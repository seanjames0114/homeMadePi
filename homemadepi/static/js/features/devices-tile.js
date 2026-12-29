/* The Devices tile on the Overview: quick on and off. Tapping a name opens its full controls. */
import { registerActions } from '../core/actions.js';
import { escHtml } from '../core/html.js';
import { showPage } from '../core/router.js';
import { canToggle, statusText, toggleFor } from './smart-home/device-card.js';
import { groupDevices } from './smart-home/device-groups.js';
import { focusDevice } from './smart-home/devices.js';
import { domainOf, entityIcon, isOn } from './smart-home/entities.js';

const MAX_SHOWN = 8;

export function showDevicesTile(states) {
    const box = document.getElementById('devices-content');
    if (!box) return;
    const devices = groupDevices(states).filter(device => device.main && domainOf(device.main.entity_id) !== 'scene');
    // Sorted by name and never by state, so a device doesn't jump away when you switch it.
    box.innerHTML = devices.slice(0, MAX_SHOWN).map(device => `
        <div class="quick-row ${isOn(device.main) ? 'on' : ''}">
            <button class="quick-open" data-on-click="openDevice" data-id="${escHtml(device.id)}">
                <span class="dev-icon"><i class="fas ${entityIcon(device.main)}"></i></span>
                <span><strong>${escHtml(device.name)}</strong><small>${escHtml([device.area, statusText(device)].filter(Boolean).join(' · '))}</small></span>
            </button>
            ${canToggle(device) ? toggleFor(device.main, device.name) : '<i class="fas fa-chevron-right quick-arrow"></i>'}
        </div>`).join('') || '<p class="his-empty">No devices yet. Add them in Home Assistant.</p>';
    if (devices.length > MAX_SHOWN) {
        box.innerHTML += `<button class="tile-more" data-on-click="showPage" data-target="smarthome">Show all ${devices.length} devices</button>`;
    }
}

export function openDevice({ dataset }) {
    focusDevice(dataset.id);
    showPage('smarthome');
}

registerActions({ openDevice });
