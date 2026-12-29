/* The "More" menu on phones. It lists every page in the sidebar, which phones don't show. */
import { registerActions } from '../core/actions.js';
import { showPage } from '../core/router.js';

const overlay = document.getElementById('more-overlay');

function openMore() {
    document.getElementById('more-list').innerHTML = [...document.querySelectorAll('.sidebar .nav-link')].map(link =>
        `<button class="more-item ${link.classList.contains('active') ? 'active' : ''}" data-on-click="goToPage" data-target="${link.dataset.page}">
            ${link.querySelector('i').outerHTML}<span>${link.querySelector('.nav-label').innerHTML}</span></button>`).join('');
    overlay.classList.add('open');
}

function closeMore() {
    overlay.classList.remove('open');
}

function goToPage({ dataset }) {
    closeMore();
    showPage(dataset.target);
    window.scrollTo(0, 0);
}

overlay.addEventListener('click', event => { if (event.target === overlay) closeMore(); });

registerActions({ openMore, closeMore, goToPage });
