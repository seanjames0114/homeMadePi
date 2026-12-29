/* Choosing which tiles show on the Overview page, and their order. Saved in this browser. */
import { registerActions } from '../core/actions.js';
import { toggleHtml } from '../core/html.js';

const HIDDEN_KEY = 'overview_tiles', ORDER_KEY = 'overview_tile_order';

const TILES = [
    { id: 'devices',      name: 'Devices',       desc: 'Quick on and off',                        icon: 'fas fa-house-signal',        color: 'var(--grad-green)' },
    { id: 'weather',      name: 'Weather',       desc: 'Current conditions and forecast',         icon: 'fas fa-cloud-sun',           color: 'var(--grad-orange)' },
    { id: 'history',      name: 'What Happened', desc: 'Who changed what, with undo',             icon: 'fas fa-clock-rotate-left',   color: 'var(--grad-amber)' },
    { id: 'system',       name: 'Pi Health',     desc: 'CPU, memory, disk and temperature',       icon: 'fas fa-microchip',           color: 'var(--grad-green)' },
    { id: 'pihole',       name: 'Ad Blocker',    desc: 'Pi-hole statistics and on/off switch',    icon: 'fas fa-shield-halved',       color: 'var(--grad-clay)' },
    { id: 'ai-mini-chat', name: 'Quick Chat',    desc: 'Ask your home AI from the overview',      icon: 'fas fa-wand-magic-sparkles', color: 'var(--grad-amber)' },
    { id: 'quick-links',  name: 'Quick Links',   desc: 'Shortcuts to pages and sites',            icon: 'fas fa-bolt-lightning',      color: 'var(--grad-green)' },
];
const elementOf = id => document.querySelector(`[data-tile="${id}"]`);
const available = TILES.filter(tile => elementOf(tile.id));   // some need Home Assistant, an AI key or an admin

const overlay = document.getElementById('customizer-overlay');
const list = document.getElementById('customizer-list');

function load(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch { return fallback; }
}

function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch {}
}

const isOn = id => load(HIDDEN_KEY, {})[id] !== false;

/** The tiles in the chosen order. Tiles added in an update keep their usual place at the end. */
function ordered() {
    const order = load(ORDER_KEY, []);
    const place = tile => order.includes(tile.id) ? order.indexOf(tile.id) : order.length + TILES.indexOf(tile);
    return [...available].sort((a, b) => place(a) - place(b));
}

export function applyTiles() {
    const grid = document.getElementById('overview-grid');
    for (const { id } of ordered()) {
        const el = elementOf(id);
        el.style.display = isOn(id) ? '' : 'none';
        grid.append(el);
    }
}

function toggleTile(input) {
    save(HIDDEN_KEY, { ...load(HIDDEN_KEY, {}), [input.dataset.id]: input.checked });
    applyTiles();
}

/* ── The sheet ───────────────────────────────────────────────────────────────── */
function renderList() {
    const tiles = ordered();
    list.innerHTML = tiles.map(({ id, name, desc, icon, color }, i) => `
        <div class="customizer-row" data-row="${id}">
            <span class="customizer-grip" title="Drag to move"><i class="fas fa-grip-vertical"></i></span>
            <div class="customizer-row-icon" style="background:${color}"><i class="${icon}"></i></div>
            <div class="customizer-row-info">
                <div class="customizer-row-name">${name}</div>
                <div class="customizer-row-desc">${desc}</div>
            </div>
            <button class="customizer-move" data-on-click="moveTile" data-id="${id}" data-step="-1" aria-label="Move ${name} up" ${i ? '' : 'disabled'}><i class="fas fa-chevron-up"></i></button>
            <button class="customizer-move" data-on-click="moveTile" data-id="${id}" data-step="1" aria-label="Move ${name} down" ${i < tiles.length - 1 ? '' : 'disabled'}><i class="fas fa-chevron-down"></i></button>
            ${toggleHtml(isOn(id), `data-on-change="toggleTile" data-id="${id}" aria-label="Show ${name}"`)}
        </div>`).join('');
}

function moveTile({ dataset: { id, step } }) {
    const ids = ordered().map(tile => tile.id), from = ids.indexOf(id), to = from + +step;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    save(ORDER_KEY, ids);
    applyTiles();
    renderList();
    const button = list.querySelector(`[data-row="${id}"] [data-step="${step}"]`);
    (button.disabled ? list.querySelector(`[data-row="${id}"] [data-step="${-step}"]`) : button).focus();
}

// Dragging by the grip. Pointer events cover mouse and touch.
list.addEventListener('pointerdown', event => {
    const grip = event.target.closest('.customizer-grip');
    if (!grip) return;
    event.preventDefault();
    const row = grip.closest('.customizer-row');
    row.classList.add('dragging');
    const move = ({ clientY }) => {
        const before = [...list.children].find(other => {
            if (other === row) return false;
            const { top, height } = other.getBoundingClientRect();
            return clientY < top + height / 2;
        });
        if ((before || null) !== row.nextElementSibling) list.insertBefore(row, before || null);
    };
    const stop = () => {
        document.removeEventListener('pointermove', move);
        document.removeEventListener('pointerup', stop);
        document.removeEventListener('pointercancel', stop);
        save(ORDER_KEY, [...list.children].map(other => other.dataset.row));
        applyTiles();
        renderList();
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', stop);
    document.addEventListener('pointercancel', stop);
});

function openTileCustomizer() {
    renderList();
    overlay.classList.add('open');
}

function closeTileCustomizer() {
    overlay.classList.remove('open');
}

overlay.addEventListener('click', event => { if (event.target === overlay) closeTileCustomizer(); });

registerActions({ openTileCustomizer, closeTileCustomizer, toggleTile, moveTile });
