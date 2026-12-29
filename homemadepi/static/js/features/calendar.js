/* Upcoming events on the Planner page. */
import { api } from '../core/api.js';
import { config } from '../core/config.js';
import { errorHtml, escHtml, loadingHtml } from '../core/html.js';

const NO_URL_HTML = `<div class="cal-no-url">
    <p>Add your calendar on the Settings page to see what’s coming up.</p>
    ${config.isAdmin ? '<button class="btn btn-sm" data-on-click="showPage" data-target="settings">Add a calendar</button>' : ''}
</div>`;

const noteHtml = text => `<div class="cal-no-url"><p>${escHtml(text)}</p></div>`;

function eventHtml(event) {
    const start = new Date(event.start);
    const day = start.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
    const time = event.all_day ? 'All day' : start.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    return `<div class="cal-event">
        <div class="cal-event-title">${escHtml(event.summary || 'Untitled event')}</div>
        <div class="cal-event-when">${day} · ${time}${event.location ? ' · ' + escHtml(event.location) : ''}</div>
    </div>`;
}

export async function fetchCalendar() {
    const el = document.getElementById('calendar-content');
    el.innerHTML = loadingHtml();
    try {
        const d = await api('/api/calendar');
        if (d.reason === 'no_url') el.innerHTML = NO_URL_HTML;
        else if (!d.available) el.innerHTML = noteHtml("Couldn't load the calendar" + (d.error ? ': ' + d.error : '.'));
        else if (!d.events.length) el.innerHTML = noteHtml('Nothing in the next two weeks.');
        else el.innerHTML = d.events.map(eventHtml).join('');
    } catch (e) { el.innerHTML = errorHtml(e.message); }
}
