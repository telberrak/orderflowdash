# OrderFlowDash — Dashboard UI Implementation Plan

**Status:** Backend complete · UI removed (blank page) · rebuild from screenshot  
**Goal:** Pixel-stable, single-screen terminal dashboard matching the reference layout exactly  
**Approach:** Skeleton first (header + footer + named empty panels), then one panel at a time

---

## 1. Current state

| Layer | Status |
|-------|--------|
| Data pipeline (simulation, Postgres ticks, IBKR client) | Done |
| 7 engines + `AnalysisPipeline` → `AnalysisBundle` | Done |
| Background worker + `MarketStateStore` | Done |
| Alerts, instrument registry, settings | Done |
| Frontend | **Removed** — `orderflowdash/serve.py` serves empty black page |
| Tests | 30 backend tests passing |

**What we are NOT reusing from the old UI**

- Streamlit column layout (broke the 4-column main row)
- Mixing `st.plotly_chart()` with HTML CSS grids
- Vertical stacking of Auction Map / HTF / Acceptance beside the chart
- Percent-height rows without a single parent grid container

---

## 2. Design reference (source of truth)

The target is the provided screenshot: **ORDERFLOWDASH — PROFESSIONAL ORDER FLOW DECISION DASHBOARD**.

Visual rules:

- Background: `#0a0e14` (terminal black)
- Panel borders: cyan `#00d4ff` (2px)
- Panel background: `#111820`
- Font: JetBrains Mono / Consolas
- Labels: uppercase, cyan titles top-left of each panel
- Semantic colors: green bullish, red bearish, amber warning, cyan info
- **One page, no vertical scroll** at 1920×1080 (minimum target)
- Missing data displays **`NaN`** (never blank, never `—`)

---

## 3. Exact layout specification

All rows live inside **one CSS grid container**. No nested Streamlit columns. No auto-flow that shifts panels vertically.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ HEADER                                                                       │
│  ORDERFLOWDASH + subtitle │ INSTRUMENT │ TIMEFRAME │ SESSION │ ▶ ⏸ ⏹ SIM LIVE│
├──────────────────────────────────────────────────────────────────────────────┤
│ STATUS BAR                                                                   │
│  CONNECTION │ DATA │ WORKER │ UPTIME │ TIME (ET)                             │
├──────────┬──────────┬──────────┬──────────┬──────────────────────────────────┤
│ MARKET   │VOLATILITY│INVENTORY │ DAY TYPE │ NEWS / EVENTS                    │  Row 1
│ INTERNALS│ STATE    │ (FUTURES)│          │                                  │
├──────────────┬──────────┬──────────┬─────────────────────────────────────────┤
│ CHART (TF)   │ AUCTION  │ HTF BIAS │ ACCEPTANCE / REJECTION                  │  Row 2
│   ~40%       │ MAP ~20% │  ~20%    │  ~20%                                   │
├──────────────┬──────────┬──────────┬─────────────────────────────────────────┤
│ ORDER FLOW   │BEHAVIOUR │LIQUIDITY │ RISK / REWARD CALCULATOR                │  Row 3
│ CONTROL ~30% │/ EFFORT  │ POOL     │  ~30%                                   │
│              │  ~20%    │  ~20%    │                                         │
├──────────┬──────────┬──────────────────────┬──────────────────────────────────┤
│ TRADE    │ SCORES   │ FINAL DECISION       │ ALERTS                           │  Row 4
│ QUALITY  │  ~15%    │  ~35%                │  ~30%                            │
│  ~20%    │          │                      │                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ FOOTER: INSTRUMENT INFO … │ DATA DELAY                                       │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Column ratios (CSS `grid-template-columns`)

| Row | Columns |
|-----|---------|
| Row 1 (intel) | `repeat(5, 1fr)` |
| Row 2 (main) | `2fr 1fr 1fr 1fr` |
| Row 3 (analytics) | `1.5fr 1fr 1fr 1.5fr` |
| Row 4 (decision) | `1fr 0.75fr 1.75fr 1.5fr` |

### Row height budget (1080p viewport)

Fixed flex/grid row heights inside a `height: 100vh` shell (header + status + footer are `flex-shrink: 0`):

| Section | Target share |
|---------|----------------|
| Header + controls | ~8% |
| Status bar | ~3% |
| Row 1 — intel | ~11% |
| Row 2 — chart row | ~26% |
| Row 3 — order flow row | ~24% |
| Row 4 — decision row | ~22% |
| Footer | auto (~2%) |

Tune in browser until all 17 panels are visible without scroll.

---

## 4. Panel inventory (17 + chrome)

### Chrome

| ID | Title / content |
|----|-----------------|
| `header-brand` | ORDERFLOWDASH + PROFESSIONAL ORDER FLOW DECISION DASHBOARD |
| `header-controls` | Instrument, Timeframe, Session dropdowns; Play / Pause / Stop; SIMULATION / LIVE |
| `status-bar` | CONNECTION, DATA, WORKER, UPTIME, TIME |
| `footer` | INSTRUMENT INFO line + DATA DELAY |

### Row 1 — Market context

| Slot ID | Panel title |
|---------|-------------|
| `intel-mkt` | MARKET INTERNALS |
| `intel-vol` | VOLATILITY STATE |
| `intel-inv` | INVENTORY (FUTURES) |
| `intel-day` | DAY TYPE |
| `intel-news` | NEWS / EVENTS |

### Row 2 — Price & structure

| Slot ID | Panel title |
|---------|-------------|
| `chart` | CHART ({TIMEFRAME}) |
| `auction` | AUCTION MAP |
| `htf` | HTF BIAS |
| `acceptance` | ACCEPTANCE / REJECTION |

### Row 3 — Flow & risk

| Slot ID | Panel title |
|---------|-------------|
| `orderflow` | ORDER FLOW CONTROL |
| `behaviour` | BEHAVIOUR / EFFORT VS RESULT |
| `liquidity` | LIQUIDITY POOL (NEAREST) |
| `rr` | RISK / REWARD CALCULATOR |

### Row 4 — Decision

| Slot ID | Panel title |
|---------|-------------|
| `trade-quality` | TRADE QUALITY SCORE |
| `scores` | SCORES |
| `decision` | FINAL DECISION |
| `alerts` | ALERTS |

---

## 5. Recommended tech stack

| Concern | Choice | Why |
|---------|--------|-----|
| HTTP server | **Starlette** (already in deps) | Async, lightweight, replaces stdlib `serve.py` |
| Templates | **Jinja2** (add dep) or Python HTML builder | One template for skeleton; partials per panel later |
| Layout | **Single CSS file, CSS Grid + Flexbox** | Exact column control; no framework layout |
| Chart | **Plotly** (re-add when chart panel is built) | Embedded via `fig.to_html(include_plotlyjs='cdn')` inside grid cell |
| Live updates | **HTMX poll** or `fetch` + 1–3s interval | UI reads from REST; worker keeps store hot |
| State | Existing `MarketStateStore` + `AnalysisPipeline` | UI never calls IBKR directly |

**Do not use Streamlit** for this rebuild. Layout must be plain HTML/CSS under our control.

---

## 6. Target file structure

```text
orderflowdash/
├── serve.py                    # Starlette app entry (replace stdlib handler)
├── web/
│   ├── __init__.py
│   ├── routes.py               # GET / , GET /api/state
│   ├── templates/
│   │   ├── dashboard.html      # Full page shell
│   │   └── partials/           # One partial per panel (added incrementally)
│   │       ├── header.html
│   │       ├── footer.html
│   │       ├── panel.html      # Generic titled box macro
│   │       └── ...             # chart.html, auction.html, etc.
│   └── static/
│       ├── terminal.css        # All layout + theme
│       └── dashboard.js        # Optional: poll /api/state, swap partials
├── ui/                         # Re-created incrementally
│   ├── __init__.py
│   ├── format.py               # NaN, num(), pct(), esc()
│   └── panels/                 # Pure functions: bundle → HTML fragment
│       ├── intel.py
│       ├── chart.py
│       ├── auction.py
│       └── ...
```

Backend (`data/`, `engines/`, `worker/`) stays untouched until a panel needs wiring.

---

## 7. Implementation phases

### Phase 0 — Shell (header, footer, named empty boxes) ⬅ START HERE

**Objective:** Full-page grid with every panel title visible, zero data, matches screenshot proportions.

**Tasks**

1. Add Starlette app in `serve.py` (or `web/routes.py`) serving `dashboard.html`
2. Create `terminal.css`:
   - `html, body, .dash-root { height: 100vh; overflow: hidden; background: #0a0e14 }`
   - `.dash-grid` flex column with 4 panel rows + header + status + footer
   - `.panel` bordered box with `.panel-title` in cyan uppercase
3. Build `dashboard.html` with all 17 panel slots — **title only**, body empty or placeholder `NaN` lines in muted text (optional; can be completely empty)
4. Header: static text + non-functional dropdown placeholders (HTML `<select>` or styled divs)
5. Footer: static placeholder text matching screenshot format
6. Status bar: static placeholder values (CONNECTED, SIMULATION, OK, 00:00:00, TIME)
7. Verify at 1920×1080 and 2560×1440: **all panels visible, no scroll, no overlap, no chart swallowing the row**

**Acceptance criteria**

- [ ] Screenshot side-by-side: same row count, same panel names, same relative widths
- [ ] Resizing window does not push panels off-screen (overflow hidden on rows)
- [ ] No JavaScript required for Phase 0
- [ ] `python -m orderflowdash.serve` renders the skeleton

**Deliverable PR:** "UI Phase 0 — dashboard skeleton"

---

### Phase 1 — Header & footer (functional chrome)

Wire chrome to real state; panels still empty.

| Task | Detail |
|------|--------|
| Instrument dropdown | `InstrumentRegistry.symbols()` |
| Timeframe / Session | Session state via query params or cookies |
| SIMULATION / LIVE | Toggle `DataMode`; highlight active button (red SIM, white LIVE) |
| Play / Pause / Stop | Simulation transport only |
| Status bar | `connected`, `data_mode`, `worker_health`, uptime, ET clock |
| Footer | `InstrumentMetadata` from registry (tick size, point value, multiplier, exchange) |
| API | `GET /api/state` returns JSON `{ symbol, timeframe, mode, connected, meta, ... }` |

**Acceptance:** Controls change backend mode; status/footer update without full page layout shift.

---

### Phase 2 — Row 1 intel panels (one at a time)

Implement in `ui/panels/intel.py`. Each sub-panel is a separate commit/PR.

| Order | Panel | Backend source | Notes |
|-------|-------|----------------|-------|
| 2a | VOLATILITY STATE | `snapshot.bars`, ATR calc | ATR(14), session range, range completion % |
| 2b | DAY TYPE | `bundle.structure` | Day type, open type, balance status |
| 2c | INVENTORY (FUTURES) | `bundle.structure.bias_score` | Derived overnight inventory % |
| 2d | MARKET INTERNALS | External feeds | SPY, VIX, TICK, ADD → **NaN** until wired |
| 2e | NEWS / EVENTS | Calendar feed | Static schedule → **NaN** / placeholder until wired |

Footer line on each panel (e.g. `INTERNALS BIAS: BULLISH`) included when data exists.

---

### Phase 3 — Row 2 (main analysis row)

**Critical rule:** All four panels are **siblings in one CSS grid row**. Chart is not a separate column layout system.

| Order | Panel | Backend source | Notes |
|-------|-------|----------------|-------|
| 3a | HTF BIAS | `bundle.structure.timeframe_biases` | Table: Daily → 5M; bias score footer |
| 3b | ACCEPTANCE / REJECTION | `bundle.behaviour`, `snapshot` levels | VWAP/VAH/ONH/PDH acceptance states |
| 3c | AUCTION MAP | `bundle.auction` | Price, ladder, dot rail |
| 3d | CHART | `snapshot.bars`, levels | Plotly embed; Candlestick/Line toggle in panel header |

Chart panel last because it is the highest risk for layout breakage.

---

### Phase 4 — Row 3 (order flow & risk)

| Order | Panel | Backend source |
|-------|-------|----------------|
| 4a | ORDER FLOW CONTROL | `bundle.orderflow` |
| 4b | BEHAVIOUR / EFFORT VS RESULT | `bundle.behaviour` |
| 4c | LIQUIDITY POOL (NEAREST) | `bundle.liquidity` |
| 4d | RISK / REWARD CALCULATOR | `bundle.rr_long`, `bundle.rr_short` |

Segmented terminal-style progress bars (CSS), not smooth gradients.

---

### Phase 5 — Row 4 (decision & alerts)

| Order | Panel | Backend source |
|-------|-------|----------------|
| 5a | SCORES | `bundle.decision` long/short/wait scores, edge |
| 5b | TRADE QUALITY SCORE | Composite from location, control, behaviour, liquidity, RR |
| 5c | FINAL DECISION | `bundle.decision` — large WAIT/LONG/SHORT + confidence + reasons |
| 5d | ALERTS | `bundle.decision.alerts` + `AlertService` |

---

### Phase 6 — Live refresh & worker integration

| Task | Detail |
|------|--------|
| Poll loop | HTMX `hx-get="/api/partial/{panel_id}"` every 1–3s or single `/api/dashboard` HTML swap |
| Worker | Dashboard reads `MarketStateStore` only |
| Simulation | Play advances ticks via existing `DataService` |
| Data delay | Footer `DATA DELAY: Nms` from snapshot timestamp |
| Performance | Partial updates per panel to avoid re-parsing Plotly every tick |

**Acceptance:** Full dashboard live on simulation; layout identical to Phase 0 during refresh.

---

## 8. Panel HTML contract

Every panel renderer follows the same shape:

```python
def render_panel_name(bundle: AnalysisBundle, snapshot: MarketSnapshot, meta: InstrumentMetadata) -> str:
    """Return inner HTML only (no outer .panel wrapper)."""
```

Wrapper in template:

```html
<div class="panel" id="panel-auction" data-panel="auction">
  <div class="panel-title">AUCTION MAP</div>
  <div class="panel-body">{% include "partials/auction.html" %}</div>
</div>
```

Formatting rules (`ui/format.py`):

- `NaN` for any missing numeric or string field
- Numbers: fixed decimals per field type
- Percentages: `+81%` with sign when applicable
- Escape all dynamic text

---

## 9. CSS layout skeleton (reference)

```css
.dash-root {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
  background: #0a0e14;
}

.dash-grid {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.12rem;
  padding: 0 0.5rem;
}

.row-intel    { flex: 0 0 11%; display: grid; grid-template-columns: repeat(5, 1fr); gap: 0.12rem; }
.row-main     { flex: 0 0 26%; display: grid; grid-template-columns: 2fr 1fr 1fr 1fr; gap: 0.12rem; }
.row-analytics{ flex: 0 0 24%; display: grid; grid-template-columns: 1.5fr 1fr 1fr 1.5fr; gap: 0.12rem; }
.row-decision { flex: 0 0 22%; display: grid; grid-template-columns: 1fr 0.75fr 1.75fr 1.5fr; gap: 0.12rem; }

.panel {
  border: 2px solid #00d4ff;
  background: #111820;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.panel-title {
  color: #00d4ff;
  font-size: 0.62rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  padding: 0.06rem 0.15rem;
  flex-shrink: 0;
}

.panel-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: 0 0.15rem 0.1rem;
  font-size: 0.58rem;
  line-height: 1.12;
}
```

---

## 10. Testing strategy

| Level | What |
|-------|------|
| Snapshot test | Render dashboard HTML; assert all 17 `data-panel` IDs present |
| Layout test | BeautifulSoup/css check: four children in `.row-main` |
| Panel unit tests | Each `render_*` function with fixture `AnalysisBundle` |
| Visual | Manual compare to screenshot at 1920×1080 before merging each phase |
| Regression | After chart panel: confirm `.row-main` still has 4 columns (no JS layout drift) |

---

## 11. Work order summary

```text
Phase 0  ─ Skeleton: header, status, footer, 17 titled empty panels
Phase 1  ─ Functional header + footer
Phase 2  ─ Intel panels (2a→2e)
Phase 3  ─ Main row (3a→3d, chart last)
Phase 4  ─ Analytics row (4a→4d)
Phase 5  ─ Decision row (5a→5d)
Phase 6  ─ Live refresh + worker
```

**Estimated effort:** Phase 0–1 ≈ 1–2 days; full dashboard ≈ 2–3 weeks at one panel per session.

---

## 12. Definition of done (full dashboard)

- [ ] Layout matches reference screenshot at 1920×1080 without scrolling
- [ ] All 17 panels populated from `AnalysisPipeline` in simulation mode
- [ ] Missing external feeds show `NaN`
- [ ] SIM/LIVE, play/pause/stop work without layout reflow
- [ ] Chart embedded in grid cell (not expanded to 60%+ width)
- [ ] Worker + UI run as separate processes
- [ ] No Streamlit dependency

---

## 13. Next action

**Implement Phase 0:**

1. Replace stdlib `serve.py` with Starlette
2. Add `web/templates/dashboard.html` + `web/static/terminal.css`
3. Render all panel titles; empty bodies
4. Open browser, compare to screenshot, adjust row heights until aligned

Once Phase 0 is approved visually, proceed to Phase 1 (functional header/footer).
