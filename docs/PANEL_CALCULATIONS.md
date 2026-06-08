# Panel Calculations Reference

> **Updated reference:** See **[PANEL_LOGIC.md](PANEL_LOGIC.md)** for the current 3-layer decision model, weighted trade scoring, current-candle HTF bias, and chart-timeframe delta. This file is kept for detailed per-field notes; some decision/scoring/HTF sections here may be outdated.

This document explains **how every value shown in each dashboard box is computed**, so you can verify correctness against the code.

## Data flow overview

```
DataProvider (mock / simulation / IBKR)
        │
        ▼
  MarketSnapshot          ← raw prices, levels, bars, order flow
        │
        ▼
  AnalysisPipeline.run()  ← core engines (single pass per refresh)
        │
        ├── AuctionLevelsEngine
        ├── MarketStructureEngine
        ├── OrderFlowMetricsEngine
        ├── AbsorptionExhaustionEngine
        ├── LiquidityEngine
        ├── RiskRewardEngine (long + short)
        ├── DecisionEngine
        └── ReversalContinuationEngine
        │
        ▼
  AnalysisBundle + intel engines (volatility, inventory, day type, market internals, alert log)
        │
        ▼
  UI panel renderers → HTML partials
```

**Source files**

| Layer | Path |
|-------|------|
| Snapshot schema | `orderflowdash/data/market_state.py` |
| Pipeline | `orderflowdash/engines/pipeline.py` |
| Panel registry | `orderflowdash/web/panels.py` |
| Web wiring | `orderflowdash/web/context.py` |

**Refresh:** Each poll cycle fetches a new `MarketSnapshot`, runs the pipeline once, then renders panels from the bundle.

---

## Shared inputs: `MarketSnapshot`

Most calculations depend on fields populated by the data provider:

| Field | Meaning | Typical source |
|-------|---------|----------------|
| `current_price` | Last traded price | Ticks / last bar close |
| `pdh`, `pdl`, `pdc` | Prior day high / low / close | Session store / prior-day ticks |
| `onh`, `onl` | Overnight high / low | Pre-RTH bars |
| `vwap` | Session VWAP | Tick or bar VWAP |
| `poc`, `vah`, `val` | Volume profile nodes | `VolumeProfileEngine` |
| `session_high`, `session_low` | Current session range | Session ticks / bars |
| `buy_volume`, `sell_volume`, `delta` | Session order flow | `TickProcessor` |
| `cumulative_delta` | Running delta | Tick processor |
| `trade_count`, `avg_trade_size` | Trade stats | Tick processor |
| `bars` | Chart timeframe OHLCV bars | Bar builder |
| `htf_bars` | Higher timeframe bars (`Daily`, `4H`, `1H`, `15m`, `5m`, `1m`) | Bar builder |
| `hvn_levels`, `lvn_levels` | High / low volume nodes | Volume profile |
| `recent_ticks` | Last ticks (momentum) | Tick buffer |
| `data_source` | `"mock"`, `"simulation"`, etc. | Provider tag |

Auction levels use `InstrumentMetadata` for tick ↔ point conversion (`ticks_from_points`, `points_from_ticks`, `round_to_tick`).

---

## Row 1 — Intel

### 1. MARKET INTERNALS (`intel-mkt`)

**Engine:** `MarketInternalsEngine`  
**UI:** `ui/panels/market_internals.py`

| Display field | Calculation |
|---------------|-------------|
| **SPY / QQQ** | **LIVE:** value from `snapshot.internals_feed` when `source=live`, else **N/A**. **SIMULATION:** replayed feed if `source=replayed`; else generated values labelled **SIM**. ES shows **SPY**; NQ shows **QQQ**. |
| **VIX** | Same data rules as equity row; inverse colour (VIX down = bullish). |
| **TICK** | Same data rules; signed integer; **SIM** suffix when simulated. |
| **ADD** | Same data rules; signed integer; **SIM** suffix when simulated. |
| **INTERNALS BIAS** | Majority vote from confirmation inputs with available readings. **ES:** SPY, VIX, TICK, ADD, sector breadth. **NQ:** QQQ, VIX, NVDA, MSFT, AAPL, AMZN, META, GOOGL. VIX vote inverted. **NEUTRAL** when mixed or no data. |
| **Footer** | **SIMULATED DATA** or **REPLAYED DATA** banner when applicable. |

**LIVE mode** never fabricates SPY/VIX/TICK/ADD. **SIMULATION** clearly labels generated values; replayed historical internals use replayed banner without SIM suffix.

---

### 2. VOLATILITY STATE (`intel-vol`)

**Engine:** `VolatilityEngine` (`compute_atr`, `true_range`)  
**UI:** `ui/panels/volatility_state.py`

| Display field | Calculation |
|---------------|-------------|
| **ATR (14) {timeframe}** | True Range: `max(H−L, |H−prevC|, |L−prevC|)`. Wilder ATR: SMA of first 14 TRs, then `(prev×13 + TR)/14`. Bars from **selected timeframe only** (`snapshot.bars` or `htf_bars[tf]`); requires ≥15 bars or **N/A**. Label shows timeframe (e.g. `ATR (14) 5m`). |
| **TODAY'S RANGE** | `session_high − session_low` only; **N/A** if either missing (no bar fallback). |
| **RANGE COMPLETION** | `today_range / expected_range × 100`. Expected = prior day range (`pdh−pdl`) if available, else 30-day average daily range; **N/A** if inputs missing. |
| **VS 30D AVG** | `(today_range − avg_daily) / avg_daily × 100` using today's session range vs mean of last 30 daily bar ranges; **N/A** if either missing (no ATR fallback). |
| **VOLATILITY STATE** | **EXTREME** if range completion ≥ 100% OR vs-30D ≥ +25%. **HIGH** if completion ≥ 85% OR vs-30D ≥ +10%. **LOW** if vs-30D ≤ −15%. Else **NORMAL**. |

---

### 3. INVENTORY (FUTURES) (`intel-inv`)

**Engine:** `InventoryEngine`  
**UI:** `ui/panels/inventory_state.py`  
**Data:** `OvernightSession` on snapshot (built from pre-RTH bars/ticks only)

| Display field | Calculation |
|---------------|-------------|
| **OVERNIGHT INVENTORY** | `long_pct` display: `"X% LONG"` if ≥ 50 else `"(100−X)% SHORT"`. **INSUFFICIENT DATA** when overnight high/low or overnight volume/delta missing. |
| **INVENTORY BIAS** | **LONG** if `long_pct ≥ 58`, **SHORT** if ≤ 42, else **NEUTRAL**. **N/A** when insufficient data. |
| **INVENTORY RISK** | **HIGH** if `long_pct ≥ 70` or ≤ 30; **MEDIUM** if ≥ 60 or ≤ 40; else **LOW**. **N/A** when insufficient. |
| **LIKELY MOTIVE** | Crowded long + failing above ONH/PDC/VWAP → **LONG LIQUIDATION / INVENTORY CORRECTION**. Crowded short + failing below ONL/PDC/VWAP → **SHORT COVERING / INVENTORY CORRECTION**. Moderate long → **LONG INVENTORY BUILDING**. Moderate short → **SHORT INVENTORY BUILDING**. Neutral → **RANGE CONTINUATION**. |

**`long_pct` formula (0–100, overnight session only):**

```text
range_position = (current_price − overnight_low) / (overnight_high − overnight_low)
delta_skew = overnight_delta / max(overnight_buy + overnight_sell, 1)
delta_component = 0.5 + delta_skew / 2
pdc_position = 1.0 if current_price > pdc else 0.0
long_pct = clamp((range_position×0.45 + delta_component×0.35 + pdc_position×0.20) × 100)
```

Uses **overnight** high/low/delta/volume only — not full-day session range or RTH order flow.

---

### 4. DAY TYPE (`intel-day`)

**Engine:** `DayTypeEngine` (day type from `MarketStructureEngine`; quality/open/balance from `DayTypeEngine`)  
**UI:** `ui/panels/day_type_state.py`

| Display field | Calculation |
|---------------|-------------|
| **Headline (e.g. TREND DAY UP)** | `structure.day_type` mapped via `DAY_TYPE_LABELS`. Detection logic in `MarketStructureEngine._detect_day_type` (see HTF section). |
| **DAY QUALITY** | **POOR** for failed breakout. Trend days: `move_pct = |close−open| / session_range`; **GOOD** if move_pct ≥ 0.65 and bias aligned (up + bias≥55 or down + bias≤45); **FAIR** if move_pct ≥ 0.45; else **POOR**. Other day types default **FAIR**. |
| **OPEN TYPE** | First 3 bars vs PDC/VWAP: **OPEN DRIVE UP/DOWN** if early move > 55% of early range and opened above/below PDC±2 ticks; **AUCTION UP/DOWN** if opened above/below PDC and close aligned; **BALANCE OPEN** if open within 8 ticks of VWAP; else auction direction from early move. |
| **INSIDE DAY** | **YES** if `session_high ≤ pdh` and `session_low ≥ pdl`; else **NO**. |
| **BALANCE STATUS** | vs prior day range: **INSIDE** if session inside PD range; **OUTSIDE** if extended beyond PDH/PDL by 8+ ticks; **TESTING** if price within 8 ticks of PDH/PDL; fallback uses VAH/VAL if PD missing. |

---

### 5. ALERTES (`intel-news`)

**Engine:** `AlertLogEngine`  
**UI:** `ui/panels/alertes.py`

Event-driven alert log (max **10** visible entries, newest first). Alerts fire on **state transitions** only; duplicates with the same key within **60 seconds** are suppressed.

| Field | Source |
|-------|--------|
| **Timestamp** | `snapshot.timestamp` — simulation: `YYYY-MM-DD HH:MM:SS ET`; live: `HH:MM:SS ET` |
| **Severity** | `INFO` (cyan), `WARN` (amber), `CRITICAL` (red) |
| **Category** | `ORDER FLOW`, `LIQUIDITY`, `AUCTION`, `RISK`, `MARKET STRUCTURE`, `SYSTEM` |
| **Message** | Event-specific text |

| Event | Trigger | Severity | Category |
|-------|---------|----------|----------|
| Buyer/seller absorption | behaviour + delta/effort/result thresholds | WARN | ORDER FLOW |
| Initiative buy/sell | behaviour state change | INFO | ORDER FLOW |
| Exhaustion | behaviour state | WARN | ORDER FLOW |
| Near liquidity | price within **20** ticks of ONH/ONL/PDH/PDL/VAH/VAL or nearest pool | INFO | LIQUIDITY |
| Liquidity sweep | price trades through level | INFO | LIQUIDITY |
| Failed auction / rejection / accepted breakout / testing | `AcceptanceEngine` | CRITICAL / WARN | AUCTION |
| VWAP reclaimed / lost | cross 4-tick VWAP band | INFO | AUCTION |
| Poor / excellent RR | `rr_ratio` vs 2.0 / 3.0 | WARN / INFO | RISK |
| High-quality setup | score ≥ 75, RR valid, no blockers | CRITICAL | RISK |
| Data feed failure | live mode + `connected=False` | CRITICAL | SYSTEM |

History is retained per symbol; log resets on simulation stop or mode change.

---

## Row 2 — Main

### 6. CHART (`chart`)

**Engine:** `build_price_chart` in `ui/charts.py`; payload in `ui/panels/chart.py`  
**UI:** Plotly client-side via `dashboard.js`

Chart uses the selected **instrument**, **timeframe**, **session**, and **data mode** (LIVE / SIMULATION). Client resets the plot when `chart_key` changes (symbol/timeframe/session/mode).

| Display field | Calculation |
|---------------|-------------|
| **Title** | `CHART ({timeframe})` from session. |
| **Symbol line** | `{symbol} · {timeframe} · {session} · {data_mode}`. |
| **OHLC line** | Forming bar O/H/L; **C** and change use **latest trade price** (`recent_ticks[-1]` if present). Change vs prior bar close. |
| **Candlesticks** | Last 120 bars at selected timeframe (from tick-built or IBKR bars). Forming bar high/low/close synced to latest trade. |
| **VWAP line** | Session cumulative: typical price × volume per bar from session start; display window maps full-session VWAP onto visible bars (not reset at trim). |
| **Horizontal levels** | Valid only: ONH, ONL, PDH, PDL, VAH, VAL, POC, Session High, Session Low — missing/NaN excluded; duplicates within 2 ticks merged. |
| **Price badge** | Latest trade price at right y-axis; green/red from session change vs forming bar open. |
| **Y-axis** | `dtick = instrument tick_size`; tick format matches tick precision. |

Chart height fills the panel container (client-side resize). Instrument/timeframe change triggers full chart remount (no stale series).

---

### 7. AUCTION MAP (`auction`)

**Engine:** `AuctionLevelsEngine`  
**UI:** `ui/panels/auction.py`

| Display field | Calculation |
|---------------|-------------|
| **CURRENT PRICE** | Latest trade price (`recent_ticks[-1].price` if ticks exist, else `snapshot.current_price`). |
| **Value context** | **Above Value** if price > VAH; **Below Value** if price < VAL; else **Inside Value**. |
| **VWAP context** | **At VWAP** if `|price − vwap| ≤ tick_size`; **Above VWAP** if price > vwap; else **Below VWAP** (hidden if VWAP missing/invalid). |
| **Level rows (PDH…PDL)** | For each level: name, price, signed distance `level_price − current_price` in points, absolute distance in ticks: `ticks_from_points(|distance|)`. Missing/invalid levels show **N/A**. Levels above price styled bearish; below price styled bullish. |
| **Price rail** | Dots positioned by linear scale between min/max of price + ladder levels (5% padding). |

Levels included in engine: PDH, PDL, PDC, ONH, ONL, VWAP, POC, VAH, VAL, Weekly High/Low.

---

### 8. HTF BIAS (`htf`)

**Engine:** `MarketStructureEngine`  
**UI:** `ui/panels/htf.py`

| Display field | Calculation |
|---------------|-------------|
| **Per-timeframe BIAS** | Each row uses **only** `htf_bars[tf]` for that timeframe (no fallback to chart bars). Requires ≥5 bars; otherwise row shows **N/A**. Classification: **Bullish** — higher highs/lows, positive directional structure (trend/range > 20%), or close advancing through range with acceptance; **Bearish** — lower highs/lows, negative structure, or declining acceptance; **Pullback** — counter-move against dominant structure (e.g. bullish structure with recent negative drift); **Balance** — overlapping ranges, weak progress, rotation around VWAP; **Neutral** — conflicting signals. |
| **Trend arrow** | ↑ bull, ↓ bear, → balance/pullback, — N/A or neutral. |
| **BIAS SCORE (footer)** | Weighted signed contribution renormalized over available TFs: Daily **30%**, 4H **25%**, 1H **20%**, 15m **15%**, 5m **10%**. Bullish rows contribute positively, bearish negatively, pullback/balance neutral. Score = `50 + signed×50` clamped 0–100. Displayed as **`round(bias_score / 2)` capped 0–50** + `/50`, or **N/A** if no TF data. |

**Day type detection** (feeds DAY TYPE panel):

- Double distribution if ≥2 HVNs with LVN between, separation ≥ 25% of session range.
- **Trend Up/Down** if |close−open| / session_range > 0.65.
- **Balance** if move_pct < 0.25.
- **Inside** if session inside prior day range.
- **Failed Breakout** if session high > PDH but close < PDH.

**Session bias** (internal): Bullish/Bearish/Neutral vs VWAP.

---

### 9. ACCEPTANCE / REJECTION (`acceptance`)

**Engine:** `AcceptanceEngine`  
**UI:** `ui/panels/acceptance.py`

Evaluates VWAP, VAH, VAL, ONH, ONL, PDH, PDL, Session High, Session Low using **only** snapshot bars and latest trade price.

| Display field | Calculation |
|---------------|-------------|
| **ABOVE VWAP** | **ACCEPTED** if price > VWAP and last 3 closes hold above; **TESTING** if within 4 ticks; **REJECTED** if broke above VWAP then closed below; else **NOT REACHED**. |
| **ABOVE VAH** | **ACCEPTED** if price > VAH with 3-close hold; **TESTING** within 12 ticks; **REJECTED** if broke above VAH then returned inside value; else **NOT REACHED**. |
| **BELOW VAL** | Mirror below-value rules (12-tick testing band). |
| **AT ONH / PDH / SESSION HIGH** | **ACCEPTED** if level broken and held above for 3 closes; **TESTING** within 40 ticks; **REJECTED** if broke above then closed below; else **NOT REACHED**. |
| **AT ONL / PDL / SESSION LOW** | Mirror support rules (break/hold below, 40-tick testing). |
| **LATEST BREAK** | Most recent **ACCEPTED** level name; else **REJECTED** / **FAILED** / **NONE**. |
| **FAILED AUCTION** | **YES** only when price broke a key level, failed to hold, and returned inside prior range/value; else **NONE**. |
| **REJECTION LEVEL** | Exact level label with **REJECTED** status (VWAP, VAH, VAL, ONH, ONL, PDH, PDL); else **NONE**. |

Missing levels display **N/A** (never NaN).

**Note:** `AbsorptionExhaustionEngine` still sets `behaviour.acceptance` for other panels; this panel uses `AcceptanceEngine` independently.

---

## Row 3 — Analytics

### 10. ORDER FLOW CONTROL (`orderflow`)

**Engine:** `OrderFlowMetricsEngine`  
**UI:** `ui/panels/orderflow_control.py`

| Display field | Calculation |
|---------------|-------------|
| **BUY / SELL VOLUME** | `snapshot.buy_volume` (at ask), `snapshot.sell_volume` (at bid). |
| **DELTA** | Always `buy_volume − sell_volume` (not snapshot delta alone). |
| **CUM DELTA** | `snapshot.cumulative_delta`. |
| **TOTAL VOLUME** | `buy_volume + sell_volume`. |
| **TRADES / AVG TRADE SIZE** | From snapshot. |
| **BUYERS / SELLERS %** | `buy/total×100`, `100 − buyer_pct` (always sums to 100). |
| **CONTROL** | Rule-based (not delta alone): **Strong Buyers** = buyer % ≥ 55 and price moving up with acceptable tick/volume response; **Weak Buyers** = buyer dominance but flat/down price or poor response; **Strong Sellers** = seller % ≥ 55 and price moving down with acceptable response; **Weak Sellers** = seller dominance but poor price response; **Neutral** = neither side ≥ 55%. Uses buyer/seller %, price direction (last bar), tick momentum (recent ticks), volume trend, delta trend. |
| **DELTA TREND** | Last bar delta vs avg of prior 4: **RISING** if > 105%, **FALLING** if < 95%, else **FLAT** (engine; panel displays from metrics). |
| **VOLUME TREND** | Last bar volume vs avg prior: **RISING** > 110%, **FALLING** < 90% (engine). |
| **IMBALANCE** | **BUY SIDE** if buyer_pct ≥ 55; **SELL SIDE** if seller_pct ≥ 55; else **BALANCED**. |

---

### 11. BEHAVIOUR / EFFORT VS RESULT (`behaviour`)

**Engine:** `AbsorptionExhaustionEngine`  
**UI:** `ui/panels/behaviour.py`

| Display field | Calculation |
|---------------|-------------|
| **BUYER/SELLER EFFORT bar** | `effort = min(1, |delta|/total_volume × 2)` × 100%. Label follows delta sign. |
| **PRICE RESULT bar** | Last 10 bars: `move = |close_last − open_first|`, `avg_range = mean(H−L)`, `result = min(1, move/avg_range)` × 100%. |
| **INITIATIVE BUYING** | **ACTIVE** only if behaviour = Initiative Buying; else **NONE**. |
| **EXHAUSTION** | **HIGH/MEDIUM/LOW** from exhaustion states or effort > 0.55 with result < 0.2. |
| **EFFORT QUALITY** | **POOR** if effort > 0.5 and result < 0.25; **GOOD** if result ≥ 0.35 and effort ≥ 0.3; etc. |
| **PARTICIPATION** | **ACTIVE** if trades ≥ 1000 or effort ≥ 0.45; **MODERATE** if trades ≥ 250 or effort ≥ 0.25; else **LOW**. |

**Behaviour classification** (engine — uses rounded effort/result and `price_direction` from last 10 bars):

| State | Conditions |
|-------|------------|
| **Seller Absorption** | `delta > 0`, `effort ≥ 0.50`, `result ≤ 0.25`, price direction ≠ UP |
| **Buyer Absorption** | `delta < 0`, `effort ≥ 0.50`, `result ≤ 0.25`, price direction ≠ DOWN |
| **Initiative Buying** | `delta > 0`, `effort ≥ 0.45`, `result ≥ 0.55`, price direction == UP |
| **Initiative Selling** | `delta < 0`, `effort ≥ 0.45`, `result ≥ 0.55`, price direction == DOWN |

`effort = min(1, |delta| / total_volume × 2)`  
`result = min(1, |price_move| / avg_candle_range)` where `price_move = last_close − first_open`  
`price_direction` = UP / DOWN / FLAT from signed `price_move`

Exhaustion and responsive states also require matching price direction. Panel shows effort/result to one decimal and a **BEHAVIOUR** row matching the engine label.

---

### 12. LIQUIDITY POOL (NEAREST) (`liquidity`)

**Engine:** `LiquidityEngine` (`MAX_LEVELS_PER_SIDE = 4`, merge within 2 ticks)  
**UI:** `ui/panels/liquidity.py`

**Sources:** PDH/PDL, ONH/ONL, Session High/Low, VWAP, VAH/VAL, POC, Equal Highs/Lows (2+ touches within 2 ticks), Swing Highs/Lows (5-bar pattern), HVN/LVN, Round Numbers (±1–2 steps of `max(tick×40, 1)`).

**Classification:** level above latest price → upside; below → downside; at current price → excluded (not shown).

**Distance:** `distance_points = abs(level − price)`; `distance_ticks = distance_points / tick_size`. Price uses latest tick when available.

**Sorting:** nearest first per side; duplicates within 2 ticks merged (nearest kept); max **4** levels per side. Panel renders only present levels — no NaN padding, no missing refs.

| Column | Meaning |
|--------|---------|
| Price | Level price |
| Label | Abbreviated name (PDH, EQ HIGH, etc.) |
| Distance | Points and ticks from current price |

---

### 13. RISK / REWARD CALCULATOR (`rr`)

**Engine:** `RiskRewardEngine` (`MIN_RR = 2.0`, `MARGINAL_RR = 1.5`)  
**UI:** `ui/panels/risk_reward.py`

Separate **LONG SETUP** and **SHORT SETUP** columns. Stops use real invalidation levels; targets prefer nearest liquidity when it satisfies minimum reward.

**Long invalidation (stop below entry):** VWAP, VAL, ONL, PDL, recent swing low, buyer absorption level (when behaviour is Buyer Absorption).

**Short invalidation (stop above entry):** VWAP, VAH, ONH, PDH, recent swing high, seller absorption level (when behaviour is Seller Absorption).

| Field | Calculation |
|-------|-------------|
| **ENTRY ZONE** | ±2 ticks around latest price; if responsive/initiative buying near VWAP, anchor entry band on VWAP (long). Short mirrors with selling near VWAP. |
| **STOP** | Nearest valid invalidation below/above entry mid, minus/plus 2 ticks. No arbitrary tick fallback — missing level → INVALID. |
| **TARGET 1** | Nearest upside/downside liquidity if it is at least 2R; else entry ± 2× risk. |
| **TARGET 2** | Next liquidity beyond T1, else entry ± 3× risk. |
| **R:R** | `(target_1 − entry) / (entry − stop)` long; short uses `(entry − target_1) / (stop − entry)`. |
| **Status** | **VALID** if RR ≥ 2.0; **MARGINAL** if 1.5 ≤ RR < 2.0; **INVALID** otherwise or when geometry fails (risk ≤ 0, stop wrong side, no invalidation). |

**Short** — mirror logic above resistance; stop above entry; targets below.

---

## Row 4 — Decision

### 14. TRADE QUALITY SCORE (`trade-quality`)

**Engine:** `ui/panels/trade_quality.py` (uses bundle; direction from decision)

Scores the **favoured direction** (LONG decision → long; SHORT → short; WAIT → whichever of long_score/short_score is higher). Each sub-metric is 0–10; **TOTAL** is always:

```python
total = min(100, (location + control + behaviour + liquidity + risk_reward) * 2)
```

Implemented in `total_score_from_components()` — the footer total is recomputed from the same displayed component scores, never from decision `long_score`.

| Metric | Max raw pts | Scaled to /10 |
|--------|-------------|---------------|
| **LOCATION** | HTF bias (long: score≥55 up to +20; short: score≤45), value position (+12 above/below, +6 inside), VWAP (+10 aligned) | / 42 |
| **CONTROL** | Strong control +15, weak +8, neutral +4, opposite 0 | / 15 |
| **BEHAVIOUR** | Initiative aligned +15; not absorption +10 | / 25 |
| **LIQUIDITY** | Nearest target distance: ≤15t→10, ≤40t→8, ≤80t→5, else 3 | discrete |
| **RISK / REWARD** | Valid RR: ≥3→10, ≥2.5→9, else 8; invalid but RR≥1.5→5; else 2 | discrete |

---

### 15. SCORES (`scores`)

**Engine:** `trade_scoring.py` (scores) + `DecisionEngine` (decision) + `ui/panels/scores.py`

| Display field | Calculation |
|---------------|-------------|
| **LONG SCORE** | Weighted sum (max 100) from `compute_long_score`: HTF bias ≥55 (+ up to 18), above VWAP (+12) or reclaiming VWAP (+8), above value (+12) or accepted back inside value (+8), strong/weak buyer control (+15/+8), initiative buying (+15) or responsive buying (+6), seller absorption penalty (−18) else no buyer absorption (+8), near upside liquidity ≤40t (+8) or ≤80t (+4), valid long RR ≥2:1 (+15) or partial ≥1.5 (+5). |
| **SHORT SCORE** | Mirror bearish factors via `compute_short_score`. |
| **WAIT SCORE** | Multi-factor `compute_wait_score` (not `100 − \|long − short\|` alone): score gap/ambiguity, directional score below 75, poor RR on either side, major blockers, behaviour vs order-flow conflict, testing key liquidity without acceptance, absorption against dominant side, effort/result exhaustion, missing VWAP, failed/rejected auction. |
| **EDGE** | `decision.decision.value` → LONG / SHORT / WAIT (matches strongest valid decision from rules below). |

**Decision rules** (`DecisionEngine`):

- **LONG** only if: `long_score ≥ 75`, `long_score ≥ short_score + 20`, long RR ≥ 2.0 (`rr_long.valid`), and no major long blockers.
- **SHORT** only if: `short_score ≥ 75`, `short_score ≥ long_score + 20`, short RR ≥ 2.0, and no major short blockers.
- Else **WAIT**.

**Major long blockers:** bearish/conflicting behaviour (initiative selling, seller absorption, etc.), rejected/failed auction, seller control, price within 8 ticks of upside liquidity (resistance).

**Major short blockers:** mirror for bullish conflicts, buyer control, support proximity.

**Confidence:**

| Decision | Formula |
|----------|---------|
| LONG | `long_score` |
| SHORT | `short_score` |
| WAIT | `max(wait_score, long_score, short_score)` where `wait_score` comes from `compute_wait_score` |

**Reasons:** WAIT lists specific blockers (threshold, edge, RR, behaviour, key levels). LONG/SHORT list supporting score context and RR. Warnings on active trades are non-blocking (e.g. neutral control).

---

### 16. FINAL DECISION (`decision`)

**Engine:** `DecisionEngine` + narrative in `ui/panels/decision_panel.py`

| Display field | Calculation |
|---------------|-------------|
| **Verdict** | LONG / SHORT / WAIT from decision engine. |
| **CONFIDENCE** | `round(decision.confidence)` — winning score for LONG/SHORT; for WAIT, `max(wait_score, long_score, short_score)`. |
| **Bullet reasons** | Up to 6 items from: control vs price narrative, initiative inefficiency, ONH/PDH/ONL/PDL testing, WAIT-specific RR/margin warnings, `decision.warnings`, `decision.reasons` (excluding "Insufficient edge"). |

Engine always appends reasons: HTF bias score, auction value position, control state, behaviour, RR ratio if directional.

---

### 17. REVERSAL & CONTINUATION PROBABILITY (`alerts`)

**Engine:** `ReversalContinuationEngine` (OFD Prob Engine v2.0)  
**UI:** `ui/panels/reversal_probability.py`

Four outcomes normalized to **100%**: Bearish Reversal, Bullish Reversal, Bearish Continuation, Bullish Continuation.

**Inputs:** full pipeline context — `AuctionMapResult`, `MarketStructureResult`, `OrderFlowMetrics`, `BehaviourResult`, `LiquidityResult`, `RiskRewardResult` (long/short), plus snapshot distance metrics.

**Core distance metrics** (from snapshot)

| Metric | Formula |
|--------|---------|
| Distance from PDC | `(price − pdc) / pdc × 100` |
| Distance from VWAP | `(price − vwap) / vwap_sd` (sd = RMS of closes vs VWAP over last 40 bars) |
| Expected move utilization | `|price − pdc| / expected_move × 100` |

**Bearish continuation** increases when: below VWAP, below value, HTF bias bearish (≤45), Trend Day Down, sellers in control, initiative selling, downside liquidity within 80t, valid short RR ≥2:1. Alignment bonus when ≥4 of 8 factors agree.

**Bullish continuation** increases when: mirror bullish factors (above VWAP/value, HTF ≥55, Trend Day Up, buyers, initiative buying, upside liquidity, valid long RR).

**Bearish reversal** increases only when a reversal setup exists (extension, absorption, divergence, or failed auction) **and**: extended above VWAP/PDC, high buying effort with weak result, seller absorption, failed breakout above PDH/ONH/VAH, negative delta divergence, or bullish continuation inefficiency.

**Bullish reversal** increases only when reversal setup exists **and**: extended below VWAP/PDC, high selling effort with weak result, buyer absorption, failed breakdown below PDL/ONL/VAL, positive delta divergence, or bearish continuation inefficiency.

**Normalization:** raw bucket scores (min 1 each) → `round(raw/total×100)`, adjusted so sum = 100.

| Display field | Calculation |
|---------------|-------------|
| **Primary bias** | `primary_bias = highest_probability_bucket` (LONG/SHORT style labels for the four outcomes). |
| **Confidence** | Top probability %; label EXTREME (>75), HIGH (≥60), MEDIUM (≥40), LOW. |
| **Top reasons** | Top 3 weighted contributions from scoring, prioritizing the winning bucket. |
| **Stretch score** | Extension from PDC %, VWAP SD, expected-move utilization (0–100). |
| **Confirmation score** | Divergence, absorption, failed BO/BD, extension with reversal setup (cap 100). |
| **Signals** | On/off flags including HTF trend alignment for continuation. |
| **Probability by timeframe** | Same scoring with per-TF delta divergence overlay; selected TF highlighted. |
| **Consensus** | Average of 1m/5m/15m/1H probabilities (normalized to 100); highest avg bucket wins. |

---

## Cross-panel dependencies

```mermaid
flowchart LR
  MS[MarketStructureEngine] --> HTF[HTF BIAS]
  MS --> DT[DAY TYPE]
  MS --> DEC[Decision / Trade Quality]
  MS --> MI[Market Internals bias]

  OF[OrderFlowMetricsEngine] --> OFP[ORDER FLOW]
  OF --> DEC
  OF --> MI

  BEH[AbsorptionExhaustionEngine] --> BEHP[BEHAVIOUR]
  BEH --> ACC[ACCEPTANCE]
  BEH --> DEC
  BEH --> RCP[REVERSAL & CONT PROB]
  BEH --> ALT[ALERTES]

  AUC[AuctionLevelsEngine] --> AMAP[AUCTION MAP]
  AUC --> DEC

  LIQ[LiquidityEngine] --> LIQP[LIQUIDITY]
  LIQ --> RR[RISK / REWARD]
  LIQ --> DEC

  RR --> DEC
  RR --> TQ[TRADE QUALITY]
  DEC --> SC[SCORES]
  DEC --> FD[FINAL DECISION]
  DEC --> ALT
```

---

## Verification checklist

When validating correctness, check in this order:

1. **Snapshot levels** — PDH/PDL/VWAP/VAH/VAL/POC match your data feed for the symbol/session.
2. **Order flow** — buy/sell volume and delta match tick classification rules.
3. **HTF bias score** — manually compute trend/range on last 30 bars per TF with weights.
4. **Decision scores** — add factor points from `DecisionEngine._long_score` / `_short_score`.
5. **RR setups** — verify stop selection from level ladder and 2:1 target math.
6. **RCP probabilities** — trace `_raw_scores` additions; confirm normalization sums to 100.
7. **Simulated internals** — SPY/VIX/TICK/ADD are **derived**, not market data, in mock/simulation mode.

---

## Known limitations

| Area | Note |
|------|------|
| Market internals | Live SPY/VIX/TICK/ADD require `internals_feed` with `source=live`; otherwise N/A. Simulation labels generated values SIM. |
| Alert timestamps | Synthetic staggered times, not event-time accurate. |
| HTF BIAS SCORE display | Internal score is 0–100; footer shows `round(score/2)/50`, or **N/A** when no timeframe bar data exists. |
| Trade quality direction on WAIT | Uses higher of long/short scores, not a neutral composite. |
| Volume profile | POC/VAH/VAL depend on tick count threshold (`min_ticks_for_profile` in settings). |

---

*Generated from codebase audit. Engine paths under `orderflowdash/engines/`; panel renderers under `orderflowdash/ui/panels/`.*
