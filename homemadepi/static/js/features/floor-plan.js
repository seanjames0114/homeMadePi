/* The Floor Plan page: every room in Home Assistant with its devices. Tapping a device opens its switch.
   Rooms line up on their own until someone arranges them to match the real home. The layout is shared
   by every screen in the house. */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { config } from '../core/config.js';
import { escHtml } from '../core/html.js';
import { isPageActive } from '../core/router.js';
import { toast } from '../core/toast.js';
import { openDevice } from './devices-tile.js';
import { canToggle, statusText, toggleFor } from './smart-home/device-card.js';
import { groupDevices } from './smart-home/device-groups.js';
import { DEVICES_CHANGED } from './smart-home/devices.js';
import { domainOf, entityIcon, isOn } from './smart-home/entities.js';

const NO_ROOM = 'No room set';
const REFRESH_MS = 30000;
const COLUMNS = 12, MAX_ROWS = 100, MIN_SIZE = 3;   // the layout is a grid, 12 squares wide
const NEW_ROOM = { w: 6, h: 4 };
const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

const plan = document.getElementById('floor-plan');   // missing until Home Assistant is connected
const overlay = document.getElementById('fp-overlay');
let devices = [], layout = {};
let boxes = null;   // the rooms' places while they are being arranged
let selected = null;   // the id of the device whose sheet is open

export async function fetchFloorPlan() {
    if (!plan) return;
    try {
        const [states, saved] = await Promise.all([api('/api/ha/states'), api('/api/home/floor-plan')]);
        if (!Array.isArray(states)) throw new Error('Home Assistant is not connected.');
        devices = groupDevices(states).filter(({ main }) => !main || domainOf(main.entity_id) !== 'scene');
        if (!boxes) {
            layout = saved;
            renderPlan();
        }
        renderSheet();
    } catch (e) {
        if (!boxes) plan.innerHTML = `<p class="fp-message">Could not load your devices. ${escHtml(e.message)}</p>`;
    }
}

/* ── Drawing ─────────────────────────────────────────────────────────────────── */
function getRooms() {
    const rooms = {};
    for (const device of devices) (rooms[device.area || NO_ROOM] ??= []).push(device);
    return Object.entries(rooms).sort(([a], [b]) => (a === NO_ROOM) - (b === NO_ROOM) || a.localeCompare(b));
}

const placeText = ({ x, y, w, h }) => `grid-area:${y + 1} / ${x + 1} / span ${h} / span ${w}`;

function renderPlan() {
    const rooms = getRooms(), isArranged = boxes || Object.keys(layout).length > 0;
    const places = boxes || (isArranged ? placeRooms(rooms.map(([name]) => name)) : {});
    plan.classList.toggle('arranged', !!isArranged);
    plan.classList.toggle('arranging', !!boxes);
    plan.innerHTML = rooms.map(([name, inside]) => `<section class="fp-room" data-room="${escHtml(name)}" style="${isArranged ? placeText(places[name]) : `flex-grow:${1 + inside.length}`}">
        <h2>${boxes ? `<button class="fp-grip" aria-label="Move ${escHtml(name)}. Drag, or use the arrow keys."><i class="fas fa-up-down-left-right"></i></button>` : ''}<span>${escHtml(name)}</span></h2>
        <div class="fp-devices" ${boxes ? 'inert' : ''}>${inside.map(deviceHtml).join('')}</div>
        ${boxes ? `<button class="fp-corner" aria-label="Resize ${escHtml(name)}. Drag, or use the arrow keys."><i class="fas fa-up-right-and-down-left-from-center"></i></button>` : ''}</section>`).join('')
        || '<p class="fp-message">No devices yet. Add them in Home Assistant and they appear here.</p>';
    document.getElementById('fp-tools').innerHTML = !config.isAdmin || !rooms.length ? '' : boxes
        ? `<button class="dev-button" data-on-click="resetFloorPlan">Line up for me</button><button class="dev-button" data-on-click="cancelFloorPlan">Cancel</button><button class="btn" data-on-click="saveFloorPlan">Save</button>`
        : '<button class="dev-button" data-on-click="arrangeFloorPlan"><i class="fas fa-ruler-combined"></i> Arrange rooms</button>';
    document.getElementById('fp-hint').textContent = boxes ? 'Drag a room by its arrows, and its corner to resize it.' : 'Tap a device to control it.';
}

const warningHtml = text => `<div class="dev-warning"><i class="fas fa-triangle-exclamation"></i> ${escHtml(text)}</div>`;
const stateText = device => device.main || device.offline ? statusText(device) : '';

function deviceHtml(device) {
    const { id, name, main, offline, warnings, readings, settings } = device;
    const icon = entityIcon(main || (readings[0] || warnings[0] || settings[0])?.entity);
    const status = [stateText(device), warnings[0]?.label].filter(Boolean).join(' · ');
    const isTrouble = warnings.length || offline;
    return `<button class="fp-device ${main && isOn(main) ? 'on' : ''} ${offline ? 'offline' : ''} ${isTrouble ? 'trouble' : ''}" data-on-click="openFloorDevice" data-id="${escHtml(id)}" title="${escHtml(name)}"
        aria-label="${escHtml(`${name}, ${status}`)}">
        <span class="dev-icon"><i class="fas ${icon}"></i></span>
        <span class="fp-text"><strong>${escHtml(name)}</strong><small class="${isTrouble ? 'fp-warning' : ''}">${escHtml(status)}</small></span>
    </button>`;
}

/* ── Arranging ───────────────────────────────────────────────────────────────── */
const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Every room's place. New rooms, and any that would cover another, go in the first free spot. */
function placeRooms(names) {
    const places = {}, isFree = box => !Object.values(places).some(other => overlaps(box, other));
    for (const name of names) if (layout[name] && isFree(layout[name])) places[name] = { ...layout[name] };
    for (const name of names) {
        for (let y = 0; !places[name]; y++) {
            const x = [0, COLUMNS - NEW_ROOM.w].find(left => isFree({ x: left, y, ...NEW_ROOM }));
            if (x !== undefined) places[name] = { x, y, ...NEW_ROOM };
        }
    }
    return places;
}

/** Move or resize a room, unless it would leave the plan or cover another room. */
function tryPlace(name, box) {
    const fits = box.w >= MIN_SIZE && box.h >= MIN_SIZE && box.x >= 0 && box.y >= 0 && box.x + box.w <= COLUMNS && box.y + box.h <= MAX_ROWS;
    if (!fits || Object.entries(boxes).some(([other, taken]) => other !== name && overlaps(box, taken))) return;
    boxes[name] = box;
    plan.querySelector(`[data-room="${CSS.escape(name)}"]`).style.cssText = placeText(box);
}

const changed = (box, isResize, dx, dy) => isResize ? { ...box, w: box.w + dx, h: box.h + dy } : { ...box, x: box.x + dx, y: box.y + dy };

function startDrag(event) {
    const handle = event.target.closest('.fp-grip, .fp-corner');
    if (!handle || !boxes) return;
    event.preventDefault();
    handle.focus();
    const room = handle.closest('.fp-room'), name = room.dataset.room, start = boxes[name];
    const isResize = handle.classList.contains('fp-corner'), { clientX, clientY } = event;
    const square = { width: room.offsetWidth / start.w, height: room.offsetHeight / start.h };
    room.classList.add('dragging');
    const move = ({ clientX: x, clientY: y }) => {
        if (boxes) tryPlace(name, changed(start, isResize, Math.round((x - clientX) / square.width), Math.round((y - clientY) / square.height)));
    };
    const stop = () => {
        room.classList.remove('dragging');
        document.removeEventListener('pointermove', move);
        document.removeEventListener('pointerup', stop);
        document.removeEventListener('pointercancel', stop);
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', stop);
    document.addEventListener('pointercancel', stop);
}

function moveWithKeys(event) {
    const handle = event.target.closest('.fp-grip, .fp-corner'), step = ARROWS[event.key];
    if (!handle || !step || !boxes) return;
    event.preventDefault();
    const name = handle.closest('.fp-room').dataset.room;
    tryPlace(name, changed(boxes[name], handle.classList.contains('fp-corner'), ...step));
}

function arrangeFloorPlan() {
    boxes = placeRooms(getRooms().map(([name]) => name));
    renderPlan();
}

function cancelFloorPlan() {
    boxes = null;
    renderPlan();
}

async function store(next) {
    try {
        await send('PUT', '/api/home/floor-plan', next);
        layout = next;
        cancelFloorPlan();
        toast('Floor plan saved', 'success');
    } catch (e) { toast(`Could not save it. ${e.message}`, 'error'); }
}

const saveFloorPlan = () => store({ ...layout, ...boxes });
const resetFloorPlan = () => store({});

/* ── One device ──────────────────────────────────────────────────────────────── */
function renderSheet() {
    const device = devices.find(({ id }) => id === selected);
    overlay.classList.toggle('open', !!device);
    if (!device) return;
    document.getElementById('fp-name').textContent = device.name;
    document.getElementById('fp-details').innerHTML = `
        <div class="dev-row"><span>${escHtml([device.area, stateText(device)].filter(Boolean).join(' · '))}</span>
            ${canToggle(device) ? toggleFor(device.main, device.name) : ''}</div>
        ${device.offline ? warningHtml('Not responding. Check that it is plugged in and on Wi-Fi.') : ''}
        ${device.warnings.map(({ label }) => warningHtml(label || 'Needs attention')).join('')}
        <button class="tile-more" data-on-click="openFloorControls" data-id="${escHtml(device.id)}">All controls</button>`;
}

function openFloorDevice({ dataset }) {
    selected = dataset.id;
    renderSheet();
}

function closeFloorDevice() {
    selected = null;
    renderSheet();
}

function openFloorControls(button) {
    closeFloorDevice();
    openDevice(button);
}

if (plan) {
    const refresh = () => { if (!document.hidden && isPageActive('floorplan')) fetchFloorPlan(); };
    setInterval(refresh, REFRESH_MS);
    document.addEventListener(DEVICES_CHANGED, refresh);
    document.addEventListener('visibilitychange', refresh);   // phones pause pages in the background
    overlay.addEventListener('click', event => { if (event.target === overlay) closeFloorDevice(); });
    plan.addEventListener('pointerdown', startDrag);
    plan.addEventListener('keydown', moveWithKeys);
}

registerActions({
    fetchFloorPlan, openFloorDevice, closeFloorDevice, openFloorControls, arrangeFloorPlan, cancelFloorPlan,
    saveFloorPlan, resetFloorPlan,
});
