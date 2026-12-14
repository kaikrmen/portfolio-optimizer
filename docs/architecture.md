# From demo to production

This is a design, not a description of what runs today. The demo is one stateless container. The question here is what it would take to serve paying clients who need every result to be reproducible.

```mermaid
flowchart LR
    client[Client] --> gateway[API gateway<br>keys, quotas, TLS]
    gateway --> api[API<br>stateless containers]
    api -- small problem --> client
    api -- large problem: 202 and a job id --> queue[(Queue)]
    queue --> workers[Workers<br>same optimizer code]
    api --> cache[(Cache)]
    api --> database[(PostgreSQL<br>jobs and results)]
    workers --> database
    api --> files[(Object storage<br>input files by hash)]
    workers --> files
```

## Parts

1. **Gateway.** Authentication per client, quotas, TLS and the request size limit. None of that belongs in the optimizer.
2. **API.** Validates the input. A few dozen assets are solved in milliseconds and answered directly. Hundreds of assets, backtests or batches become a job, and the answer is `202` with its id.
3. **Queue and workers.** The workers run the same optimizer code and scale with the length of the queue, so one heavy client does not block the others.
4. **Storage.** Input files in object storage under their hash. PostgreSQL holds the jobs: client, parameters, optimizer version, state, times and result. Together they allow any portfolio to be rebuilt exactly, which matters in a regulated setting.
5. **Cache.** The key is file hash, parameters and optimizer version. The same question gets the same answer without solving it again.

## Delivery

- **Managed containers** (ECS Fargate or Cloud Run), not Kubernetes. A stateless API with workers does not justify operating a cluster. Moving later is easy because everything is already a container.
- **Infrastructure as code**, so that staging and production are the same.
- **Numerical regression tests in CI.** If a change moves the weights of known portfolios beyond a tolerance, the pull request fails.
- **Gradual rollout** with automatic rollback when errors rise.
- **Versioned methodology.** Every answer names the optimizer version. A new method is a new version that can run next to the old one, because clients notice when yesterday's portfolio changes.

## Operation

- Structured logs with job and client ids, and traces across API, queue and workers.
- Metrics: latency, solver time, queue length, errors per client, and the share of infeasible requests. A jump in the last one usually means that a client changed its data format.
- Alerts on objectives instead of on machines. A starting point: 95% of direct answers under 2 seconds, fewer than 0.5% errors.

## Security

- Secrets in a secret manager, encryption at rest and in transit.
- A retention period for client files, agreed with the client.
- Data and quotas separated per client.

## The trade-off

This splits fast work from heavy work and stores enough to repeat any result. The price is a queue, a database and a cache to operate. With a handful of clients I would start with the API and PostgreSQL only, and add the queue when the first large problem shows up.
