# feast-feature-platform

A hardened, **Feast-style** PostgreSQL online feature store: connection
pooling (`psycopg_pool`), single-round-trip batched reads/writes, and TTL
enforced at retrieval time — the production basics the upstream contrib
Postgres store leaves on the table.

> **Attribution:** an independent implementation inspired by the semantics of
> [Feast](httpsgithub.com/feast-dev/feast)'s `OnlineStore` interface
> (`online_write_batch` / `online_read_batch` / TTL-at-retrieval). No Feast
> code is included; Feast is a trademark of its maintainers — all credit to
> the Feast project for the design vocabulary.

## Quickstart

```bash
docker run -d --name pg -e POSTGRES_PASSWORD=pg -p 55432:5432 postgres:16-alpine
pip install -r requirements.txt
export DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres

python -m pytest tests/ -q     # roundtrip · upsert · TTL expiry · pool reuse
python bench/bench.py          # throughput on your machine
```

## Design notes

- **Pool first** — every operation checks a `ConnectionPool` connection out;
  nothing opens ad-hoc connections.
- **One round trip per op** — writes go through a single `executemany` with
  `ON CONFLICT DO UPDATE`; reads use `ANY(%s)` array filters so 500 entities
  arrive in one query.
- **TTL at retrieval** — freshness window stored per feature view and enforced
  in the read's `WHERE ts >= cutoff`, mirroring Feast's retrieval-TTL option.
- **JSONB values** — typed features without schema churn.
- **ponytail:** single store class, no plugin registry; add one when there are
  two backends.

## Benchmark

PostgreSQL 16 (Docker) on this machine:

```
wrote   5000 feature-rows in 0.758s (      6,600 rows/s)
read    5000 entities   in 0.142s (     35,240 entities/s)
```

## Project evolution

* **Dec 2024** — original repo (`Redux-auth-routing-using-Mern-Stack-`)
  created during my remote full-stack internship as a React/Redux auth app.
* **Aug 2026** — rebuilt as a data-infrastructure component: the online
  feature-serving layer that ML/AI systems sit on.

## License

MIT
