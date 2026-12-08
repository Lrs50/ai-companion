import asyncio
import json
import sys
from pathlib import Path

from ai_companion.adapters.pi import PiRpcAgentRunner
from ai_companion.domain.agent import AgentTurnRequest, ToolExecutionResult, ToolSchema


class _StubToolExecutor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def execute_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, object],
    ) -> ToolExecutionResult:
        self.calls.append((tool_name, arguments))
        return ToolExecutionResult(
            ok=True,
            summary="Mood updated",
            data={"mood": arguments.get("mood", "happy")},
        )


def _sample_tools() -> list[ToolSchema]:
    return [
        ToolSchema(
            name="set_companion_mood",
            label="Set Companion Mood",
            description="Update the companion mood.",
            parameters={
                "type": "object",
                "properties": {
                    "mood": {"type": "string", "enum": ["idle", "happy"]},
                },
                "required": ["mood"],
                "additionalProperties": False,
            },
        )
    ]


def _write_fake_pi_script(script_path: Path, log_path: Path) -> None:
    script = f"""
import json
import os
import sys
import threading
import urllib.request

bridge_url = os.environ["COMPANION_BRIDGE_URL"]
bridge_token = os.environ["COMPANION_BRIDGE_TOKEN"]
base_url = bridge_url.rsplit("/", 1)[0]
tools_url = base_url + "/tools"
prompt_url = base_url + "/system-prompt"
headers = {{"Authorization": f"Bearer {{bridge_token}}"}}
log_path = {str(log_path)!r}

def record(entry):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\\n")

def emit(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)

tools_req = urllib.request.Request(tools_url, headers=headers)
with urllib.request.urlopen(tools_req, timeout=5) as resp:
    loaded_tools = json.loads(resp.read().decode("utf-8"))
record({{
    "event": "startup_tools",
    "pid": os.getpid(),
    "tools": [t["name"] for t in loaded_tools["tools"]],
}})

abort_event = threading.Event()
turn_thread = None

def run_slow_turn():
    emit({{
        "type": "message_update",
        "assistantMessageEvent": {{"type": "thinking_start"}},
    }})
    if abort_event.wait(timeout=10.0):
        record({{"event": "aborted_turn"}})
        emit({{
            "type": "agent_end",
            "messages": [{{"role": "assistant", "stopReason": "aborted"}}],
        }})
    else:
        emit({{
            "type": "agent_end",
            "messages": [{{"role": "assistant", "stopReason": "stop"}}],
        }})

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    cmd = json.loads(raw)
    ctype = cmd.get("type")
    req_id = cmd.get("id")
    if ctype == "get_state":
        record({{"event": "get_state", "pid": os.getpid()}})
        emit({{
            "id": req_id,
            "type": "response",
            "command": "get_state",
            "success": True,
            "data": {{"isStreaming": False}},
        }})
        continue
    if ctype == "set_thinking_level":
        record({{"event": "set_thinking_level", "level": cmd.get("level")}})
        emit({{
            "id": req_id,
            "type": "response",
            "command": "set_thinking_level",
            "success": True,
        }})
        continue
    if ctype == "new_session":
        emit({{
            "id": req_id,
            "type": "response",
            "command": "new_session",
            "success": True,
            "data": {{"cancelled": False}},
        }})
        continue
    if ctype == "abort":
        abort_event.set()
        emit({{"type": "response", "command": "abort", "success": True}})
        continue
    if ctype == "prompt":
        emit({{"id": req_id, "type": "response", "command": "prompt", "success": True}})
        if cmd.get("message") == "WAIT_FOR_ABORT":
            abort_event.clear()
            turn_thread = threading.Thread(target=run_slow_turn, daemon=True)
            turn_thread.start()
            continue
        req = urllib.request.Request(prompt_url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            prompt_data = json.loads(resp.read().decode("utf-8"))
        tool_payload = {{"tool_name": "set_companion_mood", "arguments": {{"mood": "happy"}}}}
        tool_body = json.dumps(tool_payload).encode("utf-8")
        treq = urllib.request.Request(
            bridge_url,
            data=tool_body,
            headers={{**headers, "Content-Type": "application/json"}},
            method="POST",
        )
        with urllib.request.urlopen(treq, timeout=5) as resp:
            tool_res = json.loads(resp.read().decode("utf-8"))
        emit({{
            "type": "message_update",
            "assistantMessageEvent": {{"type": "thinking_start"}},
        }})
        emit({{
            "type": "message_update",
            "assistantMessageEvent": {{"type": "thinking_end"}},
        }})
        emit({{
            "type": "tool_execution_start",
            "toolCallId": "tc-1",
            "toolName": "set_companion_mood",
            "args": {{"mood": "happy"}},
        }})
        emit({{
            "type": "tool_execution_end",
            "toolCallId": "tc-1",
            "toolName": "set_companion_mood",
            "result": {{"details": tool_res}},
            "isError": False,
        }})
        text = "Hi\\u2028" + prompt_data["system_prompt"][:8]
        emit({{
            "type": "message_update",
            "assistantMessageEvent": {{"type": "text_delta", "delta": text}},
        }})
        emit({{"type": "agent_end", "messages": []}})
"""
    script_path.write_text(script.strip() + "\n", encoding="utf-8")


def test_pi_rpc_runner_works_on_selector_event_loop(tmp_path: Path) -> None:
    fake_script = tmp_path / "fake_pi.py"
    log_path = tmp_path / "fake_pi.log"
    _write_fake_pi_script(fake_script, log_path)

    wrapper: Path
    if sys.platform == "win32":
        wrapper = tmp_path / "fake_pi.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{fake_script}"\r\n', encoding="utf-8")
    else:
        wrapper = tmp_path / "fake_pi.sh"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{fake_script}"\n', encoding="utf-8"
        )
        wrapper.chmod(0o755)

    tools = _sample_tools()

    async def _run_turns() -> tuple[
        list[str],
        list[str],
        list[tuple[str, dict[str, object]]],
        list[str],
        bool,
        bool,
    ]:
        runner = PiRpcAgentRunner(
            pi_binary=str(wrapper),
            gemini_api_key="test-key",
            sessions_dir=tmp_path / "sessions",
            turn_timeout_seconds=15,
        )
        executor = _StubToolExecutor()
        event_types: list[str] = []
        tokens: list[str] = []
        aborted_turn_events: list[str] = []
        abort_hit = False
        abort_miss = True
        try:
            await runner.prewarm(
                user_id="user-1",
                model="gemini-flash-latest",
                tools=tools,
            )

            req_low = AgentTurnRequest(
                user_id="user-1",
                thread_id="thread-1",
                model="gemini-flash-latest",
                system_prompt="NEBI_SYS prompt body",
                user_message="Hello",
                web_search_enabled=False,
                thinking_level="low",
                tools=tools,
            )
            req_medium = req_low.model_copy(update={"thinking_level": "medium"})

            for req in (req_low, req_low, req_medium):
                async for ev in runner.stream_turn(req, executor):
                    event_types.append(ev.type)
                    if ev.type == "token":
                        tokens.append(ev.text)

            abort_req = req_low.model_copy(update={"user_message": "WAIT_FOR_ABORT"})
            abort_miss = await runner.abort_turn(user_id="unknown-user")

            async for ev in runner.stream_turn(abort_req, executor):
                aborted_turn_events.append(ev.type)
                if ev.type == "thinking_start":
                    abort_hit = await runner.abort_turn(user_id="user-1")
        finally:
            await runner.shutdown()
        return event_types, tokens, executor.calls, aborted_turn_events, abort_hit, abort_miss

    loop = asyncio.SelectorEventLoop()
    try:
        asyncio.set_event_loop(loop)
        (
            event_types,
            tokens,
            calls,
            aborted_turn_events,
            abort_hit,
            abort_miss,
        ) = loop.run_until_complete(_run_turns())
    finally:
        loop.close()
        asyncio.set_event_loop(None)

    assert "error" not in event_types
    assert event_types.count("done") == 3
    assert event_types.count("thinking_start") == 3
    assert event_types.count("thinking_end") == 3
    assert event_types.count("companion_signal") == 3
    assert tokens == ["Hi\u2028NEBI_SYS", "Hi\u2028NEBI_SYS", "Hi\u2028NEBI_SYS"]
    assert len(calls) == 3
    assert calls[0][0] == "set_companion_mood"
    assert json.dumps(calls[0][1]) == '{"mood": "happy"}'

    assert abort_miss is False
    assert abort_hit is True
    assert aborted_turn_events == ["thinking_start", "done"]

    log_entries = [
        json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line
    ]
    startup_events = [entry for entry in log_entries if entry["event"] == "startup_tools"]
    assert len(startup_events) == 1
    assert startup_events[0]["tools"] == ["set_companion_mood"]

    state_events = [entry for entry in log_entries if entry["event"] == "get_state"]
    assert len(state_events) == 1

    thinking_events = [
        entry["level"] for entry in log_entries if entry["event"] == "set_thinking_level"
    ]
    assert thinking_events == ["low", "medium", "low"]
    assert any(entry["event"] == "aborted_turn" for entry in log_entries)
