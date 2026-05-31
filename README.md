# OrderFlowDash

Professional multi-instrument order flow decision workstation for futures traders.

OrderFlowDash transforms raw IBKR market data into a single actionable decision: **LONG**, **SHORT**, or **WAIT**.

## Features

- **Auction Map** — PDH/PDL, ONH/ONL, VWAP, POC, VAH/VAL, value/VWAP classification
- **HTF + Session Bias** — Multi-timeframe bias scoring and day type detection
- **Order Flow Control** — Tick-classified delta, cumulative delta, buyer/seller control
- **Behaviour Engine** — Effort vs result, absorption, exhaustion, acceptance/rejection
- **Volume Profile** — POC, VAH, VAL, HVN, LVN from session ticks (preferred) or bars
- **Multi-Timeframe HTF** — Separate Daily/4H/1H/15m/5m bar series for bias engine
- **Double Distribution** — Day type detection from HVN/LVN structure
- **Per-Instrument Alerts** — Configurable thresholds and alert types in `config/alert_rules.yaml`
- **Liquidity Engine** — Ranked upside/downside targets including HVN/LVN nodes
- **Risk/Reward** — Entry, stop, targets with 2:1 minimum RR
- **Final Decision** — Scored LONG / SHORT / WAIT with confidence, reasons, and alerts
- **IBKR Integration** — Live quotes, historical bars, tick-by-tick, auto-reconnect
- **Session Store** — Persistent PDH/PDL, ONH/ONL, weekly levels
- **Alerts** — Sound, desktop notifications, webhook (Discord/Slack)

## Quick Start

```bash
pip install -e ".[dev,notifications]"
python -m orderflowdash.serve
```

Open `http://localhost:8501`.

## IBKR Connection

1. Start TWS or IB Gateway with API enabled.
2. Default ports: **7497** (paper TWS), **7496** (live), **4002** (Gateway paper).
3. Enable **Use IBKR** in the dashboard.
4. Configure host/port/client ID in **Settings** or `config/settings.yaml`.

The system falls back to mock data if IBKR is unavailable.

## Configuration

### Instruments (`config/instruments.yaml`)

Add new futures without code changes:

```yaml
instruments:
  MY_SYMBOL:
    symbol: MY_SYMBOL
    description: My Future
    tick_size: 0.25
    point_value: 50.0
    multiplier: 50
    currency: USD
    exchange: CME
    category: custom
```

### Alert rules (`config/alert_rules.yaml`)

```yaml
instruments:
  ES:
    min_confidence: 78
    alert_types: [absorption, high_quality_setup, liquidity_approach]
  CL:
    min_confidence: 82
    cooldown_sec: 90
```

### Settings (`config/settings.yaml`)

```yaml
ibkr:
  host: "127.0.0.1"
  port: 7497
  client_id: 10

alerts:
  enabled: true
  sound: true
  desktop: true
  webhook_url: ""      # paste Discord/Slack webhook
  cooldown_sec: 60
```

## Architecture

```
orderflowdash/
├── dashboards/professional_dashboard.py
├── engines/              # Analysis + volume profile
├── models/                 # Metadata, decisions, liquidity
├── data/
│   ├── ibkr_client.py      # Full IBKR integration
│   ├── tick_processor.py   # Bid/ask trade classification
│   ├── session_store.py    # Persistent session levels
│   └── data_provider.py    # Unified mock/IBKR access
├── alerts/alert_service.py # Sound, desktop, webhook
└── ui/                     # Terminal theme + layout
config/
├── instruments.yaml
└── settings.yaml
data/cache/                 # Session level persistence
```

## Tests

```bash
pytest
```

## Decision Logic

| Condition | Output |
|-----------|--------|
| LongScore ≥ 75, exceeds ShortScore by 20, RR ≥ 2:1 | **LONG** |
| ShortScore ≥ 75, exceeds LongScore by 20, RR ≥ 2:1 | **SHORT** |
| Otherwise | **WAIT** |

## Supported Markets

Equity index (ES, NQ, RTY, YM + micros), Energy (CL, NG), Metals (GC, SI, HG), Treasuries (ZN, ZF, ZB), Currencies (6E, 6B, 6J, 6A), Agriculture (ZC, ZS, ZW).
