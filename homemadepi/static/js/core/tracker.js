/* Records page views, time on page, clicks and browser errors, and sends them to
   this dashboard's own server. What people type is never recorded. index.html loads
   this before main.js so errors there are caught too. */
const MAX_QUEUE = 200, BATCH = 50, FLUSH_MS = 5000;

let queue = [], page = '', pageStart = Date.now();
const visitor = getVisitorId();

function getVisitorId() {
    try {
        let id = localStorage.getItem('insights_visitor');
        if (!id) {
            id = Math.random().toString(36).slice(2) + Date.now().toString(36);
            localStorage.setItem('insights_visitor', id);
        }
        return id;
    } catch { return ''; }
}

function add(kind, name, extra = {}) {
    if (queue.length < MAX_QUEUE) queue.push({ kind, name: String(name).slice(0, 160), page, ...extra });
}

export async function flushEvents() {
    if (!queue.length) return;
    const events = queue.splice(0, BATCH);
    try {
        const response = await fetch('/api/telemetry', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ visitor, events }),
        });
        if (response.status >= 500) throw new Error();
    } catch { queue = events.concat(queue).slice(0, MAX_QUEUE); }   // server is down: retry later
}

/** Send everything now, in a way that still works while the page is closing. */
function flushNow() {
    while (queue.length) {
        const body = JSON.stringify({ visitor, events: queue.splice(0, BATCH) });
        navigator.sendBeacon('/api/telemetry', new Blob([body], { type: 'application/json' }));
    }
}

function addPageTime() {
    const ms = Date.now() - pageStart;
    if (page && ms > 1000) add('page_time', page, { ms });
}

export function trackPage(id) {
    if (!document.hidden) addPageTime();
    pageStart = Date.now();
    page = id;
    add('page', id);
}

function describe(el) {
    if (el.dataset.track) return el.dataset.track;
    if (el.dataset.page) return 'Go to ' + el.dataset.page;
    const action = el.dataset.onClick || el.dataset.onChange;
    const label = el.matches('button, a') ? (el.title || el.getAttribute('aria-label') || el.textContent) : '';
    const text = label.replace(/\s+/g, ' ').trim().slice(0, 40);
    return text && action ? `${text} (${action})` : text || action || el.id || el.tagName.toLowerCase();
}

document.addEventListener('click', event => {
    const el = event.target.closest?.('button, a, select, input[type=checkbox], input[type=range], [data-on-click], [data-track]');
    if (el) add('click', describe(el));
}, true);

window.addEventListener('error', event => {
    if (event.message) add('js_error', event.message, { detail: event.error?.stack || `${event.filename}:${event.lineno}` });
});
window.addEventListener('unhandledrejection', event => {
    const message = event.reason?.message || String(event.reason);
    if (message !== 'Signed out') add('js_error', message, { detail: event.reason?.stack || '' });
});

document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
        addPageTime();
        flushNow();
    }
    pageStart = Date.now();
});
setInterval(flushEvents, FLUSH_MS);
