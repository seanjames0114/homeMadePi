/* ── Utilities ───────────────────────────────────────────────────────────────── */
function toast(msg, type = 'info', ms = 3000) {
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    document.getElementById('toasts').appendChild(el);
    setTimeout(() => el.remove(), ms);
}

async function api(path, opts = {}) {
    const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts });
    if (r.status === 401 || r.status === 403) {
        const body = await r.clone().json().catch(() => ({}));
        if (body.error === 'login_required') { location.href = '/login'; throw new Error('Signed out'); }
        if (body.error === 'admin_only') throw new Error('Guests can only control music');
    }
    if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
    return r.json();
}

function fmt(n, unit = '') {
    if (n == null) return '—';
    return n.toLocaleString() + (unit ? ' ' + unit : '');
}

/* ── Clock ───────────────────────────────────────────────────────────────────── */
function tickClock() {
    const now = new Date();
    document.getElementById('clock').textContent = now.toLocaleTimeString();
    document.getElementById('date').textContent = now.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
}
setInterval(tickClock, 1000);
tickClock();

/* ── Overview greeting & stat strip ─────────────────────────────────────────── */
function updateOverviewGreeting() {
    const name = localStorage.getItem('userName') || 'Home';
    const el = document.getElementById('overview-greet-name');
    if (el) el.textContent = name;
    const hour = new Date().getHours();
    const label = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
    const labelEl = el && el.previousElementSibling;
    if (labelEl) labelEl.textContent = label;
}

async function loadStatStrip() {
    // Devices on stat — pull from HA if available
    try {
        const data = await api('/api/ha/states');
        const devicesOn = data.filter(e => e.state === 'on').length;
        const el = document.getElementById('stat-devices-on');
        if (el) el.textContent = devicesOn;
    } catch {}
    // Temp + humidity from sensor entities (if available)
    try {
        const data = await api('/api/ha/states');
        const temp = data.find(e => e.entity_id.startsWith('sensor.') && e.attributes && e.attributes.unit_of_measurement === '°F');
        const hum  = data.find(e => e.entity_id.startsWith('sensor.') && e.attributes && e.attributes.device_class === 'humidity');
        if (temp) {
            const el = document.getElementById('stat-temp');
            if (el) el.textContent = parseFloat(temp.state).toFixed(0) + '°';
        }
        if (hum) {
            const el = document.getElementById('stat-humidity');
            if (el) el.textContent = parseFloat(hum.state).toFixed(0) + '%';
        }
    } catch {}
}

/* ── Sidebar navigation ──────────────────────────────────────────────────────── */
const PAGE_TITLES ={ overview: 'Overview', media: 'Media', smarthome: 'Smart Home', network: 'Network', planner: 'Planner', ai: 'AI Assistant', floorplan: 'Floor Plan', routines: 'Routines' };
if (IS_ADMIN) PAGE_TITLES.insights = 'Insights';

function showPage(id) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.nav-link, .tab-item').forEach(l => l.classList.remove('active'));
    document.getElementById('page-' + id).classList.add('active');
    document.querySelectorAll(`[data-page="${id}"]`).forEach(el => el.classList.add('active'));
    document.getElementById('page-title').textContent = PAGE_TITLES[id] || id;
    location.hash = id;
    Insights.page(id);
    if (id === 'media')     { fetchSpotify(); }
    if (id === 'smarthome') {
        if (HA_TOKEN_SET) fetchHADevices();
        else { if (HUE_CONFIGURED) fetchHue(); if (KASA_AVAILABLE) fetchPlugs(); }
    }
    if (id === 'network')   { fetchDevices(); fetchUptime(); }
    if (id === 'planner')   { fetchCalendar(); fetchList('todo'); fetchList('grocery'); }
    if (id === 'ai')        { initAIChat(); _updateChatNameLabel(); }
    if (id === 'floorplan') { fetchFloorPlan(); }
    if (id === 'routines')  { fetchRoutines(); }
    if (id === 'insights')  { fetchInsights(); }
    if (id === 'overview')  { updateOverviewGreeting(); loadStatStrip(); }
}

document.querySelectorAll('.nav-link').forEach(link => {
    link.addEventListener('click', () => showPage(link.dataset.page));
});
document.querySelectorAll('.tab-item').forEach(tab => {
    tab.addEventListener('click', () => showPage(tab.dataset.page));
});

function toggleSidebar() {
    const sb = document.getElementById('sidebar');
    const main = document.getElementById('main');
    const collapsed = sb.classList.toggle('collapsed');
    document.body.classList.toggle('sidebar-collapsed', collapsed);
}


/* ── System stats ────────────────────────────────────────────────────────────── */
function setGauge(id, pct, maxPct = 100) {
    const p = Math.min(pct, maxPct) / maxPct;
    const el = document.getElementById(id);
    if (el) el.style.strokeDashoffset = 125.6 * (1 - p);
}

let lastNet = null;
const GB = 1024 ** 3;

async function fetchSystem() {
    try {
        const d = await api('/api/system');
        const cpu = d.cpu?.percent ?? 0;
        const ram = d.memory?.percent ?? 0;
        const disk = d.disk?.percent ?? 0;
        const temp = d.temperature;
        const tempPct = temp != null ? Math.min(temp / 85, 1) * 100 : 0;

        // Bar widths (new design)
        const setBar = (id, pct) => { const el = document.getElementById(id); if (el) el.style.width = Math.min(pct, 100) + '%'; };
        setBar('b-cpu', cpu); setBar('b-ram', ram); setBar('b-disk', disk);

        // Legacy gauge arcs (kept for compatibility if still in DOM)
        setGauge('g-cpu',  cpu);
        setGauge('g-ram',  ram);
        setGauge('g-disk', disk);
        setGauge('g-temp', tempPct);

        document.getElementById('v-cpu').textContent  = cpu.toFixed(0) + '%';
        document.getElementById('v-ram').textContent  = ram.toFixed(0) + '%';
        document.getElementById('v-disk').textContent = disk.toFixed(0) + '%';
        document.getElementById('v-temp').textContent = temp != null ? temp.toFixed(1) + '°C' : '—';

        const ramDetail = document.getElementById('v-ram-detail');
        if (ramDetail) ramDetail.textContent = d.memory ? `${(d.memory.used / GB).toFixed(1)} / ${(d.memory.total / GB).toFixed(1)} GB` : '—';
        const diskDetail = document.getElementById('v-disk-detail');
        if (diskDetail) diskDetail.textContent = d.disk ? `${(d.disk.used / GB).toFixed(0)} / ${(d.disk.total / GB).toFixed(0)} GB` : '—';

        // Navbar + sidebar stats
        document.getElementById('qs-cpu-val').textContent  = cpu.toFixed(0) + '%';
        document.getElementById('qs-temp-val').textContent = temp != null ? temp.toFixed(1) + '°C' : '—';
        const sc = document.getElementById('sidebar-cpu');
        const st = document.getElementById('sidebar-temp');
        if (sc) sc.textContent = cpu.toFixed(0) + '%';
        if (st) st.textContent = temp != null ? temp.toFixed(1) + '°C' : '—';

        // Network I/O on media page: the backend reports byte totals, so turn them into a rate
        const now = Date.now();
        const up = document.getElementById('net-up'), down = document.getElementById('net-down');
        if (d.network && lastNet && up && down) {
            const secs = (now - lastNet.t) / 1000;
            const rate = b => { const kb = Math.max(0, b) / secs / 1024; return kb >= 1024 ? (kb / 1024).toFixed(1) + ' MB/s' : kb.toFixed(0) + ' KB/s'; };
            up.textContent   = rate(d.network.bytes_sent - lastNet.sent);
            down.textContent = rate(d.network.bytes_recv - lastNet.recv);
        }
        if (d.network) lastNet = { t: now, sent: d.network.bytes_sent, recv: d.network.bytes_recv };
    } catch {}
}
fetchSystem();
setInterval(fetchSystem, 5000);

/* ── Weather ─────────────────────────────────────────────────────────────────── */
function requestLocation() {
    if (!navigator.geolocation) { toast('Geolocation not supported', 'error'); return; }
    navigator.geolocation.getCurrentPosition(
        pos => {
            const loc = { lat: pos.coords.latitude.toFixed(3), lon: pos.coords.longitude.toFixed(3) };
            localStorage.setItem('wx-loc', JSON.stringify(loc));
            fetchWeather();
            toast('Location saved for weather', 'success');
        },
        () => toast('Location permission denied', 'error')
    );
}

const WX_ICONS = { 0:'☀️', 1:'🌤', 2:'⛅', 3:'☁️', 45:'🌫', 48:'🌫', 51:'🌦', 53:'🌦', 55:'🌧', 56:'🌧', 57:'🌧', 61:'🌧', 63:'🌧', 65:'🌧', 66:'🌧', 67:'🌧', 71:'❄️', 73:'❄️', 75:'❄️', 77:'❄️', 80:'🌦', 81:'🌧', 82:'⛈', 85:'🌨', 86:'🌨', 95:'⛈', 96:'⛈', 99:'⛈' };
const WX_DESC = { 0:'Clear sky', 1:'Mainly clear', 2:'Partly cloudy', 3:'Overcast', 45:'Foggy', 48:'Icy fog', 51:'Light drizzle', 53:'Drizzle', 55:'Heavy drizzle', 56:'Freezing drizzle', 57:'Freezing drizzle', 61:'Light rain', 63:'Rain', 65:'Heavy rain', 66:'Freezing rain', 67:'Freezing rain', 71:'Light snow', 73:'Snow', 75:'Heavy snow', 77:'Snow grains', 80:'Showers', 81:'Rain showers', 82:'Heavy showers', 85:'Snow showers', 86:'Snow showers', 95:'Thunderstorm', 96:'Thunderstorm + hail', 99:'Heavy thunderstorm' };

async function fetchWeather() {
    const el = document.getElementById('weather-content');
    let loc = {};
    try { loc = JSON.parse(localStorage.getItem('wx-loc')) || {}; } catch {}
    try {
        const r = await api('/api/weather?' + new URLSearchParams(loc));
        const cur = r.data?.current;
        if (!cur) throw new Error(r.error || 'No data');
        const daily = r.data.daily || {};
        const code = cur.weather_code;
        const days = (daily.time || []).slice(1, 5).map((t, i) => {
            const day = new Date(t + 'T12:00').toLocaleDateString(undefined, { weekday: 'short' });
            return `<div class="wx-day"><div>${day}</div><div class="wx-day-icon">${WX_ICONS[daily.weather_code[i + 1]] || '🌡'}</div>
                <div>${Math.round(daily.temperature_2m_max[i + 1])}° <span style="color:var(--subtle)">${Math.round(daily.temperature_2m_min[i + 1])}°</span></div></div>`;
        }).join('');
        el.innerHTML = `
            <div class="weather-main">
                <div class="weather-icon">${WX_ICONS[code] || '🌡'}</div>
                <div>
                    <div class="weather-temp">${Math.round(cur.temperature_2m)}°F</div>
                    <div class="weather-desc">${WX_DESC[code] || 'Unknown'}</div>
                </div>
            </div>
            <div class="weather-details">
                <div class="weather-row"><span>Feels like ${Math.round(cur.apparent_temperature)}°F</span></div>
                <div class="weather-row"><span>Humidity ${cur.relative_humidity_2m}%</span></div>
                <div class="weather-row"><span>Wind ${Math.round(cur.wind_speed_10m)} mph</span></div>
            </div>
            ${days ? `<div class="wx-forecast">${days}</div>` : ''}
            ${loc.lat ? '' : '<div class="wx-note">Showing New York. Tap the location button to use yours.</div>'}`;
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>Weather unavailable: ${e.message}</span></div>`; }
}
fetchWeather();
setInterval(fetchWeather, 600000);

/* ── Pi-hole ─────────────────────────────────────────────────────────────────── */
async function fetchPihole() {
    const c = document.getElementById('pihole-content');
    try {
        const d = await api('/api/pihole/status');
        if (!d.available) {
            const msg = d.reason === 'auth_failed'
                ? 'Pi-hole rejected the password. For Pi-hole v6, put an app password in <code>PIHOLE_API_TOKEN</code>.'
                : 'Set <code>PIHOLE_HOST</code> and <code>PIHOLE_API_TOKEN</code> in .env';
            c.innerHTML = `<div class="setup-hint"><i class="fas fa-circle-info"></i><div><strong>Pi-hole not reachable</strong><p>${msg}</p></div></div>`;
            return;
        }
        document.getElementById('pihole-toggle').checked = d.status === 'enabled';
        c.innerHTML = `<div class="pihole-stats">
            <div class="phole-tile"><div class="num">${fmt(d.queries_today)}</div><div class="lbl">Queries today</div></div>
            <div class="phole-tile"><div class="num" style="color:var(--red)">${fmt(d.ads_blocked)}</div><div class="lbl">Ads blocked</div></div>
            <div class="phole-tile"><div class="num" style="color:var(--yellow)">${d.ads_percentage != null ? Number(d.ads_percentage).toFixed(1) + '%' : '—'}</div><div class="lbl">Block rate</div></div>
            <div class="phole-tile"><div class="num">${fmt(d.domains_blocked)}</div><div class="lbl">Blocklist size</div></div>
        </div>`;
    } catch (e) {
        c.innerHTML = `<div class="setup-hint"><i class="fas fa-circle-info"></i><div><strong>Pi-hole not reachable</strong><p>${e.message}</p></div></div>`;
    }
}
fetchPihole();
setInterval(fetchPihole, 30000);
updateOverviewGreeting();
loadStatStrip();

async function togglePihole(enable) {
    try {
        await api('/api/pihole/toggle', { method: 'POST', body: JSON.stringify({ action: enable ? 'enable' : 'disable' }) });
        toast('Ad blocking ' + (enable ? 'enabled' : 'disabled'), 'success');
        fetchPihole();
    } catch (e) { toast('Pi-hole error: ' + e.message, 'error'); fetchPihole(); }
}

/* ── Spotify ─────────────────────────────────────────────────────────────────── */
let spotifyPoller = null;
let spotifyState = {};

async function fetchSpotify() {
    if (!SPOTIFY_CLIENT_ID) return;
    try {
        const d = await api('/api/spotify/current');
        if (!d.authenticated) { showSpotifyAuth(); return; }
        if (d.error) { return; }
        spotifyState = d;

        document.getElementById('spotify-auth').style.display   = 'none';
        document.getElementById('spotify-player').style.display = 'flex';

        document.getElementById('track-name').textContent   = d.track  || 'Not playing';
        document.getElementById('track-artist').textContent = d.artist || '—';
        document.getElementById('track-album').textContent  = d.album  || '—';
        document.getElementById('spotify-device').textContent = d.device || '';

        const art = document.getElementById('album-art');
        const ph  = document.getElementById('album-placeholder');
        if (d.album_art) { art.src = d.album_art; art.style.display = 'block'; ph.style.display = 'none'; }
        else             { art.style.display = 'none'; ph.style.display = 'flex'; }

        const pct = d.duration_ms ? (d.progress_ms / d.duration_ms) * 100 : 0;
        document.getElementById('prog-fill').style.width = pct + '%';
        document.getElementById('prog-current').textContent = msToTime(d.progress_ms || 0);
        document.getElementById('prog-total').textContent   = msToTime(d.duration_ms || 0);

        document.getElementById('play-icon').className = d.playing ? 'fas fa-pause' : 'fas fa-play';

        const vol = d.volume ?? 50;
        document.getElementById('vol-slider').value      = vol;
        document.getElementById('vol-value').textContent = vol + '%';

        document.getElementById('btn-shuffle').classList.toggle('active', !!d.shuffle);
        document.getElementById('btn-repeat').classList.toggle('active', d.repeat && d.repeat !== 'off');

        if (!spotifyPoller) spotifyPoller = setInterval(fetchSpotify, 5000);
    } catch { showSpotifyAuth(); }
}

function showSpotifyAuth() {
    document.getElementById('spotify-auth').style.display   = 'flex';
    document.getElementById('spotify-player').style.display = 'none';
    if (spotifyPoller) { clearInterval(spotifyPoller); spotifyPoller = null; }
}

function msToTime(ms) {
    const s = Math.floor(ms / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

const REPEAT_NEXT = { off: 'context', context: 'track', track: 'off' };

function spotifyControl(payload) {
    return api('/api/spotify/control', { method: 'POST', body: JSON.stringify(payload) });
}

async function spotifyAction(action) {
    const payload = { action };
    if (action === 'playpause') payload.action = spotifyState.playing ? 'pause' : 'play';
    if (action === 'shuffle')   payload.value  = !spotifyState.shuffle;
    if (action === 'repeat')    payload.value  = REPEAT_NEXT[spotifyState.repeat || 'off'];
    try { await spotifyControl(payload); setTimeout(fetchSpotify, 300); }
    catch (e) { toast('Spotify: ' + e.message, 'error'); }
}

let volTimer = null;
function setVolume(val) {
    document.getElementById('vol-value').textContent = val + '%';
    clearTimeout(volTimer);
    volTimer = setTimeout(() => spotifyControl({ action: 'volume', value: parseInt(val) }).catch(() => {}), 400);
}

/* ── Home Assistant device control ──────────────────────────────────────────── */
let haStates = [];
let haFilter = 'all';
let haDebounceTimers = {};

const DOMAIN_META = {
    light:        { label: 'Lights',      icon: 'fa-lightbulb',          order: 1 },
    switch:       { label: 'Switches',    icon: 'fa-toggle-on',          order: 2 },
    input_boolean:{ label: 'Switches',    icon: 'fa-toggle-on',          order: 2 },
    climate:      { label: 'Climate',     icon: 'fa-temperature-half',   order: 3 },
    fan:          { label: 'Fans',        icon: 'fa-fan',                order: 4 },
    cover:        { label: 'Covers',      icon: 'fa-window-maximize',    order: 5 },
    media_player: { label: 'Media',       icon: 'fa-music',              order: 6 },
    lock:         { label: 'Locks',       icon: 'fa-lock',               order: 7 },
    automation:   { label: 'Automations', icon: 'fa-robot',              order: 8 },
    scene:        { label: 'Scenes',      icon: 'fa-wand-magic-sparkles',order: 9 },
    sensor:       { label: 'Sensors',     icon: 'fa-chart-line',         order: 10 },
    binary_sensor:{ label: 'Sensors',     icon: 'fa-circle-dot',         order: 10 },
};

const MDI_FA = {
    'mdi:lightbulb':'fa-lightbulb','mdi:lightbulb-outline':'fa-lightbulb',
    'mdi:power-plug':'fa-plug','mdi:power-plug-off':'fa-plug',
    'mdi:thermometer':'fa-temperature-half','mdi:thermostat':'fa-temperature-half',
    'mdi:fan':'fa-fan','mdi:fan-off':'fa-fan',
    'mdi:television':'fa-tv','mdi:television-play':'fa-tv',
    'mdi:music':'fa-music','mdi:speaker':'fa-volume-high',
    'mdi:robot':'fa-robot','mdi:robot-vacuum':'fa-robot',
    'mdi:window-shutter':'fa-window-maximize','mdi:blinds':'fa-window-maximize',
    'mdi:motion-sensor':'fa-person-walking','mdi:run':'fa-person-walking',
    'mdi:door':'fa-door-open','mdi:door-open':'fa-door-open','mdi:door-closed':'fa-door-closed',
    'mdi:lock':'fa-lock','mdi:lock-open':'fa-lock-open',
    'mdi:water':'fa-droplet','mdi:water-percent':'fa-droplet',
    'mdi:wifi':'fa-wifi','mdi:battery':'fa-battery-full',
    'mdi:home':'fa-house','mdi:home-assistant':'fa-house-chimney',
    'mdi:smoke-detector':'fa-fire','mdi:smoke':'fa-fire',
    'mdi:sun-thermometer':'fa-sun','mdi:weather-sunny':'fa-sun',
    'mdi:power':'fa-power-off','mdi:toggle-switch':'fa-toggle-on',
};

function entityIcon(entity) {
    const mdi = entity.attributes.icon || '';
    if (mdi && MDI_FA[mdi]) return MDI_FA[mdi];
    return (DOMAIN_META[entity.entity_id.split('.')[0]] || {}).icon || 'fa-circle';
}

function friendlyName(entity) {
    return entity.attributes.friendly_name || entity.entity_id.split('.')[1].replace(/_/g, ' ');
}

async function callService(domain, service, data = {}) {
    try {
        await api('/api/ha/service', { method: 'POST', body: JSON.stringify({ domain, service, data }) });
        setTimeout(fetchHADevices, 500);
    } catch (e) { toast('HA error: ' + e.message, 'error'); }
}

async function fetchHADevices() {
    if (!HA_TOKEN_SET) return;
    const loading = document.getElementById('ha-loading');
    if (loading) loading.style.display = 'flex';
    try {
        const states = await api('/api/ha/states');
        if (states.error) { renderHAError(states.error); return; }
        haStates = states;
        buildDomainChips(states);
        renderDeviceGrid(states, haFilter);
    } catch (e) { renderHAError(e.message); }
    finally { if (loading) loading.style.display = 'none'; }
}

function renderHAError(msg) {
    const grid = document.getElementById('device-grid');
    if (!grid) return;
    grid.innerHTML = `<div class="card" style="grid-column:1/-1;padding:1.5rem">
        <div style="display:flex;align-items:center;gap:.75rem;color:var(--red)">
            <i class="fas fa-circle-exclamation fa-lg"></i>
            <div>
                <div style="font-weight:600">Could not reach Home Assistant</div>
                <div style="font-size:.82rem;color:var(--muted);margin-top:.2rem">${msg}</div>
                <div style="font-size:.8rem;color:var(--subtle);margin-top:.4rem">Check that HA is running and <code>HOME_ASSISTANT_URL</code> in .env is correct</div>
            </div>
        </div>
    </div>`;
}

function buildDomainChips(states) {
    const chips = document.getElementById('domain-chips');
    if (!chips) return;
    const seen = new Set();
    states.forEach(s => {
        const d = s.entity_id.split('.')[0];
        const meta = DOMAIN_META[d];
        if (meta) seen.add(d === 'input_boolean' ? 'switch' : d);
    });
    const sorted = [...seen].sort((a, b) => (DOMAIN_META[a]?.order||99) - (DOMAIN_META[b]?.order||99));
    chips.innerHTML = `<button class="domain-chip ${haFilter==='all'?'active':''}" data-domain="all" onclick="filterDomain('all')">All</button>`
        + sorted.map(d => {
            const meta = DOMAIN_META[d] || {};
            return `<button class="domain-chip ${haFilter===d?'active':''}" data-domain="${d}" onclick="filterDomain('${d}')">
                <i class="fas ${meta.icon}"></i> ${meta.label}
            </button>`;
        }).join('');
}

function filterDomain(domain) {
    haFilter = domain;
    document.querySelectorAll('.domain-chip').forEach(c => c.classList.toggle('active', c.dataset.domain === domain));
    renderDeviceGrid(haStates, domain);
}

function renderDeviceGrid(states, filter) {
    const grid = document.getElementById('device-grid');
    if (!grid) return;

    const visible = states.filter(s => {
        const d = s.entity_id.split('.')[0];
        if (filter === 'all') return true;
        if (filter === 'switch') return d === 'switch' || d === 'input_boolean';
        if (filter === 'sensor') return d === 'sensor' || d === 'binary_sensor';
        return d === filter;
    });

    // Group by domain label
    const groups = {};
    visible.forEach(s => {
        const d = s.entity_id.split('.')[0];
        const meta = DOMAIN_META[d];
        if (!meta) return;
        const label = meta.label;
        if (!groups[label]) groups[label] = { order: meta.order, entities: [] };
        groups[label].entities.push(s);
    });

    if (!Object.keys(groups).length) {
        grid.innerHTML = `<div style="grid-column:1/-1;color:var(--muted);font-size:.88rem;padding:.5rem 0">No devices found in this category</div>`;
        return;
    }

    const sorted = Object.entries(groups).sort((a,b) => a[1].order - b[1].order);
    grid.innerHTML = sorted.map(([label, group]) => {
        const icon = Object.values(DOMAIN_META).find(m => m.label === label)?.icon || 'fa-circle';
        const cards = group.entities.map(e => renderEntityCard(e)).join('');
        return `<div class="domain-header"><i class="fas ${icon}"></i>${label}</div>${cards}`;
    }).join('');
}

function renderEntityCard(e) {
    const domain = e.entity_id.split('.')[0];
    const on = e.state === 'on' || e.state === 'playing' || e.state === 'unlocked';
    const name = friendlyName(e);
    const icon = entityIcon(e);
    const safeId = e.entity_id.replace(/\./g, '_');

    if (domain === 'scene') {
        return `<div class="device-card" data-domain="scene">
            <div class="dc-header">
                <div class="dc-icon"><i class="fas ${icon}"></i></div>
                <div class="dc-info"><div class="dc-name" title="${name}">${name}</div></div>
            </div>
            <button class="dc-activate-btn" onclick="callService('scene','turn_on',{entity_id:'${e.entity_id}'})">
                <i class="fas fa-play"></i> Activate
            </button>
        </div>`;
    }

    if (domain === 'sensor') {
        const val = e.state === 'unavailable' ? '—' : e.state;
        const unit = e.attributes.unit_of_measurement || '';
        return `<div class="device-card sensor-card" data-domain="sensor">
            <div class="dc-header">
                <div class="dc-icon"><i class="fas ${icon}"></i></div>
                <div class="dc-info"><div class="dc-name" title="${name}">${name}</div></div>
            </div>
            <div><span class="dc-sensor-val">${val}</span> <span class="dc-sensor-unit">${unit}</span></div>
        </div>`;
    }

    if (domain === 'binary_sensor') {
        const active = e.state === 'on';
        const deviceClass = e.attributes.device_class || '';
        const labels = { motion:'Motion',door:'Door',window:'Window',smoke:'Smoke',moisture:'Leak',
                         presence:'Presence',occupancy:'Occupied',lock:'Lock',plug:'Plug' };
        const stateLabel = active
            ? (deviceClass === 'door' ? 'Open' : deviceClass === 'motion' ? 'Detected' : 'Active')
            : (deviceClass === 'door' ? 'Closed' : deviceClass === 'motion' ? 'Clear' : 'Inactive');
        return `<div class="device-card sensor-card ${active?'on':''}" data-domain="binary_sensor">
            <div class="dc-header">
                <div class="dc-icon ${active?'on':''}"><i class="fas ${icon}"></i></div>
                <div class="dc-info"><div class="dc-name" title="${name}">${name}</div></div>
            </div>
            <div><span class="dc-binary-state ${active?'dc-binary-on':'dc-binary-off'}">${stateLabel}</span></div>
        </div>`;
    }

    if (domain === 'climate') {
        const current = e.attributes.current_temperature;
        const target  = e.attributes.temperature;
        const mode    = (e.attributes.hvac_mode || e.state || '').toLowerCase();
        const modeClass = mode === 'heat' ? 'dc-mode-heat' : mode === 'cool' ? 'dc-mode-cool' : mode === 'auto' || mode === 'heat_cool' ? 'dc-mode-auto' : 'dc-mode-off';
        return `<div class="device-card on" data-domain="climate" id="dc_${safeId}">
            <div class="dc-header">
                <div class="dc-icon on"><i class="fas ${icon}"></i></div>
                <div class="dc-info"><div class="dc-name" title="${name}">${name}</div></div>
                <span class="dc-mode-chip ${modeClass}">${mode}</span>
            </div>
            <div class="dc-climate-row">
                <div>
                    <div style="font-size:.7rem;color:var(--muted)">Current</div>
                    <div class="dc-temp-current">${current != null ? current + '°' : '—'}</div>
                </div>
                <i class="fas fa-arrow-right dc-temp-arrow"></i>
                <div>
                    <div style="font-size:.7rem;color:var(--muted)">Target</div>
                    <div class="dc-temp-target" id="target_${safeId}">${target != null ? target + '°' : '—'}</div>
                </div>
                <div class="dc-temp-controls">
                    <button class="dc-temp-btn" onclick="adjustTemp('${e.entity_id}', ${target||20}, -0.5)"><i class="fas fa-minus"></i></button>
                    <button class="dc-temp-btn" onclick="adjustTemp('${e.entity_id}', ${target||20}, +0.5)"><i class="fas fa-plus"></i></button>
                </div>
            </div>
        </div>`;
    }

    // Light, switch, fan, cover, lock, media_player, automation, input_boolean
    const hasSlider = domain === 'light' && e.attributes.brightness != null;
    const bri = hasSlider ? Math.round(e.attributes.brightness / 255 * 100) : null;

    return `<div class="device-card ${on?'on':''}" data-domain="${domain}" id="dc_${safeId}">
        <div class="dc-header">
            <div class="dc-icon ${on?'on':''}"><i class="fas ${icon}"></i></div>
            <div class="dc-info">
                <div class="dc-name" title="${name}">${name}</div>
            </div>
            <label class="toggle">
                <input type="checkbox" ${on?'checked':''} onchange="toggleHA('${e.entity_id}','${domain}',this.checked)">
                <span class="toggle-track"><span class="toggle-thumb"></span></span>
            </label>
        </div>
        ${hasSlider ? `
        <div class="dc-slider-row">
            <i class="fas fa-sun"></i>
            <input type="range" class="dc-slider" min="1" max="100" value="${bri}"
                oninput="document.getElementById('bri_${safeId}').textContent=this.value+'%'; debounceBri('${e.entity_id}',this.value)">
            <span class="dc-pct" id="bri_${safeId}">${bri}%</span>
        </div>` : ''}
    </div>`;
}

function toggleHA(entityId, domain, on) {
    const svc = on ? 'turn_on' : 'turn_off';
    callService(domain === 'input_boolean' ? 'input_boolean' : domain, svc, { entity_id: entityId });
}

function debounceBri(entityId, pct) {
    clearTimeout(haDebounceTimers[entityId]);
    haDebounceTimers[entityId] = setTimeout(() => {
        callService('light', 'turn_on', { entity_id: entityId, brightness_pct: parseInt(pct) });
    }, 350);
}

function adjustTemp(entityId, current, delta) {
    const next = Math.round((parseFloat(current) + delta) * 2) / 2;
    const safeId = entityId.replace(/\./g, '_');
    const el = document.getElementById('target_' + safeId);
    if (el) el.textContent = next + '°';
    clearTimeout(haDebounceTimers['temp_' + entityId]);
    haDebounceTimers['temp_' + entityId] = setTimeout(() => {
        callService('climate', 'set_temperature', { entity_id: entityId, temperature: next });
    }, 500);
}

/* ── Hue Lights ─────────────────────────────────────────────────────────────── */
async function fetchHue() {
    if (!HUE_CONFIGURED) return;
    const el = document.getElementById('hue-content');
    el.innerHTML = '<div class="loading"><i class="fas fa-spinner fa-spin"></i><span>Loading…</span></div>';
    try {
        const d = await api('/api/lights/hue');
        if (!d.available) {
            const why = { auth_error: 'The bridge rejected HUE_USERNAME. Register again.', unreachable: 'Could not reach the Hue bridge at HUE_BRIDGE_IP.' }[d.reason] || 'Hue is not configured.';
            el.innerHTML = `<div class="loading" style="color:var(--muted)">${why}</div>`; return;
        }
        const lights = d.lights;
        if (!lights.length) { el.innerHTML = '<div class="loading" style="color:var(--muted)">No lights found</div>'; return; }
        el.innerHTML = lights.map(l => `
            <div class="light-item">
                <div class="light-bulb ${l.on ? 'on' : 'off'}" id="bulb-${l.id}"><i class="fas fa-lightbulb"></i></div>
                <span class="light-name">${escHtml(l.name)}${l.reachable ? '' : ' <span style="color:var(--subtle)">(offline)</span>'}</span>
                <div class="light-controls">
                    <input type="range" class="brightness-slider" min="0" max="254" value="${l.brightness || 128}"
                        oninput="setHueBrightness('${l.id}', this.value)"
                        ${l.on ? '' : 'disabled'}>
                    <label class="toggle" title="${l.on ? 'Turn off' : 'Turn on'}">
                        <input type="checkbox" ${l.on ? 'checked' : ''} onchange="toggleHue('${l.id}', this.checked)">
                        <span class="toggle-track"><span class="toggle-thumb"></span></span>
                    </label>
                </div>
            </div>`).join('');
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${e.message}</span></div>`; }
}

let hueTimers = {};
function setHueBrightness(id, val) {
    clearTimeout(hueTimers[id]);
    hueTimers[id] = setTimeout(() => {
        api(`/api/lights/hue/${id}`, { method: 'PUT', body: JSON.stringify({ brightness: parseInt(val) }) }).catch(() => {});
    }, 300);
}

async function toggleHue(id, on) {
    try {
        await api(`/api/lights/hue/${id}`, { method: 'PUT', body: JSON.stringify({ on }) });
        const bulb = document.getElementById('bulb-' + id);
        if (bulb) { bulb.className = `light-bulb ${on ? 'on' : 'off'}`; }
        const slider = bulb?.parentElement.querySelector('.brightness-slider');
        if (slider) slider.disabled = !on;
    } catch (e) { toast('Hue error: ' + e.message, 'error'); fetchHue(); }
}

async function registerHue() {
    const btn = event.currentTarget;
    btn.disabled = true; btn.textContent = 'Press bridge button first, then click…';
    try {
        const d = await api('/api/lights/hue/register', { method: 'POST' });
        document.getElementById('hue-reg-result').innerHTML = d.username
            ? `<strong>Success!</strong> Add to .env:<br><code>HUE_USERNAME=${d.username}</code>`
            : d.error;
    } catch (e) { document.getElementById('hue-reg-result').textContent = e.message; }
    finally { btn.disabled = false; btn.innerHTML = '<i class="fas fa-link"></i> Register Bridge'; }
}

/* ── Kasa Plugs ─────────────────────────────────────────────────────────────── */
async function fetchPlugs() {
    if (!KASA_AVAILABLE) return;
    const el = document.getElementById('plugs-content');
    el.innerHTML = '<div class="loading"><i class="fas fa-spinner fa-spin"></i><span>Scanning…</span></div>';
    try {
        const d = await api('/api/plugs');
        if (!d.available) { el.innerHTML = `<div class="loading" style="color:var(--muted)">${escHtml(d.error || 'Kasa unavailable')}</div>`; return; }
        const plugs = d.devices;
        if (!plugs.length) { el.innerHTML = '<div class="loading" style="color:var(--muted)">No Kasa plugs found on network</div>'; return; }
        el.innerHTML = plugs.map(p => `
            <div class="plug-item">
                <div class="plug-icon ${p.on ? 'on' : 'off'}" id="picon-${p.ip.replace(/\./g,'-')}"><i class="fas fa-plug"></i></div>
                <div>
                    <div class="plug-name">${escHtml(p.name || p.ip)}</div>
                    <div class="plug-info">${p.ip}${p.model ? ' · ' + escHtml(p.model) : ''}${p.power != null ? ' · ' + p.power.toFixed(1) + 'W' : ''}</div>
                </div>
                <label class="toggle">
                    <input type="checkbox" ${p.on ? 'checked' : ''} onchange="togglePlug('${p.ip}', this.checked)">
                    <span class="toggle-track"><span class="toggle-thumb"></span></span>
                </label>
            </div>`).join('');
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${e.message}</span></div>`; }
}

async function togglePlug(ip, on) {
    try {
        await api(`/api/plugs/${ip}/toggle`, { method: 'POST', body: JSON.stringify({ on }) });
        const id = 'picon-' + ip.replace(/\./g, '-');
        const icon = document.getElementById(id);
        if (icon) icon.className = `plug-icon ${on ? 'on' : 'off'}`;
    } catch (e) { toast('Kasa error: ' + e.message, 'error'); fetchPlugs(); }
}

/* ── Network devices ─────────────────────────────────────────────────────────── */
async function fetchDevices() {
    const el = document.getElementById('devices-content');
    el.innerHTML = '<div class="loading"><i class="fas fa-spinner fa-spin"></i><span>Scanning ARP table…</span></div>';
    try {
        const { devices } = await api('/api/network/devices');
        if (!devices.length) { el.innerHTML = '<div class="loading" style="color:var(--muted)">No devices found</div>'; return; }
        el.innerHTML = `<table class="devices-table">
            <thead><tr><th></th><th>IP Address</th><th>Name</th><th>MAC Address</th><th>Status</th></tr></thead>
            <tbody>${devices.map(d => `
                <tr>
                    <td><span class="uptime-dot ${d.online ? 'up' : 'pending'}" style="display:inline-block"></span></td>
                    <td><span class="ip-mono">${d.ip}</span></td>
                    <td>${d.hostname ? escHtml(d.hostname) : '<span style="color:var(--subtle)">—</span>'}</td>
                    <td><span class="mac-mono">${d.mac}</span></td>
                    <td><span class="device-vendor">${d.online ? 'Active' : 'Idle'}</span></td>
                </tr>`).join('')}
            </tbody></table>`;
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${e.message}</span></div>`; }
}

/* ── Uptime monitor ──────────────────────────────────────────────────────────── */
async function fetchUptime() {
    const el = document.getElementById('uptime-content');
    try {
        const { hosts } = await api('/api/network/uptime');
        renderUptime(hosts);
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${e.message}</span></div>`; }
}

function renderUptime(hosts) {
    const el = document.getElementById('uptime-content');
    if (!hosts.length) { el.innerHTML = '<div class="loading" style="color:var(--muted)">No hosts added yet</div>'; return; }
    el.innerHTML = `<div class="uptime-list">${hosts.map(h => {
        const st = h.online ? 'up' : 'down';
        return `<div class="uptime-row">
            <div class="uptime-dot ${st}"></div>
            <div style="flex:1">
                <div class="uptime-name">${escHtml(h.name)}</div>
                <div class="uptime-host">${escHtml(h.host)}</div>
            </div>
            <span class="uptime-status ${st}">${h.online ? 'Online' + (h.rtt != null ? ' · ' + h.rtt.toFixed(0) + ' ms' : '') : 'Offline'}</span>
            <button class="uptime-rm" onclick="removeUptimeHost('${h.id}')" title="Remove"><i class="fas fa-xmark"></i></button>
        </div>`;
    }).join('')}
    </div>`;
}

async function addUptimeHost(e) {
    e.preventDefault();
    const name = document.getElementById('uptime-name').value.trim();
    const host = document.getElementById('uptime-host').value.trim();
    if (!name || !host) return;
    try {
        await api('/api/network/uptime/hosts', { method: 'POST', body: JSON.stringify({ name, host }) });
        document.getElementById('uptime-name').value = '';
        document.getElementById('uptime-host').value = '';
        fetchUptime();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

async function removeUptimeHost(id) {
    try {
        await api('/api/network/uptime/hosts/' + encodeURIComponent(id), { method: 'DELETE' });
        fetchUptime();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

setInterval(() => { if (document.getElementById('page-network').classList.contains('active')) fetchUptime(); }, 30000);

/* ── Calendar ────────────────────────────────────────────────────────────────── */
async function fetchCalendar() {
    const el = document.getElementById('calendar-content');
    el.innerHTML = '<div class="loading"><i class="fas fa-spinner fa-spin"></i></div>';
    try {
        const d = await api('/api/calendar');
        if (!d.available) {
            el.innerHTML = d.reason === 'no_url'
                ? `<div class="cal-no-url">
                    <p>Add your calendar's iCal URL to .env as <code>ICAL_URL=…</code></p>
                    <p>Google Calendar: Settings → your calendar → "Secret address in iCal format"</p>
                   </div>`
                : `<div class="cal-no-url"><p>Couldn't load the calendar${d.error ? ': ' + escHtml(d.error) : '.'}</p></div>`;
            return;
        }
        if (!d.events.length) { el.innerHTML = '<div class="cal-no-url"><p>Nothing in the next two weeks.</p></div>'; return; }
        el.innerHTML = d.events.map(ev => {
            const dt = new Date(ev.start);
            const day = dt.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
            const when = ev.all_day ? `${day} · All day` : `${day} · ${dt.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`;
            return `<div class="cal-event">
                <div class="cal-event-title">${escHtml(ev.summary || 'Untitled event')}</div>
                <div class="cal-event-when">${when}${ev.location ? ' · ' + escHtml(ev.location) : ''}</div>
            </div>`;
        }).join('');
    } catch (e) { el.innerHTML = `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${e.message}</span></div>`; }
}

/* ── Lists (todo / grocery) ──────────────────────────────────────────────────── */
async function fetchList(name) {
    const el = document.getElementById(name === 'todo' ? 'todo-list' : 'grocery-list');
    try {
        const { items } = await api('/api/list/' + name);
        renderList(name, items);
    } catch {}
}

function renderList(name, items) {
    const el = document.getElementById(name === 'todo' ? 'todo-list' : 'grocery-list');
    if (!items.length) { el.innerHTML = '<div style="font-size:.82rem;color:var(--subtle);padding:.4rem 0">Nothing here yet</div>'; return; }
    el.innerHTML = items.map(it => `
        <div class="list-item" id="item-${name}-${it.id}">
            <input type="checkbox" ${it.done ? 'checked' : ''} onchange="toggleListItem('${name}', '${it.id}', this.checked)">
            <span class="item-text ${it.done ? 'done' : ''}">${escHtml(it.text)}</span>
            <button class="item-rm" onclick="deleteListItem('${name}', '${it.id}')"><i class="fas fa-xmark"></i></button>
        </div>`).join('');
}

function escHtml(s) { return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); }

async function addListItem(name, e) {
    e.preventDefault();
    const inp = document.getElementById(name + '-input');
    const text = inp.value.trim();
    if (!text) return;
    try {
        await api('/api/list/' + name, { method: 'POST', body: JSON.stringify({ text }) });
        inp.value = '';
        fetchList(name);
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

async function toggleListItem(name, id, done) {
    try {
        await api(`/api/list/${name}/${id}`, { method: 'PATCH', body: JSON.stringify({ done }) });
        const span = document.querySelector(`#item-${name}-${id} .item-text`);
        if (span) span.classList.toggle('done', done);
    } catch (e) { toast('Error: ' + e.message, 'error'); fetchList(name); }
}

async function deleteListItem(name, id) {
    try {
        await api(`/api/list/${name}/${id}`, { method: 'DELETE' });
        document.getElementById(`item-${name}-${id}`)?.remove();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

/* ── Overview Tile Customizer ────────────────────────────────────────────────── */
const OVERVIEW_TILES = [
    { id: 'weather',       name: 'Weather',       desc: 'Current conditions and forecast',              icon: 'fas fa-cloud-sun',        grad: 'linear-gradient(135deg,#FF9F0A,#E8640C)', defaultOn: true  },
    { id: 'system',        name: 'System',         desc: 'Pi CPU, RAM, disk and temperature',            icon: 'fas fa-microchip',        grad: 'linear-gradient(135deg,#BF5AF2,#7B2FBE)', defaultOn: true  },
    { id: 'pihole',        name: 'Ad Blocker',     desc: 'Pi-hole network stats and on/off toggle',      icon: 'fas fa-shield-halved',    grad: 'linear-gradient(135deg,#FF453A,#C01010)', defaultOn: true  },
    { id: 'ai-mini-chat',  name: 'AI Chat',        desc: 'Ask your home AI right from the overview',     icon: 'fas fa-sparkles',         grad: 'linear-gradient(135deg,#BF5AF2,#5E5CE6)', defaultOn: true, requiresAI: true },
    { id: 'quick-links',   name: 'Quick Links',    desc: 'Shortcuts to your favourite sites',            icon: 'fas fa-grid-2',           grad: 'linear-gradient(135deg,#0A84FF,#0055CC)', defaultOn: true  },
];

function _getTilePrefs() {
    try {
        const raw = localStorage.getItem('overview_tiles');
        return raw ? JSON.parse(raw) : null;
    } catch { return null; }
}
function _saveTilePrefs(prefs) {
    try { localStorage.setItem('overview_tiles', JSON.stringify(prefs)); } catch {}
}
function _isTileOn(id) {
    const prefs = _getTilePrefs();
    if (!prefs) {
        const def = OVERVIEW_TILES.find(t => t.id === id);
        return def ? def.defaultOn : true;
    }
    return prefs[id] !== false;
}

function applyTileVisibility() {
    OVERVIEW_TILES.forEach(t => {
        const el = document.querySelector(`[data-tile="${t.id}"]`);
        if (!el) return;
        // ai-mini-chat only shown if AI is configured AND tile is on
        const blocked = t.requiresAI && !AI_CONFIGURED;
        el.style.display = (!blocked && _isTileOn(t.id)) ? '' : 'none';
    });
}

function openTileCustomizer() {
    _renderCustomizerList();
    document.getElementById('customizer-overlay').classList.add('open');
}
function closeTileCustomizer() {
    document.getElementById('customizer-overlay').classList.remove('open');
}
function closeTileCustomizerOverlay(e) {
    if (e.target === document.getElementById('customizer-overlay')) closeTileCustomizer();
}

function _renderCustomizerList() {
    const list = document.getElementById('customizer-list');
    if (!list) return;
    list.innerHTML = '';
    OVERVIEW_TILES.forEach(t => {
        if (t.requiresAI && !AI_CONFIGURED) return; // hide AI tile option if not configured
        const on  = _isTileOn(t.id);
        const row = document.createElement('div');
        row.className = 'customizer-row';
        row.innerHTML = `
            <div class="customizer-row-icon" style="background:${t.grad}"><i class="${t.icon}"></i></div>
            <div class="customizer-row-info">
                <div class="customizer-row-name">${t.name}</div>
                <div class="customizer-row-desc">${t.desc}</div>
            </div>
            <label class="toggle">
                <input type="checkbox" ${on ? 'checked' : ''} onchange="_toggleTile('${t.id}',this.checked)">
                <span class="toggle-track"><span class="toggle-thumb"></span></span>
            </label>`;
        list.appendChild(row);
    });
}

function _toggleTile(id, on) {
    const prefs = _getTilePrefs() || {};
    prefs[id] = on;
    _saveTilePrefs(prefs);
    applyTileVisibility();
}

// Apply visibility on overview page load
document.addEventListener('DOMContentLoaded', applyTileVisibility);

/* ── Overview Mini Chat ──────────────────────────────────────────────────────── */
async function sendMiniChat() {
    const input = document.getElementById('mini-chat-input');
    const text  = input?.value.trim();
    if (!text || _miniChat.busy) return;
    input.value = '';
    document.querySelector('.mini-chat-hint')?.remove();
    _runChat(_miniChat, text);
}

function clearMiniChat() {
    _resetChat(_miniChat);
    const msgs = document.getElementById('mini-chat-messages');
    if (msgs) msgs.innerHTML = '<div class="mini-chat-hint">Ask anything — control lights, check the weather, set your humidifier…</div>';
}

function _appendMiniBubble(role, text) {
    const msgs = document.getElementById('mini-chat-messages');
    if (!msgs) return;
    const div = document.createElement('div');
    div.className = `chat-bubble ${role}`;
    div.style.maxWidth = '85%';
    div.innerHTML = text
        .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
        .replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>')
        .replace(/\n/g,'<br>');
    msgs.appendChild(div);
    _scrollMiniChat();
}

function _appendMiniTyping() {
    const msgs = document.getElementById('mini-chat-messages');
    const div  = document.createElement('div');
    div.className = 'chat-typing';
    div.innerHTML = '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>';
    msgs?.appendChild(div);
    _scrollMiniChat();
    return div;
}

function _appendMiniToolChip(tc) {
    const msgs = document.getElementById('mini-chat-messages');
    const div  = document.createElement('div');
    div.className = 'chat-tool-chip';
    const label = (_TOOL_LABELS[tc.name] || (() => tc.name))(tc.input || {});
    div.innerHTML = `<i class="fas fa-bolt"></i>${label}`;
    msgs?.appendChild(div);
}

function _scrollMiniChat() {
    const msgs = document.getElementById('mini-chat-messages');
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
}

// Enter key for mini chat
document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && document.activeElement?.id === 'mini-chat-input') {
        e.preventDefault();
        sendMiniChat();
    }
});

/* ── AI Chat ─────────────────────────────────────────────────────────────────── */
// The server keeps each conversation (see "Chat memory" in app.py). The browser only holds
// its id, and shows what Claude still remembers and what the chat has cost.
const _newChatId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
const _makeChat  = (prefix, append, typing, chip, scroll) => ({ prefix, append, typing, chip, scroll, id: _newChatId(), cost: 0, asked: [], busy: false });
const _mainChat  = _makeChat('chat', _appendBubble, _appendTyping, _appendToolChip, _scrollChat);
const _miniChat  = _makeChat('mini-chat', _appendMiniBubble, _appendMiniTyping, _appendMiniToolChip, _scrollMiniChat);

const _chatCost = c => c >= 0.01 ? '$' + c.toFixed(2) : '$' + c.toFixed(4);

async function _runChat(chat, text) {
    const id = chat.id, box = document.getElementById(chat.prefix + '-messages');
    const send = document.getElementById(chat.prefix + '-send');
    chat.busy = true;
    if (send) send.disabled = true;

    chat.append('user', text);
    const question = box.lastElementChild;
    const typing = chat.typing();
    let d;
    try {
        const r = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: text, chat_id: id, user_name: _getChatUserName() }),
        });
        d = await r.json();
        if (d.error === 'login_required') { location.href = '/login'; return; }
    } catch (e) {
        d = { error: 'Could not reach the dashboard: ' + e.message };
    }
    if (id !== chat.id) return;   // cleared while waiting
    typing.remove();

    // Shown even when the reply failed, because these actions did happen.
    (d.tool_calls || []).forEach(tc => chat.chip(tc));
    chat.append('assistant', d.reply || d.error || 'No response');

    if (d.usage?.calls) {
        chat.cost += d.usage.cost;
        _chatNote(box, `${d.usage.tokens.toLocaleString()} tokens · about ${_chatCost(d.usage.cost)}${d.reply ? '' : ' · not remembered'}`);
    }
    if (d.reply) chat.asked.push(question);
    if (d.remembered != null) _showChatMemory(chat, box, d.remembered);

    chat.busy = false;
    if (send) send.disabled = false;
    chat.scroll();
}

function _chatNote(box, text) {
    const div = document.createElement('div');
    div.className = 'chat-note';
    div.textContent = text;
    box.appendChild(div);
}

function _showChatMemory(chat, box, remembered) {
    // Draw a line above the oldest question Claude can still see.
    box.querySelector('.chat-forgotten')?.remove();
    if (chat.asked.length > remembered) {
        const line = document.createElement('div');
        line.className = 'chat-forgotten';
        line.textContent = remembered ? 'Claude no longer remembers anything above this line' : 'Claude no longer remembers this chat';
        const oldest = remembered && chat.asked[chat.asked.length - remembered];
        oldest ? oldest.before(line) : box.appendChild(line);
    }
    const status = document.getElementById(chat.prefix + '-status');
    if (status) status.textContent = `Claude remembers ${remembered ? `your last ${remembered === 1 ? 'question' : remembered + ' questions'}` : 'nothing yet'} · This chat: about ${_chatCost(chat.cost)}`;
}

function _resetChat(chat) {
    if (chat.asked.length || chat.busy) fetch('/api/chat/' + chat.id, { method: 'DELETE' }).catch(() => {});
    Object.assign(chat, { id: _newChatId(), cost: 0, asked: [], busy: false });
    const send = document.getElementById(chat.prefix + '-send'), status = document.getElementById(chat.prefix + '-status');
    if (send) send.disabled = false;
    if (status) status.textContent = '';
}

let _chatInitiated = false;

function _getChatUserName() {
    try { return localStorage.getItem('chat_user_name') || ''; } catch { return ''; }
}

function saveChatName() {
    const input = document.getElementById('chat-name-input');
    const name  = (input?.value || '').trim();
    if (!name) { input?.focus(); return; }
    try { localStorage.setItem('chat_user_name', name); } catch {}
    document.getElementById('chat-name-overlay').style.display = 'none';
    _updateChatNameLabel();
    _startDailyBriefing(name);
}

function initAIChat() {
    if (!AI_CONFIGURED) return;
    if (_chatInitiated) return;
    _chatInitiated = true;

    const name = _getChatUserName();
    if (!name) {
        // Show name prompt, briefing fires after they save
        const overlay = document.getElementById('chat-name-overlay');
        if (overlay) overlay.style.display = 'flex';
        // Allow Enter key in name input
        document.getElementById('chat-name-input')?.addEventListener('keydown', e => {
            if (e.key === 'Enter') saveChatName();
        });
    } else {
        _startDailyBriefing(name);
    }
}

// Built from the weather and sensor data directly, so opening this page uses no AI tokens.
async function _startDailyBriefing(name) {
    const lbl = document.createElement('div');
    lbl.className = 'chat-briefing-label';
    lbl.textContent = "Today's Briefing";
    document.getElementById('chat-messages')?.appendChild(lbl);
    const typing = _appendTyping();

    let loc = {};
    try { loc = JSON.parse(localStorage.getItem('wx-loc')) || {}; } catch {}
    const [weather, states] = await Promise.all([
        api('/api/weather?' + new URLSearchParams(loc)).catch(() => null),
        HA_TOKEN_SET ? api('/api/ha/states').catch(() => null) : null,
    ]);

    const hour = new Date().getHours();
    const hello = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
    const lines = [`${hello}${name && name !== 'there' ? ', ' + name : ''}!`];

    const cur = weather?.data?.current, daily = weather?.data?.daily;
    if (cur) {
        lines.push(`• **Now:** ${Math.round(cur.temperature_2m)}°F, ${(WX_DESC[cur.weather_code] || 'unknown conditions').toLowerCase()}, feels like ${Math.round(cur.apparent_temperature)}°F`);
        if (daily?.temperature_2m_max?.length) lines.push(`• **Today:** high ${Math.round(daily.temperature_2m_max[0])}°F, low ${Math.round(daily.temperature_2m_min[0])}°F`);
    } else {
        lines.push('• Weather is unavailable right now');
    }
    if (Array.isArray(states)) {
        const wanted = ['temperature', 'humidity', 'aqi', 'pm25', 'carbon_dioxide'];
        states.filter(s => wanted.includes(s.attributes?.device_class) && !isNaN(parseFloat(s.state))).slice(0, 4)
            .forEach(s => lines.push(`• **${s.attributes.friendly_name || s.entity_id}:** ${s.state}${s.attributes.unit_of_measurement || ''}`));
        lines.push(`• **Devices on:** ${states.filter(s => s.state === 'on').length}`);
    }
    typing.remove();
    _appendBubble('assistant', lines.join('\n'));
}

async function sendChat() {
    const input = document.getElementById('chat-input');
    const text  = input.value.trim();
    if (!text || _mainChat.busy) return;
    input.value = '';
    // Hide suggestion chips once a message is sent
    const sug = document.getElementById('chat-suggestions');
    if (sug) sug.style.display = 'none';
    _runChat(_mainChat, text);
}

function clearChat() {
    _resetChat(_mainChat);
    document.querySelectorAll('#chat-messages > :not(.chat-welcome):not(.chat-suggestions)').forEach(el => el.remove());
    const sug = document.getElementById('chat-suggestions');
    if (sug) sug.style.display = '';
    document.getElementById('chat-input')?.focus();
}

function useSuggestion(btn) {
    const input = document.getElementById('chat-input');
    if (input) {
        input.value = btn.textContent;
        sendChat();
    }
}

function _appendBubble(role, text) {
    const msgs = document.getElementById('chat-messages');
    if (!msgs) return;
    const div = document.createElement('div');
    div.className = `chat-bubble ${role}`;
    // Render simple markdown-ish: **bold**, bullet lists
    div.innerHTML = text
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/\n/g, '<br>');
    msgs.appendChild(div);
    _scrollChat();
    return div;
}

function _appendTyping() {
    const msgs = document.getElementById('chat-messages');
    const div  = document.createElement('div');
    div.className = 'chat-typing';
    div.innerHTML = '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>';
    msgs?.appendChild(div);
    _scrollChat();
    return div;
}

const _TOOL_LABELS = {
    get_devices:    () => 'Checking your devices…',
    get_sensor:     i => `Reading ${(i.entity_id||'').split('.')[1]?.replace(/_/g,' ') || 'sensor'}…`,
    get_weather:    () => 'Checking weather…',
    control_device: i => `${(i.action||'toggle').replace(/_/g,' ')} ${(i.entity_id||'').split('.')[1]?.replace(/_/g,' ')||'device'}`,
    set_light:      i => `Adjusting ${(i.entity_id||'').split('.')[1]?.replace(/_/g,' ')||'light'}`,
    set_climate:    i => `Setting thermostat${i.temperature ? ` → ${i.temperature}°` : ''}`,
    set_humidifier: i => `Humidifier${i.humidity ? ` → ${i.humidity}%` : i.action ? ' '+i.action.replace(/_/g,' ') : ''}`,
    run_scene:      i => `Activating scene: ${(i.entity_id||'').split('.')[1]?.replace(/_/g,' ')||'scene'}`,
};

function _appendToolChip(tc) {
    const msgs = document.getElementById('chat-messages');
    const div  = document.createElement('div');
    div.className = 'chat-tool-chip';
    const label = (_TOOL_LABELS[tc.name] || (() => tc.name))(tc.input || {});
    div.innerHTML = `<i class="fas fa-bolt"></i>${label}`;
    msgs?.appendChild(div);
}

function _scrollChat() {
    const msgs = document.getElementById('chat-messages');
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
}

function _updateChatNameLabel() {
    const name = _getChatUserName();
    const btn  = document.getElementById('chat-change-name');
    if (btn) btn.textContent = name ? `Chatting as ${name} · Change` : 'Set your name';
}

function showChangeName() {
    const overlay = document.getElementById('chat-name-overlay');
    const input   = document.getElementById('chat-name-input');
    if (!overlay) return;
    if (input) input.value = _getChatUserName();
    overlay.style.display = 'flex';
    input?.focus();
    // On save, update label and re-init but don't re-fire briefing
    const btn = document.getElementById('chat-name-save');
    if (btn) btn.onclick = () => {
        const name = (input?.value || '').trim();
        if (!name) { input?.focus(); return; }
        try { localStorage.setItem('chat_user_name', name); } catch {}
        overlay.style.display = 'none';
        _updateChatNameLabel();
    };
}

// Enter key to send
document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && document.activeElement?.id === 'chat-input') {
        e.preventDefault();
        sendChat();
    }
});

/* ══════════════════════════════════════════════════════════════════════════════
   Floor Plan
   ══════════════════════════════════════════════════════════════════════════════ */

const FP_ROOMS = [
    { id:'living',   label:'Living Room', x:10,  y:10,  w:170, h:120 },
    { id:'kitchen',  label:'Kitchen',     x:190, y:10,  w:120, h:80  },
    { id:'bedroom',  label:'Bedroom',     x:220, y:100, w:170, h:120 },
    { id:'bathroom', label:'Bathroom',    x:10,  y:140, w:100, h:80  },
    { id:'office',   label:'Office',      x:120, y:140, w:90,  h:80  },
];

const FP_ROOM_KEYWORDS = {
    living:   ['living','lounge','couch','sofa','tv','television'],
    kitchen:  ['kitchen','stove','oven','dishwasher','fridge','refrigerator','coffee'],
    bedroom:  ['bedroom','bed','lamp','nightstand','sleep'],
    bathroom: ['bathroom','bath','shower','toilet','fan'],
    office:   ['office','desk','computer','monitor','printer','work'],
};

let _fpDevices = [];
let _fpSelected = null;

async function fetchFloorPlan() {
    const svg = document.getElementById('fp-svg');
    if (!svg) return;
    try {
        const data = await api('/api/ha/states');
        _fpDevices = (Array.isArray(data) ? data : []).map(d => ({
            entity_id: d.entity_id,
            name: d.attributes?.friendly_name || d.entity_id,
            state: d.state,
        }));
        renderFloorPlan(_fpDevices);
    } catch(e) {
        if (svg) svg.innerHTML = `<text x="200" y="140" text-anchor="middle" fill="#888" font-size="13">Could not load devices</text>`;
    }
}

function _assignRoom(device) {
    const name = (device.name || device.entity_id || '').toLowerCase();
    for (const [roomId, keywords] of Object.entries(FP_ROOM_KEYWORDS)) {
        if (keywords.some(k => name.includes(k))) return roomId;
    }
    return null;
}

function renderFloorPlan(devices) {
    const svg = document.getElementById('fp-svg');
    if (!svg) return;

    const NS = 'http://www.w3.org/2000/svg';
    svg.innerHTML = '';

    // Draw rooms
    for (const room of FP_ROOMS) {
        const rect = document.createElementNS(NS, 'rect');
        rect.setAttribute('x', room.x); rect.setAttribute('y', room.y);
        rect.setAttribute('width', room.w); rect.setAttribute('height', room.h);
        rect.setAttribute('rx', 8);
        rect.setAttribute('fill', 'var(--ios-fill)');
        rect.setAttribute('stroke', 'var(--ios-separator)');
        rect.setAttribute('stroke-width', '1.5');
        svg.appendChild(rect);

        const text = document.createElementNS(NS, 'text');
        text.setAttribute('x', room.x + room.w / 2);
        text.setAttribute('y', room.y + 16);
        text.setAttribute('text-anchor', 'middle');
        text.setAttribute('fill', 'var(--ios-text-secondary)');
        text.setAttribute('font-size', '10');
        text.setAttribute('font-family', '-apple-system,sans-serif');
        text.textContent = room.label;
        svg.appendChild(text);
    }

    // Place device dots
    const roomCounts = {};
    for (const device of devices) {
        const rid = _assignRoom(device);
        if (!rid) continue;
        const room = FP_ROOMS.find(r => r.id === rid);
        if (!room) continue;
        roomCounts[rid] = (roomCounts[rid] || 0);
        const col = roomCounts[rid] % 4;
        const row = Math.floor(roomCounts[rid] / 4);
        roomCounts[rid]++;
        const cx = room.x + 18 + col * 20;
        const cy = room.y + room.h - 18 - row * 20;
        const isOn = (device.state === 'on' || (device.state && !['off','unavailable','unknown'].includes(device.state)));
        const color = isOn ? 'var(--ios-blue)' : 'var(--ios-fill2)';

        const circle = document.createElementNS(NS, 'circle');
        circle.setAttribute('cx', cx); circle.setAttribute('cy', cy);
        circle.setAttribute('r', '7');
        circle.setAttribute('fill', color);
        circle.setAttribute('stroke', isOn ? 'rgba(10,132,255,.4)' : 'var(--ios-separator)');
        circle.setAttribute('stroke-width', '2');
        circle.style.cursor = 'pointer';
        circle.setAttribute('class', 'fp-device-dot');
        circle.addEventListener('click', () => fpShowPopup(device));
        svg.appendChild(circle);
    }
}

function fpShowPopup(device) {
    _fpSelected = device;
    const popup = document.getElementById('fp-popup');
    const isOn = (device.state === 'on' || (device.state && !['off','unavailable','unknown'].includes(device.state)));
    document.getElementById('fp-popup-name').textContent = device.name || device.entity_id;
    document.getElementById('fp-popup-state').textContent = 'State: ' + (device.state || '—');
    const btn = document.getElementById('fp-popup-toggle');
    btn.textContent = isOn ? 'Turn Off' : 'Turn On';
    btn.style.background = isOn ? 'var(--ios-red)' : 'var(--ios-blue)';
    popup.style.display = 'flex';
}

function fpClosePopup() {
    document.getElementById('fp-popup').style.display = 'none';
    _fpSelected = null;
}

async function fpToggleDevice() {
    if (!_fpSelected) return;
    const { entity_id, state } = _fpSelected;
    const domain = entity_id.split('.')[0];
    const isOn = (state === 'on' || (state && !['off','unavailable','unknown'].includes(state)));
    try {
        await api('/api/ha/service', {
            method:'POST',
            body: JSON.stringify({ domain, service: isOn ? 'turn_off' : 'turn_on', entity_id })
        });
        toast(`${_fpSelected.name || entity_id} ${isOn ? 'turned off' : 'turned on'}`, 'success');
        fpClosePopup();
        fetchFloorPlan();
    } catch(e) {
        toast('Could not control device', 'error');
    }
}

/* ══════════════════════════════════════════════════════════════════════════════
   Routines
   ══════════════════════════════════════════════════════════════════════════════ */

let _routines = [];

async function fetchRoutines() {
    const list = document.getElementById('routines-list');
    const count = document.getElementById('routines-count');
    if (!list) return;
    try {
        _routines = await api('/api/ha/automations');
        const n = _routines.length;
        if (count) count.textContent = n === 0 ? 'No routines yet' : `${n} routine${n !== 1 ? 's' : ''}`;
        list.innerHTML = '';
        if (n === 0) {
            list.innerHTML = '<div class="routines-loading">No automations found in Home Assistant.<br>Create one with the button above.</div>';
            return;
        }
        for (const r of _routines) {
            list.appendChild(_buildRoutineCard(r));
        }
    } catch(e) {
        if (list) list.innerHTML = '<div class="routines-loading">Could not load routines — is Home Assistant running?</div>';
    }
}

function _buildRoutineCard(r) {
    const isOn = r.state === 'on';
    const card = document.createElement('div');
    card.className = 'routine-card';
    const automationId = r.entity_id.replace('automation.', '');
    const lastTriggered = r.last_triggered
        ? new Date(r.last_triggered).toLocaleString(undefined, {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
        : 'Never triggered';
    card.innerHTML = `
        <div class="routine-icon ${isOn ? '' : 'off'}">⚡</div>
        <div class="routine-info">
            <div class="routine-name">${r.name}</div>
            <div class="routine-meta">Last run: ${lastTriggered}</div>
        </div>
        <div class="routine-actions">
            <button class="routine-toggle ${isOn ? 'on' : ''}" onclick="toggleRoutine('${r.entity_id}', this)" title="${isOn ? 'Disable' : 'Enable'}"></button>
            <button class="routine-delete" onclick="deleteRoutine('${automationId}', '${r.name}')" title="Delete">✕</button>
        </div>`;
    return card;
}

async function toggleRoutine(entityId, btn) {
    try {
        await api('/api/ha/automations/toggle', { method:'POST', body: JSON.stringify({ entity_id: entityId }) });
        btn.classList.toggle('on');
        const icon = btn.closest('.routine-card')?.querySelector('.routine-icon');
        if (icon) icon.classList.toggle('off');
        toast('Routine updated', 'success');
    } catch(e) {
        toast('Could not toggle routine', 'error');
    }
}

async function deleteRoutine(automationId, name) {
    if (!confirm(`Delete routine "${name}"?`)) return;
    try {
        await api('/api/ha/automations/delete', { method:'POST', body: JSON.stringify({ automation_id: automationId }) });
        toast('Routine deleted', 'success');
        fetchRoutines();
    } catch(e) {
        toast('Could not delete routine', 'error');
    }
}

/* ── Routine Builder ─────────────────────────────────────────────────────────── */

function openRoutineBuilder() {
    document.getElementById('routine-name-input').value = '';
    document.getElementById('routine-trigger-type').value = 'time';
    document.getElementById('routine-action-type').value = 'service';
    onTriggerTypeChange();
    onActionTypeChange();
    document.getElementById('routine-modal-overlay').style.display = 'flex';
}

function closeRoutineBuilder() {
    document.getElementById('routine-modal-overlay').style.display = 'none';
}

function onTriggerTypeChange() {
    const type = document.getElementById('routine-trigger-type').value;
    const cfg = document.getElementById('routine-trigger-cfg');
    if (type === 'time') {
        cfg.innerHTML = `<div class="routine-cfg"><input type="time" id="rt-time" class="routine-input" value="07:00"></div>`;
    } else if (type === 'state') {
        cfg.innerHTML = `<div class="routine-cfg">
            <input type="text" id="rt-entity" class="routine-input" placeholder="Entity ID (e.g. binary_sensor.door)" autocomplete="off">
            <select id="rt-to-state" class="routine-select">
                <option value="on">Turns On</option>
                <option value="off">Turns Off</option>
            </select>
        </div>`;
    } else {
        cfg.innerHTML = `<div class="routine-cfg"><select id="rt-sun" class="routine-select">
            <option value="sunrise">Sunrise</option>
            <option value="sunset">Sunset</option>
        </select></div>`;
    }
}

function onActionTypeChange() {
    const type = document.getElementById('routine-action-type').value;
    const cfg = document.getElementById('routine-action-cfg');
    if (type === 'service') {
        cfg.innerHTML = `<div class="routine-cfg">
            <input type="text" id="ra-entity" class="routine-input" placeholder="Entity ID (e.g. light.living_room)" autocomplete="off">
            <select id="ra-service" class="routine-select">
                <option value="turn_on">Turn On</option>
                <option value="turn_off">Turn Off</option>
                <option value="toggle">Toggle</option>
            </select>
        </div>`;
    } else {
        cfg.innerHTML = `<div class="routine-cfg">
            <input type="text" id="ra-scene" class="routine-input" placeholder="Scene ID (e.g. scene.morning)" autocomplete="off">
        </div>`;
    }
}

async function saveRoutine() {
    const name = document.getElementById('routine-name-input').value.trim();
    if (!name) { toast('Please enter a routine name', 'error'); return; }

    const trigType = document.getElementById('routine-trigger-type').value;
    let trigger = {};
    if (trigType === 'time') {
        const t = document.getElementById('rt-time')?.value || '07:00';
        trigger = [{ platform:'time', at: t + ':00' }];
    } else if (trigType === 'state') {
        const entity = document.getElementById('rt-entity')?.value.trim();
        const toState = document.getElementById('rt-to-state')?.value;
        if (!entity) { toast('Please enter an entity ID', 'error'); return; }
        trigger = [{ platform:'state', entity_id: entity, to: toState }];
    } else {
        const event = document.getElementById('rt-sun')?.value || 'sunrise';
        trigger = [{ platform:'sun', event }];
    }

    const actType = document.getElementById('routine-action-type').value;
    let action = {};
    if (actType === 'service') {
        const entity = document.getElementById('ra-entity')?.value.trim();
        const service = document.getElementById('ra-service')?.value || 'turn_on';
        if (!entity) { toast('Please enter an entity ID', 'error'); return; }
        const domain = entity.split('.')[0];
        action = [{ service: `${domain}.${service}`, target: { entity_id: entity } }];
    } else {
        const scene = document.getElementById('ra-scene')?.value.trim();
        if (!scene) { toast('Please enter a scene ID', 'error'); return; }
        action = [{ service: 'scene.turn_on', target: { entity_id: scene } }];
    }

    const saveBtn = document.getElementById('routine-modal-overlay')?.querySelector('.routine-save-btn');
    if (saveBtn) { saveBtn.textContent = 'Saving…'; saveBtn.disabled = true; }

    try {
        const res = await api('/api/ha/automations/create', {
            method:'POST',
            body: JSON.stringify({ name, trigger, action })
        });
        if (res.ok) {
            toast(`Routine "${name}" created!`, 'success');
            closeRoutineBuilder();
            fetchRoutines();
        } else {
            toast('Home Assistant rejected the routine', 'error');
        }
    } catch(e) {
        toast('Could not save routine', 'error');
    } finally {
        if (saveBtn) { saveBtn.textContent = 'Save Routine'; saveBtn.disabled = false; }
    }
}

/* ── Start: open the page in the URL (#media etc.) once everything is defined ── */
const initPage = location.hash.replace('#', '');
showPage(PAGE_TITLES[initPage] ? initPage : 'overview');
