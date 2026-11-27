#!/usr/bin/env python3
"""Build the synthetic recall-bench vault by driving vault.py (so it is a valid vault).

    build_vault.py <target-dir> [--size N]   # target must not exist or be empty
    # --size N (>40): the 40 original entries plus N-40 seeded fillers from filler_gen.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[2] / "mentat"


def build(target: Path, size: int = 0) -> None:
    env = {**os.environ, "MENTAT_VAULT": str(target)}
    vault = [sys.executable, str(SKILL / "scripts" / "vault.py")]
    subprocess.run(["bash", str(SKILL / "scripts" / "init-vault.sh")], env=env, check=True, capture_output=True)
    spec = json.loads((HERE / "vault_spec.json").read_text(encoding="utf-8"))
    if size > len(spec):
        from filler_gen import generate
        spec += generate(size - len(spec))
    for item in spec:
        cmd = vault + ["write", "--type", item["type"], "--slug", item["slug"], "--title", item["title"],
                       "--summary", item["summary"], "--project", item["project"], "--tags", item["tags"],
                       "--body", "-"]
        if item["related"]:
            cmd += ["--related", item["related"]]
        subprocess.run(cmd, env=env, check=True, input="\n".join(item["body"]) + "\n", text=True, capture_output=True)
    for item in spec:
        if item["supersedes"]:
            subprocess.run(vault + ["supersede", "--slug", item["supersedes"], "--by", item["slug"]],
                           env=env, check=True, capture_output=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]), int(sys.argv[sys.argv.index("--size") + 1]) if "--size" in sys.argv else 0)
