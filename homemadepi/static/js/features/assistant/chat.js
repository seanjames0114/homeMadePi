/* One conversation with the assistant. Used by the full chat page and the Overview tile.

   The server keeps each conversation (see services/assistant/memory.py). The browser only
   holds its id, and shows what Claude still remembers and what the chat has cost. */
import { requestHeaders, send } from '../../core/api.js';
import { escHtml } from '../../core/html.js';
import { getUserName } from '../../core/user-name.js';

const placeName = id => (id || '').split('.')[1]?.replace(/_/g, ' ');

// What to show for each tool Claude used. The tools are in services/assistant/tools.py.
const TOOL_LABELS = {
    get_devices:    () => 'Checking your devices…',
    get_sensor:     i => `Reading ${placeName(i.entity_id) || 'sensor'}…`,
    get_weather:    () => 'Checking weather…',
    control_device: i => `${(i.action || 'toggle').replace(/_/g, ' ')} ${placeName(i.entity_id) || 'device'}`,
    set_light:      i => `Adjusting ${placeName(i.entity_id) || 'light'}`,
    set_climate:    i => `Setting thermostat${i.temperature ? ` → ${i.temperature}°` : ''}`,
    set_humidifier: i => `Humidifier${i.humidity ? ` → ${i.humidity}%` : i.action ? ' ' + i.action.replace(/_/g, ' ') : ''}`,
    restart_home_assistant: () => 'Restarting Home Assistant…',
    run_scene:      i => `Activating scene: ${placeName(i.entity_id) || 'scene'}`,
};

const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
const formatCost = cost => '$' + cost.toFixed(cost >= 0.01 ? 2 : 4);

export class Chat {
    /** `prefix` is the start of the element ids: prefix-messages, prefix-send and prefix-status. */
    constructor(prefix) {
        this.box = document.getElementById(prefix + '-messages');
        this.sendButton = document.getElementById(prefix + '-send');
        this.status = document.getElementById(prefix + '-status');
        this.start();
    }

    start() {
        this.id = newId();
        this.cost = 0;
        this.asked = [];   // the bubbles of questions Claude answered
        this.setBusy(false);
    }

    /** Forget the conversation, here and on the server. */
    reset() {
        if (this.asked.length || this.busy) fetch('/api/chat/' + this.id, { method: 'DELETE' }).catch(() => {});
        this.start();
        this.status.textContent = '';
    }

    async ask(text) {
        const id = this.id;
        this.setBusy(true);
        const question = this.addBubble('user', text);
        const typing = this.addTyping();
        const reply = await this.request(text);
        if (!reply || id !== this.id) return;   // signed out, or cleared while waiting
        typing.remove();

        // Shown even when the reply failed, because these actions did happen.
        (reply.tool_calls || []).forEach(call => this.addToolChip(call));
        this.addBubble('assistant', reply.reply || reply.error || 'No response');

        (reply.confirmations || []).forEach(action => this.addConfirmation(action));

        if (reply.usage?.calls) {
            this.cost += reply.usage.cost;
            this.add('chat-note', `${reply.usage.tokens.toLocaleString()} tokens · about ${formatCost(reply.usage.cost)}${reply.reply ? '' : ' · not remembered'}`);
        }
        if (reply.reply) this.asked.push(question);
        if (reply.remembered != null) this.showMemory(reply.remembered);
        this.setBusy(false);
        this.scrollToEnd();
    }

    /** Uses fetch directly, because failed replies also carry details worth showing. */
    async request(text) {
        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: requestHeaders(),
                body: JSON.stringify({ message: text, chat_id: this.id, user_name: getUserName() }),
            });
            const reply = await response.json();
            if (reply.error === 'login_required') { location.href = '/login'; return null; }
            return reply;
        } catch (e) {
            return { error: 'Could not reach the dashboard: ' + e.message };
        }
    }

    setBusy(busy) {
        this.busy = busy;
        if (this.sendButton) this.sendButton.disabled = busy;
    }

    /* ── Messages ────────────────────────────────────────────────────────────── */
    add(className, text = '') {
        const el = document.createElement('div');
        el.className = className;
        el.textContent = text;
        this.box.appendChild(el);
        return el;
    }

    addBubble(role, text) {
        const el = this.add(`chat-bubble ${role}`);
        el.innerHTML = escHtml(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>');
        this.scrollToEnd();
        return el;
    }

    addTyping() {
        const el = this.add('chat-typing');
        el.innerHTML = '<span class="typing-dot"></span>'.repeat(3);
        this.scrollToEnd();
        return el;
    }

    addToolChip({ name, input }) {
        const label = TOOL_LABELS[name]?.(input || {}) ?? name;
        this.add('chat-tool-chip').innerHTML = `<i class="fas fa-bolt"></i>${escHtml(label)}`;
    }

    /** Confirm runs exactly the action shown, on the server, without asking Claude again. */
    addConfirmation({ id, text }) {
        const box = this.add('chat-confirm');
        box.innerHTML = `<strong>${escHtml(text)}?</strong><button>Confirm</button><button>Cancel</button>`;
        const [yes, no] = box.querySelectorAll('button');
        const finish = message => { box.textContent = message; };
        no.addEventListener('click', () => finish(`Cancelled: ${text}`));
        yes.addEventListener('click', async () => {
            yes.disabled = no.disabled = true;
            try { finish((await send('POST', '/api/chat/confirm/' + id, {})).message); }
            catch (e) { finish(`Not done: ${e.message}`); }
        });
    }

    /** Draw a line above the oldest question Claude can still see, and update the status text. */
    showMemory(remembered) {
        this.box.querySelector('.chat-forgotten')?.remove();
        if (this.asked.length > remembered) {
            const line = this.add('chat-forgotten', remembered
                ? 'Claude no longer remembers anything above this line' : 'Claude no longer remembers this chat');
            if (remembered) this.asked[this.asked.length - remembered].before(line);
        }
        const memory = !remembered ? 'nothing yet' : remembered === 1 ? 'your last question' : `your last ${remembered} questions`;
        this.status.textContent = `Claude remembers ${memory} · This chat: about ${formatCost(this.cost)}`;
    }

    scrollToEnd() {
        this.box.scrollTop = this.box.scrollHeight;
    }
}
