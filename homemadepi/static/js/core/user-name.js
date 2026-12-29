/* The name of the person using this browser, for the assistant, greeting and history. */
const STORAGE_KEY = 'chat_user_name';

export function getUserName() {
    try { return localStorage.getItem(STORAGE_KEY) || ''; } catch { return ''; }
}

export function saveUserName(name) {
    try { localStorage.setItem(STORAGE_KEY, name); } catch {}
}
