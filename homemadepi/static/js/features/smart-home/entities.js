/* What Home Assistant's values ("entities") are called, which icon they get, and how to switch them. */

const DOMAIN_ICONS = {
    light: 'fa-lightbulb', switch: 'fa-plug', input_boolean: 'fa-toggle-on', climate: 'fa-temperature-half',
    humidifier: 'fa-droplet', fan: 'fa-fan', cover: 'fa-window-maximize', media_player: 'fa-music', lock: 'fa-lock',
    vacuum: 'fa-robot', scene: 'fa-wand-magic-sparkles', sensor: 'fa-chart-line', binary_sensor: 'fa-circle-dot',
};
const CLASS_ICONS = { temperature: 'fa-temperature-half', humidity: 'fa-droplet', motion: 'fa-person-walking', door: 'fa-door-open', battery: 'fa-battery-full' };

const ON_STATES = ['on', 'playing', 'unlocked', 'open'];

export const isOn = entity => domainOf(entity.entity_id) === 'climate'
    ? !['off', 'unavailable', 'unknown'].includes(entity.state) : ON_STATES.includes(entity.state);

// Home Assistant uses Material Design icons; the dashboard uses Font Awesome.
const ICONS = {
    'mdi:lightbulb':'fa-lightbulb','mdi:lightbulb-outline':'fa-lightbulb',
    'mdi:power-plug':'fa-plug','mdi:power-plug-off':'fa-plug',
    'mdi:thermometer':'fa-temperature-half','mdi:thermostat':'fa-temperature-half',
    'mdi:fan':'fa-fan','mdi:fan-off':'fa-fan',
    'mdi:television':'fa-tv','mdi:television-play':'fa-tv',
    'mdi:music':'fa-music','mdi:speaker':'fa-volume-high',
    'mdi:robot':'fa-robot','mdi:robot-vacuum':'fa-robot',
    'mdi:window-shutter':'fa-window-maximize','mdi:blinds':'fa-window-maximize',
    'mdi:motion-sensor':'fa-person-walking','mdi:run':'fa-person-walking',
    'mdi:door':'fa-door-open','mdi:door-open':'fa-door-open','mdi:door-closed':'fa-door-closed',
    'mdi:lock':'fa-lock','mdi:lock-open':'fa-lock-open',
    'mdi:water':'fa-droplet','mdi:water-percent':'fa-droplet',
    'mdi:wifi':'fa-wifi','mdi:battery':'fa-battery-full',
    'mdi:home':'fa-house','mdi:home-assistant':'fa-house-chimney',
    'mdi:smoke-detector':'fa-fire','mdi:smoke':'fa-fire',
    'mdi:sun-thermometer':'fa-sun','mdi:weather-sunny':'fa-sun',
    'mdi:power':'fa-power-off','mdi:toggle-switch':'fa-toggle-on',
};

/** The part before the dot: "light" for "light.kitchen". */
export const domainOf = entityId => entityId.split('.')[0];

// Most devices turn on and off. These have their own words for it.
const SWITCH_SERVICES = { lock: ['unlock', 'lock'], cover: ['open_cover', 'close_cover'] };

/** The Home Assistant service that switches this device on or off. */
export const switchService = (entityId, on) =>
    (SWITCH_SERVICES[domainOf(entityId)] || ['turn_on', 'turn_off'])[on ? 0 : 1];

export const entityIcon = entity =>
    ICONS[entity?.attributes.icon] || CLASS_ICONS[entity?.attributes.device_class]
    || DOMAIN_ICONS[domainOf(entity?.entity_id || '')] || 'fa-microchip';

export const friendlyName = entity =>
    entity.attributes.friendly_name || entity.entity_id.split('.')[1].replace(/_/g, ' ');
