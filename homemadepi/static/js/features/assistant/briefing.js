/* Today's briefing at the top of the chat. Built from the weather and sensor data
   directly, so opening the page uses no AI tokens. */
import { api } from '../../core/api.js';
import { config } from '../../core/config.js';
import { greeting } from '../../core/greeting.js';
import { countOn } from '../smart-home/device-groups.js';
import { getForecast, WEATHER_DESCRIPTIONS } from '../weather.js';

const SENSOR_KINDS = ['temperature', 'humidity', 'aqi', 'pm25', 'carbon_dioxide'];
const MAX_SENSORS = 4;

export async function showBriefing(chat, name) {
    chat.add('chat-briefing-label', "Today's Briefing");
    const typing = chat.addTyping();
    const [weather, states] = await Promise.all([
        getForecast().catch(() => null),
        config.haConfigured ? api('/api/ha/states').catch(() => null) : null,
    ]);
    typing.remove();
    chat.addBubble('assistant', [
        `${greeting()}, ${name}!`,
        ...weatherLines(weather?.data),
        ...deviceLines(states),
    ].join('\n'));
}

function weatherLines(data) {
    const current = data?.current, daily = data?.daily;
    if (!current) return ['• Weather is unavailable right now'];
    const conditions = (WEATHER_DESCRIPTIONS[current.weather_code] || 'unknown conditions').toLowerCase();
    const lines = [`• **Now:** ${Math.round(current.temperature_2m)}°F, ${conditions}, feels like ${Math.round(current.apparent_temperature)}°F`];
    if (daily?.temperature_2m_max?.length) {
        lines.push(`• **Today:** high ${Math.round(daily.temperature_2m_max[0])}°F, low ${Math.round(daily.temperature_2m_min[0])}°F`);
    }
    return lines;
}

function deviceLines(states) {
    if (!Array.isArray(states)) return [];
    const sensors = states.filter(s => SENSOR_KINDS.includes(s.attributes?.device_class) && !isNaN(parseFloat(s.state)));
    return [
        ...sensors.slice(0, MAX_SENSORS).map(s =>
            `• **${s.attributes.friendly_name || s.entity_id}:** ${s.state}${s.attributes.unit_of_measurement || ''}`),
        `• **Devices on:** ${countOn(states)}`,
    ];
}
