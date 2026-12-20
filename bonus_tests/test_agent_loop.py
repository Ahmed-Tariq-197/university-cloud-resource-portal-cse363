import asyncio
import json
from types import SimpleNamespace

from bonus.agent_loop import run_dynamic_tool_loop


class FakeMessage:
    def __init__(self, *, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []

    def model_dump(self, exclude_none=True):
        payload = {"role": "assistant"}
        if self.content is not None:
            payload["content"] = self.content
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": item.id,
                    "type": "function",
                    "function": {"name": item.function.name, "arguments": item.function.arguments},
                }
                for item in self.tool_calls
            ]
        return payload


class FakeMCPClient:
    def __init__(self):
        self.called = []
        self.advertised = [
            SimpleNamespace(
                name="list_available_servers",
                description="Search available simulated servers.",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
            ),
            SimpleNamespace(
                name="check_server_availability",
                description="Check a server time window.",
                input_schema={"type": "object", "properties": {"server_id": {"type": "integer"}}},
            ),
        ]

    async def list_tools(self):
        return SimpleNamespace(tools=self.advertised)

    async def call_tool(self, name, arguments):
        self.called.append((name, arguments))
        data = {"ok": True, "server_id": 9} if name == "list_available_servers" else {"ok": True, "available": True}
        return SimpleNamespace(structured_content=data, content=[], is_error=False)


class FakeLLM:
    def __init__(self, messages):
        self.messages = list(messages)
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=self.messages.pop(0))])


def _tool_call(call_id, name, arguments):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


def test_agent_discovers_tools_and_chains_calls_before_answering():
    mcp = FakeMCPClient()
    llm = FakeLLM([
        FakeMessage(tool_calls=[_tool_call("c1", "list_available_servers", {"query": "Ubuntu"})]),
        FakeMessage(tool_calls=[_tool_call("c2", "check_server_availability", {"server_id": 9})]),
        FakeMessage(content="Server 9 is available."),
    ])
    result = asyncio.run(run_dynamic_tool_loop(
        mcp_client=mcp, llm_client=llm, model="test-model", prompt="Find and check a server."
    ))

    assert result["answer"] == "Server 9 is available."
    assert [name for name, _ in mcp.called] == ["list_available_servers", "check_server_availability"]
    assert result["tool_calls"] == 2
    assert [item["status"] for item in result["tool_trace"]] == ["success", "success"]
    assert llm.calls[0]["tools"][0]["function"]["name"] == "list_available_servers"


def test_agent_does_not_execute_tool_not_advertised_by_mcp_server():
    mcp = FakeMCPClient()
    llm = FakeLLM([
        FakeMessage(tool_calls=[_tool_call("c1", "delete_everything", {})]),
        FakeMessage(content="That tool is not available."),
    ])
    result = asyncio.run(run_dynamic_tool_loop(
        mcp_client=mcp, llm_client=llm, model="test-model", prompt="Run an unknown tool."
    ))

    assert mcp.called == []
    assert result["tool_trace"] == [{"tool": "delete_everything", "status": "error"}]
    assert result["tool_calls"] == 1
