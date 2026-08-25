"""Throughput benchmark: batched upserts + batched point-in-time reads.

Run:  DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres \
      python bench/bench.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from store import PgOnlineStore  # noqa: E402


def main(n_entities: int = 5_000) -> None:
    s = PgOnlineStore(os.environ.get(
        "DATABASE_URL", "postgresql://postgres:pg@localhost:55432/postgres"))
    with s.pool.connection() as c:
        c.execute("TRUNCATE online_features")

    t0 = time.perf_counter()
    rows = [(f"e{i}", {"f1": float(i), "f2": i % 7, "f3": f"v{i}"})
            for i in range(n_entities)]
    s.online_write_batch("fv_bench", rows)
    w_dt = time.perf_counter() - t0

    t0 = time.perf_counter()
    hits = 0
    ids = [f"e{i}" for i in range(n_entities)]
    for i in range(0, n_entities, 500):           # 500-entity batched reads
        got = s.online_read_batch("fv_bench", ids[i:i + 500], ["f1", "f2", "f3"])
        hits += len(got)
    r_dt = time.perf_counter() - t0

    print(f"wrote {len(rows):>6} feature-rows in {w_dt:.3f}s "
          f"({len(rows) / w_dt:>9,.0f} rows/s)")
    print(f"read  {hits:>6} entities   in {r_dt:.3f}s "
          f"({hits / r_dt:>9,.0f} entities/s)")
    s.close()


if __name__ == "__main__":
    main()
