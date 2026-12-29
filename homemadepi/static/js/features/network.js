/* The Network page: devices on the network, and the uptime monitor. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { errorHtml, escHtml, loadingHtml, mutedHtml } from '../core/html.js';
import { isPageActive } from '../core/router.js';
import { toast } from '../core/toast.js';

const REFRESH_MS = 30000;

/* ── Devices ─────────────────────────────────────────────────────────────────── */
export async function fetchDevices() {
    const el = document.getElementById('devices-content');
    el.innerHTML = loadingHtml('Scanning ARP table…');
    try {
        const { devices } = await api('/api/network/devices');
        if (!devices.length) { el.innerHTML = mutedHtml('No devices found'); return; }
        el.innerHTML = `<table class="devices-table">
            <thead><tr><th></th><th>IP Address</th><th>Name</th><th>MAC Address</th><th>Status</th></tr></thead>
            <tbody>${devices.map(d => `
                <tr>
                    <td><span class="uptime-dot ${d.online ? 'up' : 'pending'}" style="display:inline-block"></span></td>
                    <td><span class="ip-mono">${escHtml(d.ip)}</span></td>
                    <td>${d.hostname ? escHtml(d.hostname) : '<span style="color:var(--subtle)">—</span>'}</td>
                    <td><span class="mac-mono">${escHtml(d.mac)}</span></td>
                    <td><span class="device-vendor">${d.online ? 'Active' : 'Idle'}</span></td>
                </tr>`).join('')}
            </tbody></table>`;
    } catch (e) { el.innerHTML = errorHtml(e.message); }
}

/* ── Uptime monitor ──────────────────────────────────────────────────────────── */
export async function fetchUptime() {
    const el = document.getElementById('uptime-content');
    try {
        const { hosts } = await api('/api/network/uptime');
        el.innerHTML = hosts.length
            ? `<div class="uptime-list">${hosts.map(hostHtml).join('')}</div>`
            : mutedHtml('No hosts added yet');
    } catch (e) { el.innerHTML = errorHtml(e.message); }
}

function hostHtml(host) {
    const state = host.online ? 'up' : 'down';
    const speed = host.rtt != null ? ` · ${host.rtt.toFixed(0)} ms` : '';
    return `<div class="uptime-row">
        <div class="uptime-dot ${state}"></div>
        <div style="flex:1">
            <div class="uptime-name">${escHtml(host.name)}</div>
            <div class="uptime-host">${escHtml(host.host)}</div>
        </div>
        <span class="uptime-status ${state}">${host.online ? 'Online' + speed : 'Offline'}</span>
        <button class="uptime-rm" data-on-click="removeUptimeHost" data-id="${escHtml(host.id)}" title="Remove"><i class="fas fa-xmark"></i></button>
    </div>`;
}

async function addUptimeHost(form, event) {
    event.preventDefault();
    const name = document.getElementById('uptime-name').value.trim();
    const host = document.getElementById('uptime-host').value.trim();
    if (!name || !host) return;
    try {
        await send('POST', '/api/network/uptime/hosts', { name, host });
        form.reset();
        fetchUptime();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

async function removeUptimeHost(button) {
    try {
        await api('/api/network/uptime/hosts/' + encodeURIComponent(button.dataset.id), { method: 'DELETE' });
        fetchUptime();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

export function startUptimeRefresh() {
    setInterval(() => { if (isPageActive('network')) fetchUptime(); }, REFRESH_MS);
}

registerActions({ fetchDevices, fetchUptime, addUptimeHost, removeUptimeHost });
