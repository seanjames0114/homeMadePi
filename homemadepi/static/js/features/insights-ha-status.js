/* The Home Assistant card on the Insights page: live status and the restart button. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

const REFRESH_MS = 15000;

const GOOD = ['ins-ok', 'fa-circle-check'], WARN = ['ins-warn', 'fa-triangle-exclamation'], BAD = ['ins-bad', 'fa-circle-xmark'];
const HEALTH = {
    up:             [GOOD, 'Connected'],
    down:           [BAD, 'Not responding'],
    token_rejected: [BAD, 'Token rejected'],
    not_configured: [WARN, 'Not set up'],
};
const CONTAINER = {
    running:     [GOOD, 'Running'],
    restarting:  [WARN, 'Restarting'],
    missing:     [WARN, 'Not found'],
    unavailable: [WARN, 'Unknown'],
};

const card = document.getElementById('ins-ha');   // only admins have this page
let timer = null;

const isShown = () => !document.hidden && document.getElementById('page-insights').classList.contains('active');
const formatTime = time => new Date(time).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

function rowHtml(title, [[cls, icon], label], note) {
    return `<div class="ins-ha-row"><span>${title}</span><div><span class="${cls}"><i class="fas ${icon}"></i> ${escHtml(label)}</span>
        ${note ? `<small>${escHtml(note)}</small>` : ''}</div></div>`;
}

function render({ health, container, restarting }) {
    const lastRestart = container.last_auto_restart;
    const containerNote = container.message
        || (container.state === 'running' ? `Since ${formatTime(container.started_at)}` : '');
    card.innerHTML = `
        <div class="ins-ha-head"><h3 class="ins-title">Home Assistant</h3>
            ${container.can_restart ? `<button class="ins-ha-restart" data-on-click="restartHomeAssistant" ${restarting ? 'disabled' : ''}>
                <i class="fas fa-rotate"></i> ${restarting ? 'Restarting…' : 'Restart'}</button>` : ''}</div>
        ${rowHtml('Connection', HEALTH[health.state], health.message + (health.ms != null ? ` (${health.ms} ms)` : ''))}
        ${rowHtml('Container', CONTAINER[container.state] || [BAD, container.state], containerNote)}
        ${lastRestart ? `<div class="ins-ha-row"><span>Auto restart</span><div>Last on ${formatTime(lastRestart * 1000)}</div></div>` : ''}`;
}

async function refresh() {
    if (!isShown()) return;
    try {
        render(await api('/api/ha/status'));
    } catch (e) {
        card.textContent = `Could not check Home Assistant: ${e.message}`;
    }
}

/** Check now, then keep checking while the page is open. */
export function startHaStatus() {
    refresh();
    timer ??= setInterval(refresh, REFRESH_MS);
}

async function restartHomeAssistant(button) {
    if (!confirm('Restart Home Assistant? Your devices and routines stop responding for a minute or two.')) return;
    button.disabled = true;
    try {
        const { started, message } = await send('POST', '/api/ha/restart', {});
        toast(message, started ? 'success' : 'error', 5000);
    } catch (e) { toast('Could not restart: ' + e.message, 'error'); }
    refresh();
}

registerActions({ restartHomeAssistant });
