"""Inspect tick tables in source and target databases."""

from __future__ import annotations

import psycopg

SOURCE = "postgresql://postgres:Eagle1978@localhost:5432/orderflowbot"
TARGET = "postgresql://postgres:Eagle1978@localhost:5432/orderflowdash"


def inspect(name: str, dsn: str) -> None:
    print(f"\n=== {name} ({dsn.split('@')[-1]}) ===")
    try:
        with psycopg.connect(dsn, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name
                    """
                )
                tables = [r[0] for r in cur.fetchall()]
                print("Tables:", tables)
                tick_tables = [t for t in tables if "tick" in t.lower()]
                for t in tick_tables or tables:
                    cur.execute(
                        """
                        SELECT column_name, data_type, is_nullable
                        FROM information_schema.columns
                        WHERE table_schema='public' AND table_name=%s
                        ORDER BY ordinal_position
                        """,
                        (t,),
                    )
                    cols = cur.fetchall()
                    try:
                        cur.execute(f"SELECT COUNT(*) FROM {t}")
                        cnt = cur.fetchone()[0]
                    except Exception as exc:
                        cnt = f"error: {exc}"
                    print(f"\n  {t}: {cnt} rows")
                    for c in cols:
                        print(f"    {c[0]}: {c[1]} nullable={c[2]}")
    except Exception as exc:
        print(f"ERROR: {exc}")


if __name__ == "__main__":
    inspect("source", SOURCE)
    inspect("target", TARGET)
