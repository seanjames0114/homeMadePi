/* The Guest Passes page (admin only): make a QR code that opens chosen rooms for a while. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

const field = id => document.getElementById('pass-' + id);
const formatEnd = ts => new Date(ts * 1000).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export async function showGuestPasses() {
    loadPasses();
    const box = field('rooms');
    if (!box) return;
    try {
        const states = await api('/api/ha/states');
        const rooms = [...new Set(states.map(state => state.device?.area).filter(Boolean))].sort();
        const chosen = new Set(chosenRooms());
        box.innerHTML = rooms.map(room => `<label class="pass-room"><input type="checkbox" value="${escHtml(room)}" ${chosen.has(room) ? 'checked' : ''}> ${escHtml(room)}</label>`).join('')
            || 'Put your devices in rooms in Home Assistant first.';
    } catch (e) { box.textContent = 'Could not load your rooms: ' + e.message; }
}

const chosenRooms = () => [...document.querySelectorAll('#pass-rooms input:checked')].map(input => input.value);

async function loadPasses() {
    const list = field('list');
    try {
        const passes = await api('/api/passes');
        list.innerHTML = passes.map(pass => `<div class="dev-row"><div><strong style="text-align:left">${escHtml(pass.name)}</strong>
            <div>${pass.rooms.map(escHtml).join(', ')}${pass.doors ? ' · can open doors' : ''}<br>Ends ${formatEnd(pass.expires)}</div></div>
            <button class="dev-button" data-on-click="endPass" data-id="${escHtml(pass.id)}" data-name="${escHtml(pass.name)}">End now</button></div>`).join('')
            || '<p class="his-empty">Nobody has a pass right now.</p>';
    } catch (e) { list.textContent = 'Could not load the passes: ' + e.message; }
}

async function createPass(form, event) {
    event.preventDefault();
    try {
        const { link, qr } = await send('POST', '/api/passes', {
            name: field('name').value, rooms: chosenRooms(), hours: +field('hours').value, doors: field('doors').checked,
        });
        field('result').innerHTML = `<div class="pass-qr">${qr}</div>
            <p>Have them scan this while on your Wi-Fi. It is only shown once, and anyone who has it can use it.</p>
            <input type="text" readonly value="${escHtml(link)}" aria-label="Pass link">`;
        form.reset();
        loadPasses();
        field('result').scrollIntoView({ block: 'nearest' });
    } catch (e) { toast(e.message, 'error'); }
}

async function endPass({ dataset }) {
    if (!confirm(`End ${dataset.name}'s pass now?`)) return;
    try {
        await send('DELETE', '/api/passes/' + dataset.id);
        field('result').innerHTML = '';
        loadPasses();
    } catch (e) { toast('Could not end the pass: ' + e.message, 'error'); }
}

registerActions({ createPass, endPass });
