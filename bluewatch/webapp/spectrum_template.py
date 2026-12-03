"""The /spectrum page: the waterfall of a radio with the job "Spectrum sweep"
(spectrum.py). Newest row on top, frequency left to right, colour by power.
Receive only, and nothing on it is stored."""

SPECTRUM_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en" data-theme="cyberpunk">
<head>
<script>try { document.documentElement.setAttribute('data-theme', localStorage.getItem('bluewatch_theme') || 'cyberpunk'); } catch (e) {}</script>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>BlueWatch - Spectrum</title>
<style>
    :root {
        --bg-primary: #060410; --bg-panel: #0a0d12; --text-primary: #eaf6fa; --text-secondary: #7fa8b8; --text-muted: #45606e;
        --border-color: #16222e; --font-mono: 'JetBrains Mono', 'Fira Code', 'SF Mono', 'Cascadia Code', Consolas, monospace;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: var(--font-mono); background: var(--bg-primary); color: var(--text-primary); font-size: 13px; line-height: 1.5; min-height: 100vh; }
    .topbar { display: flex; align-items: center; justify-content: space-between; padding: 0.6rem 1rem; background: var(--bg-panel); border-bottom: 1px solid var(--border-color); }
    .page { padding: 1rem; max-width: 1400px; margin: 0 auto; }
    .head h1 { font-size: 1rem; font-weight: 700; }
    .note { color: var(--text-muted); font-size: 0.75rem; margin-top: 0.15rem; max-width: 60rem; }
    .sp-card { background: var(--ui-card, var(--bg-panel)); border: 1px solid var(--border-color); padding: 0.9rem 1rem; margin-bottom: 1rem; min-width: 0; }
    .sp-cap { font-size: 0.7rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 0.5rem; }
    .sp-bar { display: flex; flex-wrap: wrap; gap: 0.6rem 1rem; align-items: flex-end; }
    .sp-bar label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.7rem; color: var(--text-secondary); }
    .sp-bar select, .sp-bar input { font: inherit; color: var(--text-primary); background: var(--bg-primary); border: 1px solid var(--border-color); padding: 0.35rem 0.5rem; min-width: 0; }
    .sp-bar input { width: 7rem; }
    .sp-bar button { font: inherit; color: var(--text-primary); background: transparent; border: 1px solid var(--ui-accent, #22d3ee); padding: 0.35rem 0.8rem; cursor: pointer; }
    .sp-bar button:hover { background: var(--ui-accent, #22d3ee); color: #000; }
    .sp-state { font-size: 0.75rem; color: var(--text-secondary); margin-left: auto; text-align: right; }
    .sp-state.bad { color: var(--accent-amber, #ffcb47); }
    .sp-wrap { position: relative; }
    canvas { display: block; width: 100%; image-rendering: pixelated; background: #000; }
    #sp-line { height: 170px; }
    #sp-fall { height: 360px; cursor: crosshair; }
    .sp-axis { display: flex; justify-content: space-between; font-size: 0.7rem; color: var(--text-muted); margin-top: 0.3rem; }
    .sp-read { font-size: 0.75rem; color: var(--text-secondary); min-height: 1.2rem; margin-top: 0.4rem; }
    .sp-scale { display: flex; align-items: center; gap: 0.5rem; font-size: 0.7rem; color: var(--text-muted); margin-top: 0.4rem; }
    .sp-scale i { flex: 1; max-width: 16rem; height: 8px; background: linear-gradient(90deg, #000014, #0b2a6f, #19a7c9, #f4d03f, #e8452c); }
    table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
    th, td { text-align: left; padding: 0.3rem 0.6rem 0.3rem 0; white-space: nowrap; }
    th { color: var(--text-muted); font-weight: 400; font-size: 0.7rem; text-transform: uppercase; letter-spacing: 0.06em; }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    .sp-empty { color: var(--text-secondary); font-size: 0.8rem; }
    .sp-empty code { color: var(--text-primary); }
    .sp-empty a { color: var(--ui-accent, #22d3ee); }
</style>
</head>
<body>
<header class="topbar">
    <div class="topbar-left"><a href="/" class="brand">BlueWatch</a></div>
</header>

<div class="page">
    <div class="head">
        <div>
            <h1>Spectrum</h1>
            <p class="note">What one radio hears as it steps across a wide range: frequency from left to right, newest sweep on top, brighter is stronger. Receive only, and nothing here is stored.</p>
        </div>
    </div>

    <div class="sp-card" id="sp-empty" hidden>
        <div class="sp-cap">No sweep running</div>
        <p class="sp-empty" id="sp-empty-text"></p>
    </div>

    <div id="sp-main" hidden>
        <div class="sp-card">
            <div class="sp-bar">
                <label>Radio <select id="sp-radio"></select></label>
                <label>From (MHz) <input id="sp-lo" type="number" inputmode="decimal" step="1"></label>
                <label>To (MHz) <input id="sp-hi" type="number" inputmode="decimal" step="1"></label>
                <button type="button" id="sp-apply">Set range</button>
                <div class="sp-state" id="sp-state"></div>
            </div>
        </div>

        <div class="sp-card">
            <div class="sp-cap">Latest sweep and the loudest seen</div>
            <canvas id="sp-line" width="960" height="170"></canvas>
            <div class="sp-cap" style="margin-top: 0.9rem;">Waterfall</div>
            <div class="sp-wrap"><canvas id="sp-fall" width="480" height="120"></canvas></div>
            <div class="sp-axis"><span id="sp-ax0"></span><span id="sp-ax1"></span><span id="sp-ax2"></span></div>
            <div class="sp-read" id="sp-read">Point at the waterfall to read a frequency.</div>
            <div class="sp-scale"><span id="sp-min"></span><i></i><span id="sp-max"></span></div>
        </div>

        <div class="sp-card">
            <div class="sp-cap">Strongest signals in the latest sweep</div>
            <table>
                <thead><tr><th>Frequency</th><th class="num">Level</th><th class="num">Above the floor</th></tr></thead>
                <tbody id="sp-signals"></tbody>
            </table>
        </div>
    </div>
</div>

<script>
(function () {
    var key = '', seq = 0, rows = [], meta = null, edited = false;
    var $ = function (id) { return document.getElementById(id); };
    var STOPS = [[0, 0, 20], [11, 42, 111], [25, 167, 201], [244, 208, 63], [232, 69, 44]];

    function colour(t) {
        t = Math.max(0, Math.min(1, t)) * (STOPS.length - 1);
        var i = Math.min(STOPS.length - 2, Math.floor(t)), f = t - i, a = STOPS[i], b = STOPS[i + 1];
        return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
    }
    function mhz(v) { return v >= 1000 ? (v / 1000).toFixed(3) + ' GHz' : (Math.round(v * 1000) / 1000) + ' MHz'; }
    function bounds() {
        var lo = Infinity, hi = -Infinity;
        rows.forEach(function (r) { r.db.forEach(function (v) { if (v !== null) { if (v < lo) lo = v; if (v > hi) hi = v; } }); });
        if (!isFinite(lo)) return [-100, 0];
        if (hi - lo < 10) hi = lo + 10;
        return [lo, hi];
    }

    function draw() {
        var fall = $('sp-fall'), line = $('sp-line');
        if (!meta) return;
        var b = bounds(), cols = meta.columns, h = fall.height;
        fall.width = cols;
        var ctx = fall.getContext('2d'), img = ctx.createImageData(cols, h);
        var shown = rows.slice(-h).reverse();
        for (var y = 0; y < h; y++) {
            var r = shown[y];
            for (var x = 0; x < cols; x++) {
                var v = r ? r.db[x] : null, o = (y * cols + x) * 4;
                var c = v === null || v === undefined ? [0, 0, 0] : colour((v - b[0]) / (b[1] - b[0]));
                img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
            }
        }
        ctx.putImageData(img, 0, 0);

        var lc = line.getContext('2d'), w = line.width, lh = line.height;
        lc.clearRect(0, 0, w, lh);
        var latest = rows.length ? rows[rows.length - 1].db : [], hold = [];
        for (var i = 0; i < cols; i++) {
            var m = null;
            for (var k = 0; k < rows.length; k++) { var q = rows[k].db[i]; if (q !== null && (m === null || q > m)) m = q; }
            hold.push(m);
        }
        function trace(values, style) {
            lc.beginPath(); lc.strokeStyle = style; lc.lineWidth = 1;
            var started = false;
            for (var i = 0; i < cols; i++) {
                if (values[i] === null || values[i] === undefined) { started = false; continue; }
                var px = (i + 0.5) / cols * w, py = lh - 4 - (values[i] - b[0]) / (b[1] - b[0]) * (lh - 8);
                if (started) lc.lineTo(px, py); else { lc.moveTo(px, py); started = true; }
            }
            lc.stroke();
        }
        var accent = getComputedStyle(document.documentElement).getPropertyValue('--ui-accent').trim() || '#22d3ee';
        trace(hold, 'rgba(255, 203, 71, 0.75)');
        trace(latest, accent);
        $('sp-min').textContent = Math.round(b[0]) + ' dB';
        $('sp-max').textContent = Math.round(b[1]) + ' dB';
        $('sp-ax0').textContent = mhz(meta.lo);
        $('sp-ax1').textContent = mhz((meta.lo + meta.hi) / 2);
        $('sp-ax2').textContent = mhz(meta.hi);
    }

    function signals(list) {
        var body = $('sp-signals');
        body.textContent = '';
        if (!list || !list.length) {
            var tr = document.createElement('tr'), td = document.createElement('td');
            td.colSpan = 3; td.className = 'sp-empty'; td.textContent = 'Nothing stands out above the floor yet.';
            tr.appendChild(td); body.appendChild(tr);
            return;
        }
        list.forEach(function (s) {
            var tr = document.createElement('tr');
            [[mhz(s.mhz), ''], [s.db + ' dB', 'num'], ['+' + s.above + ' dB', 'num']].forEach(function (c) {
                var td = document.createElement('td'); td.textContent = c[0]; td.className = c[1]; tr.appendChild(td);
            });
            body.appendChild(tr);
        });
    }

    function empty(data) {
        $('sp-main').hidden = true; $('sp-empty').hidden = false;
        var p = $('sp-empty-text');
        p.textContent = '';
        var text = data.sdr_count
            ? 'None of the plugged-in radios has the sweep job. Give one the job '
            : 'No SDR is plugged into this host. Plug one in, then give it the job ';
        p.appendChild(document.createTextNode(text));
        var b = document.createElement('b'); b.textContent = 'Spectrum sweep (waterfall)'; p.appendChild(b);
        p.appendChild(document.createTextNode(' under '));
        var a = document.createElement('a'); a.href = '/settings'; a.textContent = 'Config > Radios (SDR)'; p.appendChild(a);
        p.appendChild(document.createTextNode('. An RTL-SDR needs rtl_power, a HackRF hackrf_sweep, any other radio soapy_power.'));
    }

    async function poll() {
        try {
            var data = await (await fetch('/api/spectrum?since=' + seq + (key ? '&key=' + encodeURIComponent(key) : ''))).json();
        } catch (e) { return; }
        if (!data.radios || !data.radios.length) { empty(data); return; }
        $('sp-empty').hidden = true; $('sp-main').hidden = false;
        var sel = $('sp-radio');
        if (sel.options.length !== data.radios.length) {
            sel.textContent = '';
            data.radios.forEach(function (r) {
                var o = document.createElement('option');
                o.value = r.key; o.textContent = (r.label || r.key) + (r.serial ? ' ' + r.serial : '');
                sel.appendChild(o);
            });
        }
        if (data.key !== key) { key = data.key; seq = 0; rows = []; edited = false; }
        sel.value = key;
        var radio = data.radios.filter(function (r) { return r.key === key; })[0] || data.radios[0];
        var state = $('sp-state');
        if (radio.error) { state.textContent = radio.error; state.className = 'sp-state bad'; }
        else { state.textContent = radio.state === 'running' ? 'Sweeping with ' + radio.tool : 'Starting within 30 seconds'; state.className = 'sp-state'; }
        $('sp-lo').min = $('sp-hi').min = radio.min; $('sp-lo').max = $('sp-hi').max = radio.max;
        if (!edited && document.activeElement !== $('sp-lo') && document.activeElement !== $('sp-hi')) {
            $('sp-lo').value = radio.lo !== null ? radio.lo : radio.min;
            $('sp-hi').value = radio.hi !== null ? radio.hi : radio.max;
        }
        var wf = data.waterfall;
        if (!wf) return;
        if (meta && (meta.lo !== wf.lo || meta.hi !== wf.hi || wf.seq < seq)) { rows = []; }
        meta = wf;
        wf.rows.forEach(function (r) { rows.push(r); });
        if (rows.length > 360) rows = rows.slice(-360);
        seq = wf.seq;
        draw(); signals(wf.signals);
    }

    $('sp-radio').addEventListener('change', function () { key = this.value; seq = 0; rows = []; meta = null; edited = false; poll(); });
    $('sp-lo').addEventListener('input', function () { edited = true; });
    $('sp-hi').addEventListener('input', function () { edited = true; });
    $('sp-apply').addEventListener('click', async function () {
        var state = $('sp-state');
        try {
            var r = await fetch('/api/spectrum/range', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ key: key, lo: $('sp-lo').value, hi: $('sp-hi').value }) });
            var d = await r.json();
            if (!r.ok) { state.textContent = d.error || 'The range was not saved.'; state.className = 'sp-state bad'; return; }
            $('sp-lo').value = d.lo; $('sp-hi').value = d.hi; edited = false;
            state.textContent = 'Range saved. The sweep restarts within 30 seconds.'; state.className = 'sp-state';
        } catch (e) { state.textContent = 'The range was not saved.'; state.className = 'sp-state bad'; }
    });
    $('sp-fall').addEventListener('mousemove', function (e) {
        if (!meta || !rows.length) return;
        var box = this.getBoundingClientRect();
        var col = Math.max(0, Math.min(meta.columns - 1, Math.floor((e.clientX - box.left) / box.width * meta.columns)));
        var y = Math.floor((e.clientY - box.top) / box.height * this.height);
        var r = rows.slice(-this.height).reverse()[y];
        var f = meta.lo + (col + 0.5) * (meta.hi - meta.lo) / meta.columns;
        var v = r ? r.db[col] : null;
        $('sp-read').textContent = mhz(f) + (r ? ' at ' + r.t.slice(11) : '') + (v === null || v === undefined ? '' : ': ' + v + ' dB');
    });

    poll();
    setInterval(poll, 5000);
})();
</script>
</body>
</html>
"""
