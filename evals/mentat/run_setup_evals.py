#!/usr/bin/env python3
"""Run the installer and the two Claude Code hooks end to end, in a temp HOME.

Nothing here touches the real ~/.mentat or ~/.claude: every subprocess gets a
throwaway HOME, MENTAT_VAULT and hook state dir.

    ./run_setup_evals.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / "mentat"
SETUP = SKILL_DIR / "scripts/setup.py"
GUARD = SKILL_DIR / "hooks/guard_vault.py"
REMINDER = SKILL_DIR / "hooks/capture_reminder.py"
RESULTS: list[tuple[str, str, bool, str]] = []


def check(group: str, assertion: str, passed: bool, evidence: str = "") -> None:
    RESULTS.append((group, assertion, bool(passed), evidence))


def sandbox() -> tuple[Path, dict[str, str]]:
    home = Path(tempfile.mkdtemp(prefix="mentat-setup-")).resolve()
    (home / ".claude").mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "MENTAT_VAULT": str(home / ".mentat"),
           "MENTAT_HOOK_STATE": str(home / "hook-state")}
    return home, env


def setup(env: dict[str, str], *flags: str) -> str:
    done = subprocess.run([sys.executable, str(SETUP), "--no-timer", "--agents", "none", *flags],
                          env=env, capture_output=True, text=True)
    return done.stdout + done.stderr


def hook(script: Path, env: dict[str, str], payload: dict) -> dict | None:
    done = subprocess.run([sys.executable, str(script)], input=json.dumps(payload), env=env,
                          capture_output=True, text=True)
    return json.loads(done.stdout) if done.stdout.strip() else None


def eval_settings() -> None:
    name = "setup-hooks"
    home, env = sandbox()
    settings = home / ".claude/settings.json"
    other = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}, "theme": "dark"}
    settings.write_text(json.dumps(other))

    out = setup(env, "--agents", "none")
    check(name, "without --hooks the settings file is untouched and a note says how to enable",
          json.loads(settings.read_text()) == other and "--hooks" in out, out)

    out = setup(env, "--hooks", "--dry-run")
    check(name, "--hooks --dry-run lists the step naming the file and writes nothing",
          str(settings) in out and "guard" in out and json.loads(settings.read_text()) == other, out)

    setup(env, "--hooks")
    data = json.loads(settings.read_text())
    stop_cmds = [h["command"] for g in data["hooks"]["Stop"] for h in g["hooks"]]
    pre_cmds = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
    check(name, "a real run registers both hooks", any("capture_reminder.py" in c for c in stop_cmds)
          and any("guard_vault.py" in c for c in pre_cmds), settings.read_text())
    check(name, "an unrelated hook and an unrelated key survive", "echo mine" in stop_cmds and data["theme"] == "dark")

    before = settings.read_text()
    out = setup(env, "--hooks")
    check(name, "a second run changes nothing", settings.read_text() == before and "hooks" not in out.lower(), out)

    setup(env, "--uninstall", "--agents", "claude", "--dry-run")
    check(name, "--uninstall --dry-run changes nothing", settings.read_text() == before)
    out = setup(env, "--uninstall", "--agents", "claude")
    check(name, "--uninstall removes only our hooks", json.loads(settings.read_text()) == other, out)

    settings.write_text("{ not json")
    out = setup(env, "--hooks")
    check(name, "invalid JSON is left alone, with a note",
          settings.read_text() == "{ not json" and "not valid JSON" in out, out)
    out = setup(env, "--uninstall", "--agents", "claude")
    check(name, "invalid JSON is left alone on uninstall too", settings.read_text() == "{ not json", out)


def eval_guard() -> None:
    name = "guard-vault"
    home, env = sandbox()
    vault = home / ".mentat"
    (vault / "entries").mkdir(parents=True)
    (vault / "entries/old.md").write_text("x")

    def denied(tool: str, path: Path) -> bool:
        out = hook(GUARD, env, {"tool_name": tool, "tool_input": {"file_path": str(path)}})
        return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"

    check(name, "denies a new file in entries/", denied("Write", vault / "entries/new.md"))
    check(name, "denies a new file in archive/", denied("Write", vault / "archive/new.md"))
    check(name, "allows editing an entry that exists", not denied("Edit", vault / "entries/old.md"))
    check(name, "denies maps, daily and index", all(denied("Write", vault / p) for p in
                                                      ("maps/a.md", "daily/2026-01-01.md", "index.md")))
    check(name, "allows profile.md and everything outside the vault",
          not denied("Write", vault / "profile.md") and not denied("Write", home / "other/entries/new.md"))
    done = subprocess.run([sys.executable, str(GUARD)], input="garbage", env=env, capture_output=True, text=True)
    check(name, "malformed input is allowed silently", done.returncode == 0 and not done.stdout.strip())


def eval_reminder() -> None:
    name = "capture-reminder"
    home, env = sandbox()

    def transcript(commands: list[str]) -> str:
        path = home / f"t{len(list(home.glob('t*.jsonl')))}.jsonl"
        path.write_text("\n".join(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": c}}]}}) for c in commands))
        return str(path)

    busy = transcript(["ls"] * 20)
    fires = lambda sid, path, **extra: (hook(REMINDER, env, {"session_id": sid, "transcript_path": path, **extra}) or {}).get("decision") == "block"

    check(name, "does not fire when the continuation is already a stop hook's", not fires("s0", busy, stop_hook_active=True))
    check(name, "does not fire on a short session", not fires("s1", transcript(["ls"] * 3)))
    check(name, "does not fire when the transcript shows vault.py write",
          not fires("s2", transcript(["ls"] * 20 + ["python3 vault.py write --type bug"])))
    check(name, "fires on a busy session", fires("s3", busy))
    check(name, "does not fire twice in the same session", not fires("s3", busy))


def main() -> None:
    for runner in (eval_settings, eval_guard, eval_reminder):
        try:
            runner()
        except Exception as exc:  # a crashed check is a failed check, not a lost run
            check(runner.__name__, "check ran without crashing", False, f"{type(exc).__name__}: {exc}")
    current = None
    for group, assertion, passed, evidence in RESULTS:
        if group != current:
            current, _ = group, print(f"\n{group}")
        print(f"  [{'PASS' if passed else 'FAIL'}] {assertion}")
        if evidence and not passed:
            print(f"         {evidence}")
    failed = sum(1 for *_, passed, _ in RESULTS if not passed)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} assertions passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
