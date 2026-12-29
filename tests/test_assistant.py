from types import SimpleNamespace as Block

import anthropic
import pytest

from homemadepi.services.assistant import memory
from homemadepi.services.assistant.tool_definitions import TOOL_DEFINITIONS
from homemadepi.services.assistant.tools import _HOME_ASSISTANT_TOOLS, _OTHER_TOOLS

USAGE = Block(input_tokens=1000, output_tokens=100)


def answer(text):
    return Block(stop_reason="end_turn", usage=USAGE, content=[Block(type="text", text=text)])


def use_tool(name, **args):
    return Block(stop_reason="tool_use", usage=USAGE, content=[Block(type="tool_use", id="1", name=name, input=args)])


@pytest.fixture
def chat(make_app, sign_in, monkeypatch):
    """Returns ask(message, *replies), where replies are what Claude says at each step."""
    monkeypatch.setattr("homemadepi.routes.chat._conversations", memory.ConversationStore())
    client = sign_in(make_app(ANTHROPIC_API_KEY="key", HA_TOKEN="token"))

    def ask(message, *replies):
        steps = iter(replies)

        def create(**kwargs):
            step = next(steps)
            if isinstance(step, Exception):
                raise step
            return step

        monkeypatch.setattr(anthropic, "Anthropic", lambda **kwargs: Block(messages=Block(create=create)))
        return client.post("/api/chat", json={"message": message, "chat_id": "c1"})

    return ask


def test_every_described_tool_has_code():
    assert {tool["name"] for tool in TOOL_DEFINITIONS} == {*_HOME_ASSISTANT_TOOLS, *_OTHER_TOOLS}


def test_reply_runs_tools_and_adds_up_usage(chat, outgoing):
    reply = chat("lamp on", use_tool("control_device", entity_id="light.a", action="turn_on"), answer("Done")).json
    assert reply["reply"] == "Done"
    assert reply["tool_calls"][0]["result"]["success"] is True
    assert reply["usage"]["calls"] == 2 and reply["usage"]["tokens"] == 2200
    assert reply["remembered"] == 1
    assert outgoing.calls[-1].url == "http://ha.test/api/services/light/turn_on"


def test_failed_question_is_not_remembered(chat):
    chat("hello", answer("Hi"))
    response = chat("again", anthropic.APIConnectionError(request=None))
    assert response.status_code == 502
    assert response.json["remembered"] == 1


def test_trimming_keeps_whole_recent_turns():
    messages = []
    for i in range(memory.MAX_TURNS + 1):
        messages += [{"role": "user", "content": f"q{i}"},
                     {"role": "assistant", "content": [Block(type="thinking"), Block(type="text", text="a")]}]
    kept = memory.trim(messages)
    assert kept[0]["content"] == f"q{memory.MAX_TURNS + 1 - memory.KEEP_TURNS}"
    assert len(kept) == memory.KEEP_TURNS * 2
    assert [block.type for block in kept[1]["content"]] == ["text"]
