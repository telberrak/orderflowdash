# OrderFlowDash — Panel Logic Reference

This document explains **how every dashboard box is calculated**, what it means for trading, and where the code lives. Use it to interpret the UI and to verify behaviour against the engines.

**Related:** [`PANEL_CALCULATIONS.md`](PANEL_CALCULATIONS.md) (older audit; prefer this file for decision/scoring/HTF updates).

---

## Table of contents

1. [Data flow](#data-flow)
2. [Shared inputs (`MarketSnapshot`)](#shared-inputs-marketsnapshot)
3. [Row 1 — Intel](#row-1--intel)
4. [Row 2 — Main](#row-2--main)
5. [Row 3 — Analytics](#row-3--analytics)
6. [Row 4 — Decision](#row-4--decision)
7. [Trade scoring & decision architecture](#trade-scoring--decision-architecture)
8. [Cross-panel dependencies](#cross-panel-dependencies)
9. [Source file index](#source-file-index)

---

## Data flow

```
DataProvider (mock / simulation / IBKR)
        │
        ▼
  MarketSnapshot          ← prices, levels, bars, order flow (chart TF)
        │
        ▼
  AnalysisPipeline.run()
        │
        ├── VolumeProfileEngine (POC / VAH / VAL when enough ticks)
        ├── AuctionLevelsEngine
        ├── MarketStructureEngine
        ├── OrderFlowMetricsEngine
        ├── AbsorptionExhaustionEngine
        ├── LiquidityEngine
        ├── RiskRewardEngine (long + short)
        ├── ReversalContinuationEngine
        ├── ConflictEngine (inside DecisionEngine)
        └── DecisionEngine → TradeDecision
        │
        ▼
  AnalysisBundle + intel engines (volatility, inventory, day type, internals, alert log)
        │
        ▼
  UI panel renderers → HTML partials (polled / worker refresh)
```

**Acceptance / Rejection** panel uses `AcceptanceEngine` separately in `web/context.py` (same snapshot; not in the core bundle).

**Refresh:** Each cycle builds a new snapshot, runs the pipeline once, then renders panels.

---

## Shared inputs (`MarketSnapshot`)

| Field | Meaning |
|-------|---------|
| `current_price` | Last trade or forming bar close |
| `pdh`, `pdl`, `pdc` | Prior day high / low / close |
| `onh`, `onl` | Overnight high / low |
| `vwap`, `poc`, `vah`, `val` | Session auction references |
| `session_high`, `session_low` | Current session range |
| `buy_volume`, `sell_volume` | Often **chart-timeframe** scoped via `metrics_for_timeframe` |
| `bars` | Selected chart timeframe OHLCV |
| `htf_bars` | `Daily`, `4H`, `1H`, `15m`, `5m`, … |
| `recent_ticks` | Short tick buffer (momentum) |
| `internals_feed` | SPY/QQQ, VIX, TICK, ADD (live or sim) |
| `overnight_session` | Pre-RTH stats for inventory |

Tick ↔ point conversion: `InstrumentMetadata` (`config/instruments.yaml`).

---

## Row 1 — Intel

### MARKET INTERNALS (`intel-mkt`)

| Item | Logic |
|------|--------|
| **SPY / QQQ** | ES → SPY % change; NQ/MNQ → QQQ. Live feed only when `source=live`; else N/A or sim/replay label. |
| **VIX** | % change; vote inverted for bias (lower VIX = bullish vote). |
| **TICK / ADD** | Signed breadth; sim values suffixed **SIM**. |
| **INTERNALS BIAS** | Majority of confirmation votes (ES: SPY, VIX, TICK, ADD, breadth; NQ: QQQ, VIX, mega-cap basket). |

**Engine:** `engines/market_internals_engine.py` · **UI:** `ui/panels/market_internals.py`

---

### VOLATILITY STATE (`intel-vol`)

| Item | Logic |
|------|--------|
| **ATR (14)** | Wilder ATR on True Range; bars = selected timeframe (`snapshot.bars` or `htf_bars[tf]`). Needs ≥15 bars or N/A. |
| **Today's range** | `session_high − session_low` |
| **Range completion** | `today_range / expected_range × 100` (expected = prior day range or 30d avg) |
| **Vs 30D avg** | % vs mean of last 30 daily ranges |
| **State** | EXTREME / HIGH / LOW / NORMAL from completion and vs-30D thresholds |

**Engine:** `engines/volatility_engine.py` · **UI:** `ui/panels/volatility_state.py`

---

### INVENTORY (FUTURES) (`intel-inv`)

Overnight session only (not full RTH).

| Item | Logic |
|------|--------|
| **Overnight inventory** | `long_pct` display: `X% LONG` or `(100−X)% SHORT` |
| **Bias** | LONG if `long_pct ≥ 58`, SHORT if `≤ 42`, else NEUTRAL |
| **Risk** | HIGH if `≥ 70` or `≤ 30`; MEDIUM if `≥ 60` or `≤ 40`; else LOW |
| **Likely motive** | Crowding + failure at ONH/ONL/PDC/VWAP → liquidation/correction labels |

**`long_pct`:** blend of overnight range position (45%), delta skew (35%), vs PDC (20%).

**Engine:** `engines/inventory_engine.py` · **UI:** `ui/panels/inventory_state.py`

---

### DAY TYPE (`intel-day`)

| Item | Logic |
|------|--------|
| **Headline** | `MarketStructureEngine.day_type` → label (TREND DAY UP, BALANCE DAY, …) |
| **Day quality** | Trend days: move % of session range + bias alignment → GOOD / FAIR / POOR |
| **Open type** | First 3 bars vs PDC/VWAP |
| **Inside day** | Session inside prior day range |
| **Balance status** | Inside / outside / testing PDH/PDL |

**Engine:** `engines/day_type_engine.py` (structure from `market_structure_engine.py`)

---

### ALERTES (`intel-news`)

Event log (max 10 entries). Fires on **state transitions**; 60s dedupe per key.

Categories: ORDER FLOW, LIQUIDITY, AUCTION, RISK, MARKET STRUCTURE, SYSTEM. Examples: absorption, initiative change, near liquidity (20t), failed auction, VWAP cross, RR quality, high-quality setup (legacy score rules), feed failure.

**Engine:** `engines/alert_log_engine.py` · **UI:** `ui/panels/alertes.py`

---

## Row 2 — Main

### CHART (`chart`)

Plotly: last ~120 bars at selected TF; forming bar synced to latest tick; session VWAP overlay; horizontal levels (ONH, ONL, PDH, PDL, VAH, VAL, POC, session H/L). Y-axis uses instrument `tick_size`.

**UI:** `ui/charts.py`, `ui/panels/chart.py`, `web/static/dashboard.js`

---

### AUCTION MAP (`auction`)

| Item | Logic |
|------|--------|
| **Current price** | Latest tick or `current_price` |
| **Value** | Above VAH / below VAL / inside value |
| **VWAP** | At (within 1 tick) / above / below |
| **Level ladder** | Distance in points and ticks to PDH, PDL, PDC, ONH, ONL, VWAP, POC, VAH, VAL, weekly H/L |
| **Rail** | Dots scaled between min/max displayed levels |

**Engine:** `engines/auction_levels_engine.py` · **UI:** `ui/panels/auction.py`

---

### HTF BIAS (`htf`)

**Per timeframe (Daily, 4H, 1H, 15m, 5m):** uses **only** `htf_bars[tf]` — the **current (forming) candle**:

- Compare **live close** (`snapshot.current_price` when set) vs **bar open**
- `close > open` → **Bullish**; `close < open` → **Bearish**; else Neutral
- Strength = body size relative to candle range (clamped ±100)

No multi-bar trend structure on this row (by design: reflects *now*, not lagging structure).

| Item | Logic |
|------|--------|
| **BIAS SCORE (footer)** | Weighted signed score over available TFs: Daily 30%, 4H 25%, 1H 20%, 15m 15%, 5m 10% → mapped to **0–100** (`50 + signed×50`). UI shows **`round(score/2)/50`**. |
| **Day type** (internal) | Double distribution, trend % of range, balance, inside, failed breakout — feeds DAY TYPE panel |

**Engine:** `engines/market_structure_engine.py` · **UI:** `ui/panels/htf.py`

---

### ACCEPTANCE / REJECTION (`acceptance`)

Independent of behaviour panel’s `acceptance` enum. Evaluates key levels with **3-close hold** rules and tick bands:

| Row | States |
|-----|--------|
| Above VWAP | ACCEPTED / TESTING (4t) / REJECTED / NOT REACHED |
| Above VAH / below VAL | Similar with value context |
| At ONH, PDH, session high | Break + hold vs reject (40t testing) |
| At ONL, PDL, session low | Mirror support |

Footer: **LATEST BREAK**, **FAILED AUCTION**, **REJECTION LEVEL**.

**Engine:** `engines/acceptance_engine.py` · **UI:** `ui/panels/acceptance.py`

---

## Row 3 — Analytics

### ORDER FLOW CONTROL (`orderflow`)

**Delta scope (chart timeframe):** providers call `metrics_for_timeframe(ticks, timeframe, bars)`:

- **DELTA (TF BAR):** buy − sell for ticks in the **current bar bucket** only
- **CUM DELTA (TF):** sum of per-bar deltas across loaded `bars` for that TF

| Item | Logic |
|------|--------|
| **Buy / sell volume** | Classified tick volume (tick rule) for current bar or bar fallback |
| **Control** | Not delta alone — see below |
| **Delta trend** | Last bar delta vs avg of prior 4: RISING >105%, FALLING <95% |
| **Volume trend** | Last bar vol vs prior avg: RISING >110%, FALLING <90% |
| **Imbalance** | BUY SIDE if buyer ≥55%; SELL SIDE if seller ≥55%; else BALANCED |

**Control states:**

| State | When |
|-------|------|
| **Strong Buyers** | Buyer % ≥55, price up, tick/volume/delta response not “poor” |
| **Weak Buyers** | Buyer dominance but flat/down or poor response |
| **Strong Sellers** | Seller % ≥55, price down, good response |
| **Weak Sellers** | Seller dominance but poor response |
| **Neutral** | Neither side ≥55% |

**Engine:** `engines/orderflow_metrics_engine.py` · **UI:** `ui/panels/orderflow_control.py`

---

### BEHAVIOUR / EFFORT VS RESULT (`behaviour`)

Uses last **5 bars** (window) for price result; session **10 bars** for phase.

| Concept | Formula |
|---------|---------|
| **Dominant side** | ≥55% volume on one side or delta-led |
| **Effort** | `min(1, max(dom_pct, |delta|/total×2))` |
| **Result score** | −100..+100: signed price change vs expected move (avg range) |
| **Price direction** | UP / DOWN / FLAT vs 15% of expected move |

**Behaviour states (simplified):**

| State | Idea |
|-------|------|
| **Initiative Buying** | Buyers dominant, price up meaningfully |
| **Initiative Selling** | Sellers dominant, price down |
| **Seller Absorption** | Buyers aggressive, price flat/up little |
| **Buyer Absorption** | Sellers aggressive, price flat/down little |
| **Strong * Absorption** | Failed initiative (larger counter-move) |
| **Neutral** | Low effort |

**Absorption strength / confidence:** effort, delta divergence, failed price progress, persistence.

**Acceptance** (for scoring): breakout acceptance vs failed auction from snapshot levels.

**Engine:** `engines/absorption_exhaustion_engine.py` · **UI:** `ui/panels/behaviour.py`

---

### LIQUIDITY POOL (NEAREST) (`liquidity`)

Builds upside/downside pools from: PDH/PDL, ONH/ONL, session H/L, VWAP, VAH/VAL, POC, equal highs/lows, swings, HVN/LVN, round numbers. Sorted by distance; merge within 2 ticks; **max 4 per side**.

**Engine:** `engines/liquidity_engine.py` · **UI:** `ui/panels/liquidity.py`

---

### RISK / REWARD CALCULATOR (`rr`)

Separate **LONG** and **SHORT** columns.

| Item | Logic |
|------|--------|
| **Entry** | ±2 ticks around price; VWAP anchor when responsive near VWAP |
| **Stop** | Nearest invalidation (VWAP, VAL/VAH, ONL/ONH, PDL/PDH, swing, absorption window) ±2 ticks |
| **Target 1** | Nearest liquidity if ≥2R; else 2× risk |
| **Target 2** | Next liquidity or 3× risk |
| **R:R** | Reward / risk to T1 |
| **Status** | VALID if R:R ≥ **2.0**; MARGINAL if ≥ **1.5**; else INVALID |

**Engine:** `engines/risk_reward_engine.py` · **UI:** `ui/panels/risk_reward.py`

---

## Row 4 — Decision

### TRADE QUALITY SCORE (`trade-quality`)

Scores the **favoured direction**: LONG/SHORT decision → that side; otherwise higher of long/short score.

Five components **0–10** each; **TOTAL = sum × 2** (max 100):

| Component | Drivers |
|-----------|---------|
| **LOCATION** | HTF bias, value position, VWAP side |
| **CONTROL** | Strong / weak / neutral control aligned with direction |
| **BEHAVIOUR** | Initiative aligned; penalize opposing absorption |
| **LIQUIDITY** | Distance to nearest target (ticks) |
| **RISK / REWARD** | Valid 2:1+ RR vs marginal vs invalid |

**UI:** `ui/panels/trade_quality.py` (no separate engine)

---

### SCORES (`scores`)

Displays outputs from `DecisionEngine` + `trade_scoring.py`:

| Field | Meaning |
|-------|---------|
| **LONG / SHORT SCORE** | 0–100 weighted composites (see [Trade scoring](#trade-scoring--decision-architecture)) |
| **LONG / SHORT EDGE** | NO EDGE / WEAK / DEVELOPING / TRADEABLE / STRONG from score bands |
| **TRADE READINESS** | % of “to become” checklist items met + label |
| **BIAS** | Market bias enum |
| **STATE** | Trade state enum |

**UI:** `ui/panels/scores.py`

---

### FINAL DECISION (`decision`)

Three-layer discretionary model (not a single LONG/SHORT/WAIT label).

| Field | Meaning |
|-------|---------|
| **MARKET BIAS** | STRONG BULLISH / BULLISH / NEUTRAL / BEARISH / STRONG BEARISH |
| **TRADE STATE** | See [Trade states](#trade-states) |
| **CONFIDENCE** | Score adjusted for conflict penalty |
| **READINESS** | e.g. `67/100 (Developing)` |
| **MISSING** | Pending checklist items (when applicable) |
| **TO BECOME LONG / SHORT** | ✓ met vs pending conditions |
| **MAJOR BLOCKERS** | What prevents activation |

**Legacy `Decision` enum** (LONG/SHORT/WAIT) still exists for alerts; only **LONG ACTIVE** / **SHORT ACTIVE** map to LONG/SHORT.

**UI:** `ui/panels/decision_panel.py` · **Engine:** `engines/decision_engine.py`

---

### REVERSAL & CONTINUATION PROBABILITY (`alerts`)

Four outcomes normalized to **100%**: bear/bull reversal and bear/bull continuation.

Uses auction, structure, order flow, behaviour, liquidity, RR, stretch from PDC/VWAP/expected move, divergence, absorption, failed breaks. Per-timeframe overlay + consensus across 1m/5m/15m/1H.

**Engine:** `engines/reversal_continuation_engine.py` · **UI:** `ui/panels/reversal_probability.py`

---

## Trade scoring & decision architecture

### Weighted long / short scores

`compute_long_score` / `compute_short_score` in `engines/trade_scoring.py`:

| Component | Weight |
|-----------|--------|
| Behaviour | **25%** |
| Order flow control | **20%** |
| Acceptance / rejection | **20%** |
| HTF bias | **15%** |
| Liquidity | **10%** |
| Probability (reversal engine) | **10%** |

Each component is 0–100; weighted sum clamped 0–100. RR is **not** in the weighted sum but gates **ACTIVE** state.

**Behaviour component examples:** Initiative buying ≈95; responsive buying ≈75; opposing absorption ≈10–15; absorption on your side can add with strength.

**Acceptance component:** Accepted breakout high; rejected/failed low; VWAP/value position fills mid scores.

**HTF component:** From `bias_score` (50 neutral) and count of bullish/bearish TF rows (+8 to +25).

**Wait score:** Rises when scores are close, below tradeable threshold, poor RR, blockers, conflict, failed auction, liquidity without acceptance — feeds neutral/chop detection.

---

### Market bias (Layer 1)

Point system (`DecisionEngine._market_bias`): bullish vs bearish votes from:

- Long−short score gap (±12 / ±25 thresholds)
- Initiative / absorption behaviour
- Order flow control
- Accepted breakout + VWAP side; rejected/failed auction
- ≥3 bullish or bearish HTF candles
- Reversal engine primary key (bull/bear cont or rev)

| Net votes | Bias |
|-----------|------|
| ≥3 | STRONG BULLISH |
| ≥1 | BULLISH |
| ≤−3 | STRONG BEARISH |
| ≤−1 | BEARISH |
| else | NEUTRAL |

---

### Trade states (Layer 2)

Constants (`engines/edge_bands.py`): `ACTIVE_SCORE=85`, `SETUP_SCORE=65`, `OPPOSITE_MAX=35`, `TRADEABLE_SCORE=75`.

Evaluated in order:

| State | Conditions |
|-------|------------|
| **LONG ACTIVE** | `long ≥ 85`, long ≥ short+15, long RR valid (≥2:1), **no hard long blockers** → legacy `Decision.LONG` |
| **SHORT ACTIVE** | Mirror for short |
| **LONG SETUP FORMING** | `long ≥ 65`, `short ≤ 35`, **no hard blockers** (soft OK, e.g. near equal high) |
| **SHORT SETUP FORMING** | Mirror |
| **WAIT FOR LONG CONFIRMATION** | Bullish or strong bullish bias, not setup/active |
| **WAIT FOR SHORT CONFIRMATION** | Bearish bias, not setup/active |
| **NEUTRAL** | Everything else (including no-edge chop) |

**Hard blockers** (block ACTIVE and SETUP): opposing initiative/absorption, rejected/failed auction, order flow strongly against side (unless absorption explains it).

**Soft blockers** (listed, do not block SETUP): price within 8 ticks of nearest opposing liquidity; no delta expansion.

---

### Readiness (Layer 3)

`TradeReadiness` = % of checklist items met for the active direction (from market bias or higher score).

| Score | Label |
|-------|--------|
| 0–30 | Not Tradeable |
| 31–50 | Weak |
| 51–70 | Developing |
| 71–85 | Tradeable |
| 86–100 | High Conviction |

**To become long** checklist: hold above VWAP; positive delta expansion; long score >75; initiative/responsive buying; acceptance above value/VWAP; RR ≥2:1; no major blockers.

**To become short:** acceptance below value/session low; initiative selling; negative delta expansion; short score >75; RR; no blockers.

---

### Edge bands

| Long/short score | Edge label |
|------------------|------------|
| ≥90 | STRONG |
| ≥75 | TRADEABLE |
| ≥60 | DEVELOPING |
| ≥40 | WEAK |
| <40 | NO EDGE |

---

### Conflict engine

Adds **LOW / MEDIUM / HIGH** conflict when structure, auction, flow, and behaviour disagree (e.g. bullish HTF but seller control, above VWAP with negative delta, absorption vs delta).

| Level | Confidence penalty |
|-------|-------------------|
| HIGH (≥7 pts) | −20 |
| MEDIUM (≥4) | −10 |
| LOW | −4 if any reason |

---

## Cross-panel dependencies

```mermaid
flowchart TB
  subgraph inputs [Snapshot]
    SNAP[MarketSnapshot]
  end

  subgraph core [AnalysisPipeline]
    AUC[AuctionLevels]
    MS[MarketStructure]
    OF[OrderFlowMetrics]
    BEH[AbsorptionExhaustion]
    LIQ[Liquidity]
    RR[RiskReward]
    RCP[ReversalContinuation]
    DEC[DecisionEngine]
  end

  SNAP --> core
  MS --> HTF[HTF BIAS]
  MS --> DAY[DAY TYPE]
  AUC --> AMAP[AUCTION MAP]
  OF --> OFP[ORDER FLOW]
  BEH --> BEHP[BEHAVIOUR]
  LIQ --> LIQP[LIQUIDITY]
  RR --> RRP[RISK REWARD]
  RCP --> ALERTS[REVERSAL PROB]
  DEC --> SCORES[SCORES]
  DEC --> FD[FINAL DECISION]
  DEC --> TQ[TRADE QUALITY]
  ACC[AcceptanceEngine] --> ACCP[ACCEPTANCE PANEL]
```

---

## Source file index

| Panel ID | Title | Engine | UI renderer |
|----------|-------|--------|-------------|
| `intel-mkt` | Market Internals | `market_internals_engine.py` | `market_internals.py` |
| `intel-vol` | Volatility State | `volatility_engine.py` | `volatility_state.py` |
| `intel-inv` | Inventory | `inventory_engine.py` | `inventory_state.py` |
| `intel-day` | Day Type | `day_type_engine.py` | `day_type_state.py` |
| `intel-news` | Alertes | `alert_log_engine.py` | `alertes.py` |
| `chart` | Chart | bar builder + charts | `chart.py` / `charts.py` |
| `auction` | Auction Map | `auction_levels_engine.py` | `auction.py` |
| `htf` | HTF Bias | `market_structure_engine.py` | `htf.py` |
| `acceptance` | Acceptance / Rejection | `acceptance_engine.py` | `acceptance.py` |
| `orderflow` | Order Flow Control | `orderflow_metrics_engine.py` | `orderflow_control.py` |
| `behaviour` | Behaviour | `absorption_exhaustion_engine.py` | `behaviour.py` |
| `liquidity` | Liquidity Pool | `liquidity_engine.py` | `liquidity.py` |
| `rr` | Risk / Reward | `risk_reward_engine.py` | `risk_reward.py` |
| `trade-quality` | Trade Quality | (panel logic) | `trade_quality.py` |
| `scores` | Scores | `trade_scoring.py` + `decision_engine.py` | `scores.py` |
| `decision` | Final Decision | `decision_engine.py` | `decision_panel.py` |
| `alerts` | Reversal & Continuation | `reversal_continuation_engine.py` | `reversal_probability.py` |

**Orchestration:** `engines/pipeline.py`, `web/context.py`, `web/panels.py`

**Models:** `models/trade_decision.py` (`MarketBias`, `TradeState`, `TradeDecision`)

---

## Quick interpretation guide

| You see | It usually means |
|---------|------------------|
| BULLISH BIAS + LONG SETUP FORMING | Direction aligned; score edge present; still missing activation checklist (RR, delta expansion, score >75, etc.) |
| WAIT FOR LONG CONFIRMATION | Bullish lean but scores not in setup band or hard conflict present |
| NEUTRAL + low scores | No directional edge — different from strong bullish WAIT |
| Weak Buyers + Initiative Buying | Aggressive buys not translating (check absorption / blockers) |
| HTF all Bullish but NEUTRAL bias | Intraday flow/behaviour may offset HTF candle votes |

---

*Last updated for the 3-layer decision model, weighted trade scoring, current-candle HTF bias, and chart-timeframe delta.*
