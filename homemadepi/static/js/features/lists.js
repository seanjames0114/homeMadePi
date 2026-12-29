/* The to-do and grocery lists on the Planner page. `name` is "todo" or "grocery". */
import { registerActions } from '../core/actions.js';
import { api, send } from '../core/api.js';
import { escHtml } from '../core/html.js';
import { toast } from '../core/toast.js';

export async function fetchList(name) {
    let items;
    try { ({ items } = await api('/api/list/' + name)); } catch { return; }
    document.getElementById(name + '-list').innerHTML = items.map(item => itemHtml(name, item)).join('')
        || '<div style="font-size:.82rem;color:var(--subtle);padding:.4rem 0">Nothing here yet</div>';
}

function itemHtml(name, item) {
    const target = `data-list="${name}" data-id="${escHtml(item.id)}"`;
    return `<div class="list-item">
        <input type="checkbox" ${item.done ? 'checked' : ''} data-on-change="toggleListItem" ${target}>
        <span class="item-text ${item.done ? 'done' : ''}">${escHtml(item.text)}</span>
        <button class="item-rm" data-on-click="deleteListItem" ${target}><i class="fas fa-xmark"></i></button>
    </div>`;
}

async function addListItem(form, event) {
    event.preventDefault();
    const name = form.dataset.list;
    const input = document.getElementById(name + '-input');
    const text = input.value.trim();
    if (!text) return;
    try {
        await send('POST', '/api/list/' + name, { text });
        input.value = '';
        fetchList(name);
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

async function toggleListItem(checkbox) {
    const { list, id } = checkbox.dataset, done = checkbox.checked;
    try {
        await send('PATCH', `/api/list/${list}/${id}`, { done });
        checkbox.closest('.list-item').querySelector('.item-text').classList.toggle('done', done);
    } catch (e) { toast('Error: ' + e.message, 'error'); fetchList(list); }
}

async function deleteListItem(button) {
    const { list, id } = button.dataset;
    try {
        await api(`/api/list/${list}/${id}`, { method: 'DELETE' });
        button.closest('.list-item').remove();
    } catch (e) { toast('Error: ' + e.message, 'error'); }
}

registerActions({ addListItem, toggleListItem, deleteListItem });
