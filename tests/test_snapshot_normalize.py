"""Verify snapshot normalization fixes stale schema instances."""

from datetime import datetime, timezone

from orderflowdash.data.market_state import MarketSnapshot, normalize_snapshot


class LegacySnapshot:
    """Mimics pre-schema-v2 snapshot objects held in a hot Streamlit process."""

    def __init__(self) -> None:
        self.symbol = "ES"
        self.timeframe = "5m"
        self.current_price = 5200.0
        self.timestamp = datetime.now(timezone.utc)
        self.bars = []
        self.recent_ticks = []
        self.connected = True
        self.data_source = "mock"


def test_normalize_snapshot_adds_missing_fields() -> None:
    legacy = LegacySnapshot()
    assert not hasattr(legacy, "volume_profile_source")

    fixed = normalize_snapshot(legacy)  # type: ignore[arg-type]
    assert fixed.volume_profile_source == "bars"
    assert fixed.htf_bars == {}
    assert fixed.hvn_levels == []
    assert fixed.symbol == "ES"
