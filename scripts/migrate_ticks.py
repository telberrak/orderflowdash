#!/usr/bin/env python3
"""Migrate ticks from orderflowbot schema to orderflowdash simulation schema.

Source (orderflowbot.ticks):
  instrument, ts, price, size, side (enum)

Target (orderflowdash.ticks):
  symbol, ts, price, size, side

Usage:
  python scripts/migrate_ticks.py
  python scripts/migrate_ticks.py --source-dsn ... --target-dsn ...
  python scripts/migrate_ticks.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import psycopg

DEFAULT_SOURCE = os.environ.get(
    "ORDERFLOWBOT_DATABASE_URL",
    "postgresql://postgres:Eagle1978@localhost:5432/orderflowbot",
)
DEFAULT_TARGET = os.environ.get(
    "ORDERFLOWDASH_DATABASE_URL",
    "postgresql://postgres:Eagle1978@localhost:5432/orderflowdash",
)

CREATE_TARGET_SQL = """
CREATE TABLE IF NOT EXISTS ticks (
    id     BIGSERIAL PRIMARY KEY,
    symbol VARCHAR(16) NOT NULL,
    ts     TIMESTAMPTZ NOT NULL,
    price  DOUBLE PRECISION NOT NULL,
    size   DOUBLE PRECISION NOT NULL,
    side   VARCHAR(8)
);
CREATE INDEX IF NOT EXISTS idx_ticks_symbol_ts ON ticks (symbol, ts);
"""

SOURCE_COUNT_SQL = "SELECT COUNT(*), MIN(id), MAX(id) FROM ticks"
SOURCE_BATCH_SQL = """
SELECT id, instrument, ts, price, size, side::text
FROM ticks
WHERE id > %s
ORDER BY id
LIMIT %s
"""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Migrate ticks to orderflowdash database")
    p.add_argument("--source-dsn", default=DEFAULT_SOURCE)
    p.add_argument("--target-dsn", default=DEFAULT_TARGET)
    p.add_argument("--batch-size", type=int, default=50_000)
    p.add_argument("--truncate", action="store_true", help="Truncate target ticks before load")
    p.add_argument("--dry-run", action="store_true", help="Count rows only, no write")
    return p.parse_args()


def ensure_target_schema(conn: psycopg.Connection, truncate: bool) -> None:
    with conn.cursor() as cur:
        cur.execute(CREATE_TARGET_SQL)
        if truncate:
            cur.execute(
                "TRUNCATE TABLE ticks RESTART IDENTITY"
            )
    conn.commit()


def migrate(source_dsn: str, target_dsn: str, batch_size: int, truncate: bool, dry_run: bool) -> int:
    total_written = 0
    started = time.time()

    target_count = 0
    with psycopg.connect(source_dsn, connect_timeout=15) as src:
        with src.cursor() as cur:
            cur.execute(SOURCE_COUNT_SQL)
            total_rows, min_id, max_id = cur.fetchone()
            print(f"Source: {total_rows:,} ticks (id {min_id} .. {max_id})")

        if dry_run:
            print("Dry run — no data written.")
            return 0

        with psycopg.connect(target_dsn, connect_timeout=15) as dst:
            ensure_target_schema(dst, truncate=truncate)
            last_id = 0

            while True:
                with src.cursor() as read_cur:
                    read_cur.execute(SOURCE_BATCH_SQL, (last_id, batch_size))
                    rows = read_cur.fetchall()

                if not rows:
                    break

                with dst.cursor() as write_cur:
                    with write_cur.copy(
                        "COPY ticks (symbol, ts, price, size, side) FROM STDIN"
                    ) as copy:
                        for row_id, instrument, ts, price, size, side in rows:
                            copy.write_row(
                                (instrument, ts, float(price), float(size), side)
                            )

                dst.commit()
                last_id = rows[-1][0]
                total_written += len(rows)
                elapsed = time.time() - started
                rate = total_written / elapsed if elapsed > 0 else 0
                pct = total_written / total_rows * 100 if total_rows else 100
                print(
                    f"  {total_written:,} / {total_rows:,} ({pct:.1f}%) "
                    f"— {rate:,.0f} rows/s — last_id={last_id}",
                    flush=True,
                )

            with dst.cursor() as verify:
                verify.execute("SELECT COUNT(*) FROM ticks")
                target_count = verify.fetchone()[0]

    elapsed = time.time() - started
    print(f"Done: {total_written:,} rows migrated in {elapsed:.1f}s")
    print(f"Target ticks count: {target_count:,}")
    return total_written


def main() -> int:
    args = parse_args()
    try:
        migrate(
            args.source_dsn,
            args.target_dsn,
            args.batch_size,
            args.truncate,
            args.dry_run,
        )
        return 0
    except Exception as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
