/* The Overview page: greeting, problems, figures, and the tiles that show devices. */
import { registerActions } from '../core/actions.js';
import { api } from '../core/api.js';
import { config } from '../core/config.js';
import { greeting } from '../core/greeting.js';
import { setText } from '../core/html.js';
import { isPageActive, showPage } from '../core/router.js';
import { getUserName } from '../core/user-name.js';
import { showAttention, showHomeUnreachable } from './attention.js';
import { showDevicesTile } from './devices-tile.js';
import { fetchHistory } from './history.js';
import { showModes } from './modes.js';
import { countOn } from './smart-home/device-groups.js';
import { DEVICES_CHANGED } from './smart-home/devices.js';

const REFRESH_MS = 30000;

export function showOverview() {
    const name = document.getElementById('overview-greet-name');
    name.textContent = getUserName() || 'Home';
    name.previousElementSibling.textContent = greeting();
    refresh();
}

function refresh() {
    if (!config.haConfigured || document.hidden || !isPageActive('overview')) return;
    showModes();
    loadDevices();
    fetchHistory();
}

async function loadDevices() {
    let states;
    try {
        states = await api('/api/ha/states');
        if (!Array.isArray(states)) throw new Error('No devices');
    } catch {
        showHomeUnreachable();
        return;
    }
    showAttention(states);
    showDevicesTile(states);
    setText('stat-devices-on', countOn(states));
    const sensors = states.filter(e => e.entity_id.startsWith('sensor.') && !isNaN(parseFloat(e.state)));
    const temperature = sensors.find(e => ['°F', '°C'].includes(e.attributes.unit_of_measurement));
    const humidity = sensors.find(e => e.attributes.device_class === 'humidity');
    if (temperature) setText('stat-temp', parseFloat(temperature.state).toFixed(0) + '°');
    if (humidity) setText('stat-humidity', parseFloat(humidity.state).toFixed(0) + '%');
}

export function startOverviewRefresh() {
    setInterval(refresh, REFRESH_MS);
    document.addEventListener(DEVICES_CHANGED, refresh);
    document.addEventListener('visibilitychange', refresh);   // phones pause pages in the background
}

registerActions({ showPage: el => showPage(el.dataset.target) });
