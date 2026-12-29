/* Switches between pages. Each one is a <section id="page-..."> that is already in the HTML. */
import { trackPage } from './tracker.js';

const DEFAULT_PAGE = 'overview';
let pages = {};

/** `definitions` maps a page id to { title, onShow }, where onShow loads its data. */
export function startRouter(definitions) {
    pages = definitions;
    document.querySelectorAll('.nav-link, .tab-item[data-page]').forEach(link => {
        link.addEventListener('click', () => showPage(link.dataset.page));
    });
    const requested = location.hash.replace('#', '');
    showPage(pages[requested] ? requested : DEFAULT_PAGE);
    window.addEventListener('hashchange', () => {   // the Back button or gesture
        const id = location.hash.replace('#', '');
        if (pages[id] && !isPageActive(id)) showPage(id);
    });
}

export function showPage(id) {
    document.querySelectorAll('.page, .nav-link, .tab-item').forEach(el => el.classList.remove('active'));
    document.getElementById('page-' + id).classList.add('active');
    document.querySelectorAll(`[data-page="${id}"]`).forEach(el => el.classList.add('active'));
    // Pages without their own tab are reached through More.
    document.getElementById('tab-more').classList.toggle('active', !document.querySelector(`.tab-item[data-page="${id}"]`));
    document.getElementById('page-title').textContent = pageTitle(id);
    location.hash = id;
    trackPage(id);
    pages[id].onShow();
}

export const pageTitle = id => pages[id]?.title || id;

export const isPageActive = id => document.getElementById('page-' + id).classList.contains('active');
