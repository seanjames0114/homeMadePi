"""Chat with the AI assistant."""
from flask import Blueprint, current_app, jsonify, request

from ..services.assistant import agent, confirmations
from ..services.assistant.memory import ConversationStore

bp = Blueprint("chat", __name__, url_prefix="/api/chat")

MAX_MESSAGE_CHARS = 4000

_conversations = ConversationStore()


@bp.post("")
def send_message():
    if not agent.AVAILABLE:
        return jsonify({"error": "anthropic package not installed — run: pip install anthropic"}), 503
    if not agent.is_configured():
        return jsonify({"error": "The AI key is not set. Add it on the Settings page."}), 503

    body = request.get_json() or {}
    message = str(body.get("message") or "").strip()
    chat_id = str(body.get("chat_id") or "")[:64]
    if not message or not chat_id:
        return jsonify({"error": "No message. Refresh the page if you just updated the dashboard."}), 400
    if len(message) > MAX_MESSAGE_CHARS:
        return jsonify({"error": f"That message is too long (limit {MAX_MESSAGE_CHARS:,} characters)."}), 400

    user_name = (body.get("user_name") or current_app.config["DASHBOARD_USER"]).strip()
    conversation = _conversations.get(chat_id, agent.system_prompt(user_name))
    with conversation.lock:
        reply, status = agent.reply_to(conversation, message, chat_id)
    return jsonify(reply), status


@bp.post("/confirm/<key>")
def confirm(key):
    action = confirmations.take(key)
    if not action:
        return jsonify({"error": "That request has expired. Ask again."}), 410
    result = agent.confirm(action, _conversations.find(action.chat_id))
    if "error" in result:
        return jsonify({"error": result["error"]}), 502
    return jsonify({"message": result.get("message") or f"Done: {action.text}"})


@bp.delete("/<chat_id>")
def clear(chat_id):
    _conversations.clear(chat_id)
    return jsonify({"success": True})
