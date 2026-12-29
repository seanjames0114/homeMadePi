/* The time and date in the top bar. */
import { setText } from '../core/html.js';

function tick() {
    const now = new Date();
    setText('clock', now.toLocaleTimeString());
    setText('date', now.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }));
}

export function startClock() {
    tick();
    setInterval(tick, 1000);
}
