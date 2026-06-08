(function () {
  'use strict';

  const SIM_POLL_MS = 800;
  const LIVE_STATE_POLL_MS = 2000;
  const LIVE_PANEL_POLL_MS = 5000;
  const FALLBACK_POLL_MS = 15000;
  const FETCH_OPTS = { cache: 'no-store' };

  let chartMounted = false;
  let chartResizeObserver = null;
  let lastChartKey = null;
  let lastDataMode = null;
  let lastStoreVersion = null;
  let controlInFlight = false;
  let panelsRefreshing = false;
  let lastWorkerOk = null;
  let panelsRefreshQueued = false;
  let wsConnected = false;
  let wsBackoff = 1000;
  let pendingQuoteRef = null;
  let quoteRafRef = null;
  let simPollHandle = null;

  function apiGet(path) {
    return fetch(path, FETCH_OPTS);
  }

  const PLOTLY_CONFIG = {
    displayModeBar: false,
    displaylogo: false,
    responsive: true,
  };

  function payload(extra) {
    return {
      symbol: document.getElementById('sel-symbol').value,
      timeframe: document.getElementById('sel-timeframe').value,
      session: document.getElementById('sel-session').value,
      ...extra,
    };
  }

  function chartEmbedEl(plotEl) {
    return plotEl.closest('.chart-embed');
  }

  function layoutForChartContainer(fig, plotEl) {
    const embed = chartEmbedEl(plotEl);
    const layout = Object.assign({}, fig.layout);
    layout.autosize = false;
    if (embed) {
      const h = embed.clientHeight;
      const w = embed.clientWidth;
      if (h > 0) layout.height = h;
      if (w > 0) layout.width = w;
    }
    return layout;
  }

  function resizeChart(plotEl) {
    if (!chartMounted || !window.Plotly || !plotEl) return;
    const embed = chartEmbedEl(plotEl);
    if (!embed || embed.clientHeight <= 0 || embed.clientWidth <= 0) return;
    Plotly.relayout(plotEl, {
      height: embed.clientHeight,
      width: embed.clientWidth,
      autosize: false,
    });
  }

  function ensureChartResizeObserver(plotEl) {
    const embed = chartEmbedEl(plotEl);
    if (!embed || chartResizeObserver) return;
    chartResizeObserver = new ResizeObserver(function () {
      resizeChart(plotEl);
    });
    chartResizeObserver.observe(embed);
    window.addEventListener('resize', function () {
      resizeChart(plotEl);
    });
  }

  function applyChartPayload(data) {
    const symbolEl = document.getElementById('chart-symbol');
    const ohlcEl = document.getElementById('chart-ohlc');
    const plotEl = document.getElementById('ofdash-price-chart');
    if (!symbolEl || !ohlcEl || !plotEl || !window.Plotly || !data || !data.figure) {
      return;
    }

    symbolEl.textContent = data.symbol_label || '';
    ohlcEl.textContent = data.ohlc || '';
    ohlcEl.className = 'chart-ohlc ' + (data.ohlc_class || 'neutral');

    const resetChart = Boolean(data.chart_key && data.chart_key !== lastChartKey);
    if (resetChart) {
      lastChartKey = data.chart_key;
      chartMounted = false;
    }

    const fig = data.figure;
    const layout = layoutForChartContainer(fig, plotEl);
    if (!chartMounted) {
      if (window.Plotly && plotEl.data) {
        Plotly.purge(plotEl);
      }
      Plotly.newPlot(plotEl, fig.data, layout, PLOTLY_CONFIG);
      chartMounted = true;
      ensureChartResizeObserver(plotEl);
      requestAnimationFrame(function () {
        resizeChart(plotEl);
      });
    } else {
      Plotly.react(plotEl, fig.data, layout, PLOTLY_CONFIG);
      resizeChart(plotEl);
    }
  }

  async function refreshChart() {
    try {
      const res = await apiGet('/api/chart/figure');
      if (res.ok) applyChartPayload(await res.json());
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelMkt() {
    const body = document.querySelector('#panel-intel-mkt .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/intel-mkt');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelAlertes() {
    const body = document.querySelector('#panel-intel-news .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/intel-alertes');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelDay() {
    const body = document.querySelector('#panel-intel-day .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/intel-day');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelInv() {
    const body = document.querySelector('#panel-intel-inv .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/intel-inv');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelVol() {
    const body = document.querySelector('#panel-intel-vol .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/intel-vol');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAuction() {
    const body = document.querySelector('#panel-auction .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/auction');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshHtf() {
    const body = document.querySelector('#panel-htf .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/htf');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAcceptance() {
    const body = document.querySelector('#panel-acceptance .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/acceptance');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshOrderflow() {
    const body = document.querySelector('#panel-orderflow .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/orderflow');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshBehaviour() {
    const body = document.querySelector('#panel-behaviour .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/behaviour');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshLiquidity() {
    const body = document.querySelector('#panel-liquidity .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/liquidity');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshRr() {
    const body = document.querySelector('#panel-rr .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/rr');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshTradeQuality() {
    const body = document.querySelector('#panel-trade-quality .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/trade-quality');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshScores() {
    const body = document.querySelector('#panel-scores .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/scores');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshDecision() {
    const body = document.querySelector('#panel-decision .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/decision');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAlerts() {
    const body = document.querySelector('#panel-alerts .panel-body');
    if (!body) return;
    try {
      const res = await apiGet('/api/partial/alerts');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  function setPanelHtml(panelId, html) {
    const body = document.querySelector('#panel-' + panelId + ' .panel-body');
    if (body && html != null) body.innerHTML = html;
  }

  function applyLiveQuote(state) {
    if (!state || state.current_price == null || state.current_price <= 0) return;
    const price = Number(state.current_price).toFixed(2);
    const auction = document.querySelector('#panel-auction .auction-price');
    if (auction) auction.textContent = price;
    const ohlc = document.getElementById('chart-ohlc');
    if (ohlc && state.ohlc) {
      ohlc.textContent = state.ohlc;
      ohlc.className = 'chart-ohlc ' + (state.ohlc_class || 'neutral');
    }
  }

  function applyCriticalPanels(data) {
    if (!data) return;
    setPanelHtml('auction', data.auction);
    setPanelHtml('orderflow', data.orderflow);
    setPanelHtml('htf', data.htf);
    setPanelHtml('acceptance', data.acceptance);
    setPanelHtml('scores', data.scores);
    setPanelHtml('decision', data.decision);
  }

  function applyDeferredPanels(data) {
    if (!data) return;
    setPanelHtml('intel-mkt', data['intel-mkt']);
    setPanelHtml('intel-vol', data['intel-vol']);
    setPanelHtml('intel-inv', data['intel-inv']);
    setPanelHtml('intel-day', data['intel-day']);
    setPanelHtml('intel-news', data['intel-news']);
    setPanelHtml('behaviour', data.behaviour);
    setPanelHtml('liquidity', data.liquidity);
    setPanelHtml('rr', data.rr);
    setPanelHtml('trade-quality', data['trade-quality']);
    setPanelHtml('alerts', data.alerts);
  }

  function applyQuoteMessage(msg) {
    applyLiveQuote(msg);
    if (msg.store_version != null) {
      lastStoreVersion = msg.store_version;
    }
    const conn = document.getElementById('st-connection');
    if (conn && msg.connection_label) {
      conn.textContent = '● ' + msg.connection_label;
      setConnectionClass(conn, msg.connection_css || '');
    }
    const worker = document.getElementById('st-worker');
    if (worker && msg.worker_label) {
      worker.textContent = msg.worker_label;
      setWorkerClass(worker, msg.worker_css || '');
    }
    const timeEl = document.getElementById('st-time');
    if (timeEl && msg.market_time) {
      timeEl.textContent = msg.market_time;
    }
    const delayEl = document.getElementById('footer-delay');
    if (delayEl && msg.data_delay_ms != null) {
      delayEl.textContent = msg.data_delay_ms;
    }
    lastWorkerOk = Boolean(msg.worker_ok);
  }

  function flushQuoteUi() {
    quoteRafRef = null;
    if (pendingQuoteRef) {
      applyQuoteMessage(pendingQuoteRef);
      pendingQuoteRef = null;
    }
  }

  function applyWsMessage(msg) {
    if (!msg || !msg.type) return;
    switch (msg.type) {
      case 'system':
        applyState(msg);
        break;
      case 'quote':
        pendingQuoteRef = msg;
        if (quoteRafRef == null) {
          quoteRafRef = requestAnimationFrame(flushQuoteUi);
        }
        break;
      case 'panels_critical':
        applyCriticalPanels(msg.panels);
        break;
      case 'panels_deferred':
        applyDeferredPanels(msg.panels);
        break;
      case 'chart':
        applyChartPayload(msg);
        break;
      default:
        break;
    }
  }

  function connectWs() {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const socket = new WebSocket(proto + '://' + window.location.host + '/ws/live');
    socket.onopen = function () {
      wsConnected = true;
      wsBackoff = 1000;
    };
    socket.onmessage = function (ev) {
      try {
        applyWsMessage(JSON.parse(ev.data));
      } catch (_) { /* ignore */ }
    };
    socket.onclose = function () {
      wsConnected = false;
      setTimeout(connectWs, wsBackoff);
      wsBackoff = Math.min(wsBackoff * 2, 30000);
    };
  }

  async function refreshCriticalPanelsBatch() {
    try {
      const res = await apiGet('/api/partials/critical');
      if (!res.ok) return;
      applyCriticalPanels(await res.json());
    } catch (_) { /* ignore */ }
  }

  function refreshCriticalPanels() {
    return refreshCriticalPanelsBatch();
  }

  async function refreshDeferredPanelsBatch() {
    try {
      const res = await apiGet('/api/partials/deferred');
      if (!res.ok) return;
      applyDeferredPanels(await res.json());
    } catch (_) { /* ignore */ }
  }

  function refreshDeferredPanels() {
    return refreshDeferredPanelsBatch();
  }

  async function refreshPanels() {
    if (panelsRefreshing) {
      panelsRefreshQueued = true;
      return;
    }
    panelsRefreshing = true;
    try {
      await refreshCriticalPanels();
    } finally {
      panelsRefreshing = false;
      if (panelsRefreshQueued) {
        panelsRefreshQueued = false;
        refreshPanels();
      }
    }
  }

  function scheduleSimPoll(state) {
    if (simPollHandle) {
      clearInterval(simPollHandle);
      simPollHandle = null;
    }
    if (state.is_simulation && state.sim_playing) {
      simPollHandle = setInterval(refreshPanels, SIM_POLL_MS);
    }
  }

  function initChart() {
    const boot = document.getElementById('chart-bootstrap');
    const run = function () {
      if (boot && boot.textContent) {
        try {
          applyChartPayload(JSON.parse(boot.textContent));
        } catch (_) { /* ignore */ }
      } else {
        refreshChart();
      }
    };
    requestAnimationFrame(run);
  }

  async function postControl(extra) {
    if (controlInFlight) return;
    controlInFlight = true;
    setModeButtonsBusy(true);

    const action = extra && extra.action;
    if (action === 'set_live' || action === 'set_simulation') {
      applyState({
        data_mode: action === 'set_live' ? 'live' : 'simulation',
        data_label: action === 'set_live' ? 'LIVE' : 'SIMULATION',
        data_css: action === 'set_live' ? 'live' : 'sim',
        is_simulation: action !== 'set_live',
        connection_label: 'CONNECTING…',
        connection_css: 'no-data',
        worker_label: '…',
        worker_css: 'lagging',
        uptime: (document.getElementById('st-uptime') || {}).textContent || '',
        market_time: (document.getElementById('st-time') || {}).textContent || '--:--:--',
        time_et: (document.getElementById('st-time') || {}).textContent || '--:--:--',
        data_delay_ms: 0,
        sim_playing: false,
        sim_speed: document.getElementById('sel-speed') ? document.getElementById('sel-speed').value : 1,
        symbol: document.getElementById('sel-symbol').value,
        timeframe: document.getElementById('sel-timeframe').value,
        timeframe_display: document.getElementById('sel-timeframe').value,
        session: document.getElementById('sel-session').value,
        meta: {
          symbol: document.getElementById('sel-symbol').value,
          tick_size: 0.25,
          point_value: 0,
          multiplier: 0,
          exchange: '',
          currency: '',
        },
      });
    }

    try {
      const res = await fetch('/api/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload(extra)),
        cache: 'no-store',
      });
      if (!res.ok) {
        throw new Error('Control request failed (' + res.status + ')');
      }
      applyState(await res.json());
      lastChartKey = null;
      lastStoreVersion = null;
      await refreshPanels();
      if (!wsConnected) {
        refreshChart();
        refreshDeferredPanels();
      }
    } catch (err) {
      console.error('postControl failed:', err);
      await pollState();
    } finally {
      controlInFlight = false;
      setModeButtonsBusy(false);
    }
  }

  function setModeButtonsBusy(busy) {
    ['btn-live', 'btn-simulation'].forEach(function (id) {
      const el = document.getElementById(id);
      if (el) el.disabled = busy;
    });
  }

  function bindClick(id, handler) {
    const el = document.getElementById(id);
    if (el) el.addEventListener('click', handler);
  }

  function bindChange(id, handler) {
    const el = document.getElementById(id);
    if (el) el.addEventListener('change', handler);
  }

  function setWorkerClass(el, css) {
    el.classList.remove('ok', 'err', 'nan', 'lagging', 'stopped');
    if (css) el.classList.add(css);
  }

  function setConnectionClass(el, css) {
    el.classList.remove('connected', 'no-data', 'disconnected');
    if (css) el.classList.add(css);
  }

  function setSimControlsVisible(isSim) {
    document.querySelectorAll('.sim-only').forEach(function (el) {
      if (isSim) {
        el.classList.remove('hidden');
        el.disabled = false;
      } else {
        el.classList.add('hidden');
        if (el.tagName === 'BUTTON' || el.tagName === 'SELECT') {
          el.disabled = true;
        }
      }
    });
  }

  function applyState(state) {
    const conn = document.getElementById('st-connection');
    if (!conn) return;

    conn.textContent = '● ' + state.connection_label;
    conn.className = 'status-connected';
    setConnectionClass(conn, state.connection_css || (state.connected ? 'connected' : 'disconnected'));

    const data = document.getElementById('st-data');
    if (data) {
      data.textContent = state.data_label;
      data.className = 'status-data ' + (state.data_css || (state.is_simulation ? 'sim' : 'live'));
    }

    const worker = document.getElementById('st-worker');
    if (worker) {
      worker.textContent = state.worker_label;
      worker.className = 'status-worker';
      setWorkerClass(worker, state.worker_css || state.worker_label.toLowerCase());
    }

    const uptimeEl = document.getElementById('st-uptime');
    if (uptimeEl) uptimeEl.textContent = state.uptime;
    const timeEl = document.getElementById('st-time');
    if (timeEl) timeEl.textContent = state.market_time || state.time_et;
    const delayEl = document.getElementById('footer-delay');
    if (delayEl) delayEl.textContent = state.data_delay_ms;

    const meta = state.meta;
    const footerInfo = document.getElementById('footer-info');
    if (footerInfo && meta) {
      footerInfo.textContent =
        'INSTRUMENT INFO: ' + meta.symbol +
        ' | TICK SIZE: ' + meta.tick_size +
        ' | POINT VALUE: $' + Math.round(meta.point_value) +
        ' | CONTRACT MULTIPLIER: ' + Math.round(meta.multiplier) +
        ' | EXCHANGE: ' + meta.exchange +
        ' | CURRENCY: ' + meta.currency;
    }

    applyLiveQuote(state);

    const chartTitle = document.querySelector('#panel-chart .panel-title');
    if (chartTitle) {
      const tf = state.timeframe_display || state.timeframe;
      chartTitle.textContent = 'CHART (' + String(tf).toUpperCase() + ')';
    }

    const simBtn = document.getElementById('btn-simulation');
    const liveBtn = document.getElementById('btn-live');
    if (simBtn) simBtn.classList.toggle('active', state.is_simulation);
    if (liveBtn) liveBtn.classList.toggle('active', !state.is_simulation);
    setSimControlsVisible(state.is_simulation);

    const modeChanged = lastDataMode !== null && lastDataMode !== state.data_mode;
    if (modeChanged) {
      lastChartKey = null;
    }
    lastDataMode = state.data_mode;

    if (document.getElementById('sel-symbol').value !== state.symbol) {
      document.getElementById('sel-symbol').value = state.symbol;
    }
    const tfDisplay = state.timeframe_display || state.timeframe;
    if (document.getElementById('sel-timeframe').value !== tfDisplay) {
      document.getElementById('sel-timeframe').value = tfDisplay;
    }
    if (document.getElementById('sel-session').value !== state.session) {
      document.getElementById('sel-session').value = state.session;
    }
    const speedEl = document.getElementById('sel-speed');
    if (speedEl && String(speedEl.value) !== String(state.sim_speed)) {
      speedEl.value = String(state.sim_speed);
    }

    scheduleSimPoll(state);
  }

  async function pollState() {
    try {
      const res = await apiGet('/api/state');
      if (!res.ok) return;
      const state = await res.json();
      applyState(state);
      if (state.is_simulation) {
        const workerNowOk = Boolean(state.worker_ok);
        const versionChanged =
          state.store_version != null && state.store_version !== lastStoreVersion;
        if (versionChanged || (workerNowOk && lastWorkerOk === false)) {
          if (versionChanged) {
            lastStoreVersion = state.store_version;
          }
          lastWorkerOk = workerNowOk;
          refreshPanels();
        } else {
          lastWorkerOk = workerNowOk;
        }
      }
    } catch (_) { /* ignore */ }
  }

  bindChange('sel-symbol', function () {
    postControl({ action: 'update' });
  });
  bindChange('sel-timeframe', function () {
    postControl({ action: 'update' });
  });
  bindChange('sel-session', function () {
    postControl({ action: 'update' });
  });

  bindClick('btn-play', function () {
    postControl({ action: 'play' });
  });
  bindClick('btn-pause', function () {
    postControl({ action: 'pause' });
  });
  bindClick('btn-stop', function () {
    postControl({ action: 'stop' });
  });
  bindClick('btn-ff', function () {
    postControl({ action: 'fast_forward' });
  });
  bindChange('sel-speed', function () {
    postControl({ action: 'update', sim_speed: parseInt(this.value, 10) });
  });
  bindClick('btn-simulation', function () {
    postControl({ action: 'set_simulation' });
  });
  bindClick('btn-live', function () {
    postControl({ action: 'set_live' });
  });

  initChart();
  connectWs();
  pollState();
  setInterval(pollState, LIVE_STATE_POLL_MS);
  setInterval(function () {
    if (lastDataMode === 'simulation') {
      return;
    }
    refreshCriticalPanelsBatch();
  }, LIVE_PANEL_POLL_MS);
  setInterval(function () {
    if (lastDataMode === 'simulation' || !wsConnected) {
      pollState();
    }
  }, SIM_POLL_MS);
})();
