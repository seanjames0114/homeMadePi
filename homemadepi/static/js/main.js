/* Starts the dashboard: lists the pages, then begins the things that run all the time. */
import { startActions } from './core/actions.js';
import { config } from './core/config.js';
import { startRouter } from './core/router.js';
import { showAssistant } from './features/assistant/assistant-page.js';
import './features/assistant/mini-chat.js';
import { fetchCalendar } from './features/calendar.js';
import { startClock } from './features/clock.js';
import { fetchFloorPlan } from './features/floor-plan.js';
import './features/connect-home-assistant.js';
import { showGuestPasses } from './features/guest-passes.js';
import { fetchInsights } from './features/insights.js';
import { fetchList } from './features/lists.js';
import './features/more-menu.js';
import { fetchDevices, fetchUptime, startUptimeRefresh } from './features/network.js';
import { showOverview, startOverviewRefresh } from './features/overview.js';
import { showPhone } from './features/phone-alerts.js';
import { startPihole } from './features/pihole.js';
import { fetchRoutines } from './features/routines/routines-page.js';
import { startDeviceRefresh } from './features/smart-home/devices.js';
import { showSmartHome } from './features/smart-home/smart-home-page.js';
import { showSettings } from './features/settings.js';
import { fetchSpotify } from './features/spotify.js';
import { startSystemStats } from './features/system.js';
import { applyTiles } from './features/tiles.js';
import { startWeather } from './features/weather.js';

const PAGES = {
    overview:  { title: 'Overview',     onShow: showOverview },
    media:     { title: 'Media',        onShow: fetchSpotify },
    smarthome: { title: 'Smart Home',   onShow: showSmartHome },
    network:   { title: 'Network',      onShow: () => { fetchDevices(); fetchUptime(); } },
    planner:   { title: 'Planner',      onShow: () => { fetchCalendar(); fetchList('todo'); fetchList('grocery'); } },
    ai:        { title: 'AI Assistant', onShow: showAssistant },
    floorplan: { title: 'Floor Plan',   onShow: fetchFloorPlan },
    routines:  { title: 'Routines',     onShow: fetchRoutines },
};
if (config.isAdmin) PAGES.phone = { title: 'Phone & Alerts', onShow: showPhone };
if (config.isAdmin) PAGES.guests = { title: 'Guest Passes', onShow: showGuestPasses };
if (config.isAdmin) PAGES.insights = { title: 'Insights', onShow: () => fetchInsights() };
if (config.isAdmin) PAGES.settings = { title: 'Settings', onShow: showSettings };

startActions();
applyTiles();
startClock();
startSystemStats();
startWeather();
startPihole();
startUptimeRefresh();
startOverviewRefresh();
startDeviceRefresh();
startRouter(PAGES);
