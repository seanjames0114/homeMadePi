/* Kasa smart plugs, controlled directly when Home Assistant isn't set up. */
import { registerActions } from '../../core/actions.js';
import { api, send } from '../../core/api.js';
import { config } from '../../core/config.js';
import { errorHtml, escHtml, loadingHtml, mutedHtml, toggleHtml } from '../../core/html.js';
import { toast } from '../../core/toast.js';

export async function fetchPlugs() {
    if (!config.kasaAvailable) return;
    const el = document.getElementById('plugs-content');
    el.innerHTML = loadingHtml('Scanning…');
    try {
        const d = await api('/api/plugs');
        if (!d.available) el.innerHTML = mutedHtml(d.error || 'Kasa unavailable');
        else el.innerHTML = d.devices.map(plugHtml).join('') || mutedHtml('No Kasa plugs found on network');
    } catch (e) { el.innerHTML = errorHtml(e.message); }
}

function plugHtml(plug) {
    const details = [plug.ip, plug.model, plug.power != null ? plug.power.toFixed(1) + 'W' : null];
    return `<div class="plug-item">
        <div class="plug-icon ${plug.on ? 'on' : 'off'}"><i class="fas fa-plug"></i></div>
        <div>
            <div class="plug-name">${escHtml(plug.name || plug.ip)}</div>
            <div class="plug-info">${escHtml(details.filter(Boolean).join(' · '))}</div>
        </div>
        ${toggleHtml(plug.on, `data-on-change="togglePlug" data-id="${escHtml(plug.ip)}"`)}
    </div>`;
}

async function togglePlug(input) {
    const on = input.checked;
    try {
        await send('POST', `/api/plugs/${input.dataset.id}/toggle`, { on });
        input.closest('.plug-item').querySelector('.plug-icon').className = `plug-icon ${on ? 'on' : 'off'}`;
    } catch (e) { toast('Kasa error: ' + e.message, 'error'); fetchPlugs(); }
}

registerActions({ fetchPlugs, togglePlug });
