/* The AI Assistant page: the full chat, its suggestions and the name prompt. */
import { onEnter, registerActions } from '../../core/actions.js';
import { config } from '../../core/config.js';
import { setText } from '../../core/html.js';
import { showBriefing } from './briefing.js';
import { Chat } from './chat.js';
import { getUserName, saveUserName } from '../../core/user-name.js';

const chat = config.aiConfigured ? new Chat('chat') : null;   // without a key the page shows setup steps
const input = document.getElementById('chat-input');
const suggestions = document.getElementById('chat-suggestions');
const nameDialog = document.getElementById('chat-name-overlay');
const nameInput = document.getElementById('chat-name-input');
let briefed = false;

export function showAssistant() {
    if (!chat) return;
    showNameLabel();
    if (getUserName()) briefOnce();
    else nameDialog.style.display = 'flex';   // the briefing follows once the name is saved
}

function briefOnce() {
    if (briefed) return;
    briefed = true;
    showBriefing(chat, getUserName());
}

/* ── Chat ────────────────────────────────────────────────────────────────────── */
function sendChat() {
    const text = input.value.trim();
    if (!text || chat.busy) return;
    input.value = '';
    suggestions.style.display = 'none';
    chat.ask(text);
}

function useSuggestion(button) {
    input.value = button.textContent;
    sendChat();
}

function clearChat() {
    chat.reset();
    document.querySelectorAll('#chat-messages > :not(.chat-welcome):not(.chat-suggestions)').forEach(el => el.remove());
    suggestions.style.display = '';
    input.focus();
}

/* ── Name ────────────────────────────────────────────────────────────────────── */
function showNameLabel() {
    const name = getUserName();
    setText('chat-change-name', name ? `Chatting as ${name} · Change` : 'Set your name');
}

function showChangeName() {
    nameInput.value = getUserName();
    nameDialog.style.display = 'flex';
    nameInput.focus();
}

function saveChatName() {
    const name = nameInput.value.trim();
    if (!name) { nameInput.focus(); return; }
    saveUserName(name);
    nameDialog.style.display = 'none';
    showNameLabel();
    briefOnce();
}

onEnter('chat-input', sendChat);
onEnter('chat-name-input', saveChatName);
registerActions({ sendChat, useSuggestion, clearChat, showChangeName, saveChatName });
