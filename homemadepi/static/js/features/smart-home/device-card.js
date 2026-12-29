/* The HTML for one device: its main control, warnings, readings, and settings behind a fold. */
import { escHtml, toggleHtml } from '../../core/html.js';
import { domainOf, entityIcon, isOn } from './entities.js';

const DEFAULT_TARGET = 20;
const NO_TOGGLE = ['climate', 'scene', 'vacuum'];
const BINARY_LABELS = {
    door: ['Open', 'Closed'], window: ['Open', 'Closed'], garage_door: ['Open', 'Closed'], opening: ['Open', 'Closed'],
    motion: ['Detected', 'Clear'], occupancy: ['Detected', 'Clear'], presence: ['Home', 'Away'],
    connectivity: ['Connected', 'Disconnected'],
};

const idOf = entity => `data-id="${escHtml(entity.entity_id)}"`;
const words = text => { const t = String(text).replace(/_/g, ' '); return t.charAt(0).toUpperCase() + t.slice(1); };

/* ── Text ────────────────────────────────────────────────────────────────────── */
function valueText({ state, attributes, entity_id }) {
    const domain = domainOf(entity_id), kind = attributes.device_class;
    if (domain === 'update') return 'Update available';
    if (domain === 'binary_sensor') return (BINARY_LABELS[kind] || ['Yes', 'No'])[state === 'on' ? 0 : 1];
    if (kind === 'timestamp' || domain === 'event') {
        return new Date(state).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' });
    }
    if (state.trim() === '' || isNaN(state)) return words(state);
    const unit = attributes.unit_of_measurement || '';
    return `${+Number(state).toFixed(1)}${/^[%°]/.test(unit) ? '' : ' '}${unit}`.trim();
}

export function statusText({ main, offline, area }) {
    if (offline) return 'Offline';
    if (!main || domainOf(main.entity_id) === 'scene') return area ? '' : 'No room set';
    const { mode } = main.attributes;
    return words(main.state) + (mode && isOn(main) ? ` · ${words(mode)}` : '');
}

/* ── Small controls ──────────────────────────────────────────────────────────── */
function dropdownHtml(options, selected, attributes) {
    return `<select class="dev-select" ${attributes}>${options.map(option =>
        `<option value="${escHtml(option)}" ${option === selected ? 'selected' : ''}>${escHtml(words(option))}</option>`).join('')}</select>`;
}

function sliderHtml({ min, max, step = 1, value, unit = '' }, attributes) {
    return `<div class="dev-slider"><input type="range" min="${min}" max="${max}" step="${step}" value="${escHtml(value)}"
        data-unit="${escHtml(unit)}" ${attributes}><span>${escHtml(value + unit)}</span></div>`;
}

const rowHtml = (label, control) => `<div class="dev-row"><span>${escHtml(label)}</span>${control}</div>`;

function targetHtml({ current, target, unit, action, attributes, step }) {
    const button = (delta, icon, name) => `<button class="dev-step" data-on-click="${action}" data-delta="${delta}" ${attributes}
        aria-label="${name}"><i class="fas ${icon}"></i></button>`;
    return `<div class="dev-target">
        <div><small>Now</small><strong>${current != null ? current + unit : '—'}</strong></div>
        <div><small>Target</small><div class="dev-stepper">
            ${button(-step, 'fa-minus', 'Lower')}
            <span class="dev-target-value" data-value="${escHtml(target ?? DEFAULT_TARGET)}">${target != null ? target + unit : '—'}</span>
            ${button(step, 'fa-plus', 'Raise')}
        </div></div>
    </div>`;
}

/* ── The main control ────────────────────────────────────────────────────────── */
function mainHtml(entity) {
    const { attributes } = entity;
    switch (domainOf(entity.entity_id)) {
        case 'climate':
            return targetHtml({ current: attributes.current_temperature, target: attributes.temperature, unit: '°',
                                action: 'adjustTemp', attributes: idOf(entity), step: 0.5 });
        case 'humidifier': {
            const locked = isOn(entity) ? '' : 'disabled title="Turn it on first"';   // it refuses changes while off
            const { min_humidity: min = 0, max_humidity: max = 100, available_modes: modes = [] } = attributes;
            return targetHtml({ current: attributes.current_humidity, target: attributes.humidity ?? min, unit: '%', step: 5,
                                action: 'adjustHumidity', attributes: `${idOf(entity)} data-min="${min}" data-max="${max}" ${locked}` })
                + (modes.length ? rowHtml('Mode', dropdownHtml(modes, attributes.mode,
                    `data-on-change="setHumidifierMode" aria-label="Mode" ${idOf(entity)} ${locked}`)) : '');
        }
        case 'light':
            return attributes.brightness == null ? '' : sliderHtml(
                { min: 1, max: 100, value: Math.round(attributes.brightness / 255 * 100), unit: '%' },
                `data-on-input="setBrightness" aria-label="Brightness" ${idOf(entity)}`);
        case 'scene':
            return `<button class="dev-button" data-on-click="activateScene" ${idOf(entity)}><i class="fas fa-play"></i> Activate</button>`;
        default:
            return '';
    }
}

export const toggleFor = (entity, label) =>
    toggleHtml(isOn(entity), `data-on-change="toggleHA" aria-label="${escHtml(label)}" ${idOf(entity)}`);

function settingHtml({ entity, domain, label }) {
    const { attributes, state } = entity, name = label || 'Power', aria = `aria-label="${escHtml(name)}"`;
    switch (domain) {
        case 'number': {
            const { min = 0, max = 100, step = 1, unit_of_measurement: unit = '' } = attributes;
            return rowHtml(name, sliderHtml({ min, max, step, value: +state, unit }, `data-on-input="setNumber" ${aria} ${idOf(entity)}`));
        }
        case 'select':
            return rowHtml(name, dropdownHtml(attributes.options || [], state, `data-on-change="chooseOption" ${aria} ${idOf(entity)}`));
        case 'button':
            return rowHtml(name, `<button class="dev-button" data-on-click="pressButton" ${idOf(entity)}>Run</button>`);
        default:
            return rowHtml(name, toggleFor(entity, name));
    }
}

export const canToggle = ({ main, offline }) => !!main && !offline && !NO_TOGGLE.includes(domainOf(main.entity_id));

/* ── The card ────────────────────────────────────────────────────────────────── */
export function deviceCardHtml(device, isOpen) {
    const { main, name, warnings, readings, settings, offline } = device;
    const icon = main ? entityIcon(main) : entityIcon((readings[0] || warnings[0] || settings[0])?.entity);
    const status = statusText(device);
    const settingRows = settings.map(settingHtml).join('');
    return `<article class="card dev-card ${main && isOn(main) ? 'on' : ''} ${offline ? 'offline' : ''}" data-card="${escHtml(device.id)}">
        <div class="dev-head">
            <div class="dev-icon"><i class="fas ${icon}"></i></div>
            <div class="dev-title"><h3>${escHtml(name)}</h3>${status ? `<small>${escHtml(status)}</small>` : ''}</div>
            ${canToggle(device) ? toggleFor(main, name) : ''}
        </div>
        ${warnings.map(({ label }) => `<div class="dev-warning"><i class="fas fa-triangle-exclamation"></i> ${escHtml(label || 'Needs attention')}</div>`).join('')}
        ${main && !offline ? mainHtml(main) : ''}
        ${readings.length ? `<div>${readings.map(({ entity, label }) =>
            rowHtml(label || 'Status', `<strong>${escHtml(valueText(entity))}</strong>`)).join('')}</div>` : ''}
        ${!settings.length || offline ? '' : main
            ? `<details class="dev-settings" data-device="${escHtml(device.id)}" ${isOpen ? 'open' : ''}><summary>Settings</summary>${settingRows}</details>`
            : `<div>${settingRows}</div>`}
    </article>`;
}
