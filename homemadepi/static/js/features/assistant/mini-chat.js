/* The Quick Chat tile on the Overview page. It is a separate conversation from the full chat. */
import { onEnter, registerActions } from '../../core/actions.js';
import { Chat } from './chat.js';

const chat = new Chat('mini-chat');
const input = document.getElementById('mini-chat-input');
const HINT_HTML = chat.box.innerHTML;

function sendMiniChat() {
    const text = input.value.trim();
    if (!text || chat.busy) return;
    input.value = '';
    chat.box.querySelector('.mini-chat-hint')?.remove();
    chat.ask(text);
}

function clearMiniChat() {
    chat.reset();
    chat.box.innerHTML = HINT_HTML;
}

onEnter('mini-chat-input', sendMiniChat);
registerActions({ sendMiniChat, clearMiniChat });
