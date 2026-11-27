#!/usr/bin/env python3
"""Stop hook: once per session, nudge the agent to consider saving to the vault.

Fires only when the session did real work (at least MIN_TOOL_CALLS tool calls in
the transcript) and never called `vault.py write`. It makes the agent continue
with one instruction: propose anything durable in a line or two and wait for a yes.
A marker per session id keeps it to one nudge, and `stop_hook_active` (true when
Claude is already continuing because of a stop hook) is respected so it cannot loop.
Any error exits silently.

State dir: $MENTAT_HOOK_STATE or the system temp dir. `--self-test` checks the logic.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

MIN_TOOL_CALLS = 15  # below this it was a chat or a small fix, not an afternoon of work
VAULT_WRITE = re.compile(r"vault\.py\s+write\b")
INSTRUCTION = (
    "Before ending: check whether anything from this session is durable enough for the Mentat vault "
    "(a decision, a bug and its fix, a learning). If so, propose it to the user in one or two lines and "
    "wait for a yes before saving with the mentat skill. If not, end without mentioning this."
)


def tool_calls(transcript: Path) -> list[dict]:
    calls = []
    for line in transcript.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except ValueError:
            continue
        if isinstance(content, list):
            calls += [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
    return calls


def worth_reminding(transcript: Path) -> bool:
    calls = tool_calls(transcript)
    saved = any(VAULT_WRITE.search(str((c.get("input") or {}).get("command", ""))) for c in calls)
    return len(calls) >= MIN_TOOL_CALLS and not saved


def marker_for(session_id: str) -> Path:
    state = Path(os.environ.get("MENTAT_HOOK_STATE") or Path(tempfile.gettempdir()) / "mentat-hooks")
    return state / ("reminded-" + re.sub(r"[^\w.-]", "_", session_id))


def reminder(payload: dict) -> str | None:
    session_id, transcript = payload.get("session_id"), payload.get("transcript_path")
    if payload.get("stop_hook_active") or not session_id or not transcript:
        return None
    marker = marker_for(str(session_id))
    if marker.exists() or not worth_reminding(Path(os.path.expanduser(transcript))):
        return None
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return INSTRUCTION


def self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MENTAT_HOOK_STATE"] = str(Path(tmp) / "state")

        def transcript(name, commands):
            path = Path(tmp) / name
            path.write_text("\n".join(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": c}}]}}) for c in commands) + "\n")
            return str(path)

        busy = transcript("busy.jsonl", ["ls"] * MIN_TOOL_CALLS)
        short = transcript("short.jsonl", ["ls"] * (MIN_TOOL_CALLS - 1))
        saved = transcript("saved.jsonl", ["ls"] * MIN_TOOL_CALLS + ["python3 s/vault.py write --type bug"])

        assert reminder({"session_id": "a", "transcript_path": busy, "stop_hook_active": True}) is None
        assert reminder({"session_id": "a", "transcript_path": short}) is None
        assert reminder({"session_id": "a", "transcript_path": saved}) is None
        assert reminder({"session_id": "a", "transcript_path": busy}) == INSTRUCTION
        assert reminder({"session_id": "a", "transcript_path": busy}) is None  # once per session
        assert reminder({"session_id": "b", "transcript_path": busy}) == INSTRUCTION
    print("ok")


def main() -> None:
    if "--self-test" in sys.argv:
        return self_test()
    try:
        text = reminder(json.load(sys.stdin))
    except Exception:
        return
    if text:
        json.dump({"decision": "block", "reason": text}, sys.stdout)


if __name__ == "__main__":
    main()
