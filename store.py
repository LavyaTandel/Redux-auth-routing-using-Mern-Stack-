"""A hardened, Feast-style PostgreSQL online feature store.

Interface mirrors Feast's OnlineStore semantics (`online_write_batch`,
`online_read_batch`, TTL at retrieval) while adding the production basics the
upstream contrib module lacks: a real connection pool and single-round-trip
batched reads.

Independent implementation — no Feast code copied. See README attribution.
"""

from __future__ import annotations

import os
import time

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

DDL = """
CREATE TABLE IF NOT EXISTS online_features (
  entity_id    TEXT        NOT NULL,
  feature_view TEXT        NOT NULL,
  feature_name TEXT        NOT NULL,
  value        JSONB       NOT NULL,
  ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (entity_id, feature_view, feature_name)
);
CREATE INDEX IF NOT EXISTS online_features_fv_idx ON online_features (feature_view);
"""


class PgOnlineStore:
    def __init__(self, dsn: str | None = None,
                 min_size: int = 2, max_size: int = 16) -> None:
        self.dsn = dsn or os.environ.get(
            "DATABASE_URL", "postgresql://postgres:pg@localhost:55432/postgres")
        self.pool = ConnectionPool(self.dsn, min_size=min_size,
                                   max_size=max_size, open=True)
        with self.pool.connection() as conn:
            conn.execute(DDL)

    def online_write_batch(self, feature_view: str,
                           rows: list[tuple[str, dict]],
                           ttl_seconds: int | None = None) -> int:
        """Upsert (entity_id, features{}) rows in one executemany round trip."""
        now = time.time()
        payload = []
        for entity_id, features in rows:
            for name, value in features.items():
                payload.append((entity_id, feature_view, name,
                                Jsonb({"v": value}), now))
        if not payload:
            return 0
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO online_features
                     (entity_id, feature_view, feature_name, value, ts)
                   VALUES (%s,%s,%s,%s,to_timestamp(%s))
                   ON CONFLICT (entity_id, feature_view, feature_name)
                   DO UPDATE SET value = EXCLUDED.value, ts = EXCLUDED.ts""",
                payload)
            if ttl_seconds is not None:
                # persist the freshness window alongside the row family
                cur.execute(
                    """INSERT INTO online_features
                         (entity_id, feature_view, feature_name, value, ts)
                       VALUES ('__meta__', %s, '__ttl__', to_jsonb(%s), to_timestamp(%s))
                       ON CONFLICT (entity_id, feature_view, feature_name)
                       DO UPDATE SET value = EXCLUDED.value, ts = EXCLUDED.ts""",
                    (feature_view, ttl_seconds, now))
        return len(payload)

    def _stored_ttl(self, conn, feature_view: str) -> float | None:
        row = conn.execute(
            "SELECT (value::jsonb)::text FROM online_features "
            "WHERE entity_id='__meta__' AND feature_view=%s AND feature_name='__ttl__'",
            (feature_view,)).fetchone()
        return float(row[0]) if row else None

    def online_read_batch(self, feature_view: str,
                          entity_ids: list[str],
                          feature_names: list[str],
                          ttl_seconds: int | None = None) -> dict[str, dict]:
        """Single-round-trip batched read; TTL applied at retrieval time."""
        out = {e: {} for e in entity_ids}
        if not entity_ids or not feature_names:
            return out
        cutoff = time.time() - (ttl_seconds if ttl_seconds is not None else 10**9)
        with self.pool.connection() as conn:
            stored_ttl = self._stored_ttl(conn, feature_view)
            if stored_ttl is not None:
                cutoff = min(cutoff, time.time() - stored_ttl)
            cur = conn.execute(
                """SELECT entity_id, feature_name, value
                     FROM online_features
                    WHERE feature_view = %s
                      AND entity_id   = ANY(%s)
                      AND feature_name = ANY(%s)
                      AND ts >= to_timestamp(%s)
                      AND entity_id <> '__meta__'""",
                (feature_view, entity_ids, feature_names, cutoff))
            for entity_id, name, val in cur.fetchall():
                out.setdefault(entity_id, {})[name] = val["v"]
        return out

    def close(self) -> None:
        self.pool.close()
