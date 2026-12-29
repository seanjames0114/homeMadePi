/* CPU, memory, disk, temperature and network speed. */
import { api } from '../core/api.js';
import { setText } from '../core/html.js';

const REFRESH_MS = 5000;
let lastNetwork = null;

function showPercent(name, percent) {
    setText('v-' + name, percent.toFixed(0) + '%');
    document.getElementById('b-' + name).style.width = Math.min(percent, 100) + '%';
}

function formatRate(bytes, seconds) {
    const kb = Math.max(0, bytes) / seconds / 1024;
    return kb >= 1024 ? (kb / 1024).toFixed(1) + ' MB/s' : kb.toFixed(0) + ' KB/s';
}

/** The server reports byte totals, so compare with the last ones to get a speed. */
function showNetwork({ bytes_sent: sent, bytes_recv: received }) {
    const now = Date.now();
    if (lastNetwork) {
        const seconds = (now - lastNetwork.time) / 1000;
        setText('net-up', formatRate(sent - lastNetwork.sent, seconds));
        setText('net-down', formatRate(received - lastNetwork.received, seconds));
    }
    lastNetwork = { time: now, sent, received };
}

async function fetchSystem() {
    let stats;
    try { stats = await api('/api/system'); } catch { return; }   // try again next time

    const cpu = stats.cpu?.percent ?? 0;
    const temperature = stats.temperature != null ? stats.temperature.toFixed(1) + '°C' : '—';
    showPercent('cpu', cpu);
    showPercent('ram', stats.memory?.percent ?? 0);
    showPercent('disk', stats.disk?.percent ?? 0);
    for (const id of ['qs-cpu-val', 'sidebar-cpu']) setText(id, cpu.toFixed(0) + '%');
    for (const id of ['v-temp', 'qs-temp-val', 'sidebar-temp']) setText(id, temperature);
    if (stats.network) showNetwork(stats.network);
}

export function startSystemStats() {
    fetchSystem();
    setInterval(fetchSystem, REFRESH_MS);
}
