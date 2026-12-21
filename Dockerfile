FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --requirement requirements.txt \
    && useradd --system --uid 10001 app
COPY app ./app
COPY example_returns.csv .
USER app
# One BLAS thread: the matrices are small and the container has a fraction of a CPU.
ENV PORT=8000 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/health\", timeout=2)"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --no-server-header"]
