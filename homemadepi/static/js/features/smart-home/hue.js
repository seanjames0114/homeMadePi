/* Philips Hue lights, controlled directly when Home Assistant isn't set up. */
import { registerActions } from '../../core/actions.js';
import { api, send } from '../../core/api.js';
import { config } from '../../core/config.js';
import { errorHtml, escHtml, loadingHtml, mutedHtml, toggleHtml } from '../../core/html.js';
import { toast } from '../../core/toast.js';

const PROBLEMS = {
    auth_error: 'The bridge no longer knows this dashboard. On the Settings page, remove Philips Hue and set it up again.',
    unreachable: 'Could not reach the Hue bridge. Check that it’s on, and its address on the Settings page.',
};
const timers = {};

export async function fetchHue() {
    if (!config.hueConfigured) return;
    const el = document.getElementById('hue-content');
    el.innerHTML = loadingHtml('Loading…');
    try {
        const d = await api('/api/lights/hue');
        if (!d.available) el.innerHTML = mutedHtml(PROBLEMS[d.reason] || 'Hue is not configured.');
        else el.innerHTML = d.lights.map(lightHtml).join('') || mutedHtml('No lights found');
    } catch (e) { el.innerHTML = errorHtml(e.message); }
}

function lightHtml(light) {
    const id = escHtml(light.id);
    return `<div class="light-item">
        <div class="light-bulb ${light.on ? 'on' : 'off'}"><i class="fas fa-lightbulb"></i></div>
        <span class="light-name">${escHtml(light.name)}${light.reachable ? '' : ' <span style="color:var(--subtle)">(offline)</span>'}</span>
        <div class="light-controls">
            <input type="range" class="brightness-slider" min="0" max="254" value="${light.brightness || 128}"
                data-on-input="setHueBrightness" data-id="${id}" ${light.on ? '' : 'disabled'}>
            ${toggleHtml(light.on, `data-on-change="toggleHue" data-id="${id}"`, light.on ? 'Turn off' : 'Turn on')}
        </div>
    </div>`;
}

function setHueBrightness(slider) {
    const { id } = slider.dataset;
    clearTimeout(timers[id]);
    timers[id] = setTimeout(() => {
        send('PUT', '/api/lights/hue/' + id, { brightness: parseInt(slider.value) }).catch(() => {});
    }, 300);
}

async function toggleHue(input) {
    const on = input.checked, row = input.closest('.light-item');
    try {
        await send('PUT', '/api/lights/hue/' + input.dataset.id, { on });
        row.querySelector('.light-bulb').className = `light-bulb ${on ? 'on' : 'off'}`;
        row.querySelector('.brightness-slider').disabled = !on;
    } catch (e) { toast('Hue error: ' + e.message, 'error'); fetchHue(); }
}

registerActions({ fetchHue, setHueBrightness, toggleHue });
