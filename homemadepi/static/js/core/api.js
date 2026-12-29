/* Calls to the dashboard's own server. */
import { getUserName } from './user-name.js';

export const requestHeaders = () => ({ 'Content-Type': 'application/json', 'X-Person': encodeURIComponent(getUserName()) });

/** Fetch JSON. Goes to the login page if signed out, and throws on any other failure. */
export async function api(path, options = {}) {
    const response = await fetch(path, { headers: requestHeaders(), ...options });
    if (response.status === 401 || response.status === 403) {
        const body = await response.clone().json().catch(() => ({}));
        if (body.error === 'login_required') { location.href = '/login'; throw new Error('Signed out'); }
        if (body.error === 'device_not_approved') { location.href = '/approve'; throw new Error('This device isn’t approved'); }
        if (body.error === 'admin_only') throw new Error('Guests can only control music');
        if (body.error === 'not_on_your_pass') throw new Error('Your guest pass doesn’t include that');
    }
    if (!response.ok) {
        const { error } = await response.json().catch(() => ({}));
        // Errors with spaces are sentences meant for people; the others are codes.
        throw new Error(/ /.test(error) ? error : `${response.status} ${response.statusText}`);
    }
    return response.json();
}

/** Send a JSON body with the given method. */
export function send(method, path, body) {
    return api(path, { method, body: JSON.stringify(body) });
}
