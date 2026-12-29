/* "Needs attention" at the top of the Overview: only problems, and what to do about them.
   Built from device states directly, so it uses no AI. */
import { registerActions } from '../core/actions.js';
import { escHtml } from '../core/html.js';
import { groupDevices } from './smart-home/device-groups.js';

const HIDDEN_KEY = 'attention_hidden';
const HIDE_MS = 24 * 3600000;
const URGENT_CLASSES = ['smoke', 'gas', 'carbon_monoxide', 'moisture', 'safety'];

// What to do, by words in the warning. The first match wins.
const ADVICE = [
    [/smoke|carbon monoxide|\bco\b|gas/i, 'Check this right away. If you see or smell anything, get out and call emergency services.'],
    [/tank lifted|tank removed|tank missing/i, 'Put the water tank back in place.'],
    [/water.*(low|lack|empty)|(low|no|out of).*water/i, 'Refill the tank. It may not run until you do.'],
    [/moisture|leak|flood/i, 'Look for a leak nearby.'],
    [/battery/i, 'Replace or charge the battery soon.'],
    [/filter/i, 'Clean or replace the filter.'],
];

let latest = [];

function readHidden() {
    try {
        const saved = Object.entries(JSON.parse(localStorage.getItem(HIDDEN_KEY)) || {});
        return Object.fromEntries(saved.filter(([, until]) => until > Date.now()));
    } catch { return {}; }
}

function findProblems(states) {
    return groupDevices(states).flatMap(device => {
        const where = device.area ? `${device.name} · ${device.area}` : device.name;
        const problems = device.warnings.map(({ entity, label }) => ({
            key: entity.entity_id, device: device.id, where, title: label || 'Needs attention',
            advice: ADVICE.find(([pattern]) => pattern.test(`${label} ${entity.attributes.device_class}`))?.[1] || 'Check the device.',
            urgent: URGENT_CLASSES.includes(entity.attributes.device_class),
        }));
        if (device.offline) {
            problems.push({ key: device.id + ':offline', device: device.id, where, title: 'Not responding',
                            advice: 'Check that it is plugged in and on Wi-Fi.', urgent: false });
        }
        return problems;
    }).sort((a, b) => b.urgent - a.urgent);
}

function render() {
    const hidden = readHidden();
    const shown = latest.filter(problem => problem.urgent || !hidden[problem.key]);
    const box = document.getElementById('attention');
    box.classList.toggle('clear', !shown.length);
    box.innerHTML = shown.length ? `<h2>Needs attention</h2>${shown.map(({ key, device, where, title, advice, urgent }) => `
        <div class="att-item ${urgent ? 'urgent' : ''}">
            <i class="fas fa-triangle-exclamation"></i>
            <button class="att-text" ${device ? `data-on-click="openDevice" data-id="${escHtml(device)}"` : 'disabled'}>
                <strong>${escHtml(title)}</strong><span>${escHtml(where)}</span><span>${escHtml(advice)}</span></button>
            ${urgent ? '' : `<button class="att-hide" data-on-click="hideProblem" data-key="${escHtml(key)}">Hide for today</button>`}
        </div>`).join('')}` : '<i class="fas fa-circle-check"></i> Everything looks good at home';
    box.hidden = false;
}

export function showAttention(states) {
    latest = findProblems(states);
    render();
}

export function showHomeUnreachable() {
    latest = [{ key: 'home', device: null, where: 'Home Assistant', title: 'Your devices can’t be reached', urgent: true,
                advice: 'It may be restarting. If this lasts more than a few minutes, open Insights and restart it.' }];
    render();
}

function hideProblem({ dataset }) {
    try { localStorage.setItem(HIDDEN_KEY, JSON.stringify({ ...readHidden(), [dataset.key]: Date.now() + HIDE_MS })); } catch {}
    render();
}

registerActions({ hideProblem });
