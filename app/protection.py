"""Request size, response headers and the number of optimizations at a time."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
# The multipart envelope and the two numbers travel in the same body as the file.
MAX_BODY_BYTES = MAX_UPLOAD_BYTES + 64 * 1024
BODY_SECONDS = 60
TOO_LARGE = "File too large (max 20 MB)."

PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
    "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
# Swagger UI is loaded from a CDN by an inline script that FastAPI writes.
DOCS_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'unsafe-inline' https://cdn.jsdelivr.net; connect-src 'self'; "
    "img-src 'self' data: https://fastapi.tiangolo.com; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
}


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        policy = DOCS_POLICY if scope.get("path") == "/docs" else PAGE_POLICY

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(HEADERS | {"Content-Security-Policy": policy})
            await send(message)

        await self._app(scope, receive, send_with_headers)


class BodyLimit:
    """Stops an upload while it arrives. Checking the size in the endpoint is too late:
    by then the whole body has been written to a temporary file."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "0")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            await JSONResponse({"detail": TOO_LARGE}, 413)(scope, receive, send)
            return

        received, complete = 0, False
        stop_at = asyncio.get_running_loop().time() + BODY_SECONDS

        async def limited_receive() -> Message:
            nonlocal received, complete
            if complete:  # What follows is the wait for a disconnect, which has no limit.
                return await receive()
            try:
                async with asyncio.timeout_at(stop_at):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(408, "The upload took too long.") from None
            received += len(message.get("body", b""))
            complete = not message.get("more_body", False)
            if received > MAX_BODY_BYTES:
                raise HTTPException(413, TOO_LARGE)
            return message

        await self._app(scope, limited_receive, send)


class SolverSlots:
    """A few optimizations run at once, a few wait, and the rest are told to come back."""

    def __init__(self, running: int, waiting: int) -> None:
        self._free = asyncio.Semaphore(running)
        self._room = running + waiting

    @asynccontextmanager
    async def take(self) -> AsyncIterator[None]:
        if self._room == 0:
            raise HTTPException(
                503, "Too many optimizations at the moment.", headers={"Retry-After": "10"}
            )
        self._room -= 1
        try:
            async with self._free:
                yield
        finally:
            self._room += 1
