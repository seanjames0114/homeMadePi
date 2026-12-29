/* The Smart Home page: devices grouped by room, and the actions behind their controls. */
import { registerActions } from '../../core/actions.js';
import { api, send } from '../../core/api.js';
import { escHtml } from '../../core/html.js';
import { toast } from '../../core/toast.js';
import { deviceCardHtml } from './device-card.js';
import { groupDevices } from './device-groups.js';
import { domainOf, isOn, switchService } from './entities.js';

const NO_ROOM = 'Other devices', SCENES = 'Scenes';
const REFRESH_MS = 30000;
const LONG_TOAST_MS = 8000;   // explanations take longer to read

let states = [];
let room = 'all';
let focused = null;   // a device to scroll to once the page is drawn
const openSettings = new Set();   // devices whose settings are unfolded, so a refresh keeps them open
const timers = {};   // so dragging a slider sends one request, not dozens

/** Sent after a change, so every part of the page that shows devices can update. */
export const DEVICES_CHANGED = 'devices-changed';
export const devicesChanged = () => document.dispatchEvent(new Event(DEVICES_CHANGED));
document.addEventListener(DEVICES_CHANGED, () => fetchHADevices());

export function focusDevice(id) {
    focused = id;
    room = 'all';
}

/* ── Showing devices ─────────────────────────────────────────────────────────── */
export async function fetchHADevices() {
    const loading = document.getElementById('ha-loading');
    if (!loading) return;   // the page shows setup steps instead
    if (!states.length) loading.style.display = 'flex';
    try {
        const reply = await api('/api/ha/states');
        if (reply.error) throw new Error(reply.error);
        states = reply;
        render();
    } catch (e) { renderError(e.message); }
    finally { loading.style.display = 'none'; }
}

/** Keep the page current, except while someone is using a slider or menu on it. */
export function startDeviceRefresh() {
    const refresh = () => {
        const grid = document.getElementById('device-grid');
        if (grid?.offsetParent && !document.hidden && !grid.querySelector('select:focus, input[type=range]:focus')) fetchHADevices();
    };
    setInterval(refresh, REFRESH_MS);
    document.addEventListener('visibilitychange', refresh);   // phones pause pages in the background
}

function renderError(message) {
    document.getElementById('device-grid').innerHTML = `<div class="card" style="grid-column:1/-1;padding:1.5rem">
        <div style="display:flex;align-items:center;gap:.75rem;color:var(--red)">
            <i class="fas fa-circle-exclamation fa-lg"></i>
            <div>
                <div style="font-weight:600">Could not reach Home Assistant</div>
                <div style="font-size:.82rem;color:var(--muted);margin-top:.2rem">${escHtml(message)}</div>
                <div style="font-size:.8rem;color:var(--subtle);margin-top:.4rem">Check that Home Assistant is running, and its address on the Settings page</div>
            </div>
        </div>
    </div>`;
}

function sectionOf({ main, area }) {
    return main && domainOf(main.entity_id) === 'scene' ? SCENES : area || NO_ROOM;
}

function render() {
    const sections = {};
    for (const device of groupDevices(states)) (sections[sectionOf(device)] ??= []).push(device);
    const last = [NO_ROOM, SCENES];
    const names = Object.keys(sections).sort((a, b) => last.indexOf(a) - last.indexOf(b) || a.localeCompare(b));
    if (!names.includes(room)) room = 'all';

    document.getElementById('domain-chips').innerHTML = names.length < 2 ? '' : ['all', ...names].map(name =>
        `<button class="domain-chip ${name === room ? 'active' : ''}" data-on-click="filterRoom" data-room="${escHtml(name)}">${name === 'all' ? 'All' : escHtml(name)}</button>`).join('');
    document.getElementById('device-grid').innerHTML = names.filter(name => room === 'all' || name === room).map(name =>
        `<section class="dev-section"><h2>${escHtml(name)}</h2><div class="dev-grid">
            ${sections[name].map(device => deviceCardHtml(device, openSettings.has(device.id))).join('')}</div></section>`).join('')
        || '<p style="color:var(--sys-label-2)">No devices yet. Add them in Home Assistant and they appear here.</p>';
    if (focused) {
        const card = document.querySelector(`[data-card="${CSS.escape(focused)}"]`);
        card?.scrollIntoView({ block: 'center' });
        card?.classList.add('focused');
        focused = null;
    }
}

function filterRoom(chip) {
    room = chip.dataset.room;
    render();
}

// "toggle" events don't bubble, so catch them on the way down.
document.getElementById('device-grid')?.addEventListener('toggle', ({ target }) => {
    if (target.dataset.device) openSettings[target.open ? 'add' : 'delete'](target.dataset.device);
}, true);

/* ── Controlling devices ─────────────────────────────────────────────────────── */
/** What the device itself says is wrong, which is often why it won't do as asked. */
async function troubleWith(entityId) {
    const reply = await api('/api/ha/states').catch(() => []);
    const current = Array.isArray(reply) ? reply : [];
    const id = current.find(entity => entity.entity_id === entityId)?.device?.id || entityId;
    const device = groupDevices(current).find(found => found.id === id);
    if (!device || device.offline) return '';
    const warnings = device.warnings.map(({ label }) => label).filter(Boolean);
    if (warnings.length) return `${device.name} reports: ${warnings.join(', ')}. It may not run until that is fixed.`;
    return device.main && device.main.entity_id !== entityId && !isOn(device.main) ? `${device.name} is off. Try turning it on first.` : '';
}

async function callService(domain, service, data) {
    try {
        await send('POST', '/api/ha/service', { domain, service, data });
        if (service === 'turn_on' && domain !== 'scene') {
            troubleWith(data.entity_id).then(trouble => { if (trouble) toast(trouble, 'info', LONG_TOAST_MS); });
        }
        setTimeout(devicesChanged, 500);
    } catch (e) {
        devicesChanged();   // put the control back to what the device is really doing
        toast(`${e.message} ${await troubleWith(data.entity_id)}`.trim(), 'error', LONG_TOAST_MS);
    }
}

function callServiceSoon(key, delay, ...args) {
    clearTimeout(timers[key]);
    timers[key] = setTimeout(() => callService(...args), delay);
}

function toggleHA(input) {
    const { dataset, checked } = input;
    if (checked && ['lock', 'cover'].includes(domainOf(dataset.id))   // a stray tap shouldn't open the house
        && !confirm(`${domainOf(dataset.id) === 'lock' ? 'Unlock' : 'Open'} ${input.getAttribute('aria-label')}?`)) {
        input.checked = false;
        return;
    }
    callService(domainOf(dataset.id), switchService(dataset.id, checked), { entity_id: dataset.id });
}

function activateScene({ dataset }) {
    callService('scene', 'turn_on', { entity_id: dataset.id });
}

function setBrightness(slider) {
    const { id } = slider.dataset;
    slider.nextElementSibling.textContent = slider.value + '%';
    callServiceSoon('brightness_' + id, 350, 'light', 'turn_on',
        { entity_id: id, brightness_pct: parseInt(slider.value) });
}

function adjustTemp(button) {
    const { id, delta } = button.dataset;
    const target = button.closest('.dev-stepper').querySelector('.dev-target-value');
    const next = Math.round((parseFloat(target.dataset.value) + parseFloat(delta)) * 2) / 2;
    target.dataset.value = next;   // so pressing again before it is sent adds up
    target.textContent = next + '°';
    callServiceSoon('temperature_' + id, 500, 'climate', 'set_temperature', { entity_id: id, temperature: next });
}

function adjustHumidity(button) {
    const { id, delta, min, max } = button.dataset;
    const target = button.closest('.dev-stepper').querySelector('.dev-target-value');
    const next = Math.min(+max, Math.max(+min, +target.dataset.value + +delta));
    target.dataset.value = next;
    target.textContent = next + '%';
    callServiceSoon('humidity_' + id, 500, 'humidifier', 'set_humidity', { entity_id: id, humidity: next });
}

function setHumidifierMode({ dataset, value }) {
    callService('humidifier', 'set_mode', { entity_id: dataset.id, mode: value });
}

function setNumber(slider) {
    const { id, unit } = slider.dataset;
    slider.nextElementSibling.textContent = slider.value + unit;
    callServiceSoon('number_' + id, 350, 'number', 'set_value', { entity_id: id, value: +slider.value });
}

function pressButton({ dataset }) {
    callService('button', 'press', { entity_id: dataset.id });
}

function chooseOption({ dataset, value }) {
    callService('select', 'select_option', { entity_id: dataset.id, option: value });
}

registerActions({
    fetchHADevices, filterRoom, toggleHA, activateScene, setBrightness, adjustTemp,
    adjustHumidity, setHumidifierMode, setNumber, chooseOption, pressButton,
});
