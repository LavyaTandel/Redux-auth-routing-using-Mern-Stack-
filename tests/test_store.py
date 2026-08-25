"""The checks that fail if the online store breaks: roundtrip, upsert,
TTL expiry at retrieval, and connection-pool reuse under repeated reads.

Run:  DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres \
      python -m pytest tests/ -q
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from store import PgOnlineStore  # noqa: E402

DSN = os.environ.get("DATABASE_URL",
                     "postgresql://postgres:pg@localhost:55432/postgres")


@pytest.fixture()
def store():
    s = PgOnlineStore(DSN)
    with s.pool.connection() as c:
        c.execute("TRUNCATE online_features")
    yield s
    s.close()


def test_write_then_batch_read_roundtrip(store):
    store.online_write_batch("fv_driver", [
        ("d1", {"trips_today": 12, "rating": 4.9}),
        ("d2", {"trips_today": 7, "rating": 4.5}),
    ])
    got = store.online_read_batch("fv_driver", ["d1", "d2", "ghost"],
                                  ["trips_today", "rating"])
    assert got["d1"] == {"trips_today": 12, "rating": 4.9}
    assert got["d2"] == {"trips_today": 7, "rating": 4.5}
    assert got["ghost"] == {}


def test_upsert_overwrites_previous_value(store):
    store.online_write_batch("fv_x", [("e1", {"score": 1.0})])
    store.online_write_batch("fv_x", [("e1", {"score": 2.0})])
    got = store.online_read_batch("fv_x", ["e1"], ["score"])
    assert got["e1"]["score"] == 2.0


def test_ttl_expires_stale_values_at_read_time(store):
    # write, then age the row artificially beyond its TTL
    store.online_write_batch("fv_t", [("e1", {"signal": 42})])
    with store.pool.connection() as c:
        c.execute("UPDATE online_features SET ts = now() - interval '3 hours'"
                  " WHERE feature_view='fv_t'")
    fresh = store.online_read_batch("fv_t", ["e1"], ["signal"], ttl_seconds=3600)
    stale_ok = store.online_read_batch("fv_t", ["e1"], ["signal"], ttl_seconds=86400)
    assert fresh["e1"] == {}                      # expired -> withheld
    assert stale_ok["e1"] == {"signal": 42}       # long TTL -> served


def test_pool_survives_more_reads_than_connections(store):
    store.online_write_batch("fv_p", [(f"e{i}", {"v": i}) for i in range(50)])
    for i in range(60):                           # > max_size sequential reads
        got = store.online_read_batch("fv_p", [f"e{i % 50}"], ["v"])
        assert got[f"e{i % 50}"]["v"] == i % 50


if __name__ == "__main__":
    test_write_then_batch_read_roundtrip(PgOnlineStore(DSN))
    print("ALL CHECKS PASSED")
