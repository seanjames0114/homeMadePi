/* Decides what the Smart Home page shows: everything through Home Assistant,
   or Hue lights and Kasa plugs directly if Home Assistant isn't set up. */
import { config } from '../../core/config.js';
import { findHomeAssistant } from '../connect-home-assistant.js';
import { fetchHADevices } from './devices.js';
import { fetchHue } from './hue.js';
import { fetchPlugs } from './kasa.js';

export function showSmartHome() {
    if (config.haConfigured) {
        fetchHADevices();
        return;
    }
    findHomeAssistant();
    fetchHue();
    fetchPlugs();
}
