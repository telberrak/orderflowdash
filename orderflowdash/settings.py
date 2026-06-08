from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml


def _settings_kwargs(cls: type, raw: dict | None) -> dict:
    allowed = {f.name for f in fields(cls)}
    return {k: v for k, v in (raw or {}).items() if k in allowed}


@dataclass
class IBKRSettings:
    host: str = "127.0.0.1"
    port: int = 7497
    client_id: int = 10
    reconnect_interval_sec: float = 5.0
    historical_cache_sec: float = 30.0
    full_snapshot_interval_sec: float = 30.0
    enabled: bool = False
    log_data: bool = True


@dataclass
class AlertSettings:
    enabled: bool = True
    sound: bool = True
    desktop: bool = True
    webhook_url: str = ""
    cooldown_sec: float = 60.0
    min_severity: str = "info"


@dataclass
class SessionSettings:
    cache_dir: str = "data/cache"
    overnight_start_hour_et: int = 18
    rth_start_hour_et: int = 9
    rth_start_minute_et: int = 30
    # HTF bar buckets for 4H resample + live candle: UTC | America/New_York
    htf_bar_timezone: str = "UTC"


@dataclass
class VolumeProfileSettings:
    value_area_pct: float = 0.70
    hvn_threshold_pct: float = 0.15
    lvn_threshold_pct: float = 0.40
    min_ticks_for_profile: int = 200
    max_session_ticks: int = 50000


@dataclass
class PostgresSettings:
    dsn: str = "postgresql://postgres:postgres@localhost:5432/orderflowdash"
    # Override with env ORDERFLOWDASH_DATABASE_URL


@dataclass
class TicksTableSettings:
    name: str = "ticks"
    symbol_col: str = "symbol"
    timestamp_col: str = "ts"
    price_col: str = "price"
    size_col: str = "size"
    side_col: str = "side"  # empty string to disable
    bid_col: str = ""
    ask_col: str = ""


@dataclass
class SimulationSettings:
    ticks_per_step: int = 50
    max_ticks_load: int = 500_000
    start_time: str = ""  # ISO8601, empty = from first tick
    end_time: str = ""


@dataclass
class WorkerSettings:
    enabled: bool = True
    poll_interval_sec: float = 0.5
    analysis_interval_sec: float = 5.0
    mock_poll_interval_sec: float = 3.0
    simulation_poll_interval_sec: float = 1.0
    symbols: list[str] = field(default_factory=list)  # empty = focus symbol only


@dataclass
class AppSettings:
    ibkr: IBKRSettings = field(default_factory=IBKRSettings)
    alerts: AlertSettings = field(default_factory=AlertSettings)
    session: SessionSettings = field(default_factory=SessionSettings)
    volume_profile: VolumeProfileSettings = field(default_factory=VolumeProfileSettings)
    postgres: PostgresSettings = field(default_factory=PostgresSettings)
    ticks_table: TicksTableSettings = field(default_factory=TicksTableSettings)
    simulation: SimulationSettings = field(default_factory=SimulationSettings)
    worker: WorkerSettings = field(default_factory=WorkerSettings)


def load_settings(path: Path | str | None = None) -> AppSettings:
    import os

    if path is None:
        path = Path(__file__).resolve().parents[1] / "config" / "settings.yaml"
    config_path = Path(path)
    raw: dict = {}
    if config_path.exists():
        with config_path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

    postgres_raw = raw.get("postgres", {})
    if env_dsn := os.environ.get("ORDERFLOWDASH_DATABASE_URL"):
        postgres_raw = {**postgres_raw, "dsn": env_dsn}

    ticks_raw = raw.get("ticks_table", {})
    for optional in ("side_col", "bid_col", "ask_col"):
        if optional in ticks_raw and ticks_raw[optional] is None:
            ticks_raw[optional] = ""

    ibkr_raw = dict(raw.get("ibkr", {}))
    if os.environ.get("ORDERFLOWDASH_USE_IBKR", "").strip().lower() in ("1", "true", "yes"):
        ibkr_raw["enabled"] = True

    return AppSettings(
        ibkr=IBKRSettings(**_settings_kwargs(IBKRSettings, ibkr_raw)),
        alerts=AlertSettings(**_settings_kwargs(AlertSettings, raw.get("alerts"))),
        session=SessionSettings(**_settings_kwargs(SessionSettings, raw.get("session"))),
        volume_profile=VolumeProfileSettings(
            **_settings_kwargs(VolumeProfileSettings, raw.get("volume_profile"))
        ),
        postgres=PostgresSettings(**_settings_kwargs(PostgresSettings, postgres_raw)),
        ticks_table=TicksTableSettings(**_settings_kwargs(TicksTableSettings, ticks_raw)),
        simulation=SimulationSettings(**_settings_kwargs(SimulationSettings, raw.get("simulation"))),
        worker=WorkerSettings(**_settings_kwargs(WorkerSettings, raw.get("worker"))),
    )
