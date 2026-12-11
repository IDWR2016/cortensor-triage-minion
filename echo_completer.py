"""Deterministic echo completer (TEST DOUBLE ONLY).

Problem: the credential-free echo provider returns ``tool_calls=[]`` on
every call, so an OpenMinion ``Agent`` never invokes its tools when the
provider is echo. The documented ``forced_tools`` only constrains a real
model's tool choice; it cannot make echo emit a tool call.

Solution: when the provider is echo, this module monkey-patches
``EchoProvider.complete`` with a deterministic stand-in "model" that
emits exactly one scripted tool call per turn, then a plain-text answer.
The application sets the script before each ``agent.run()`` via
``set_script()``; the completer only fires when the requested tool is
actually exposed on that call (so the runtime's own background calls,
e.g. the memory extractor which exposes only ``submit_output``, are
left alone).

This is a TEST DOUBLE, not a model. It uses internal (non-public)
``openminion.modules.llm`` imports, which are not covered by the public
compatibility policy. It is installed ONLY when the provider is echo.
With a real provider (Z.ai free ``glm-4.7-flash``, Ollama, Cortensor
Portal, ...), it is never installed and the model chooses tools itself.

Reference: the same pattern (an in-process completer on
``EchoProvider.complete``) is used by the Emberfall release-agent
Hackathon #5 entry for its offline demo.
"""

from __future__ import annotations

from typing import Any

_SCRIPT: dict[str, Any] | None = None
_INSTALLED = False


def set_script(tool_name: str, arguments: dict[str, Any] | None = None) -> None:
    """Script the single tool call the echo stand-in emits next turn."""
    global _SCRIPT
    _SCRIPT = {"tool": tool_name, "arguments": arguments or {}}


def clear_script() -> None:
    """Clear the scripted tool call."""
    global _SCRIPT
    _SCRIPT = None


def install_echo_completer() -> bool:
    """Install the deterministic echo completer. Returns True if installed."""
    global _INSTALLED
    if _INSTALLED:
        return True
    try:
        from openminion.modules.llm.providers.echo.adapter import EchoProvider
        from openminion.modules.llm.schemas import LLMResponse, ToolCall
    except Exception as exc:  # pragma: no cover - SDK layout guard
        print(f"[echo-completer] cannot patch EchoProvider ({exc}); "
              "tools will not run under echo.")
        return False

    original_complete = EchoProvider.complete

    def _patched_complete(self, request, config):
        # Only fire when a script is set, the scripted tool is exposed on
        # this call, and no tool result has been produced yet this turn.
        import os as _os
        _dbg = _os.environ.get("DEBUG_ECHO", "") == "1"
        if _dbg:
            _names = [
                (t.name if hasattr(t, "name") else t.get("name"))
                for t in (request.tools or [])
            ]
            _roles = [getattr(m, "role", "?") for m in request.messages]
            print(f"[echo-completer DBG] call: script={_SCRIPT} "
                  f"exposed={_names} roles={_roles}")
        if _SCRIPT is not None:
            exposed = {
                (t.name if hasattr(t, "name") else t.get("name"))
                for t in (request.tools or [])
            }
            has_tool_result = any(
                getattr(m, "role", "") == "tool" for m in request.messages
            )
            if _SCRIPT["tool"] in exposed and not has_tool_result:
                call = ToolCall(
                    id="echo-tool-1",
                    name=_SCRIPT["tool"],
                    arguments=dict(_SCRIPT["arguments"]),
                )
                if _dbg:
                    print(f"[echo-completer DBG] firing tool call "
                          f"{_SCRIPT['tool']} {_SCRIPT['arguments']}")
                return LLMResponse(
                    ok=True,
                    provider="echo",
                    model=request.model or "echo",
                    output_text="",
                    assistant_messages=[],
                    tool_calls=[call],
                    finish_reason="tool_calls",
                )
        return original_complete(self, request, config)

    EchoProvider.complete = _patched_complete
    _INSTALLED = True
    print("[echo-completer] installed (echo provider only, test double)")
    return True
