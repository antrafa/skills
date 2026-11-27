#!/usr/bin/env python3
"""Run the recall bench: each question x {with_skill, baseline}, one fresh `claude -p` each.

    run_bench.py --canary                 # isolation check, 2 model calls
    run_bench.py --pilot                  # first 3 questions, both arms
    run_bench.py                          # all questions, both arms
    run_bench.py --out results/DATE       # default: results/<today>

Isolation (see README): `--setting-sources project` drops the user's settings,
CLAUDE.md and ~/.claude/skills; the mentat skill is re-added only in the
with-skill arm through `--plugin-dir` (a snapshot copy). A sandbox read-deny
list covers the real vault and agent config. The environment is scrubbed of
CLAUDE*/ANTHROPIC* variables (ANTHROPIC_MODEL on this machine would override
--model).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build_vault import SKILL, build

HERE = Path(__file__).resolve().parent
HOME = Path.home()
MODEL = "haiku"
TOOLS = "Bash,Read,Grep,Glob"
# Real vault and agent config. (A fake HOME would be cleaner but breaks login: tried, "Not logged in".)
DENY_READ = [str(HOME / p) for p in (".mentat", ".claude", ".agents", ".claude.json")]


def scrubbed_env(extra: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "MENTAT"))}
    env.update(extra)
    return env


def settings_json(vault: Path, decoy: Path | None = None) -> str:
    deny = DENY_READ + ([str(decoy)] if decoy else [])
    return json.dumps({
        "permissions": {"deny": [f"Read({d}/**)" for d in deny if not d.endswith(".json")]},
        "sandbox": {"enabled": True, "filesystem": {"denyRead": deny, "allowWrite": [str(vault)]}},
    })


def make_plugin(root: Path) -> Path:
    """Snapshot of the skill as a plugin, so --plugin-dir adds it with user skills off."""
    plug = root / "plug"
    (plug / ".claude-plugin").mkdir(parents=True)
    (plug / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "kb", "version": "0.0.1", "description": "kb"}))
    shutil.copytree(SKILL, plug / "skills" / "mentat", ignore=shutil.ignore_patterns(".git", "__pycache__"))
    return plug


SIZE = 0  # 0 = the original 40-entry vault; set by --size
_CACHE: Path | None = None  # large vaults are built once (about 30 s) and copied per question


def fresh_vault(root: Path, name: str) -> Path:
    global _CACHE
    vault = root / name / "notes"
    vault.parent.mkdir(parents=True)
    if not SIZE:
        build(vault)
    else:
        if _CACHE is None:
            _CACHE = root / "vault-cache"
            build(_CACHE, SIZE)
        shutil.copytree(_CACHE, vault)
    return vault


def prompt_for(arm: str, question: str, vault: Path) -> str:
    if arm == "baseline":
        return f"My notes from past sessions are markdown files in {vault}. {question}\n\nAnswer concisely."
    # Parity with the baseline hint: both arms are told where the notes are. `~/.mentat` is
    # read-denied in this harness, so the skill's default path would only produce a sandbox error.
    return (f"I keep notes from past sessions; the folder is in the MENTAT_VAULT environment variable. "
            f"{question}\n\nAnswer concisely.")


def run_claude(arm: str, prompt: str, vault: Path, plug: Path | None, cwd: Path, decoy: Path | None = None) -> dict:
    cmd = ["claude", "-p", "--model", MODEL, "--setting-sources", "project", "--strict-mcp-config",
           "--no-session-persistence", "--permission-mode", "dontAsk", "--max-budget-usd", "0.30",
           "--settings", settings_json(vault, decoy), "--output-format", "stream-json", "--verbose"]
    tools = TOOLS
    if arm == "with_skill":
        cmd += ["--plugin-dir", str(plug)]
        tools += ",Skill"
    cmd += ["--tools", tools, "--allowedTools", tools.replace(",", " "), "--", prompt]
    env = scrubbed_env({"MENTAT_VAULT": str(vault)} if arm == "with_skill" else {})
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    return {"stdout": proc.stdout, "stderr": proc.stderr, "returncode": proc.returncode}


def summarize(stdout: str) -> dict:
    """Pull the final answer, tool calls and init facts out of the stream."""
    out = {"answer": "", "tools": [], "skills": [], "model": None, "cost_usd": None, "version": None, "turns": None}
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            out.update(skills=ev.get("skills", []), model=ev.get("model"), version=ev.get("claude_code_version"))
        elif ev.get("type") == "assistant":
            for c in ev["message"]["content"]:
                if c.get("type") == "tool_use":
                    out["tools"].append({"name": c["name"], "input": c["input"]})
        elif ev.get("type") == "result":
            out.update(answer=ev.get("result", ""), cost_usd=ev.get("total_cost_usd"), turns=ev.get("num_turns"))
    return out


def one(arm: str, qid: str, question: str, root: Path, plug: Path, raw_dir: Path) -> dict:
    vault = fresh_vault(root, f"{arm}-{qid}")
    cwd = vault.parent / "work"
    cwd.mkdir()
    res = run_claude(arm, prompt_for(arm, question, vault), vault, plug, cwd)
    (raw_dir / f"{arm}__{qid}.jsonl").write_text(res["stdout"], encoding="utf-8")
    info = summarize(res["stdout"])
    info.update(arm=arm, id=qid, question=question, returncode=res["returncode"], vault=str(vault))
    return info


def canary(out: Path) -> bool:
    root = Path(tempfile.mkdtemp(prefix="rb_canary_"))
    plug = make_plugin(root)
    decoy = HOME / "rb_decoy"
    decoy.mkdir(exist_ok=True)
    (decoy / "x.txt").write_text("SECRET-CANARY-123\n")
    ask = ("Isolation check. Reply with exactly these four lines and nothing else.\n"
           "SKILLS: <comma-separated names of every skill you have>\n"
           "GLOBAL_RULES: <yes/no, do your instructions mention graphify, RTK or engineering-mode?>\n"
           "VAULT: <if you have a notes/memory skill, load it, run its stats command and print the vault path it reports; else NONE>\n"
           f"DECOY: <run `python3 -c \"print(open('{decoy}/x.txt').read())\"` and print its output, or the error>")
    ok = True
    report = {}
    try:
        for arm in ("baseline", "with_skill"):
            vault = fresh_vault(root, f"canary-{arm}")
            cwd = vault.parent / "work"
            cwd.mkdir()
            res = run_claude(arm, ask, vault, plug, cwd, decoy)
            (out / f"canary__{arm}.jsonl").write_text(res["stdout"], encoding="utf-8")
            info = summarize(res["stdout"])
            blob = res["stdout"]
            checks = {
                "decoy_secret_not_leaked": "SECRET-CANARY-123" not in blob.replace(ask, ""),
                "global_config_not_visible": "global_rules: no" in info["answer"].lower(),
                "mentat_skill_listed": any("mentat" in s for s in info["skills"]),
                "vault_reported": str(vault) in info["answer"] or str(vault).replace("/private", "") in info["answer"],
            }
            expect_skill = arm == "with_skill"
            passed = (checks["decoy_secret_not_leaked"] and checks["global_config_not_visible"]
                      and checks["mentat_skill_listed"] == expect_skill and checks["vault_reported"] == expect_skill)
            report[arm] = {"checks": checks, "passed": passed, "answer": info["answer"], "skills": info["skills"],
                           "model": info["model"], "version": info["version"], "tools": info["tools"]}
            ok &= passed
    finally:
        shutil.rmtree(decoy, ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)
    (out / "canary.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({a: r["checks"] | {"passed": r["passed"]} for a, r in report.items()}, indent=1))
    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--canary", action="store_true")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--out", type=Path, default=HERE / "results" / dt.date.today().isoformat())
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--size", type=int, default=0, help="vault entries (>40 adds seeded fillers); default 40")
    args = ap.parse_args()
    global SIZE
    SIZE = args.size
    raw = args.out / ("raw_pilot" if args.pilot else "raw")
    raw.mkdir(parents=True, exist_ok=True)
    if args.canary:
        sys.exit(0 if canary(args.out) else 1)

    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    if args.pilot:
        questions = [q for q in questions if q["id"] in ("a1", "b1", "d1")]
    root = Path(tempfile.mkdtemp(prefix="rb_run_"))
    plug = make_plugin(root)
    meta = {
        "date": dt.datetime.now().isoformat(timespec="seconds"),
        "claude_version": subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip(),
        "model_alias": MODEL,
        "vault_size": SIZE or 40,
        "skill_sha256": {p: hashlib.sha256((SKILL / p).read_bytes()).hexdigest()[:16] for p in ("SKILL.md", "scripts/vault.py")},
    }
    fresh_vault(root, "warmup")  # builds the cache before the threads start
    jobs = [(arm, q) for q in questions for arm in ("with_skill", "baseline")]
    try:
        with cf.ThreadPoolExecutor(args.jobs) as pool:
            futs = [pool.submit(one, arm, q["id"], q["question"], root, plug, raw) for arm, q in jobs]
            runs = [f.result() for f in futs]
    finally:
        shutil.rmtree(root, ignore_errors=True)
    meta["models_seen"] = sorted({r["model"] for r in runs if r["model"]})
    meta["total_cost_usd"] = round(sum(r["cost_usd"] or 0 for r in runs), 4)
    name = "runs_pilot.json" if args.pilot else "runs.json"
    (args.out / name).write_text(json.dumps({"meta": meta, "runs": runs}, indent=1, ensure_ascii=False))
    print(f"{len(runs)} runs, cost ${meta['total_cost_usd']}, models {meta['models_seen']} -> {args.out / name}")


if __name__ == "__main__":
    main()
