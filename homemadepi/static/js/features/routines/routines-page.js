/* The Routines page: a list of Home Assistant automations. */
import { registerActions } from '../../core/actions.js';
import { api, send } from '../../core/api.js';
import { config } from '../../core/config.js';
import { escHtml, setText, toggleHtml } from '../../core/html.js';
import { toast } from '../../core/toast.js';
import { openSuggestion, startRoutineBuilder } from './routine-builder.js';

const noteHtml = html => `<div class="routines-loading">${html}</div>`;

export async function fetchRoutines() {
    const list = document.getElementById('routines-list');
    if (!list) return;   // the page shows setup steps instead
    showSuggestions();
    try {
        const routines = await api('/api/ha/automations');
        const count = routines.length;
        setText('routines-count', count === 0 ? 'No routines yet' : `${count} routine${count === 1 ? '' : 's'}`);
        list.innerHTML = routines.map(routineHtml).join('')
            || noteHtml('Routines turn things on and off for you.<br>Make one with the button above.');
    } catch { list.innerHTML = noteHtml('Could not load routines — is Home Assistant running?'); }
}

/* ── Suggestions, from things people already do at the same time most days ────── */
const DOES = { on: 'turn on', off: 'turn off', locked: 'lock' };
let suggestions = [];

async function showSuggestions() {
    if (!config.isAdmin) return;
    try { suggestions = await api('/api/home/suggestions'); } catch { return; }   // nice to have, so not worth an error
    document.getElementById('routine-suggestions').innerHTML = suggestions.map(({ name, state, at, days, days_done: done, days_total: total }, i) => {
        const time = new Date(`2000-01-01T${at}`).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
        return `<div class="suggestion"><strong>You ${DOES[state]} ${escHtml(name)} around ${time} most ${days.length === 5 ? 'weekdays' : 'days'}</strong>
            ${done} of the last ${total} days. Want it to happen on its own?
            <div class="suggestion-buttons"><button class="btn" data-on-click="takeSuggestion" data-index="${i}">Make it a routine</button>
            <button class="dev-button" data-on-click="dismissSuggestion" data-index="${i}">No thanks</button></div></div>`;
    }).join('');
}

async function dismissSuggestion({ dataset }) {
    await send('POST', '/api/home/suggestions/dismiss', { key: suggestions[dataset.index].key }).catch(() => {});
    showSuggestions();
}

let taken = null;   // the suggestion being made into a routine

function takeSuggestion({ dataset }) {
    taken = suggestions[dataset.index];
    openSuggestion(taken);
}

async function afterSaving() {
    const used = taken;
    if (used) await send('POST', '/api/home/suggestions/dismiss', { key: used.key }).catch(() => {});
    fetchRoutines();
}

/* ── The list ────────────────────────────────────────────────────────────────── */
function routineHtml(routine) {
    const on = routine.state === 'on', id = escHtml(routine.entity_id), name = escHtml(routine.name);
    const lastRun = routine.last_triggered
        ? 'Last ran ' + new Date(routine.last_triggered).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
        : 'Has not run yet';
    return `<div class="routine-card">
        <div class="routine-icon ${on ? '' : 'off'}"><i class="fas fa-bolt"></i></div>
        <div class="routine-info">
            <div class="routine-name">${name}</div>
            <div class="routine-meta">${lastRun}</div>
        </div>
        <div class="routine-actions">
            <button class="routine-button" data-on-click="runRoutine" data-id="${id}" title="Run now" aria-label="Run ${name} now"><i class="fas fa-play"></i></button>
            ${routine.can_edit ? `<button class="routine-button" data-on-click="editRoutine" data-id="${escHtml(routine.id)}" title="Edit" aria-label="Edit ${name}"><i class="fas fa-pen"></i></button>` : ''}
            ${routine.id ? `<button class="routine-button routine-delete" data-on-click="deleteRoutine" data-id="${escHtml(routine.id)}" data-name="${name}" title="Delete" aria-label="Delete ${name}"><i class="fas fa-trash"></i></button>` : ''}
            ${toggleHtml(on, `data-on-change="toggleRoutine" data-id="${id}" aria-label="${name}"`)}
        </div>
    </div>`;
}

async function runRoutine({ dataset }) {
    try {
        await send('POST', '/api/ha/service', { domain: 'automation', service: 'trigger', data: { entity_id: dataset.id } });
        toast('Routine started', 'success');
        setTimeout(fetchRoutines, 1000);
    } catch (e) { toast(e.message, 'error'); }
}

async function toggleRoutine({ dataset }) {
    try {
        await send('POST', '/api/ha/automations/toggle', { entity_id: dataset.id });
        toast('Routine updated', 'success');
    } catch { toast('Could not change the routine', 'error'); }
    fetchRoutines();
}

async function deleteRoutine({ dataset }) {
    if (!confirm(`Delete routine "${dataset.name}"?`)) return;
    try {
        await send('POST', '/api/ha/automations/delete', { automation_id: dataset.id });
        toast('Routine deleted', 'success');
        fetchRoutines();
    } catch { toast('Could not delete routine', 'error'); }
}

startRoutineBuilder({ onSaved: afterSaving, onClosed: () => { taken = null; } });
registerActions({ takeSuggestion, dismissSuggestion, runRoutine, toggleRoutine, deleteRoutine });
