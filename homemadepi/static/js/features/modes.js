/* Home, Away and Night: one tap sets the whole house. Also the sheet for choosing what each one does. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { config } from '../core/config.js';
import { errorHtml, escHtml, loadingHtml } from '../core/html.js';
import { toast } from '../core/toast.js';
import { actionText, buildActions, choiceHtml, choose, chooseNext, findBadField, setChoice, usable } from './routines/choice-fields.js';
import { actionsFor, listDevices } from './routines/routine-options.js';
import { devicesChanged } from './smart-home/devices.js';
import { domainOf } from './smart-home/entities.js';

const ICONS = { home: 'fa-house', away: 'fa-person-walking-arrow-right', night: 'fa-moon' };
const FIELDS = { change: 'changeMode', type: 'typeMode' };
const OPENS_THE_HOUSE = /^(lock\.unlock|cover\.open_cover)$/;
const LONG_TOAST_MS = 8000;

const bar = document.getElementById('mode-bar');
const overlay = document.getElementById('mode-overlay');   // not on the wall screen
const body = document.getElementById('mode-body');

let modes = [], current = '';
let devices = [], editing = '', choices = [];

const modeOf = id => modes.find(mode => mode.id === id);

/* ── The buttons ─────────────────────────────────────────────────────────────── */
export async function showModes() {
    if (!bar || !config.haConfigured) return;
    try { ({ modes, current } = await api('/api/home/modes')); } catch { return; }   // the attention list says what is wrong
    renderBar();
}

function renderBar() {
    bar.innerHTML = modes.map(({ id, name }) => `<button class="mode-button ${id === current ? 'active' : ''}" aria-pressed="${id === current}"
            data-on-click="useMode" data-mode="${id}" ${config.isAdmin ? '' : 'disabled'}><i class="fas ${ICONS[id]}"></i> ${name}</button>`).join('')
        + (overlay && config.isAdmin ? '<button class="mode-edit" data-on-click="editModes" title="Choose what each does" aria-label="Choose what Home, Away and Night do"><i class="fas fa-pen"></i></button>' : '');
    bar.hidden = false;
}

async function useMode({ dataset }) {
    const { id, name, ready, choices: saved } = modeOf(dataset.mode);
    if (!ready && id !== 'home') {
        if (overlay) openEditor(id);
        else toast(`Choose what ${name} does on the Overview page first.`);
        return;
    }
    const opens = saved.some(({ option }) => OPENS_THE_HOUSE.test(option.split('>')[1]));
    if (opens && !confirm(`${name} also unlocks or opens a door. Continue?`)) return;
    const before = current;
    current = id;
    renderBar();
    try {
        const { changed, failed } = await send('POST', `/api/home/modes/${id}/use`);
        if (failed.length) toast(`${name} is on, but: ${failed.join(' ')}`, 'error', LONG_TOAST_MS);
        else toast(changed ? `${name} is on. ${changed} device${changed === 1 ? '' : 's'} set.` : `${name} is on.`, 'success');
        setTimeout(devicesChanged, 500);
    } catch (e) {
        current = before;
        renderBar();
        toast(e.message, 'error');
    }
}

/* ── Choosing what they do ───────────────────────────────────────────────────── */
async function openEditor(id) {
    body.innerHTML = loadingHtml('Finding your devices…');
    overlay.classList.add('open');
    try {
        devices = listDevices(await api('/api/ha/states'));
        edit(id);
    } catch (e) { body.innerHTML = errorHtml(`Could not load your devices. ${e.message}`); }
}

/** Lights off and doors locked. Plugs are left out on purpose: one might be a fridge. */
function startingChoices(id) {
    if (id === 'home') return [];
    const services = { light: 'light.turn_off', lock: 'lock.lock' };
    return devices.filter(({ main }) => main && services[domainOf(main.entity_id)])
        .map(({ id: device, main }) => choose(devices, actionsFor, device, `${main.entity_id}>${services[domainOf(main.entity_id)]}`));
}

function edit(id) {
    editing = id;
    const mode = modeOf(id);
    // Devices that were removed from Home Assistant drop out.
    choices = mode.ready ? mode.choices.map(choice => choose(devices, actionsFor, choice.device, choice.option, choice.level)).filter(Boolean) : startingChoices(id);
    renderEditor();
}

function renderEditor() {
    const { name } = modeOf(editing);
    body.innerHTML = `<div class="domain-chips">${modes.map(mode => `<button class="domain-chip ${mode.id === editing ? 'active' : ''}" aria-pressed="${mode.id === editing}"
            data-on-click="pickMode" data-mode="${mode.id}"><i class="fas ${ICONS[mode.id]}"></i> ${mode.name}</button>`).join('')}</div>
        <h3>When I tap ${name}</h3>
        ${choices.map((choice, i) => `<div class="rb-fields">${choiceHtml(devices, choice, actionsFor, { ...FIELDS, part: i })}
            <button class="rb-remove" data-on-click="removeModeChoice" data-index="${i}" aria-label="Remove"><i class="fas fa-xmark"></i></button></div>`).join('')}
        ${usable(devices, actionsFor).length ? '<button class="dev-button" data-on-click="addModeChoice"><i class="fas fa-plus"></i> Add a device</button>' : ''}
        <p class="rb-summary" id="mode-summary" aria-live="polite"></p>
        <button class="btn rb-save" data-on-click="saveMode">Save ${name}</button>`;
    describe();
}

function describe() {
    document.getElementById('mode-summary').textContent = choices.length
        ? choices.map(choice => actionText(devices, choice)).join(', ') + '.' : `${modeOf(editing).name} doesn't change any devices.`;
}

function changeMode({ dataset, value }) {
    setChoice(devices, actionsFor, choices[dataset.part], dataset.field, value);
    renderEditor();
}

function typeMode({ dataset, value }) {
    if (value === '') return;
    setChoice(devices, actionsFor, choices[dataset.part], dataset.field, value);
    describe();
}

function addModeChoice() {
    choices.push(chooseNext(devices, choices));
    renderEditor();
}

function removeModeChoice({ dataset }) {
    choices.splice(dataset.index, 1);
    renderEditor();
}

async function saveMode() {
    if (findBadField(body)) return;
    try {
        ({ modes, current } = await send('PUT', `/api/home/modes/${editing}`, { actions: buildActions(devices, choices), choices }));
        renderBar();
        closeModes();
        toast(`Saved. Tap ${modeOf(editing).name} to use it.`, 'success');
    } catch (e) { toast(`Could not save it. ${e.message}`, 'error'); }
}

const editModes = () => openEditor(current || 'home');
const pickMode = ({ dataset }) => edit(dataset.mode);

function closeModes() { overlay.classList.remove('open'); }

registerActions({
    useMode, editModes, pickMode, changeMode, typeMode, addModeChoice, removeModeChoice, saveMode, closeModes,
});
