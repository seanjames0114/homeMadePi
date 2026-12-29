/* The "New routine" sheet: pick when it runs and what it does. Every choice comes from the devices
   in this home, and the sentence at the bottom always says what the routine will do. */
import { registerActions } from '../../core/actions.js';
import { api, send } from '../../core/api.js';
import { errorHtml, escHtml, loadingHtml } from '../../core/html.js';
import { toast } from '../../core/toast.js';
import { actionText, buildActions, choiceHtml, choose, chooseNext, deviceOf, findBadField, optionHtml, optionOf, setChoice, usable } from './choice-fields.js';
import { actionsFor, ideasFor, listDevices, startsFor } from './routine-options.js';

const DAYS = [['mon', 'Mon'], ['tue', 'Tue'], ['wed', 'Wed'], ['thu', 'Thu'], ['fri', 'Fri'], ['sat', 'Sat'], ['sun', 'Sun']];
const WEEKDAYS = 'mon,tue,wed,thu,fri', WEEKEND = 'sat,sun';
const KINDS = [['time', 'fa-clock', 'At a time'], ['sun', 'fa-sun', 'Sunrise or sunset'], ['device', 'fa-bolt', 'When a device…']];
const OFFSETS = [['-01:00:00', '1 hour before'], ['-00:30:00', '30 minutes before'], ['', 'Right at'], ['00:30:00', '30 minutes after'], ['01:00:00', '1 hour after']];
const FIELDS = { change: 'changeRoutine', type: 'typeRoutine' };

const byId = id => document.getElementById(id);
const overlay = byId('routine-overlay'), body = byId('routine-body');
let onSaved = () => {}, onClosed = () => {};
let devices = [], ideas = [];
let draft = null;
let editingId = null;   // the routine being edited, or null for a new one

/* ── Starting point ──────────────────────────────────────────────────────────── */
/** A new routine, or one filled in from an idea, a suggestion or a saved routine. */
function newDraft(from) {
    const start = usable(devices, startsFor)[0], target = usable(devices, actionsFor)[0];
    const when = { kind: 'time', at: '07:00', event: 'sunset', offset: '', days: DAYS.map(([id]) => id), ...(start && choose(devices, startsFor, start.id)) };
    draft = { name: '', actions: target ? [choose(devices, actionsFor, target.id)] : [], when };
    if (!from) return;
    const actions = from.actions.map(({ device, option, level }) => choose(devices, actionsFor, device, option, level));
    const { device, option, level, ...timing } = from.when;
    const trigger = device && choose(devices, startsFor, device, option, level);
    draft.name = from.name;
    draft.actions = actions.some(Boolean) ? actions.filter(Boolean) : draft.actions;
    Object.assign(when, timing, trigger);
    const isTriggerGone = timing.kind === 'device' && !trigger;
    if (isTriggerGone) when.kind = 'time';
    if (isTriggerGone || actions.includes(null)) toast('A device in this routine is gone, so check it before saving.', 'error', 8000);
}

/** A suggestion names an entity; the form works with devices. */
function fromSuggestion({ entity_id: entity, service, at, days }) {
    const device = devices.find(({ main }) => main?.entity_id === entity);
    return device && { name: '', when: { kind: 'time', at, days }, actions: [{ device: device.id, option: `${entity}>${service}` }] };
}

/* ── In words ────────────────────────────────────────────────────────────────── */
const timeText = at => new Date(`2000-01-01T${at}`).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

function daysText({ kind, days }) {
    const chosen = days.join();
    if (kind === 'device' || days.length === 7) return '';
    if (chosen === WEEKDAYS) return ' on weekdays';
    if (chosen === WEEKEND) return ' on weekends';
    return ' on ' + DAYS.filter(([id]) => days.includes(id)).map(([, name]) => name).join(', ');
}

function whenText(when) {
    if (when.kind === 'time') return `at ${timeText(when.at)}`;
    if (when.kind === 'sun') return `${OFFSETS.find(([id]) => id === when.offset)[1].toLowerCase().replace('right ', '')} ${when.event}`;
    const { text, level } = optionOf(devices, when, startsFor);
    return `when ${deviceOf(devices, when).name} ${text}${level ? ` ${when.level}${level.unit}` : ''}`;
}

const lowerFirst = text => text.charAt(0).toLowerCase() + text.slice(1);
const listText = items => items.length < 2 ? items.join() : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`;

function suggestedName() {
    const [first, ...rest] = draft.actions.map(action => actionText(devices, action));
    return `${first}${rest.length ? ` and ${rest.length} more` : ''} ${whenText(draft.when)}`;
}

/* ── Drawing ─────────────────────────────────────────────────────────────────── */
const chipHtml = (active, action, attributes, content) =>
    `<button class="domain-chip ${active ? 'active' : ''}" aria-pressed="${active}" data-on-click="${action}" ${attributes}>${content}</button>`;

function whenHtml({ kind, at, event, offset, days, ...choice }) {
    const fields = {
        time: () => `<input type="time" class="dev-select" aria-label="Time" value="${at}" data-on-input="typeRoutine" data-field="at" data-part="when" required>`,
        sun: () => `<select class="dev-select" aria-label="How long before or after" data-on-change="changeRoutine" data-field="offset" data-part="when">${OFFSETS.map(([id, text]) => optionHtml(id, text, offset)).join('')}</select>
            <select class="dev-select" aria-label="Sunrise or sunset" data-on-change="changeRoutine" data-field="event" data-part="when">${optionHtml('sunrise', 'Sunrise', event)}${optionHtml('sunset', 'Sunset', event)}</select>`,
        device: () => choiceHtml(devices, choice, startsFor, { ...FIELDS, part: 'when' }),
    };
    return `<div class="domain-chips">${KINDS.filter(([id]) => id !== 'device' || usable(devices, startsFor).length).map(([id, icon, text]) =>
            chipHtml(id === kind, 'pickRoutineStart', `data-kind="${id}"`, `<i class="fas ${icon}"></i> ${text}`)).join('')}</div>
        <div class="rb-fields">${fields[kind]()}</div>
        ${kind === 'device' ? '' : `<div class="domain-chips rb-days">${DAYS.map(([id, name]) => chipHtml(days.includes(id), 'toggleRoutineDay', `data-day="${id}"`, name)).join('')}</div>`}`;
}

function render() {
    if (!draft.actions.length) {
        body.innerHTML = '<p class="rb-note">There are no devices to control yet. Add them in Home Assistant first.</p>';
        return;
    }
    body.innerHTML = `
        ${ideas.length && !editingId ? `<h3>Start from an idea</h3><div class="domain-chips">${ideas.map(({ icon, name }, i) =>
            `<button class="domain-chip" data-on-click="useRoutineIdea" data-index="${i}"><i class="fas ${icon}"></i> ${escHtml(name)}</button>`).join('')}</div>` : ''}
        <h3>When</h3>${whenHtml(draft.when)}
        <h3>Do this</h3>
        ${draft.actions.map((action, i) => `<div class="rb-fields">${choiceHtml(devices, action, actionsFor, { ...FIELDS, part: i })}
            ${draft.actions.length > 1 ? `<button class="rb-remove" data-on-click="removeRoutineAction" data-index="${i}" aria-label="Remove"><i class="fas fa-xmark"></i></button>` : ''}</div>`).join('')}
        <button class="dev-button" data-on-click="addRoutineAction"><i class="fas fa-plus"></i> Add another device</button>
        <h3><label for="routine-name">Name</label></h3>
        <input type="text" id="routine-name" class="dev-select" autocomplete="off" data-on-input="nameRoutine" value="${escHtml(draft.name)}">
        <p class="rb-summary" id="routine-summary" aria-live="polite"></p>
        <button class="btn rb-save" data-on-click="saveRoutine">Save routine</button>`;
    describe();
}

function describe() {
    const { when, actions } = draft;
    const start = whenText(when);
    byId('routine-summary').textContent = `${start.charAt(0).toUpperCase()}${start.slice(1)}${daysText(when)}, ${listText(actions.map(action => lowerFirst(actionText(devices, action))))}.`;
    byId('routine-name').placeholder = suggestedName();
}

/* ── Changing it ─────────────────────────────────────────────────────────────── */
function setField({ dataset: { part, field }, value }) {
    const isWhen = part === 'when';
    setChoice(devices, isWhen ? startsFor : actionsFor, isWhen ? draft.when : draft.actions[part], field, value);
}

function changeRoutine(menu) {
    setField(menu);
    render();
}

function typeRoutine(input) {   // without redrawing, so the keyboard stays open
    if (input.value === '') return;
    setField(input);
    describe();
}

function nameRoutine(input) { draft.name = input.value; }

function pickRoutineStart({ dataset }) {
    draft.when.kind = dataset.kind;
    render();
}

function toggleRoutineDay({ dataset: { day } }) {
    const { when } = draft, on = when.days.includes(day);
    if (on && when.days.length === 1) return;   // it has to run on some day
    when.days = DAYS.map(([id]) => id).filter(id => id === day ? !on : when.days.includes(id));
    render();
}

function addRoutineAction() {
    draft.actions.push(chooseNext(devices, draft.actions));
    render();
}

function removeRoutineAction({ dataset }) {
    draft.actions.splice(dataset.index, 1);
    render();
}

function useRoutineIdea({ dataset }) {
    newDraft(ideas[dataset.index]);
    render();
}

/* ── Saving ──────────────────────────────────────────────────────────────────── */
function toHomeAssistant({ name, when, actions }) {
    const triggers = {
        time: () => ({ trigger: 'time', at: when.at.length === 5 ? when.at + ':00' : when.at }),
        sun: () => ({ trigger: 'sun', event: when.event, ...(when.offset && { offset: when.offset }) }),
        device: () => optionOf(devices, when, startsFor).build(+when.level),
    };
    return {
        name: name.trim() || suggestedName(),
        trigger: [triggers[when.kind]()],
        condition: when.kind === 'device' || when.days.length === 7 ? [] : [{ condition: 'time', weekday: when.days }],
        action: buildActions(devices, actions),
        draft,
        ...(editingId && { id: editingId }),
    };
}

async function saveRoutine(button) {
    if (findBadField(body)) return;
    const routine = toHomeAssistant(draft);
    button.disabled = true;
    try {
        await send('POST', '/api/ha/automations/create', routine);
        toast('Routine saved', 'success');
        onSaved();
        closeRoutineBuilder();
    } catch (e) { toast(`Could not save it. ${e.message}`, 'error', 8000); }
    finally { button.disabled = false; }
}

/** `getStart` returns what to fill in, once the devices are known. */
async function open(title, getStart) {
    byId('routine-title').textContent = title;
    body.innerHTML = loadingHtml('Finding your devices…');
    overlay.classList.add('open');
    try {
        devices = listDevices(await api('/api/ha/states'));
        ideas = ideasFor(devices);
        newDraft(await getStart());
        render();
    } catch (e) { body.innerHTML = errorHtml(e.message); }
}

function openRoutineBuilder() {
    editingId = null;
    open('New routine', () => null);
}

function editRoutine({ dataset }) {
    editingId = dataset.id;
    open('Edit routine', () => api('/api/ha/automations/' + dataset.id));
}

export function openSuggestion(suggestion) {
    editingId = null;
    open('New routine', () => fromSuggestion(suggestion));
}

function closeRoutineBuilder() {
    overlay.classList.remove('open');
    onClosed();
}

export function startRoutineBuilder(options) {
    ({ onSaved, onClosed } = options);
    registerActions({
        openRoutineBuilder, editRoutine, closeRoutineBuilder, changeRoutine, typeRoutine, nameRoutine, pickRoutineStart, toggleRoutineDay,
        addRoutineAction, removeRoutineAction, useRoutineIdea, saveRoutine,
    });
}
