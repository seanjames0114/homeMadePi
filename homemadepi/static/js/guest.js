/* The page someone with a guest pass sees: only the devices in their rooms. */
import { startActions } from './core/actions.js';
import { fetchHADevices, startDeviceRefresh } from './features/smart-home/devices.js';

startActions();
fetchHADevices();
startDeviceRefresh();
