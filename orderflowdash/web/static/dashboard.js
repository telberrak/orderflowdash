(function () {
  'use strict';

  const POLL_MS = 1000;

  function payload(extra) {
    return {
      symbol: document.getElementById('sel-symbol').value,
      timeframe: document.getElementById('sel-timeframe').value,
      session: document.getElementById('sel-session').value,
      ...extra,
    };
  }

  async function postControl(extra) {
    const res = await fetch('/api/control', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload(extra)),
    });
    if (!res.ok) return;
    applyState(await res.json());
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

  setInterval(pollState, POLL_MS);
})();
