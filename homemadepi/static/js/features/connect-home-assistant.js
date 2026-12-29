/* The form that connects Home Assistant the first time, on the Smart Home page. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';

const url = document.getElementById('connect-url');
const message = document.getElementById('connect-message');
const link = document.getElementById('connect-link');

function updateLink() {
    // "localhost" on the server isn't this phone or computer, so link to the server's own address.
    try {
        const target = new URL(url.value);
        if (['localhost', '127.0.0.1'].includes(target.hostname)) target.hostname = location.hostname;
        link.href = new URL('/profile/security', target).href;
    } catch { link.removeAttribute('href'); }
}

export async function findHomeAssistant() {
    if (!url || url.dataset.searched) return;
    url.dataset.searched = '1';
    updateLink();
    try {
        const found = await api('/api/setup/home-assistant');
        if (found.url) url.value = found.url;
        message.textContent = found.url ? 'Found Home Assistant.' : 'Home Assistant was not found automatically. Type its address.';
        updateLink();
    } catch {}
}

async function connectHomeAssistant(form, event) {
    event.preventDefault();
    const button = form.querySelector('button');
    button.disabled = true;
    message.textContent = 'Checking…';
    try {
        await send('POST', '/api/setup/home-assistant', { url: url.value, token: document.getElementById('connect-token').value });
        location.reload();
    } catch (e) {
        message.textContent = e.message;
        button.disabled = false;
    }
}

url?.addEventListener('input', updateLink);
registerActions({ connectHomeAssistant });
