/* Picking a device and what happens with it. Used by routines and by Home, Away and Night.
   A choice is { device, option, level }. `find` is startsFor or actionsFor from routine-options.js. */
import { escHtml } from '../../core/html.js';
import { actionsFor } from './routine-options.js';

const NO_ROOM = 'No room set';

export const deviceOf = (devices, { device }) => devices.find(({ id }) => id === device);
export const usable = (devices, find) => devices.filter(device => find(device).length);

export function optionOf(devices, choice, find) {
    const device = deviceOf(devices, choice);
    return device && find(device).find(({ id }) => id === choice.option);
}

/** Choose a device's first option, or the given one, with a sensible number to start from. Null if the device is gone. */
export function choose(devices, find, device, option, level) {
    const options = find(deviceOf(devices, { device }) || { entities: [], settings: [] });
    const found = options.find(({ id }) => id === option) || (option ? null : options[0]);
    return found ? { device, option: found.id, level: level ?? found.level?.value } : null;
}

/** The first device that isn't used yet. */
export function chooseNext(devices, choices) {
    const used = choices.map(({ device }) => device), all = usable(devices, actionsFor);
    return choose(devices, actionsFor, (all.find(({ id }) => !used.includes(id)) || all[0]).id);
}

/** "Turn on Lamp" or "Set the brightness of Lamp to 50%". */
export function actionText(devices, choice) {
    const { text, level } = optionOf(devices, choice, actionsFor);
    return `${text} ${deviceOf(devices, choice).name}${level ? ` to ${choice.level}${level.unit}` : ''}`;
}

export const buildActions = (devices, choices) =>
    choices.flatMap(choice => optionOf(devices, choice, actionsFor).build(+choice.level));

/** Apply a menu or number to the choice it belongs to. */
export function setChoice(devices, find, choice, field, value) {
    if (field === 'device') Object.assign(choice, choose(devices, find, value));
    else if (field === 'option') Object.assign(choice, choose(devices, find, choice.device, value));
    else choice[field] = value;
}

export const optionHtml = (value, text, chosen) =>
    `<option value="${escHtml(value)}" ${value === chosen ? 'selected' : ''}>${escHtml(text)}</option>`;

/** A device menu grouped by room, what it does, and a number if that needs one. */
export function choiceHtml(devices, choice, find, { change, type, part }) {
    const rooms = {}, common = `data-part="${part}"`;
    for (const device of usable(devices, find)) (rooms[device.area || NO_ROOM] ??= []).push(device);
    const groups = Object.keys(rooms).sort().map(room =>
        `<optgroup label="${escHtml(room)}">${rooms[room].map(({ id, name }) => optionHtml(id, name, choice.device)).join('')}</optgroup>`).join('');
    const { level } = optionOf(devices, choice, find);
    return `<select class="dev-select" aria-label="Device" data-on-change="${change}" data-field="device" ${common}>${groups}</select>
        <select class="dev-select" aria-label="What happens" data-on-change="${change}" data-field="option" ${common}>
            ${find(deviceOf(devices, choice)).map(({ id, text }) => optionHtml(id, text.charAt(0).toUpperCase() + text.slice(1).replace(/ of$/, ''), choice.option)).join('')}</select>
        ${level ? `<label class="rb-level"><input type="number" inputmode="decimal" aria-label="Level" value="${escHtml(choice.level)}" min="${level.min ?? ''}" max="${level.max ?? ''}" step="any" required
            data-on-input="${type}" data-field="level" ${common}> ${escHtml(level.unit)}</label>` : ''}`;
}

/** The first field that isn't filled in properly, after pointing it out. */
export function findBadField(box) {
    const bad = [...box.querySelectorAll('input')].find(input => !input.checkValidity());
    bad?.reportValidity();
    return bad;
}
