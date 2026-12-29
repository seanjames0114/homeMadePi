/* The Ad Blocker tile. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

const REFRESH_MS = 30000;

const formatCount = n => n == null ? '—' : n.toLocaleString();

const hintHtml = message => `<div class="setup-hint"><i class="fas fa-circle-info"></i><div>
    <strong>Pi-hole not reachable</strong><p>${message}</p></div></div>`;

const tileHtml = (label, value, color) => `<div class="phole-tile">
    <div class="num"${color ? ` style="color:${color}"` : ''}>${value}</div><div class="lbl">${label}</div></div>`;

async function fetchPihole() {
    const el = document.getElementById('pihole-content');
    try {
        const d = await api('/api/pihole/status');
        if (!d.available) {
            el.innerHTML = hintHtml(d.reason === 'auth_failed'
                ? 'Pi-hole rejected the password. Create a new app password and paste it on the Settings page.'
                : 'If you use Pi-hole, connect it on the Settings page.');
            return;
        }
        document.getElementById('pihole-toggle').checked = d.status === 'enabled';
        const rate = d.ads_percentage != null ? Number(d.ads_percentage).toFixed(1) + '%' : '—';
        el.innerHTML = `<div class="pihole-stats">
            ${tileHtml('Queries today', formatCount(d.queries_today))}
            ${tileHtml('Ads blocked', formatCount(d.ads_blocked), 'var(--red)')}
            ${tileHtml('Block rate', rate, 'var(--yellow)')}
            ${tileHtml('Blocklist size', formatCount(d.domains_blocked))}
        </div>`;
    } catch (e) { el.innerHTML = hintHtml(escHtml(e.message)); }
}

async function togglePihole(input) {
    const enable = input.checked;
    try {
        await send('POST', '/api/pihole/toggle', { action: enable ? 'enable' : 'disable' });
        toast('Ad blocking ' + (enable ? 'enabled' : 'disabled'), 'success');
    } catch (e) { toast('Pi-hole error: ' + e.message, 'error'); }
    fetchPihole();
}

export function startPihole() {
    fetchPihole();
    setInterval(fetchPihole, REFRESH_MS);
}

registerActions({ togglePihole });
