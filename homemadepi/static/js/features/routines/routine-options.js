/* What each device can start a routine with, and what a routine can do to it.

   Everything is worked out from Home Assistant's own data, so nobody has to know an entity ID.
   Each option is { id, text, level?, build }. `text` completes a sentence about the device, `level`
   describes the number to ask for, and `build(level)` gives Home Assistant's format. */
import { groupDevices } from '../smart-home/device-groups.js';
import { domainOf, friendlyName } from '../smart-home/entities.js';

const NO_VALUE = ['unavailable', 'unknown'];
const CHANGES = { lock: [['unlocked', 'is unlocked'], ['locked', 'is locked']], cover: [['open', 'opens'], ['closed', 'closes']],
                  media_player: [['playing', 'starts playing']], vacuum: [['cleaning', 'starts cleaning'], ['docked', 'is docked']] };
const ON_OFF = ['light', 'switch', 'fan', 'humidifier', 'input_boolean'];
const SENSOR_WORDS = {
    door: ['opens', 'closes'], window: ['opens', 'closes'], garage_door: ['opens', 'closes'], opening: ['opens', 'closes'],
    motion: ['detects motion', 'stops detecting motion'], occupancy: ['detects someone', 'stops detecting anyone'],
    presence: ['arrives home', 'leaves home'], connectivity: ['connects', 'disconnects'],
};

/** Every device, each with all of its entities. */
export function listDevices(states) {
    return groupDevices(states).map(device => ({
        ...device, entities: states.filter(entity => (entity.device?.id || entity.entity_id) === device.id),
    }));
}

const labelOf = (entity, device) => {
    const name = friendlyName(entity);
    return (name.toLowerCase().startsWith(device.name.toLowerCase()) ? name.slice(device.name.length) : name).trim();
};

/* ── When ────────────────────────────────────────────────────────────────────── */
// `not_from` stops a device that only came back online from starting the routine.
const changeTo = (entity, to, text) => ({
    id: `${entity.entity_id}>${to}`, text,
    build: () => ({ trigger: 'state', entity_id: entity.entity_id, to, not_from: NO_VALUE }),
});

function passes(entity, text, unit, value, attribute) {
    const number = Number.isFinite(+value) ? Math.round(+value) : 50;
    return ['above', 'below'].map(side => ({
        id: `${entity.entity_id}>${side}`, text: `${text} goes ${side}`, level: { value: number, unit },
        build: level => ({ trigger: 'numeric_state', entity_id: entity.entity_id, ...(attribute && { attribute }), [side]: level }),
    }));
}

export function startsFor(device) {
    const { main, entities } = device, options = [];
    if (main && domainOf(main.entity_id) !== 'scene') {
        const domain = domainOf(main.entity_id);
        const changes = CHANGES[domain] || (ON_OFF.includes(domain) ? [['on', 'turns on'], ['off', 'turns off']] : []);
        options.push(...changes.map(([to, text]) => changeTo(main, to, text)));
        if (main.attributes.current_temperature != null) {
            options.push(...passes(main, 'temperature', '°', main.attributes.current_temperature, 'current_temperature'));
        }
    }
    for (const entity of entities) {
        const domain = domainOf(entity.entity_id), { device_class: kind, unit_of_measurement: unit } = entity.attributes;
        const label = labelOf(entity, device);
        if (domain === 'binary_sensor') {
            const words = SENSOR_WORDS[kind];
            options.push(changeTo(entity, 'on', words ? words[0] : `reports ${label.toLowerCase() || 'a problem'}`));
            if (words) options.push(changeTo(entity, 'off', words[1]));
        } else if (domain === 'sensor' && unit) {
            options.push(...passes(entity, label.toLowerCase() || 'its reading', unit, entity.state));
        }
    }
    return options;
}

/* ── Do ──────────────────────────────────────────────────────────────────────── */
const act = (entity, service, data) => ({
    action: service, target: { entity_id: entity.entity_id }, ...(data && { data }),
});
const does = (entity, service, text) => ({ id: `${entity.entity_id}>${service}`, text, build: () => [act(entity, service)] });

const DOMAIN_ACTIONS = {
    lock: [['lock', 'Lock'], ['unlock', 'Unlock']], cover: [['close_cover', 'Close'], ['open_cover', 'Open']],
    scene: [['turn_on', 'Activate']], vacuum: [['start', 'Start'], ['return_to_base', 'Send home']],
    media_player: [['media_pause', 'Pause'], ['media_play', 'Play'], ['turn_off', 'Turn off']],
};

export function actionsFor({ main, settings, name }) {
    const options = [];
    if (main) {
        const domain = domainOf(main.entity_id), { attributes } = main;
        const verbs = DOMAIN_ACTIONS[domain] || (ON_OFF.includes(domain) ? [['turn_on', 'Turn on'], ['turn_off', 'Turn off']] : []);
        options.push(...verbs.map(([service, text]) => does(main, `${domain}.${service}`, text)));
        if (domain === 'light' && (attributes.supported_color_modes || []).some(mode => mode !== 'onoff')) {
            options.push({ id: `${main.entity_id}>brightness`, text: 'Set the brightness of', level: { value: 50, min: 1, max: 100, unit: '%' },
                           build: level => [act(main, 'light.turn_on', { brightness_pct: level })] });
        }
        if (domain === 'climate') {
            options.push({ id: `${main.entity_id}>temperature`, text: 'Set the temperature of', level: { value: attributes.temperature ?? 68, min: attributes.min_temp, max: attributes.max_temp, unit: '°' },
                           build: level => [act(main, 'climate.set_temperature', { temperature: level })] });
        }
        if (domain === 'humidifier') {   // it refuses a new target while it is off
            options.push({ id: `${main.entity_id}>humidity`, text: 'Turn on and set the humidity of', level: { value: attributes.humidity ?? 45, min: attributes.min_humidity, max: attributes.max_humidity, unit: '%' },
                           build: level => [act(main, 'humidifier.turn_on'), act(main, 'humidifier.set_humidity', { humidity: level })] });
        }
    }
    for (const { entity, domain, label } of settings) {
        if (!ON_OFF.includes(domain)) continue;
        const what = label ? `the ${label.toLowerCase()} of` : '';
        options.push(does(entity, `${domain}.turn_on`, `Turn on ${what}`.trim()), does(entity, `${domain}.turn_off`, `Turn off ${what}`.trim()));
    }
    return options;
}

/* ── Ideas ───────────────────────────────────────────────────────────────────── */
/** Ready-made routines for the devices in this home. Each one fills in the form. */
export function ideasFor(devices) {
    const mainOf = domain => devices.filter(({ main, offline }) => main && !offline && domainOf(main.entity_id) === domain);
    const pick = (list, service) => list.map(device => ({ device: device.id, option: `${device.main.entity_id}>${service}` }));
    const lights = mainOf('light'), locks = mainOf('lock'), switches = [...mainOf('switch'), ...mainOf('fan')];
    const ideas = [];
    if (lights.length) {
        ideas.push({ icon: 'fa-sun', name: 'Lights on at sunset', when: { kind: 'sun', event: 'sunset' }, actions: pick(lights, 'light.turn_on') });
        ideas.push({ icon: 'fa-moon', name: 'Lights off at bedtime', when: { kind: 'time', at: '23:00' }, actions: pick(lights, 'light.turn_off') });
    }
    if (locks.length) ideas.push({ icon: 'fa-lock', name: 'Lock up at night', when: { kind: 'time', at: '22:00' }, actions: pick(locks, 'lock.lock') });
    for (const device of mainOf('humidifier')) {
        const sensor = device.entities.find(entity => domainOf(entity.entity_id) === 'sensor' && entity.attributes.device_class === 'humidity');
        if (sensor) {
            ideas.push({ icon: 'fa-droplet', name: `${device.name} on when the air is dry`, actions: pick([device], 'humidifier.turn_on'),
                         when: { kind: 'device', device: device.id, option: `${sensor.entity_id}>below`, level: 40 } });
        }
        ideas.push({ icon: 'fa-bed', name: `${device.name} on at bedtime`, when: { kind: 'time', at: '22:00' }, actions: pick([device], 'humidifier.turn_on') });
    }
    if (switches.length) {
        ideas.push({ icon: 'fa-plug', name: 'Plugs and fans off at night', when: { kind: 'time', at: '23:30' },
                     actions: switches.flatMap(device => pick([device], `${domainOf(device.main.entity_id)}.turn_off`)) });
    }
    return ideas;
}
