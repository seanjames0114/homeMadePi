/* The "What happened" tile: who or what changed something, with Undo. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';
import { devicesChanged } from './smart-home/devices.js';

const SHORT_LENGTH = 5;

let changes = [];
let showAll = false;

const formatTime = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

function rowHtml({ id, ts, name, text, who, source, can_undo, undone, careful }) {
    const by = [who, source === 'Dashboard' || source === 'Guest pass' ? '' : source, undone ? 'Undone' : ''].filter(Boolean);
    return `<div class="his-row ${undone ? 'undone' : ''}">
        <time>${formatTime(ts)}</time>
        <div><strong>${escHtml(name)}</strong> ${escHtml(text.charAt(0).toLowerCase() + text.slice(1))}<small>${by.map(escHtml).join(' · ')}</small></div>
        ${can_undo ? `<button class="dev-button" data-on-click="undoChange" data-id="${escHtml(id)}" data-name="${escHtml(name)}" ${careful ? 'data-careful="1"' : ''}>Undo</button>` : ''}
    </div>`;
}

function render() {
    const box = document.getElementById('history-content');
    if (!changes.length) {
        box.innerHTML = '<p class="his-empty">Nothing has changed in the last 24 hours.</p>';
        return;
    }
    box.innerHTML = changes.slice(0, showAll ? undefined : SHORT_LENGTH).map(rowHtml).join('')
        + (changes.length > SHORT_LENGTH ? `<button class="tile-more" data-on-click="toggleHistoryLength">${showAll ? 'Show less' : `Show all ${changes.length}`}</button>` : '');
}

export async function fetchHistory() {
    const box = document.getElementById('history-content');
    if (!box) return;   // only admins with Home Assistant have this tile
    try {
        changes = await api('/api/history');
        render();
    } catch (e) { box.innerHTML = `<p class="his-empty">Could not load the history: ${escHtml(e.message)}</p>`; }
}

async function undoChange(button) {
    const { id, name, careful } = button.dataset;
    if (careful && !confirm(`Undo the change to ${name}? This can lock, unlock, open or close it.`)) return;
    button.disabled = true;
    try {
        const { message } = await send('POST', `/api/history/${id}/undo`, {});
        toast(message, 'success');
        devicesChanged();
    } catch (e) {
        toast('Could not undo: ' + e.message, 'error');
        fetchHistory();
    }
}

function toggleHistoryLength() {
    showAll = !showAll;
    render();
}

registerActions({ undoChange, toggleHistoryLength });
