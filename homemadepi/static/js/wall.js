/* The wall screen: a clock, problems, modes, devices and weather, big enough to use from across the room.
   At night it dims to just the time after two quiet minutes. */
import { registerActions, startActions } from './core/actions.js';
import { api } from './core/api.js';
import { config } from './core/config.js';
import { setText } from './core/html.js';
import { showAttention, showHomeUnreachable } from './features/attention.js';
import { showDevicesTile } from './features/devices-tile.js';
import { showModes } from './features/modes.js';
import { DEVICES_CHANGED } from './features/smart-home/devices.js';
import { startWeather } from './features/weather.js';

const REFRESH_MS = 30000, CLOCK_MS = 1000, DIM_AFTER_MS = 120000;
const NIGHT_FROM = 21, NIGHT_TO = 6;

const night = document.getElementById('wall-night');
let lastTouch = Date.now();

function tick() {
    const now = new Date(), time = now.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    setText('wall-time', time);
    setText('wall-night-time', time);
    setText('wall-date', now.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' }));
    const isNight = now.getHours() >= NIGHT_FROM || now.getHours() < NIGHT_TO;
    night.hidden = !isNight || Date.now() - lastTouch < DIM_AFTER_MS;
}

async function refresh() {
    if (!config.haConfigured || document.hidden) return;
    showModes();
    try {
        const states = await api('/api/ha/states');
        if (!Array.isArray(states)) throw new Error();
        showAttention(states);
        showDevicesTile(states);
    } catch { showHomeUnreachable(); }
}

/** Browsers only allow this at the secure address. Otherwise the tablet's own settings must keep it on. */
async function keepScreenOn() {
    try { await navigator.wakeLock?.request('screen'); } catch {}
}

document.addEventListener('pointerdown', () => { lastTouch = Date.now(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) { keepScreenOn(); refresh(); } });
document.addEventListener(DEVICES_CHANGED, refresh);
night.addEventListener('click', tick);

// There is no device page here, so tapping a device's name switches it.
registerActions({
    openDevice: button => button.closest('.quick-row')?.querySelector('input')?.click(),
    showPage: ({ dataset }) => { location.href = '/#' + dataset.target; },
});
startActions();
tick();
setInterval(tick, CLOCK_MS);
refresh();
setInterval(refresh, REFRESH_MS);
startWeather();
keepScreenOn();
