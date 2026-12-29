/* The Phone & Alerts page (admin only): alerts on this device, what to hear about, and reaching home from anywhere. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { errorHtml, escHtml, toggleHtml } from '../core/html.js';
import { toast } from '../core/toast.js';
import { getUserName } from '../core/user-name.js';

const DEVICE_KEY = 'alert_device';   // which of the listed devices this browser is
const KINDS = [
    ['danger', 'Smoke, gas and leaks', 'Right away, day or night'],
    ['care', 'Low water, batteries and filters', ''],
    ['offline', 'Devices that stop responding', 'After 10 minutes'],
    ['door', 'Doors left open or unlocked', 'After 15 minutes, or right away when Away is on'],
    ['hub', 'Home Assistant not answering', 'After 5 minutes'],
];

const byId = id => document.getElementById(id);
let key = '', devices = [], settings = {};

const thisDevice = () => {
    let id = '';
    try { id = localStorage.getItem(DEVICE_KEY); } catch {}
    return devices.find(device => device.id === id);
};

export async function showPhone() {
    showRemoteAccess();
    try { read(await api('/api/alerts')); }
    catch (e) { byId('alerts-device').innerHTML = errorHtml(e.message); }
}

function read(reply) {
    ({ key, devices, settings } = reply);
    renderDevice();
    renderSettings();
}

/* ── This device ─────────────────────────────────────────────────────────────── */
const isApple = () => /iPhone|iPad/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const isInstalled = () => navigator.standalone || matchMedia('(display-mode: standalone)').matches;

/** What still has to happen before this device can get alerts, or nothing. */
function missingStep() {
    if (!window.isSecureContext) return 'Alerts need the dashboard’s secure address. Set up <strong>Use it away from home</strong> below, then open that address on your phone and come back to this page.';
    if (isApple() && !isInstalled()) return 'On an iPhone or iPad: tap <strong>Share</strong>, then <strong>Add to Home Screen</strong>. Open Home from your Home Screen, sign in, and come back to this page.';
    if (!('serviceWorker' in navigator) || !('PushManager' in window)) return 'This browser can’t show alerts. Try Chrome, Edge, Firefox or Safari.';
    if (Notification.permission === 'denied') return 'Notifications are blocked for this site. Allow them in your browser or phone settings, then come back.';
    return '';
}

function renderDevice() {
    const on = thisDevice(), step = missingStep();
    byId('alerts-device').innerHTML = on
        ? `<p class="alerts-on"><i class="fas fa-circle-check"></i> Alerts are on for this device.</p>
           <button class="dev-button" data-on-click="testAlert" data-id="${escHtml(on.id)}">Send a test</button>`
        : step ? `<p>${step}</p>` : '<button class="btn" data-on-click="turnOnAlerts"><i class="fas fa-bell"></i> Turn on alerts here</button>';
    byId('alerts-devices').innerHTML = devices.map(({ id, name }) => `<div class="dev-row"><span>${escHtml(name)}${on?.id === id ? ' (this one)' : ''}</span>
        <button class="dev-button" data-on-click="removeAlerts" data-id="${escHtml(id)}" aria-label="Turn off alerts on ${escHtml(name)}">Turn off</button></div>`).join('');
}

function deviceName() {
    const agent = navigator.userAgent;
    const kind = isApple() ? (/iPhone/.test(agent) ? 'iPhone' : 'iPad') : /Android/.test(agent) ? 'Android' : /Windows/.test(agent) ? 'Windows PC' : /Mac/.test(agent) ? 'Mac' : 'Browser';
    return getUserName() ? `${getUserName()}’s ${kind}` : kind;
}

const toBytes = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), char => char.charCodeAt(0));

async function turnOnAlerts(button) {
    button.disabled = true;
    try {
        if (await Notification.requestPermission() !== 'granted') { renderDevice(); return; }
        await navigator.serviceWorker.register('/sw.js');
        const { pushManager } = await navigator.serviceWorker.ready;
        await (await pushManager.getSubscription())?.unsubscribe();   // it may belong to an earlier setup
        const subscription = await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(key) });
        const { id } = await send('POST', '/api/alerts/devices', { subscription, name: deviceName() });
        localStorage.setItem(DEVICE_KEY, id);
        read(await api('/api/alerts'));
        await send('POST', `/api/alerts/devices/${id}/test`);
        toast('Alerts are on. A test is on its way.', 'success');
    } catch (e) { toast(`Could not turn on alerts. ${e.message}`, 'error', 8000); }
    finally { button.disabled = false; }
}

async function testAlert({ dataset }) {
    try {
        await send('POST', `/api/alerts/devices/${dataset.id}/test`);
        toast('Test sent', 'success');
    } catch (e) { toast(e.message, 'error', 8000); }
}

async function removeAlerts({ dataset }) {
    try {
        await send('DELETE', '/api/alerts/devices/' + dataset.id);
        if (thisDevice()?.id === dataset.id) {
            const worker = await navigator.serviceWorker?.getRegistration();
            await (await worker?.pushManager.getSubscription())?.unsubscribe();
        }
        read(await api('/api/alerts'));
    } catch (e) { toast(e.message, 'error'); }
}

/* ── What to hear about ──────────────────────────────────────────────────────── */
const hourText = hour => new Date(2000, 0, 1, hour).toLocaleTimeString([], { hour: 'numeric' });

function renderSettings() {
    const hours = (field, label) => `<select class="dev-select" aria-label="${label}" data-on-change="changeQuietHours" data-field="${field}" ${settings.quiet ? '' : 'disabled'}>
        ${Array.from({ length: 24 }, (_, hour) => `<option value="${hour}" ${hour === settings[field] ? 'selected' : ''}>${hourText(hour)}</option>`).join('')}</select>`;
    byId('alerts-settings').innerHTML = KINDS.map(([kind, name, note]) => `<div class="alerts-kind"><span><strong>${name}</strong>${note ? `<small>${note}</small>` : ''}</span>
            ${toggleHtml(settings.kinds[kind], `data-on-change="changeAlertKind" data-kind="${kind}" aria-label="${name}"`)}</div>`).join('')
        + `<div class="alerts-kind"><span><strong>Quiet at night</strong><small>Only urgent alerts. The rest wait for morning.</small></span>
            ${toggleHtml(settings.quiet, 'data-on-change="changeQuiet" aria-label="Quiet at night"')}</div>
        <div class="alerts-hours">${hours('quiet_from', 'Quiet from')}<span>to</span>${hours('quiet_to', 'Quiet until')}</div>`;
}

async function save(changes) {
    try { read(await send('PUT', '/api/alerts', changes)); }
    catch (e) { toast(e.message, 'error'); renderSettings(); }
}

const changeAlertKind = input => save({ kinds: { [input.dataset.kind]: input.checked } });
const changeQuiet = input => save({ quiet: input.checked });
const changeQuietHours = menu => save({ [menu.dataset.field]: +menu.value });

/* ── Away from home ──────────────────────────────────────────────────────────── */
const COMMAND = '<code class="alerts-command">bash deploy/install-remote-access.sh</code>';
const REMOTE = {
    not_installed: `<p>Get a free, secure web address that opens your dashboard on any phone, anywhere. Phones need no app.</p>
        <p>On the Raspberry Pi, in the dashboard’s folder, run this and follow the link it shows:</p>${COMMAND}`,
    signed_out: `<p>Almost there, but this Pi isn’t signed in to Tailscale. On the Pi, run this again and follow the link it shows:</p>${COMMAND}`,
    not_shared: `<p>This Pi is signed in, but doesn’t have its address yet. On the Pi, run this again:</p>${COMMAND}`,
};

async function showRemoteAccess() {
    const box = byId('remote-access');
    try {
        const { state, url } = await api('/api/setup/remote-access');
        if (state !== 'ready') { box.innerHTML = REMOTE[state]; return; }
        box.innerHTML = `<p class="alerts-on"><i class="fas fa-circle-check"></i> Ready at <a href="${escHtml(url)}">${escHtml(url)}</a></p><div id="approve-box"></div><div id="approved-list"></div>`;
        await showApproved();
    } catch (e) { box.innerHTML = errorHtml(e.message); }
}

async function showApproved() {
    const { at_home: atHome, devices: approved } = await api('/api/devices');
    byId('approve-box').innerHTML = atHome
        ? '<p>Only phones and computers you approve can open it.</p><button class="btn" data-on-click="approvePhone"><i class="fas fa-mobile-screen"></i> Approve a phone</button>'
        : '<p>To approve another phone, open this page on your home Wi-Fi.</p>';
    byId('approved-list').innerHTML = approved.map(({ id, name, added }) => `<div class="dev-row"><span>${escHtml(name)}, added ${new Date(added * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' })}</span>
        <button class="dev-button" data-on-click="removeApproved" data-id="${escHtml(id)}" aria-label="Remove ${escHtml(name)}">Remove</button></div>`).join('');
}

async function approvePhone(button) {
    button.disabled = true;
    try {
        const { code, qr, minutes } = await send('POST', '/api/devices/code');
        byId('approve-box').innerHTML = `<p>Scan this with the phone’s camera, or open the address above on it and type the code.</p>
            <div class="approve-code">${qr}<strong>${escHtml(code)}</strong></div>
            <p>The code works for ${minutes} minutes. On an iPhone, add the page to your Home Screen, open it from there, and type the same code once more.</p>
            <button class="dev-button" data-on-click="showApproved">Done</button>`;
    } catch (e) { toast(e.message, 'error', 8000); button.disabled = false; }
}

async function removeApproved({ dataset }) {
    if (!confirm('Remove this device? It won’t be able to open the dashboard away from home.')) return;
    try {
        await send('DELETE', '/api/devices/' + dataset.id);
        await showApproved();
    } catch (e) { toast(e.message, 'error'); }
}

registerActions({ turnOnAlerts, testAlert, removeAlerts, changeAlertKind, changeQuiet, changeQuietHours, showApproved, approvePhone, removeApproved });
