"""Answers a chat message by letting Claude call tools until it has a reply."""
import json

from flask import current_app

from ... import telemetry
from .. import home_assistant
from . import confirmations
from .memory import Conversation, trim
from .tool_definitions import TOOL_DEFINITIONS
from .tools import run_tool

try:
    import anthropic
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

MODEL = "claude-haiku-5-5"  # its prices are in telemetry/ai.py
MAX_TOKENS = 4096
MAX_STEPS = 10


class AssistantError(Exception):
    """A failed request to Claude, with a message that can be shown to the person."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


def is_configured() -> bool:
    return bool(AVAILABLE and current_app.config["ANTHROPIC_API_KEY"])


def system_prompt(user_name: str) -> str:
    ha_status = "connected" if home_assistant.is_configured() else "not configured (it is connected on the Settings page)"
    return (
        "You are a friendly home assistant AI built into a Raspberry Pi smart-home dashboard. "
        f"The person you are talking to is named {user_name}. "
        "You can control every smart home device via Home Assistant tools. "
        "When asked to control devices, always use the tools — call get_devices first if you do not know the entity IDs. "
        "Tool results from earlier messages may be out of date, so check again before stating what is happening now. "
        "Locks, doors, covers, the thermostat and restarts are held until the person presses a Confirm button that "
        "appears below your reply. When a tool says it is waiting, say what will happen and that they need to confirm. "
        "Never say it is done. "
        "Be concise and warm. Confirm what you did after acting. "
        f"Home Assistant is currently {ha_status}."
    )


def reply_to(conversation: Conversation, message: str, chat_id: str) -> tuple[dict, int]:
    """Answer one message. Returns the JSON body for the browser and an HTTP status."""
    # Work on a copy and save it only when the reply is complete, so a failed
    # request can't leave the conversation in a state the API would reject.
    notes = "".join(f"[{note}]\n" for note in conversation.notes)
    messages = trim(conversation.messages + [{"role": "user", "content": notes + message}])
    tool_calls: list[dict] = []
    waiting: list[dict] = []
    usage = {"calls": 0, "tokens": 0, "cost": 0}
    status = 200
    try:
        outcome = _run_steps(conversation.system, messages, tool_calls, usage, waiting, chat_id)
    except AssistantError as e:
        outcome, status = {"error": str(e)}, e.status
    if "reply" in outcome:
        conversation.messages = messages
        conversation.notes = []
    return {**outcome, "tool_calls": tool_calls, "confirmations": waiting, "usage": usage,
            "remembered": conversation.remembered}, status


def confirm(action: confirmations.Pending, conversation: Conversation | None) -> dict:
    """Run an action the person confirmed. Claude hears about it with the next question."""
    result = run_tool(action.name, action.args)
    telemetry.record("tool", action.name, service="AI tools", ok=int("error" not in result))
    if conversation:
        conversation.notes.append(f"The person confirmed: {action.text}. Result: {result.get('error') or 'done'}")
    return result


def _run_steps(system: str, messages: list, tool_calls: list, usage: dict, waiting: list, chat_id: str) -> dict:
    """Call Claude and run the tools it asks for until it answers.

    `messages`, `tool_calls`, `usage` and `waiting` are updated as it goes, so what already
    happened is still known if a later step fails.
    """
    client = anthropic.Anthropic(api_key=current_app.config["ANTHROPIC_API_KEY"])
    for _ in range(MAX_STEPS):
        response = _call_claude(client, system, messages)
        spent = telemetry.ai_usage(MODEL, response.usage)
        usage["calls"] += 1
        usage["tokens"] += spent["tokens_in"] + spent["tokens_out"]
        usage["cost"] += spent["cost"] or 0

        # Keep the reply untouched: thinking blocks are rejected without their signature.
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            return _final_answer(response)
        messages.append({"role": "user", "content": _run_tools(response.content, tool_calls, waiting, chat_id)})
    return {"error": "That needed too many steps, so I stopped. Try asking for less at once."}


def _call_claude(client, system: str, messages: list):
    try:
        return telemetry.ai_call(
            client.messages.create,
            model=MODEL,
            max_tokens=MAX_TOKENS,
            output_config={"effort": "low"},
            cache_control={"type": "ephemeral"},  # repeated context is billed at a tenth of the price
            system=system,
            tools=TOOL_DEFINITIONS,
            messages=messages,
        )
    except anthropic.AuthenticationError as e:
        raise AssistantError("Anthropic rejected the API key. Replace it on the Settings page.", 502) from e
    except anthropic.RateLimitError as e:
        raise AssistantError("The AI is rate limited right now. Try again in a minute.", 503) from e
    except anthropic.APIStatusError as e:
        current_app.logger.error("Anthropic API error %s: %s", e.status_code, e.message)
        if "credit balance" in str(e.message).lower():
            raise AssistantError("Your Anthropic API account is out of credits. "
                                 "Add some under Billing at platform.claude.com.", 502) from e
        raise AssistantError(f"AI request failed ({e.status_code}): {e.message}", 502) from e
    except anthropic.APIConnectionError as e:
        raise AssistantError("Couldn't reach Anthropic. Check the internet connection.", 502) from e


def _hold_back(name: str, args: dict, waiting: list, chat_id: str) -> dict:
    try:
        waiting.append(confirmations.add(name, args, chat_id))
    except Exception as e:
        return {"error": str(e)}
    return {"status": "waiting_for_confirmation", "action": waiting[-1]["text"],
            "message": "NOT done yet. It runs only if the person presses Confirm."}


def _run_tools(content: list, tool_calls: list, waiting: list, chat_id: str) -> list[dict]:
    results = []
    for block in content:
        if block.type != "tool_use":
            continue
        if confirmations.is_needed(block.name, block.input):
            result = _hold_back(block.name, block.input, waiting, chat_id)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(result)})
            continue
        result = run_tool(block.name, block.input)
        telemetry.record("tool", block.name, service="AI tools", ok=int("error" not in result))
        tool_calls.append({"name": block.name, "input": block.input, "result": result})
        results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(result)})
    return results


def _final_answer(response) -> dict:
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if response.stop_reason == "end_turn" and text:
        return {"reply": text}
    if response.stop_reason == "max_tokens":
        return {"error": (text + "\n\n" if text else "") + "(The reply was too long and got cut off.)"}
    return {"error": text or "Claude didn't give an answer to that. Try rephrasing it."}
