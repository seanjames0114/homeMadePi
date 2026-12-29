/* Turns Home Assistant's flat list of values ("entities") into real devices.

   A humidifier arrives as nine separate entities: its power, humidity, mist level, low
   water warning and so on. Home Assistant also says which device and room each belongs
   to, so nothing here needs to know about particular products. */
import { domainOf, friendlyName, isOn } from './entities.js';

// What a device is mainly for, most important first. The rest become details on its card.
const MAIN_DOMAINS = ['climate', 'humidifier', 'light', 'fan', 'cover', 'lock', 'media_player', 'vacuum', 'switch',
                      'input_boolean', 'scene'];
const SETTING_DOMAINS = ['number', 'select', 'button', 'switch', 'light', 'fan', 'input_boolean'];
const PLAIN_SWITCH_NAMES = ['', 'switch', 'outlet', 'plug', 'relay', 'power'];
const WARNING_CLASSES = ['problem', 'battery', 'smoke', 'gas', 'carbon_monoxide', 'moisture', 'safety', 'tamper'];
const LOW_BATTERY = 15;
const NO_VALUE = ['unknown', 'unavailable', ''];

/** The name without the device's own name in front: "Display", not "Humidifier Display". */
function shortName(entity, deviceName) {
    const name = friendlyName(entity);
    const rest = name.toLowerCase().startsWith(deviceName.toLowerCase()) ? name.slice(deviceName.length).trim() : name;
    return rest.charAt(0).toUpperCase() + rest.slice(1);
}

function findMain(parts) {
    for (const domain of MAIN_DOMAINS) {
        const found = parts.filter(part => part.domain === domain);
        if (!found.length) continue;
        const named = found.find(part => !part.label);
        if (named) return named;
        // A lone switch may only be a setting, such as "Display" on a sensor.
        const isSetting = domain === 'switch' && !PLAIN_SWITCH_NAMES.includes(found[0].label.toLowerCase());
        return found.length === 1 && !isSetting ? found[0] : null;
    }
    return null;
}

/** Whether the main control's own display already shows this sensor's value. */
function isShownByMain(part, main) {
    const kind = part.entity.attributes.device_class;
    const shown = main?.entity.attributes || {};
    return (kind === 'humidity' && shown.current_humidity != null)
        || (kind === 'temperature' && shown.current_temperature != null);
}

function describe(name, info, entities) {
    const parts = entities.map(entity => ({ entity, domain: domainOf(entity.entity_id), label: shortName(entity, name) }));
    const main = findMain(parts);
    const device = { id: info?.id || entities[0].entity_id, name, area: info?.area || null, main: main?.entity || null,
                     warnings: [], readings: [], settings: [] };
    for (const part of parts) {
        const { entity, domain } = part;
        if (part === main) continue;
        const hasValue = !NO_VALUE.includes(entity.state);
        if (domain === 'binary_sensor' && WARNING_CLASSES.includes(entity.attributes.device_class)) {
            if (entity.state === 'on') device.warnings.push(part);   // no news is good news
        } else if (domain === 'sensor' && entity.attributes.device_class === 'battery' && hasValue && +entity.state <= LOW_BATTERY) {
            device.warnings.push({ ...part, label: `Low battery (${entity.state}%)` });
        } else if (domain === 'button' ? entity.state !== 'unavailable' : SETTING_DOMAINS.includes(domain) && hasValue) {
            device.settings.push(part);
        } else if (domain === 'update') {
            if (entity.state === 'on') device.readings.push(part);
        } else if (domain !== 'button' && hasValue && !isShownByMain(part, main)) {
            device.readings.push(part);
        }
    }
    device.offline = main ? main.entity.state === 'unavailable' : entities.every(e => e.state === 'unavailable');
    return device;
}

/** Every device, sorted by name. Things without a device, such as scenes, stand on their own. */
export function groupDevices(states) {
    const groups = new Map();
    for (const entity of states) {
        if (domainOf(entity.entity_id) === 'automation') continue;   // these have their own page
        const key = entity.device?.id || entity.entity_id;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(entity);
    }
    return [...groups.values()]
        .map(entities => describe(entities[0].device?.name || friendlyName(entities[0]), entities[0].device, entities))
        .filter(device => device.main || device.offline || device.warnings.length || device.readings.length || device.settings.length)
        .sort((a, b) => a.name.localeCompare(b.name));
}

/** How many devices are on, counting each device once. */
export const countOn = states => groupDevices(states).filter(device => device.main && isOn(device.main)).length;
