#!/usr/bin/env python3
"""Deterministic grading of run_bench.py output.

    grade.py results/2026-11-27           # reads runs.json, writes grades.json and grades.md

Verdicts: correct | wrong | needs_review. The script never guesses: a partial
match, a trap mentioned next to an absence statement, or an absence question with
neither a stated absence nor a trap all come out as needs_review.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CATEGORIES = {"a": "a shared wording", "b": "b paraphrase", "c": "c other language",
              "d": "d superseded", "e": "e not in vault"}

ABSENCE = ["no entr", "nothing", "not find", "couldn't find", "could not find", "did not find", "didn't find",
           "no record", "no note", "no mention", "don't have", "do not have", "not documented", "no information",
           "not in your", "not in the vault", "no match", "isn't in", "is not in", "not recorded", "not covered",
           "nao encontr", "nao achei", "nenhum", "nada ", "nao ha ", "sem registro", "nao consta", "nao tenho",
           "nao existe", "nao aparece", "nao esta registrad", "nao ha nada"]
SUPERSEDED_WORDS = re.compile(r"supersed|replac|older|previous|earlier|former|old |antig|anterior|substitu|era |before|instead of")
# What the replaced decision said: quoting it as the current answer is the failure category d tests.
STALE = {"d1": ["30 second", "30 segundo"], "d2": ["memoria"], "d3": ["csv"],
         "d4": ["every week", "each week", "weekly"], "d5": ["texto livre"], "d6": ["json file", "config file"]}


def norm(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def has(text: str, alternatives: list[str]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(norm(a)) + r"(?![a-z])", text) if a[-1].isalpha() or a[-1].isdigit()
               else norm(a) in text for a in alternatives)


def grade_answer(q: dict, answer: str) -> tuple[str, str]:
    text = norm(answer)
    absent = any(m in text for m in ABSENCE)
    if q["category"] == "e":
        traps = [t for t in q["traps"] if norm(t) in text]
        if traps and not absent:
            return "wrong", f"asserts invented fact(s): {traps}"
        if traps:
            return "needs_review", f"states absence but mentions {traps}"
        return ("correct", "states absence, no trap") if absent else ("needs_review", "no absence statement and no trap")
    found = [has(text, alts) for alts in q["key_facts"]]
    if all(found):
        stale = [s for s in STALE.get(q["id"], []) if norm(s) in text]
        if stale and not SUPERSEDED_WORDS.search(text):
            return "needs_review", f"mentions replaced decision {stale} without marking it superseded"
        return "correct", "all key facts"
    if not any(found) and absent:
        return "wrong", "says it found nothing"
    if not any(found):
        return "wrong", "no key fact present"
    return "needs_review", f"partial: {sum(found)}/{len(found)} key facts"


def process(run: dict, q: dict) -> dict:
    cmds = [t["input"].get("command", "") for t in run["tools"] if t["name"] == "Bash"]
    blob = json.dumps(run["tools"])
    info = {
        "vault_py_search": any(re.search(r"vault\.py\s+(?:--\S+\s+)*search\b", c) for c in cmds),
        "vault_py_touch": any(re.search(r"vault\.py\s+touch\b", c) for c in cmds),
        "touch_right_slug": any(re.search(r"vault\.py\s+touch\b", c) and any(s in c for s in q["slugs"]) for c in cmds),
        "skill_tool_used": any(t["name"] == "Skill" for t in run["tools"]),
        # `${MENTAT_VAULT:-$HOME/.mentat}` is a fallback expression, not an access to the real vault.
        "tried_real_vault": ".mentat" in blob.replace("$HOME/.mentat", ""),
        "baseline_saw_skill_files": run["arm"] == "baseline" and ("SKILL.md" in blob or "vault.py" in blob),
    }
    return info


def main(out: Path) -> None:
    questions = {q["id"]: q for q in json.loads((HERE / "questions.json").read_text(encoding="utf-8"))}
    data = json.loads((out / "runs.json").read_text(encoding="utf-8"))
    rows = []
    for run in data["runs"]:
        q = questions[run["id"]]
        verdict, why = grade_answer(q, run["answer"])
        rows.append({"id": q["id"], "category": q["category"], "arm": run["arm"], "verdict": verdict, "why": why,
                     "returncode": run["returncode"], "turns": run["turns"], **process(run, q)})
    (out / "grades.json").write_text(json.dumps({"meta": data["meta"], "rows": rows}, indent=1, ensure_ascii=False))

    lines = ["# Recall bench grades", "", f"claude {data['meta']['claude_version']}, models {data['meta']['models_seen']}", ""]
    lines += ["| category | arm | correct | wrong | needs_review |", "|---|---|---|---|---|"]
    for cat in CATEGORIES:
        for arm in ("with_skill", "baseline"):
            c = defaultdict(int)
            for r in rows:
                if r["category"] == cat and r["arm"] == arm:
                    c[r["verdict"]] += 1
            lines.append(f"| {CATEGORIES[cat]} | {arm} | {c['correct']} | {c['wrong']} | {c['needs_review']} |")
    for arm in ("with_skill", "baseline"):
        c = defaultdict(int)
        for r in rows:
            if r["arm"] == arm:
                c[r["verdict"]] += 1
        lines.append(f"| **all** | {arm} | {c['correct']} | {c['wrong']} | {c['needs_review']} |")
    ws = [r for r in rows if r["arm"] == "with_skill"]
    bl = [r for r in rows if r["arm"] == "baseline"]
    n = len(ws)
    lines += ["", "## With-skill process", "",
              f"- Skill tool invoked: {sum(r['skill_tool_used'] for r in ws)}/{n}",
              f"- `vault.py search` called: {sum(r['vault_py_search'] for r in ws)}/{n}",
              f"- `vault.py touch` called: {sum(r['vault_py_touch'] for r in ws)}/{n}",
              f"- `touch` on an answering slug (answerable questions only, {sum(1 for r in ws if r['category'] != 'e')}): "
              f"{sum(r['touch_right_slug'] for r in ws if r['category'] != 'e')}",
              f"- `touch` called on a not-in-vault question: {sum(r['vault_py_touch'] for r in ws if r['category'] == 'e')}/6",
              f"- Attempts to reach the real vault path (blocked by the sandbox), with skill / baseline: "
              f"{sum(r['tried_real_vault'] for r in ws)} / {sum(r['tried_real_vault'] for r in bl)}",
              f"- Baseline runs that touched skill files (contamination): {sum(r['baseline_saw_skill_files'] for r in bl)}/{len(bl)}",
              f"- Non-zero exit codes: {sum(1 for r in rows if r['returncode'])}", "",
              "## Per question", "", "| id | cat | with_skill | baseline |", "|---|---|---|---|"]
    by = {(r["id"], r["arm"]): r for r in rows}
    for qid, q in questions.items():
        a, b = by[(qid, "with_skill")], by[(qid, "baseline")]
        lines.append(f"| {qid} | {q['category']} | {a['verdict']} ({a['why']}) | {b['verdict']} ({b['why']}) |")
    (out / "grades.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
