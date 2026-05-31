"""Sample source ticks for migration mapping."""

import psycopg

SOURCE = "postgresql://postgres:Eagle1978@localhost:5432/orderflowbot"

with psycopg.connect(SOURCE) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT instrument FROM ticks ORDER BY instrument LIMIT 30")
        print("instruments:", [r[0] for r in cur.fetchall()])
        cur.execute("SELECT DISTINCT side::text FROM ticks LIMIT 10")
        print("side values:", [r[0] for r in cur.fetchall()])
        cur.execute("SELECT instrument, ts, price, size, side::text FROM ticks ORDER BY ts LIMIT 5")
        for r in cur.fetchall():
            print("sample:", r)
        cur.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM ticks")
        print("range:", cur.fetchone())
