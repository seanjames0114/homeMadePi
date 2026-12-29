/* The Weather tile. The location is saved in this browser only. */
import { registerActions } from '../core/actions.js';
import { api } from '../core/api.js';
import { errorHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

const REFRESH_MS = 600000;
const LOCATION_KEY = 'wx-loc';

const ICONS = { 0:'☀️', 1:'🌤', 2:'⛅', 3:'☁️', 45:'🌫', 48:'🌫', 51:'🌦', 53:'🌦', 55:'🌧', 56:'🌧', 57:'🌧', 61:'🌧', 63:'🌧', 65:'🌧', 66:'🌧', 67:'🌧', 71:'❄️', 73:'❄️', 75:'❄️', 77:'❄️', 80:'🌦', 81:'🌧', 82:'⛈', 85:'🌨', 86:'🌨', 95:'⛈', 96:'⛈', 99:'⛈' };
export const WEATHER_DESCRIPTIONS = { 0:'Clear sky', 1:'Mainly clear', 2:'Partly cloudy', 3:'Overcast', 45:'Foggy', 48:'Icy fog', 51:'Light drizzle', 53:'Drizzle', 55:'Heavy drizzle', 56:'Freezing drizzle', 57:'Freezing drizzle', 61:'Light rain', 63:'Rain', 65:'Heavy rain', 66:'Freezing rain', 67:'Freezing rain', 71:'Light snow', 73:'Snow', 75:'Heavy snow', 77:'Snow grains', 80:'Showers', 81:'Rain showers', 82:'Heavy showers', 85:'Snow showers', 86:'Snow showers', 95:'Thunderstorm', 96:'Thunderstorm + hail', 99:'Heavy thunderstorm' };

function savedLocation() {
    try { return JSON.parse(localStorage.getItem(LOCATION_KEY)) || {}; } catch { return {}; }
}

/** Current conditions and forecast for the saved location (or home, if this browser has none). */
export function getForecast() {
    return api('/api/weather?' + new URLSearchParams(savedLocation()));
}

function forecastHtml(daily) {
    const days = (daily.time || []).slice(1, 5).map((date, i) => {
        const day = new Date(date + 'T12:00').toLocaleDateString(undefined, { weekday: 'short' });
        const high = Math.round(daily.temperature_2m_max[i + 1]), low = Math.round(daily.temperature_2m_min[i + 1]);
        return `<div class="wx-day">
            <div class="wx-day-name">${day}</div>
            <div class="wx-day-icon">${ICONS[daily.weather_code[i + 1]] || '🌡'}</div>
            <div class="wx-day-temps">${high}° <span>${low}°</span></div>
        </div>`;
    }).join('');
    return days ? `<div class="wx-forecast">${days}</div>` : '';
}

function todayRangeHtml(daily) {
    const high = daily.temperature_2m_max?.[0], low = daily.temperature_2m_min?.[0];
    if (high == null || low == null) return '';
    return `<div class="wx-range">H ${Math.round(high)}° · L ${Math.round(low)}°</div>`;
}

function statHtml(icon, label, value) {
    return `<div class="wx-stat"><i class="fas ${icon}"></i><div class="wx-stat-value">${value}</div><div class="wx-stat-label">${label}</div></div>`;
}

async function fetchWeather() {
    const el = document.getElementById('weather-content');
    try {
        const reply = await getForecast();
        const current = reply.data?.current;
        if (!current) throw new Error(reply.error || 'No data');
        const daily = reply.data.daily || {};
        el.innerHTML = `
            <div class="wx-now">
                <div class="wx-icon">${ICONS[current.weather_code] || '🌡'}</div>
                <div class="wx-now-text">
                    <div class="wx-temp">${Math.round(current.temperature_2m)}°F</div>
                    <div class="wx-desc">${WEATHER_DESCRIPTIONS[current.weather_code] || 'Unknown'}</div>
                    ${todayRangeHtml(daily)}
                </div>
            </div>
            <div class="wx-stats">
                ${statHtml('fa-temperature-half', 'Feels like', `${Math.round(current.apparent_temperature)}°`)}
                ${statHtml('fa-droplet', 'Humidity', `${current.relative_humidity_2m}%`)}
                ${statHtml('fa-wind', 'Wind', `${Math.round(current.wind_speed_10m)} mph`)}
            </div>
            ${forecastHtml(daily)}
            ${savedLocation().lat || reply.place ? '' : '<div class="wx-note">Showing New York. Choose your town on the Settings page.</div>'}`;
    } catch (e) { el.innerHTML = errorHtml('Weather unavailable: ' + e.message); }
}

function requestLocation() {
    // Browsers only share the location with secure addresses, so this doesn't work on the home network.
    if (!window.isSecureContext || !navigator.geolocation) { toast('Choose your town on the Settings page.', 'info'); return; }
    navigator.geolocation.getCurrentPosition(
        ({ coords }) => {
            const location = { lat: coords.latitude.toFixed(3), lon: coords.longitude.toFixed(3) };
            localStorage.setItem(LOCATION_KEY, JSON.stringify(location));
            fetchWeather();
            toast('Location saved for weather', 'success');
        },
        () => toast('Location permission denied', 'error'),
    );
}

export function startWeather() {
    fetchWeather();
    setInterval(fetchWeather, REFRESH_MS);
}

registerActions({ requestLocation });
