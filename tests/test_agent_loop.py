import copy
import json
from types import SimpleNamespace

import pytest

from core.agent_loop import AgentLoopError, run_turn
from core.llm import LLMError

MESSAGES = [{"role": "user", "content": "Vad blir 1/2 + 1/4?"}]


def text_response(text):
    message = SimpleNamespace(type="message")
    return SimpleNamespace(output=[message], output_text=text)


def function_call(call_id, left="1/2", operator="+", right="1/4", name="fraction_calculator"):
    arguments = json.dumps({"left": left, "operator": operator, "right": right})
    return SimpleNamespace(type="function_call", call_id=call_id, name=name, arguments=arguments)


def tool_response(*calls):
    return SimpleNamespace(output=list(calls), output_text="")


class ScriptedClient:
    """Returns the given responses in order and records a copy of each request."""

    def __init__(self, *responses):
        self.remaining = list(responses)
        self.requests = []
        self.responses = self

    def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self.remaining.pop(0)


def run(client, max_iterations=5, messages=MESSAGES):
    return run_turn(client, "test-model", "Be kind.", messages, max_iterations)


def test_text_reply_needs_one_request():
    client = ScriptedClient(text_response("Vad tror du själv?"))

    result = run(client)

    assert result.reply == "Vad tror du själv?"
    assert result.tool_calls == []
    assert len(client.requests) == 1
    assert client.requests[0]["tools"][0]["name"] == "fraction_calculator"


def test_tool_call_is_executed_and_result_sent_back_with_same_call_id():
    client = ScriptedClient(tool_response(function_call("call_1")), text_response("Det blir 3/4."))

    result = run(client)

    assert result.reply == "Det blir 3/4."
    assert len(client.requests) == 2
    second_input = client.requests[1]["input"]
    assert second_input[0] == MESSAGES[0]
    echoed_call, call_output = second_input[1], second_input[2]
    assert echoed_call["type"] == "function_call"
    assert echoed_call["call_id"] == "call_1"
    assert call_output["type"] == "function_call_output"
    assert call_output["call_id"] == "call_1"
    assert json.loads(call_output["output"])["result"] == "3/4"
    assert [r.name for r in result.tool_calls] == ["fraction_calculator"]


def test_multiple_tool_calls_in_one_response_are_all_executed():
    client = ScriptedClient(
        tool_response(function_call("a"), function_call("b", operator="*")),
        text_response("Klart."),
    )

    result = run(client)

    second_input = client.requests[1]["input"]
    types_and_ids = [(item.get("type"), item.get("call_id")) for item in second_input[1:]]
    assert types_and_ids == [
        ("function_call", "a"),
        ("function_call", "b"),
        ("function_call_output", "a"),
        ("function_call_output", "b"),
    ]
    assert [json.loads(r.output)["result"] for r in result.tool_calls] == ["3/4", "1/8"]


def test_invalid_tool_arguments_are_returned_to_model_as_error():
    client = ScriptedClient(
        tool_response(function_call("call_1", right="0", operator="/")),
        text_response("Man kan inte dela med noll."),
    )

    result = run(client)

    output = json.loads(client.requests[1]["input"][2]["output"])
    assert "Division by zero" in output["error"]
    assert result.reply == "Man kan inte dela med noll."


def test_unknown_tool_is_not_executed_but_reported():
    client = ScriptedClient(
        tool_response(function_call("call_1", name="run_shell")),
        text_response("Det verktyget finns inte."),
    )

    run(client)

    output = json.loads(client.requests[1]["input"][2]["output"])
    assert "Unknown tool" in output["error"]


def test_loop_stops_at_max_iterations():
    client = ScriptedClient(*[tool_response(function_call(f"c{i}")) for i in range(3)])

    with pytest.raises(AgentLoopError, match="3"):
        run(client, max_iterations=3)

    assert len(client.requests) == 3


def test_empty_final_reply_raises():
    client = ScriptedClient(text_response("   "))

    with pytest.raises(LLMError, match="empty"):
        run(client)


def test_caller_history_is_not_modified():
    messages = list(MESSAGES)
    client = ScriptedClient(tool_response(function_call("call_1")), text_response("3/4"))

    run(client, messages=messages)

    assert messages == MESSAGES
