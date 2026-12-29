/* The Insights page (admin only): usage, service health, errors and AI cost. */
import { registerActions } from '../core/actions.js';
import { api } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { pageTitle } from '../core/router.js';
import { flushEvents } from '../core/tracker.js';
import { startHaStatus } from './insights-ha-status.js';

let selectedDays = 1, report = null, serviceFilter = '';

const insNum  = n => Math.round(n || 0).toLocaleString();
const insMs   = ms => ms == null ? '—' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
const insCost = c => c == null ? '—' : c === 0 ? '$0.00' : c < 0.01 ? '$' + c.toFixed(4) : '$' + c.toFixed(2);
const insTime = ts => ts ? new Date(ts * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '—';
const insSpan = ms => ms < 60000 ? `${Math.round(ms / 1000)} s` : ms < 3600000 ? `${Math.round(ms / 60000)} min` : `${(ms / 3600000).toFixed(1)} h`;
const insPage = id => pageTitle(id) || '—';

function insTable(heads, rows, empty) {
    if (!rows.length) return `<p class="ins-empty">${empty}</p>`;
    const cls = i => i ? ' class="ins-num"' : '';
    return `<div class="ins-scroll"><table class="ins-table"><thead><tr>${heads.map((h, i) => `<th${cls(i)}>${h}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(r => `<tr>${r.map((c, i) => `<td${cls(i)}>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function insSlot(ts) {
    const d = new Date(ts * 1000);
    return selectedDays === 1 ? d.toLocaleTimeString([], { hour: 'numeric' }) : d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function insChart(title, key, color, format) {
    const s = report.series, max = Math.max(...s.map(p => p[key]));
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
    const all = report.errors, services = [...new Set(all.map(e => e.service))].sort();
    if (!services.includes(serviceFilter)) serviceFilter = '';
    const shown = all.filter(e => !serviceFilter || e.service === serviceFilter);
    document.getElementById('ins-errors').innerHTML = `
        ${services.length > 1 ? `<div class="domain-chips" style="margin-bottom:12px">
            ${['', ...services].map((s, i) => `<button class="domain-chip ${s === serviceFilter ? 'active' : ''}" data-track="Filter errors" data-service="${i}">${s ? escHtml(s) : 'All'}</button>`).join('')}</div>` : ''}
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
        serviceFilter = ['', ...services][+b.dataset.service];
        renderInsightErrors();
    }));
}

const SIGN_IN_NAMES = { success: 'Signed in', failed: 'Failed sign-in' };

function insActivityRow(e) {
    const icon = e.ok ? '<span class="ins-ok"><i class="fas fa-circle-check" title="OK"></i></span>'
        : '<span class="ins-bad"><i class="fas fa-circle-xmark" title="Failed"></i></span>';
    const name = e.kind === 'login' ? SIGN_IN_NAMES[e.name] || e.name : e.name;
    return `<div class="ins-ha-row"><span>${insTime(e.ts)}</span><div>${icon} ${escHtml(name || '')}
        <small>${[e.service, e.source, e.message].filter(Boolean).map(escHtml).join(' · ')}</small></div></div>`;
}

function renderInsights() {
    const d = report, t = d.totals;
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
        ${card('Activity log', d.activity.length
            ? `<div class="ins-log">${d.activity.map(insActivityRow).join('')}</div>`
            : '<p class="ins-empty">No device actions, status changes or sign-ins in this period.</p>')}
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

export async function fetchInsights(days) {
    if (days) selectedDays = days;
    document.querySelectorAll('#ins-range [data-days]').forEach(b => b.classList.toggle('active', +b.dataset.days === selectedDays));
    startHaStatus();
    try {
        await flushEvents();
        report = await api(`/api/insights?days=${selectedDays}`);
        renderInsights();
    } catch (e) {
        document.getElementById('insights-content').innerHTML = `<div class="loading" style="color:var(--ios-red)"><i class="fas fa-circle-exclamation"></i><span>Could not load insights: ${escHtml(e.message)}</span></div>`;
    }
}

registerActions({ fetchInsights: el => fetchInsights(+el.dataset.days || undefined) });
