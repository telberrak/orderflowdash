from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from orderflowdash.settings import SessionSettings, load_settings


@dataclass
class SessionLevels:
    symbol: str
    session_date: str
    pdh: float | None = None
    pdl: float | None = None
    pdc: float | None = None
    onh: float | None = None
    onl: float | None = None
    weekly_high: float | None = None
    weekly_low: float | None = None
    session_high: float | None = None
    session_low: float | None = None
    updated_at: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> SessionLevels:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class SessionStore:
    """Persistent cache for PDH/PDL, ONH/ONL, and weekly levels."""

    def __init__(
        self,
        cache_dir: Path | str | None = None,
        settings: SessionSettings | None = None,
    ) -> None:
        app = load_settings()
        self.settings = settings or app.session
        base = Path(cache_dir) if cache_dir else Path(__file__).resolve().parents[2]
        self.cache_dir = base / self.settings.cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "session_levels.json"
        self._data: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.cache_file.exists():
            return {}
        try:
            with self.cache_file.open(encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save(self) -> None:
        with self.cache_file.open("w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)

    def _key(self, symbol: str, session_date: date | None = None) -> str:
        d = session_date or date.today()
        return f"{symbol.upper()}:{d.isoformat()}"

    def get(self, symbol: str, session_date: date | None = None) -> SessionLevels | None:
        raw = self._data.get(self._key(symbol, session_date))
        if not raw:
            return None
        return SessionLevels.from_dict(raw)

    def save(self, levels: SessionLevels) -> None:
        levels.updated_at = datetime.now(timezone.utc).isoformat()
        self._data[self._key(levels.symbol, date.fromisoformat(levels.session_date))] = asdict(
            levels
        )
        self._save()

    def update_from_bars(
        self,
        symbol: str,
        daily_bars: list,
        intraday_bars: list,
        weekly_bars: list | None = None,
    ) -> SessionLevels:
        today = date.today().isoformat()
        levels = self.get(symbol) or SessionLevels(symbol=symbol.upper(), session_date=today)

        if len(daily_bars) >= 2:
            prior = daily_bars[-2]
            levels.pdh = prior.high
            levels.pdl = prior.low
            levels.pdc = prior.close

        if intraday_bars:
            highs = [b.high for b in intraday_bars]
            lows = [b.low for b in intraday_bars]
            levels.session_high = max(highs)
            levels.session_low = min(lows)

            overnight = self._overnight_bars(intraday_bars)
            if overnight:
                levels.onh = max(b.high for b in overnight)
                levels.onl = min(b.low for b in overnight)

        if weekly_bars:
            levels.weekly_high = max(b.high for b in weekly_bars)
            levels.weekly_low = min(b.low for b in weekly_bars)

        self.save(levels)
        return levels

    def _overnight_bars(self, bars: list) -> list:
        """Bars before RTH open (approximate overnight session)."""
        rth_hour = self.settings.rth_start_hour_et
        rth_min = self.settings.rth_start_minute_et
        overnight: list = []
        for bar in bars:
            ts = bar.timestamp
            if ts.hour < rth_hour or (ts.hour == rth_hour and ts.minute < rth_min):
                overnight.append(bar)
        return overnight
