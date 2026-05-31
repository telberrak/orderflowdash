# OrderFlowDash — Implementation Plan (v2)

**Status:** v1 complete (engines, dashboard, mock/IBKR data, alerts, volume profile)  
**Goal:** Production-ready workstation for live discretionary futures trading  
**Horizon:** 6 phases, ~4–6 weeks depending on IBKR access and scope

---

## Current State (v1)

| Area | Status |
|------|--------|
| 7 analysis engines + scoring model | Done |
| Single-page Streamlit dashboard | Done |
| Mock data provider | Done |
| IBKR client (bars, ticks, reconnect) | Done — needs live validation |
| Volume profile (bars + ticks) | Done |
| Session level cache (PDH/ONL) | Done — approximate ET hours |
| HTF bias (Daily → 5m) | Done |
| Alerts (sound, desktop, webhook) | Done |
| Per-instrument alert rules | Done |
| Tests | 17 passing |

**Known limitations**

- Streamlit reruns full script every 3s; IBKR work blocks the UI thread
- Single symbol at a time; no desk-wide view
- No decision history or outcome tracking
- Session boundaries are hardcoded ET, not exchange calendars
- IBKR path untested end-to-end on real TWS/Gateway with live ticks

---

## Architecture Target (v2)

```text
┌─────────────────────────────────────────────────────────────┐
│  Streamlit UI (read-only, fragment refresh)                 │
│  - Focus panel (selected symbol)                            │
│  - Watchlist strip (all symbols → LONG/SHORT/WAIT)          │
└──────────────────────────┬──────────────────────────────────┘
                           │ read latest
┌──────────────────────────▼──────────────────────────────────┐
│  MarketStateStore (thread-safe in-memory + optional Redis)  │
│  symbol → { snapshot, analysis_bundle, updated_at }         │
└──────────────────────────┬──────────────────────────────────┘
                           │ write
┌──────────────────────────▼──────────────────────────────────┐
│  DataWorker (background thread / asyncio)                   │
│  - IBKR poll loop per subscribed symbol                     │
│  - AnalysisPipeline.run() on each tick/bar update           │
│  - AlertService on decision change                          │
│  - DecisionJournal.append()                                 │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│  IBKRClient | MockDataProvider | SessionStore | TickAgg     │
└─────────────────────────────────────────────────────────────┘
```

---

## Phase 0 — Live IBKR Validation

**Objective:** Prove data accuracy before building on top of IBKR.

**Duration:** 2–3 days (depends on market hours + permissions)

### Tasks

1. **Connection checklist**
   - TWS/Gateway API enabled, correct port (7497 paper / 7496 live)
   - Market data subscriptions for ES, NQ, CL, GC
   - Tick-by-tick / AllLast permissions verified

2. **Validation matrix** (manual, log results in `docs/ibkr_validation.md`)

   | Field | Source | Compare against |
   |-------|--------|-----------------|
   | Last / Bid / Ask | `reqMktData` | TWS watchlist |
   | PDH / PDL / PDC | daily bars | Prior session on chart |
   | ONH / ONL | 1m bars pre-RTH | Chart overnight range |
   | VWAP | tick or 1m | Chart VWAP |
   | POC / VAH / VAL | tick profile | Footprint / VP chart |
   | Delta / Cum Δ | tick classifier | DOM / footprint delta |

3. **Fix gaps found**
   - Contract rollover: add `ib_contract_month` override in `instruments.yaml` if auto-qualify picks wrong month
   - Historical tick gaps: increase `reqHistoricalTicks` window or fall back to bar VP gracefully
   - Timezone: ensure all bar timestamps are UTC-aware before session logic

### Files

| Action | Path |
|--------|------|
| Add | `docs/ibkr_validation.md` (checklist + results) |
| Modify | `config/instruments.yaml` (contract overrides as needed) |
| Modify | `orderflowdash/data/ibkr_client.py` (fixes from validation) |

### Acceptance criteria

- [ ] ES and NQ run 30+ minutes without disconnect
- [ ] PDH/PDL within 1 tick of chart platform
- [ ] Status bar shows `VP:ticks` during RTH with active tape
- [ ] Delta sign matches visual aggression on 5+ manual spot checks

### Dependencies

- TWS/Gateway running during US session
- No code phase should start until P0 blockers are resolved

---

## Phase 1 — Background Data Service

**Objective:** Decouple IBKR polling and analysis from Streamlit; eliminate UI freezes and stale-module issues.

**Duration:** 3–5 days

### Tasks

1. **`MarketStateStore`**
   - Thread-safe dict: `symbol → MarketStateEntry(snapshot, bundle, updated_at, error)`
   - `get(symbol)`, `get_all()`, `subscribe(symbols)`
   - Optional: version counter for UI change detection

2. **`DataWorker`**
   - Starts on dashboard load (or standalone via CLI)
   - Configurable poll interval per symbol (default 1s live, 3s mock)
   - Runs `AnalysisPipeline` + `AlertService` in worker thread
   - Emits only when decision or confidence changes (alert dedup stays in AlertService)
   - Graceful shutdown on Streamlit stop / SIGTERM

3. **Refactor `DataService`**
   - Becomes thin facade: starts worker, reads from store
   - `get_snapshot()` → store latest (never blocks on IBKR)
   - `get_analysis(symbol)` → full bundle from store

4. **Dashboard changes**
   - Remove IBKR calls from `_render_dashboard_body`
   - Fragment reads store only; show `last_update` + worker health (green/red)
   - Keep `normalize_snapshot()` at store write boundary

5. **CLI entry point** (optional but recommended)
   - `orderflowdash-worker` — run worker headless for always-on desk

### Files

| Action | Path |
|--------|------|
| Create | `orderflowdash/data/market_state_store.py` |
| Create | `orderflowdash/data/data_worker.py` |
| Create | `orderflowdash/worker/__main__.py` or `scripts/run_worker.py` |
| Modify | `orderflowdash/data/data_provider.py` |
| Modify | `orderflowdash/dashboards/professional_dashboard.py` |
| Modify | `config/settings.yaml` — add `worker.poll_interval_sec`, `worker.symbols` |
| Modify | `pyproject.toml` — optional `orderflowdash-worker` script |
| Add tests | `tests/test_market_state_store.py`, `tests/test_data_worker.py` |

### Acceptance criteria

- [ ] UI refresh never takes > 200ms (no IBKR in render path)
- [ ] Worker survives IBKR disconnect and reconnects without restart
- [ ] Mock mode works identically with worker enabled
- [ ] Two symbols polled concurrently without cross-contamination

### Dependencies

- Phase 0 complete (or mock-only worker testing)

---

## Phase 2 — Multi-Instrument Watchlist

**Objective:** Desk view — see LONG / SHORT / WAIT for all watched symbols at a glance.

**Duration:** 2–3 days

### Tasks

1. **Config**
   ```yaml
   # config/watchlist.yaml
   default: [ES, NQ, CL, GC]
   groups:
     equity_index: [ES, NQ, RTY, YM]
     energy: [CL, NG]
   ```

2. **Watchlist model**
   - `WatchlistEntry`: symbol, decision, confidence, long_score, short_score, behaviour, rr_ratio, updated_at

3. **UI — watchlist strip**
   - Horizontal row above main grid (terminal theme)
   - Color: green LONG, red SHORT, amber WAIT
   - Click symbol → sets focus symbol (session state)
   - Highlight focus symbol; show stale indicator if `updated_at` > 10s

4. **Worker**
   - Poll all watchlist symbols (respect IBKR pacing: batch or stagger 200ms)
   - Store all in `MarketStateStore`

5. **Alerts**
   - Optional: alert on watchlist symbol decision *change* (not just focus)

### Files

| Action | Path |
|--------|------|
| Create | `config/watchlist.yaml` |
| Create | `orderflowdash/models/watchlist.py` |
| Create | `orderflowdash/ui/watchlist_panel.py` |
| Modify | `orderflowdash/data/data_worker.py` |
| Modify | `orderflowdash/dashboards/professional_dashboard.py` |
| Modify | `orderflowdash/ui/dashboard_layout.py` |

### Acceptance criteria

- [ ] 4-symbol watchlist updates independently every poll cycle
- [ ] Clicking watchlist item switches focus panel without full reload
- [ ] Watchlist fits single row on 1920×1080 without scroll
- [ ] IBKR pacing: no Error 162 / pacing violations in 1-hour test

### Dependencies

- Phase 1 (worker + store)

---

## Phase 3 — Decision Journal

**Objective:** Record every decision for review, calibration, and trust-building.

**Duration:** 3–4 days

### Tasks

1. **Model**
   ```python
   @dataclass
   class JournalEntry:
       id: str
       timestamp: datetime
       symbol: str
       timeframe: str
       decision: Decision
       confidence: float
       long_score: float
       short_score: float
       plan: TradePlan
       reasons: list[str]
       warnings: list[str]
       context: dict  # auction/structure summaries
       outcome: str | None  # win | loss | scratch | open
       notes: str
   ```

2. **`DecisionJournal` service**
   - Append-only SQLite (`data/journal/decisions.db`) or JSONL
   - `append(bundle, snapshot)` — called from worker on decision *change* or every N minutes
   - `query(symbol, date_range)` for UI
   - `update_outcome(id, outcome, notes)` manual mark

3. **UI — journal panel**
   - Collapsible expander or sidebar tab (keep main grid no-scroll)
   - Last 20 decisions for focus symbol
   - Export CSV button

4. **Analytics (minimal v1)**
   - Count LONG/SHORT/WAIT per day
   - Win rate on manually marked outcomes

### Files

| Action | Path |
|--------|------|
| Create | `orderflowdash/journal/decision_journal.py` |
| Create | `orderflowdash/journal/__init__.py` |
| Create | `orderflowdash/models/journal_entry.py` |
| Create | `orderflowdash/ui/journal_panel.py` |
| Modify | `orderflowdash/data/data_worker.py` |
| Modify | `config/settings.yaml` — `journal.enabled`, `journal.db_path` |
| Add tests | `tests/test_decision_journal.py` |

### Acceptance criteria

- [ ] Decision change on ES creates journal row with full plan
- [ ] Duplicate WAIT→WAIT does not spam journal (configurable: change-only vs interval)
- [ ] CSV export opens correctly in Excel
- [ ] Journal survives dashboard restart

### Dependencies

- Phase 1 (worker emits decisions)

---

## Phase 4 — Exchange Session Calendar

**Objective:** Correct PDH/PDL, ONH/ONL, and session VWAP per exchange (CME, NYMEX, COMEX, CBOT).

**Duration:** 3–4 days

### Tasks

1. **Session definitions**
   ```yaml
   # config/sessions.yaml
   CME:
     timezone: America/Chicago
     overnight_start: "17:00"
     rth_start: "08:30"
     rth_end: "15:15"
   NYMEX: ...
   ```

2. **`SessionCalendar` engine**
   - Map instrument → exchange from `instruments.yaml`
   - `current_session(symbol, ts)` → overnight | rth | closed
   - `session_bars(bars, symbol)` → filter bars for ONH/ONL vs RTH
   - Handle DST via `zoneinfo`

3. **Integrate**
   - `SessionStore.update_from_bars()` uses calendar filters
   - `compute_vwap()` optional mode: RTH-only vs full session
   - Dashboard shows session label: "RTH" / "Overnight" / "Closed"

4. **Validation**
   - Compare ONH/ONL vs TradingView / Sierra with same session template

### Files

| Action | Path |
|--------|------|
| Create | `config/sessions.yaml` |
| Create | `orderflowdash/data/session_calendar.py` |
| Modify | `orderflowdash/data/session_store.py` |
| Modify | `orderflowdash/data/ibkr_client.py` |
| Modify | `orderflowdash/data/data_provider.py` (mock) |
| Add tests | `tests/test_session_calendar.py` |

### Acceptance criteria

- [ ] ES ONH/ONL matches CME Globex session (17:00 CT open)
- [ ] CL uses NYMEX hours, not CME equity
- [ ] Session label correct at 8:00 AM ET (overnight) vs 10:00 AM ET (RTH)

### Dependencies

- Phase 0 validation data for comparison

---

## Phase 5 — Deployment & Operations

**Objective:** Run reliably at login; easy install on Windows and Linux.

**Duration:** 2–3 days

### Tasks

1. **Docker**
   - `Dockerfile` — Python 3.11, install package, expose 8501
   - `docker-compose.yml` — worker + streamlit (two services) or single container with supervisor
   - Volume mounts: `config/`, `data/cache/`, `data/journal/`

2. **Process management**
   - `start.sh` — already exists; add worker start
   - `run_dashboard.ps1` — start worker + streamlit on Windows
   - Optional: systemd unit files for Linux desk PC

3. **Health & logging**
   - Structured logging (`logging.json` config)
   - `/health` endpoint on worker (simple HTTP or file heartbeat)
   - Log rotation for journal and tick cache

4. **Environment**
   - `.env.example` for IBKR host/port, webhook URL
   - Document ports, firewall, TWS trusted IP

### Files

| Action | Path |
|--------|------|
| Create | `Dockerfile`, `docker-compose.yml` |
| Create | `.env.example` |
| Modify | `start.sh`, `run_dashboard.ps1` |
| Modify | `README.md` — deployment section |
| Create | `docs/operations.md` |

### Acceptance criteria

- [ ] `docker compose up` brings dashboard up on clean machine
- [ ] Restart policy recovers from IBKR disconnect
- [ ] Config changes do not require image rebuild (volume mount)

### Dependencies

- Phases 1–3 stable

---

## Phase 6 — Optional / Future

Not in v2 scope unless explicitly requested.

| Feature | Description | Effort |
|---------|-------------|--------|
| **IBKR execution** | Bracket orders from `TradePlan`; kill switch; paper only first | 1–2 weeks |
| **Tick replay** | Replay `data/cache/ticks/*.jsonl` through pipeline for backtest | 1 week |
| **Scoring calibration** | Tune thresholds from journal outcomes; per-instrument weights | 1 week |
| **Native UI** | React/Electron; WebSocket from worker; sub-second updates | 3–4 weeks |
| **Redis store** | Multi-machine: worker on data box, UI on laptop | 3–5 days |

---

## Implementation Order & Timeline

```text
Week 1   Phase 0 ──► Phase 1 (start)
Week 2   Phase 1 (finish) ──► Phase 2
Week 3   Phase 3 ──► Phase 4 (start)
Week 4   Phase 4 (finish) ──► Phase 5
Week 5–6 Buffer: IBKR edge cases, performance tuning, user feedback
```

**Critical path:** Phase 0 → Phase 1 → Phase 2  
**Parallelizable:** Phase 4 can start during Phase 3 if session validation data exists from Phase 0

---

## Testing Strategy

| Layer | Approach |
|-------|----------|
| Unit | Engines, session calendar, journal, store — pytest |
| Integration | Mock worker + 4 symbols, 5-minute soak test |
| Live | Phase 0 matrix; 1-hour ES/NQ watchlist soak |
| Manual | Trader sign-off: "Would I trust this screen for a decision?" |

**CI:** GitHub Actions — `pytest` on push; no IBKR in CI (mock only).

---

## Configuration Summary (v2)

| File | Purpose |
|------|---------|
| `config/instruments.yaml` | Symbol metadata, IBKR overrides |
| `config/settings.yaml` | IBKR, worker, volume profile, journal |
| `config/alert_rules.yaml` | Per-symbol alert thresholds |
| `config/watchlist.yaml` | **new** — desk symbols |
| `config/sessions.yaml` | **new** — exchange hours |

---

## Risk Register

| Risk | Mitigation |
|------|------------|
| IBKR pacing / rate limits | Stagger requests; cache bars; subscribe only watchlist |
| Streamlit not real-time enough | Phase 1 worker; Phase 6 native UI if needed |
| Wrong front-month contract | Manual override in YAML; rollover alert |
| Stale module cache (seen in v1) | Worker process separate from Streamlit; schema version bump |
| Over-trading on alerts | Per-symbol min_confidence; change-only journal/alerts |

---

## Definition of Done (v2)

OrderFlowDash v2 is complete when:

1. **Live:** 4-symbol watchlist runs on IBKR through a full RTH session without manual restart  
2. **Fast:** UI never blocks on market data; updates feel continuous  
3. **Accurate:** Session levels and VWAP match reference platform within 1 tick  
4. **Accountable:** Every LONG/SHORT decision is journaled with plan and export  
5. **Deployable:** One command (`./start.sh` or `docker compose up`) starts worker + dashboard  
6. **Trusted:** You would use it as your primary decision screen for at least 2 weeks paper trading  

---

## Next Action

Start **Phase 0** during the next live session:

1. Enable **Use IBKR** in the dashboard  
2. Run ES on 5m for 30 minutes  
3. Fill in the validation matrix  
4. Log issues → fix in `ibkr_client.py` → then begin Phase 1  

When ready to implement Phase 1 in code, say: **"implement phase 1"**.
