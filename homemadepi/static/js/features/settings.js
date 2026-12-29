/* The Settings page (admin only). The server checks each form, saves it on the Pi and starts using it. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { errorHtml, escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

const SAVED_KEY = 'settings-saved';   // shows a message after the page reloads
const link = (address, text) => `<a href="${escHtml(address)}" target="_blank" rel="noopener">${text}</a>`;

/* Each field is [name, label, example]. Names in SECRETS are never shown again after saving. */
const SECRETS = new Set(['token', 'ANTHROPIC_API_KEY', 'ICAL_URL', 'SPOTIFY_CLIENT_SECRET', 'PIHOLE_API_TOKEN', 'KASA_PASSWORD', 'GUEST_PASSWORD', 'current', 'new']);
const GROUPS = [
    {
        id: 'home', icon: 'fa-house-chimney', name: 'Home Assistant', about: 'Your lights, plugs, locks and sensors', keep: true,
        help: ({ url }) => `<ol><li>${link(profileAddress(url.value), 'Open your Home Assistant profile')} and scroll to <strong>Long-lived access tokens</strong>.</li>
            <li>Choose <strong>Create token</strong>, copy it, and paste it here.</li></ol>`,
        fields: [['url', 'Address', 'http://localhost:8123'], ['token', 'Token']],
    },
    {
        id: 'weather', icon: 'fa-cloud-sun', name: 'Weather', about: 'Where your home is',
        help: () => '<p>If the wrong place comes up, add the state or country after a comma.</p>',
        fields: [['HOME_PLACE', 'Town or city', 'Springfield, Illinois']],
    },
    {
        id: 'assistant', icon: 'fa-wand-magic-sparkles', name: 'AI assistant', about: 'Control your home by typing',
        help: () => `<p>${link('https://console.anthropic.com/settings/keys', 'Create a key')} in your Anthropic account and paste it here. You only pay for messages you send, usually less than a cent each.</p>`,
        fields: [['ANTHROPIC_API_KEY', 'Key', 'sk-ant-…']],
    },
    {
        id: 'calendar', icon: 'fa-calendar-days', name: 'Calendar', about: 'Your next events, on the Planner page',
        help: () => `<ol><li>In ${link('https://calendar.google.com/calendar/r/settings', 'Google Calendar’s settings')}, choose your calendar.</li>
            <li>Copy the <strong>Secret address in iCal format</strong>.</li></ol><p>iCloud and Outlook calendar links work too.</p>`,
        fields: [['ICAL_URL', 'Calendar link', 'https://…']],
    },
    {
        id: 'spotify', icon: 'fa-music', name: 'Spotify', about: 'Needs Spotify Premium',
        help: (fields, { spotify_redirect: address }) => /^http:\/\/localhost/.test(address)
            ? '<p>Spotify only works with a secure address. First set up <strong>Use it away from home</strong> on the Phone &amp; Alerts page, then come back.</p>'
            : `<ol><li>In ${link('https://developer.spotify.com/dashboard', 'Spotify’s developer page')}, choose <strong>Create app</strong>.</li>
                <li>Use this as the <strong>Redirect URI</strong>:<code class="alerts-command">${escHtml(address)}</code></li>
                <li>Copy the Client ID and secret here. Then choose <strong>Connect Spotify</strong> on the Media page.</li></ol>`,
        fields: [['SPOTIFY_CLIENT_ID', 'Client ID'], ['SPOTIFY_CLIENT_SECRET', 'Client secret']],
    },
    {
        id: 'pihole', icon: 'fa-shield-halved', name: 'Pi-hole', about: 'Ad blocking for your whole network',
        help: () => '<p>In Pi-hole, open <strong>Settings → Web interface / API</strong> and create an app password.</p>',
        fields: [['PIHOLE_HOST', 'Address', 'http://pi.hole'], ['PIHOLE_API_TOKEN', 'App password']],
    },
    {
        id: 'hue', icon: 'fa-lightbulb', name: 'Philips Hue', about: 'Only needed without Home Assistant',
        help: ({ HUE_BRIDGE_IP: bridge, HUE_USERNAME: paired }) => bridge.saved && !paired.saved
            ? `<p>Address saved. Now press the round button on your Hue bridge, then choose Pair within 30 seconds.</p>
               <p><button type="button" class="btn btn-sm" data-on-click="pairHue">Pair</button></p>`
            : `<p>${link('https://discovery.meethue.com', 'Look up your bridge')} and copy the address after “internalipaddress”.</p>`,
        fields: [['HUE_BRIDGE_IP', 'Bridge address', '192.168.1.20']],
    },
    {
        id: 'kasa', icon: 'fa-plug', name: 'Kasa plugs', about: 'Only needed without Home Assistant',
        help: () => '<p>Older plugs are found by themselves. Newer ones need your TP-Link account. Add addresses only if a plug isn’t found.</p>',
        fields: [['KASA_USERNAME', 'TP-Link email'], ['KASA_PASSWORD', 'TP-Link password'], ['KASA_HOSTS', 'Plug addresses', '192.168.1.30, 192.168.1.31']],
    },
    {
        id: 'guests', icon: 'fa-user-group', name: 'Guest password', about: 'Lets people look around and play music, nothing else',
        help: () => '', fields: [['GUEST_PASSWORD', 'Password for guests', 'At least 8 characters']],
    },
];
const PASSWORD = {
    id: 'password', icon: 'fa-lock', name: 'Your password', about: 'For signing in to this dashboard', keep: true,
    help: () => '<p>Changing it signs out every other phone and computer.</p>',
    fields: [['current', 'Current password'], ['new', 'New password', 'At least 8 characters']],
};

/** "localhost" on the Pi isn't this phone or computer, so use the address this page came from. */
function profileAddress(url) {
    try {
        const target = new URL(url);
        if (['localhost', '127.0.0.1'].includes(target.hostname)) target.hostname = location.hostname;
        return new URL('/profile/security', target).href;
    } catch { return ''; }
}

function fieldHtml([name, label, example = ''], saved = {}) {
    const secret = SECRETS.has(name), id = 'set-' + name;
    const hint = secret && saved.saved ? 'Saved. Leave blank to keep it' : example;
    return `<label for="${id}">${label}</label><input type="${secret ? 'password' : 'text'}" id="${id}" name="${name}" value="${escHtml(saved.value)}"
        placeholder="${escHtml(hint)}" autocomplete="${name === 'current' ? 'current-password' : secret ? 'new-password' : 'off'}" autocapitalize="none" spellcheck="false">`;
}

function groupHtml(group, state, overview) {
    const { ready, fields } = state;
    const started = Object.values(fields).some(field => field.saved);
    const status = group === PASSWORD ? '' : `<span class="settings-status ${ready ? 'ready' : ''}">${ready ? 'On' : 'Not set up'}</span>`;
    return `<details class="settings-group" data-group="${group.id}"><summary><i class="fas ${group.icon}"></i><span><strong>${group.name}</strong><small>${group.about}</small></span>${status}</summary>
        <form class="settings-body pass-form" data-on-submit="saveSettings" data-group="${group.id}">
            ${group.help(fields, overview)}
            ${group.fields.map(field => fieldHtml(field, fields[field[0]])).join('')}
            <p class="settings-message" aria-live="polite"></p>
            <div class="settings-buttons"><button type="submit" class="btn btn-sm">Save</button>
                ${started && !group.keep ? `<button type="button" class="dev-button" data-on-click="removeSettings" data-group="${group.id}">Remove</button>` : ''}</div>
        </form></details>`;
}

export async function showSettings() {
    const list = document.getElementById('settings-list');
    try {
        const overview = await api('/api/setup/settings');
        list.innerHTML = GROUPS.map(group => groupHtml(group, overview.groups[group.id], overview)).join('') + groupHtml(PASSWORD, { fields: {} }, overview);
    } catch (e) { list.innerHTML = errorHtml(e.message); return; }
    const saved = sessionStorage.getItem(SAVED_KEY);
    if (!saved) return;
    sessionStorage.removeItem(SAVED_KEY);
    toast('Saved', 'success');
    // Pairing a Hue bridge has a second step
    if (saved === 'hue' && list.querySelector('[data-on-click=pairHue]')) list.querySelector('[data-group=hue]').open = true;
}

/** The other pages were built with the old settings, so load everything again. */
function reload(id) {
    sessionStorage.setItem(SAVED_KEY, id);
    location.reload();
}

const REQUESTS = { home: ['POST', '/api/setup/home-assistant'], password: ['POST', '/api/setup/password'] };

async function saveSettings(form, event) {
    event.preventDefault();
    const { group } = form.dataset, message = form.querySelector('.settings-message'), button = form.querySelector('[type=submit]');
    const [method, path] = REQUESTS[group] || ['PUT', '/api/setup/settings/' + group];
    button.disabled = true;
    message.textContent = 'Checking…';
    try {
        await send(method, path, Object.fromEntries(new FormData(form)));
        reload(group);
    } catch (e) {
        message.textContent = e.message;
        button.disabled = false;
    }
}

async function removeSettings({ dataset }) {
    const { name } = GROUPS.find(group => group.id === dataset.group);
    if (!confirm(`Remove ${name}? You can set it up again later.`)) return;
    try {
        await send('DELETE', '/api/setup/settings/' + dataset.group);
        reload(dataset.group);
    } catch (e) { toast(e.message, 'error'); }
}

async function pairHue(button) {
    button.disabled = true;
    try {
        await send('POST', '/api/lights/hue/register');
        reload('hue');
    } catch (e) {
        button.closest('form').querySelector('.settings-message').textContent = e.message;
        button.disabled = false;
    }
}

registerActions({ saveSettings, removeSettings, pairHue });
