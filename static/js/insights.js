/* ── Tracking ──────────────────────────────────────────────────────────────────
   Records page views, time on page, clicks and browser errors, and sends them to
   this dashboard's own server. What people type is never recorded. Loaded before
   app.js so errors there are caught too. */
const Insights = (() => {
    let queue = [], page = '', pageStart = Date.now();

    let visitor = '';
    try {
        visitor = localStorage.getItem('insights_visitor') || '';
        if (!visitor) {
            visitor = Math.random().toString(36).slice(2) + Date.now().toString(36);
            localStorage.setItem('insights_visitor', visitor);
        }
    } catch {}

    function add(kind, name, extra = {}) {
        if (queue.length < 200) queue.push({ kind, name: String(name).slice(0, 160), page, ...extra });
    }

    async function flush() {
        if (!queue.length) return;
        const events = queue.splice(0, 50);
        try {
            const r = await fetch('/api/telemetry', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ visitor, events }),
            });
            if (r.status >= 500) throw new Error();
        } catch { queue = events.concat(queue).slice(0, 200); }   // server is down: retry later
    }

    function flushNow() {
        while (queue.length) {
            const body = JSON.stringify({ visitor, events: queue.splice(0, 50) });
            navigator.sendBeacon('/api/telemetry', new Blob([body], { type: 'application/json' }));
        }
    }

    function endPageTimer() {
        const ms = Date.now() - pageStart;
        if (page && !document.hidden && ms > 1000) add('page_time', page, { ms });
        pageStart = Date.now();
    }

    function showing(id) {
        endPageTimer();
        page = id;
        add('page', id);
    }

    function describe(el) {
        if (el.dataset.track) return el.dataset.track;
        if (el.dataset.page) return 'Go to ' + el.dataset.page;
        const fn = (el.getAttribute('onclick') || el.getAttribute('onchange') || '').match(/([\w$]+)\s*\(/)?.[1];
        const label = el.matches('button, a') ? (el.title || el.getAttribute('aria-label') || el.textContent) : '';
        const text = label.replace(/\s+/g, ' ').trim().slice(0, 40);
        return text && fn ? `${text} (${fn})` : text || fn || el.id || el.tagName.toLowerCase();
    }

    document.addEventListener('click', e => {
        const el = e.target.closest?.('button, a, select, input[type=checkbox], input[type=range], [onclick], [data-track]');
        if (el) add('click', describe(el));
    }, true);

    window.addEventListener('error', e => {
        if (e.message) add('js_error', e.message, { detail: e.error?.stack || `${e.filename}:${e.lineno}` });
    });
    window.addEventListener('unhandledrejection', e => {
        const message = e.reason?.message || String(e.reason);
        if (message !== 'Signed out') add('js_error', message, { detail: e.reason?.stack || '' });
    });

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            const ms = Date.now() - pageStart;
            if (page && ms > 1000) add('page_time', page, { ms });
            flushNow();
        }
        pageStart = Date.now();
    });
    setInterval(flush, 5000);

    return { page: showing, flush };
})();

/* ── Insights page (admin only) ──────────────────────────────────────────────── */
let _insDays = 1, _insData = null, _insService = '';

const insNum  = n => Math.round(n || 0).toLocaleString();
const insMs   = ms => ms == null ? '—' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
const insCost = c => c == null ? '—' : c === 0 ? '$0.00' : c < 0.01 ? '$' + c.toFixed(4) : '$' + c.toFixed(2);
const insTime = ts => ts ? new Date(ts * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '—';
const insSpan = ms => ms < 60000 ? `${Math.round(ms / 1000)} s` : ms < 3600000 ? `${Math.round(ms / 60000)} min` : `${(ms / 3600000).toFixed(1)} h`;
const insPage = id => (typeof PAGE_TITLES !== 'undefined' && PAGE_TITLES[id]) || id || '—';

function insTable(heads, rows, empty) {
    if (!rows.length) return `<p class="ins-empty">${empty}</p>`;
    const cls = i => i ? ' class="ins-num"' : '';
    return `<div class="ins-scroll"><table class="ins-table"><thead><tr>${heads.map((h, i) => `<th${cls(i)}>${h}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(r => `<tr>${r.map((c, i) => `<td${cls(i)}>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function insSlot(ts) {
    const d = new Date(ts * 1000);
    return _insDays === 1 ? d.toLocaleTimeString([], { hour: 'numeric' }) : d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function insChart(title, key, color, format) {
    const s = _insData.series, max = Math.max(...s.map(p => p[key]));
    const bars = s.map(p => `<div class="ins-slot" tabindex="0" data-tip="${insSlot(p.ts)}: ${format(p[key])}">
        <div class="ins-bar" style="height:${max ? Math.max(p[key] / max * 100, p[key] ? 3 : 0) : 0}%;background:${color}"></div></div>`).join('');
    return `<div class="card"><div class="ins-chart-head"><strong>${title}</strong><span>Peak ${format(max)}</span></div>
        <div class="ins-chart" role="group" aria-label="${title}">${bars}</div>
        <div class="ins-axis"><span>${insSlot(s[0].ts)}</span><span>${insSlot(s[s.length - 1].ts)}</span></div></div>`;
}

function insHealth(s) {
    if (!s.failures) return '<span class="ins-ok"><i class="fas fa-circle-check"></i> Working</span>';
    if (!s.last_success || s.last_failure > s.last_success) return '<span class="ins-bad"><i class="fas fa-circle-xmark"></i> Failing</span>';
    return '<span class="ins-warn"><i class="fas fa-triangle-exclamation"></i> Some errors</span>';
}

function renderInsightErrors() {
    const all = _insData.errors, services = [...new Set(all.map(e => e.service))].sort();
    if (!services.includes(_insService)) _insService = '';
    const shown = all.filter(e => !_insService || e.service === _insService);
    document.getElementById('ins-errors').innerHTML = `
        ${services.length > 1 ? `<div class="domain-chips" style="margin-bottom:12px">
            ${['', ...services].map((s, i) => `<button class="domain-chip ${s === _insService ? 'active' : ''}" data-track="Filter errors" data-service="${i}">${s ? escHtml(s) : 'All'}</button>`).join('')}</div>` : ''}
        ${shown.length ? shown.map(e => `
            <details class="ins-error"><summary>
                <span class="ins-tag">${escHtml(e.service)}</span>
                <span class="ins-msg">${escHtml(e.message || 'Unknown error')}</span>
                <span class="ins-when">${e.count > 1 ? `×${insNum(e.count)} · ` : ''}${insTime(e.last_ts)}</span>
            </summary>
            <div class="ins-detail">
                <div>Where: ${escHtml(e.name || '—')}${e.status ? ` · Status ${escHtml(String(e.status))}` : ''}</div>
                <div>First seen: ${insTime(e.first_ts)} · Last seen: ${insTime(e.last_ts)}</div>
                ${e.detail ? `<pre>${escHtml(e.detail)}</pre>` : ''}
            </div></details>`).join('') : '<p class="ins-empty">No errors in this period.</p>'}`;
    document.querySelectorAll('#ins-errors [data-service]').forEach(b => b.addEventListener('click', () => {
        _insService = ['', ...services][+b.dataset.service];
        renderInsightErrors();
    }));
}

function renderInsights() {
    const d = _insData, t = d.totals;
    const logins = Object.fromEntries(d.logins.map(l => [l.name, l.count]));
    const tile = (label, value, note) => `<div class="card ins-tile"><span>${label}</span><strong>${value}</strong><small>${note}</small></div>`;
    const card = (title, body) => `<div class="card"><h3 class="ins-title">${title}</h3>${body}</div>`;

    document.getElementById('insights-content').innerHTML = `
        <div class="ins-tiles">
            ${tile('Page views', insNum(t.views), `${insNum(t.browsers)} browser${t.browsers === 1 ? '' : 's'}`)}
            ${tile('Clicks', insNum(t.clicks), `${insNum(t.requests)} server requests`)}
            ${tile('Errors', insNum(t.errors), `${insNum(d.errors.length)} different`)}
            ${tile('AI cost (est.)', insCost(t.cost), `${insNum(t.ai_calls)} calls`)}
            ${tile('AI tokens', insNum(t.tokens_in + t.tokens_out), `${insNum(t.tokens_in)} in · ${insNum(t.tokens_out)} out`)}
            ${tile('Sign-ins', insNum(logins.success), `${insNum(logins.failed)} failed`)}
        </div>
        <div class="ins-charts">
            ${insChart('Views and clicks', 'activity', 'var(--orange)', insNum)}
            ${insChart('Errors', 'errors', 'var(--ios-red)', insNum)}
            ${insChart('AI cost', 'cost', 'var(--orange)', insCost)}
        </div>
        ${card('Service health', insTable(['Service', 'Status', 'Calls', 'Failed', 'Average time', 'Last failure'],
            d.services.map(s => [escHtml(s.service), insHealth(s), insNum(s.calls), insNum(s.failures), insMs(s.avg_ms), insTime(s.last_failure)]),
            'No service calls in this period.'))}
        ${card('Error log', '<div id="ins-errors"></div>')}
        ${card('AI model usage', insTable(['Model', 'Calls', 'Failed', 'Tokens in', 'Tokens out', 'Average time', 'Cost (est.)'],
            d.models.map(m => [escHtml(m.name), insNum(m.calls), insNum(m.failures), insNum(m.tokens_in), insNum(m.tokens_out), insMs(m.avg_ms), insCost(m.cost)]),
            'The assistant has not been used in this period.')
            + (d.tools.length ? insTable(['Assistant action', 'Used', 'Failed'], d.tools.map(x => [escHtml(x.name), insNum(x.count), insNum(x.failures)]), '') : ''))}
        <div class="ins-pair">
            ${card('Pages', insTable(['Page', 'Views', 'Time spent'], d.pages.map(p => [escHtml(insPage(p.name)), insNum(p.views), insSpan(p.ms)]), 'No page views yet.'))}
            ${card('Top clicks', insTable(['Clicked', 'Page', 'Clicks'], d.clicks.map(c => [escHtml(c.name), escHtml(insPage(c.page)), insNum(c.count)]), 'No clicks yet.'))}
        </div>
        ${card('Slowest requests', insTable(['Request', 'Count', 'Failed', 'Average', 'Slowest'],
            d.endpoints.map(e => [escHtml(e.name), insNum(e.count), insNum(e.failures), insMs(e.avg_ms), insMs(e.max_ms)]), 'No requests yet.'))}
        <details class="card"><summary class="ins-title">Chart data as a table</summary>
            ${insTable(['Time', 'Views and clicks', 'Errors', 'AI cost'], d.series.map(p => [insSlot(p.ts), insNum(p.activity), insNum(p.errors), insCost(p.cost)]), '')}</details>
        <p class="ins-empty">Stored only on this device and deleted after ${insNum(d.retention_days)} days.</p>`;
    renderInsightErrors();
}

async function fetchInsights(days) {
    if (days) _insDays = days;
    document.querySelectorAll('#ins-range [data-days]').forEach(b => b.classList.toggle('active', +b.dataset.days === _insDays));
    try {
        await Insights.flush();
        _insData = await api(`/api/insights?days=${_insDays}`);
        renderInsights();
    } catch (e) {
        document.getElementById('insights-content').innerHTML = `<div class="loading" style="color:var(--ios-red)"><i class="fas fa-circle-exclamation"></i><span>Could not load insights: ${escHtml(e.message)}</span></div>`;
    }
}
