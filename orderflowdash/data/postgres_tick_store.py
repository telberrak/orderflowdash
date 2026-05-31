"""PostgreSQL tick store — reads from the ticks table for simulation replay."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any, Iterator

from orderflowdash.data.market_state import Tick
from orderflowdash.settings import PostgresSettings, TicksTableSettings

logger = logging.getLogger(__name__)


@dataclass
class TickRange:
    symbol: str
    count: int
    start: datetime | None
    end: datetime | None


class PostgresTickStore:
    """Read-only access to historical ticks in PostgreSQL."""

    def __init__(
        self,
        postgres: PostgresSettings | None = None,
        table: TicksTableSettings | None = None,
    ) -> None:
        from orderflowdash.settings import load_settings

        app = load_settings()
        self.postgres = postgres or app.postgres
        self.table = table or app.ticks_table
        self._conn: Any = None

    def connect(self) -> bool:
        try:
            import psycopg

            self._conn = psycopg.connect(self.postgres.dsn, connect_timeout=10)
            return True
        except Exception as exc:
            logger.warning("PostgreSQL connect failed: %s", exc)
            self._conn = None
            return False

    def disconnect(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._conn = None

    @property
    def connected(self) -> bool:
        return self._conn is not None and not self._conn.closed

    def _ensure_connected(self) -> None:
        if not self.connected:
            if not self.connect():
                raise ConnectionError("PostgreSQL not connected")

    def _row_to_tick(self, row: dict) -> Tick:
        t = self.table
        ts = row[t.timestamp_col]
        if isinstance(ts, datetime) and ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)

        side_raw = row.get(t.side_col)
        side = "unknown"
        if side_raw is not None:
            s = str(side_raw).lower()
            if s in ("buy", "b", "1", "ask"):
                side = "buy"
            elif s in ("sell", "s", "-1", "bid"):
                side = "sell"

        return Tick(
            timestamp=ts,
            price=float(row[t.price_col]),
            size=float(row[t.size_col]),
            side=side,
        )

    def _base_query(self, symbol: str) -> tuple[str, list]:
        t = self.table
        sql = (
            f"SELECT {t.timestamp_col}, {t.price_col}, {t.size_col}"
            f"{f', {t.side_col}' if t.side_col else ''}"
            f"{f', {t.bid_col}' if t.bid_col else ''}"
            f"{f', {t.ask_col}' if t.ask_col else ''}"
            f" FROM {t.name}"
            f" WHERE {t.symbol_col} = %s"
        )
        return sql, [symbol.upper()]

    def get_range(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> TickRange:
        self._ensure_connected()
        t = self.table
        sql = (
            f"SELECT COUNT(*), MIN({t.timestamp_col}), MAX({t.timestamp_col})"
            f" FROM {t.name} WHERE {t.symbol_col} = %s"
        )
        params: list = [symbol.upper()]
        if start is not None:
            sql += f" AND {t.timestamp_col} >= %s"
            params.append(start)
        if end is not None:
            sql += f" AND {t.timestamp_col} <= %s"
            params.append(end)

        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            count, ts_min, ts_max = cur.fetchone()

        return TickRange(
            symbol=symbol.upper(),
            count=int(count or 0),
            start=ts_min,
            end=ts_max,
        )

    def fetch_ticks(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
        after: datetime | None = None,
        limit: int = 5000,
    ) -> list[Tick]:
        self._ensure_connected()
        t = self.table
        sql, params = self._base_query(symbol)

        if start is not None:
            sql += f" AND {t.timestamp_col} >= %s"
            params.append(start)
        if end is not None:
            sql += f" AND {t.timestamp_col} <= %s"
            params.append(end)
        if after is not None:
            sql += f" AND {t.timestamp_col} > %s"
            params.append(after)

        sql += f" ORDER BY {t.timestamp_col} ASC LIMIT %s"
        params.append(limit)

        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            columns = [desc[0] for desc in cur.description]
            rows = [dict(zip(columns, row)) for row in cur.fetchall()]

        return [self._row_to_tick(row) for row in rows]

    def fetch_ticks_for_day(self, symbol: str, day: date) -> list[Tick]:
        start = datetime.combine(day, time.min, tzinfo=timezone.utc)
        end = datetime.combine(day, time.max, tzinfo=timezone.utc)
        return self.fetch_ticks(symbol, start=start, end=end, limit=500_000)

    def iter_ticks(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
        chunk_size: int = 5000,
    ) -> Iterator[list[Tick]]:
        after: datetime | None = None
        while True:
            batch = self.fetch_ticks(
                symbol,
                start=start if after is None else None,
                end=end,
                after=after,
                limit=chunk_size,
            )
            if not batch:
                break
            yield batch
            after = batch[-1].timestamp
            if len(batch) < chunk_size:
                break
