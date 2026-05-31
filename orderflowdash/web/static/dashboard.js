(function () {
  'use strict';

  const POLL_MS = 1000;
  const PLOTLY_CONFIG = {
    displayModeBar: false,
    displaylogo: false,
    responsive: true,
  };

  let chartMounted = false;
  let chartResizeObserver = null;
  let lastChartKey = null;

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
      const res = await fetch('/api/chart/figure');
      if (res.ok) applyChartPayload(await res.json());
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelMkt() {
    const body = document.querySelector('#panel-intel-mkt .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/intel-mkt');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelAlertes() {
    const body = document.querySelector('#panel-intel-news .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/intel-alertes');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelDay() {
    const body = document.querySelector('#panel-intel-day .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/intel-day');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelInv() {
    const body = document.querySelector('#panel-intel-inv .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/intel-inv');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshIntelVol() {
    const body = document.querySelector('#panel-intel-vol .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/intel-vol');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAuction() {
    const body = document.querySelector('#panel-auction .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/auction');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshHtf() {
    const body = document.querySelector('#panel-htf .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/htf');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAcceptance() {
    const body = document.querySelector('#panel-acceptance .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/acceptance');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshOrderflow() {
    const body = document.querySelector('#panel-orderflow .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/orderflow');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshBehaviour() {
    const body = document.querySelector('#panel-behaviour .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/behaviour');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshLiquidity() {
    const body = document.querySelector('#panel-liquidity .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/liquidity');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshRr() {
    const body = document.querySelector('#panel-rr .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/rr');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshTradeQuality() {
    const body = document.querySelector('#panel-trade-quality .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/trade-quality');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshScores() {
    const body = document.querySelector('#panel-scores .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/scores');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshDecision() {
    const body = document.querySelector('#panel-decision .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/decision');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshAlerts() {
    const body = document.querySelector('#panel-alerts .panel-body');
    if (!body) return;
    try {
      const res = await fetch('/api/partial/alerts');
      if (res.ok) body.innerHTML = await res.text();
    } catch (_) { /* ignore */ }
  }

  async function refreshPanels() {
    await Promise.all([
      refreshIntelMkt(),
      refreshIntelVol(),
      refreshIntelInv(),
      refreshIntelDay(),
      refreshIntelAlertes(),
      refreshChart(),
      refreshAuction(),
      refreshHtf(),
      refreshAcceptance(),
      refreshOrderflow(),
      refreshBehaviour(),
      refreshLiquidity(),
      refreshRr(),
      refreshTradeQuality(),
      refreshScores(),
      refreshDecision(),
      refreshAlerts(),
    ]);
  }

  function chartPollMs(state) {
    return state && state.sim_playing ? 800 : 2000;
  }

  let chartPollHandle = null;
  function scheduleChartPoll(state) {
    const ms = chartPollMs(state);
    if (chartPollHandle) clearInterval(chartPollHandle);
    chartPollHandle = setInterval(refreshPanels, ms);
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
    const res = await fetch('/api/control', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload(extra)),
    });
    if (!res.ok) return;
    applyState(await res.json());
    refreshPanels();
  }

  function setWorkerClass(el, label) {
    el.classList.remove('ok', 'err', 'nan');
    if (label === 'OK') el.classList.add('ok');
    else if (label === 'ERR') el.classList.add('err');
    else el.classList.add('nan');
  }

  function applyState(state) {
    const conn = document.getElementById('st-connection');
    conn.textContent = '● ' + state.connection_label;
    conn.className = state.connected ? 'status-connected' : 'status-worker err';

    const data = document.getElementById('st-data');
    data.textContent = state.data_label;
    data.className = 'status-data ' + (state.is_simulation ? 'sim' : 'live');

    const worker = document.getElementById('st-worker');
    worker.textContent = state.worker_label;
    worker.className = 'status-worker';
    setWorkerClass(worker, state.worker_label);

    document.getElementById('st-uptime').textContent = state.uptime;
    document.getElementById('st-time').textContent = state.time_et;
    document.getElementById('footer-delay').textContent = state.data_delay_ms;

    const meta = state.meta;
    document.getElementById('footer-info').textContent =
      'INSTRUMENT INFO: ' + meta.symbol +
      ' | TICK SIZE: ' + meta.tick_size +
      ' | POINT VALUE: $' + Math.round(meta.point_value) +
      ' | CONTRACT MULTIPLIER: ' + Math.round(meta.multiplier) +
      ' | EXCHANGE: ' + meta.exchange +
      ' | CURRENCY: ' + meta.currency;

    const chartTitle = document.querySelector('#panel-chart .panel-title');
    if (chartTitle) chartTitle.textContent = 'CHART (' + state.timeframe.toUpperCase() + ')';

    const simBtn = document.getElementById('btn-simulation');
    const liveBtn = document.getElementById('btn-live');
    simBtn.classList.toggle('active', state.is_simulation);
    liveBtn.classList.toggle('active', !state.is_simulation);

    const transportDisabled = !state.is_simulation;
    ['btn-play', 'btn-pause', 'btn-stop'].forEach(function (id) {
      document.getElementById(id).disabled = transportDisabled;
    });

    if (document.getElementById('sel-symbol').value !== state.symbol) {
      document.getElementById('sel-symbol').value = state.symbol;
    }
    if (document.getElementById('sel-timeframe').value !== state.timeframe) {
      document.getElementById('sel-timeframe').value = state.timeframe;
    }
    if (document.getElementById('sel-session').value !== state.session) {
      document.getElementById('sel-session').value = state.session;
    }

    scheduleChartPoll(state);
  }

  async function pollState() {
    try {
      const res = await fetch('/api/state');
      if (res.ok) applyState(await res.json());
    } catch (_) { /* ignore */ }
  }

  document.getElementById('sel-symbol').addEventListener('change', function () {
    postControl({ action: 'update' });
  });
  document.getElementById('sel-timeframe').addEventListener('change', function () {
    postControl({ action: 'update' });
  });
  document.getElementById('sel-session').addEventListener('change', function () {
    postControl({ action: 'update' });
  });

  document.getElementById('btn-play').addEventListener('click', function () {
    postControl({ action: 'play' });
  });
  document.getElementById('btn-pause').addEventListener('click', function () {
    postControl({ action: 'pause' });
  });
  document.getElementById('btn-stop').addEventListener('click', function () {
    postControl({ action: 'stop' });
  });
  document.getElementById('btn-simulation').addEventListener('click', function () {
    postControl({ action: 'set_simulation' });
  });
  document.getElementById('btn-live').addEventListener('click', function () {
    postControl({ action: 'set_live' });
  });

  initChart();
  setInterval(pollState, POLL_MS);
  pollState();
})();
