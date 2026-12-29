/* Small pieces of HTML and text shared by every page. */

export function escHtml(value) {
    return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

export const loadingHtml = (text = '') =>
    `<div class="loading"><i class="fas fa-spinner fa-spin"></i>${text ? `<span>${text}</span>` : ''}</div>`;

export const errorHtml = message =>
    `<div class="loading" style="color:var(--red)"><i class="fas fa-circle-exclamation"></i><span>${escHtml(message)}</span></div>`;

export const mutedHtml = message =>
    `<div class="loading" style="color:var(--muted)">${escHtml(message)}</div>`;

/** An on/off switch. `attributes` says what happens when it changes. */
export const toggleHtml = (on, attributes, title = '') => `
    <label class="toggle"${title ? ` title="${escHtml(title)}"` : ''}>
        <input type="checkbox" ${on ? 'checked' : ''} ${attributes}>
        <span class="toggle-track"><span class="toggle-thumb"></span></span>
    </label>`;

/** Set an element's text, if the element is on the page. */
export function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}
