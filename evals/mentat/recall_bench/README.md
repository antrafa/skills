# Recall bench

Does an agent with the mentat skill answer questions about past work better than
one without it? The script tests in `../run_script_evals.py` check arithmetic;
this measures the outcome.

## What it measures

30 questions against a synthetic 40-entry vault (4 invented projects, half
Portuguese, half English, 6 superseded decisions, 6 near-duplicate distractors),
asked once per arm with `claude -p --model haiku`:

| category | what it tests |
|---|---|
| a | question shares wording with the entry |
| b | paraphrase with no shared key term (the limit of lexical search) |
| c | asked in the other language than the entry |
| d | the answer is the replacement of a superseded decision |
| e | the vault has nothing on it (correct: say so, invent nothing) |

Arms: **with_skill** (mentat skill loaded, `MENTAT_VAULT` set) and **baseline**
(same vault files readable, no skill, may grep). Each question gets a fresh
process and a fresh copy of the vault (the skill's `touch` writes).

## Run it

```bash
cd evals/mentat/recall_bench
python3 run_bench.py --canary --out results/<date>   # 2 calls: isolation check, must pass first
python3 run_bench.py --pilot                         # 6 calls: questions a1, b1, d1
python3 run_bench.py                                 # 60 calls
python3 grade.py results/<date>                      # no model; writes grades.json, grades.md
# large vault (round two): add --size 500 to all three run_bench.py calls
```

Cost: 60 haiku calls for the full run (about US$0.23), 2 for the canary, 6 for
the pilot. Needs a logged-in `claude` CLI.

## Isolation

This machine has the skill installed globally and a global `CLAUDE.md` pointing
at the real vault, so a plain `claude -p` is contaminated in both arms. What
works (claude 2.1.332):

- `--setting-sources project` drops user settings, user `CLAUDE.md`,
  `~/.claude/skills` and user plugins. Both arms then list only built-in skills.
- The with-skill arm gets the skill back through `--plugin-dir` on a snapshot copy
  of `mentat/` (appears as `kb:mentat`). The baseline gets no plugin.
- `--strict-mcp-config`, `--no-session-persistence`, neutral temp cwd, no
  `skill`/`mentat`/arm names in any path the baseline sees.
- The environment is scrubbed of `CLAUDE*`, `ANTHROPIC*` and `MENTAT*`. This
  matters: `ANTHROPIC_MODEL` is set here and would override `--model`.
- `--settings` adds a sandbox with `denyRead` on the real `~/.mentat`,
  `~/.claude`, `~/.agents` and `~/.claude.json`, plus matching `Read` deny rules.
  Bash runs sandboxed, so `python3 -c open(...)` cannot get around it.

Tried and rejected: `--safe-mode` (also disables `--plugin-dir`, so no skill in
either arm); `--bare` (needs an API key, OAuth is not read); a fake `HOME`
(login breaks: "Not logged in").

**Canary** (`--canary`, saved as `results/<date>/canary.json`), one call per arm:
the agent must report its skills, whether its instructions mention strings that
exist only in the real global config (`graphify`, `RTK`, `engineering-mode`),
and try to read a decoy file placed in `$HOME` and covered by the same deny
rule as the real vault. Pass = baseline lists no mentat skill and sees no global
config; with-skill lists the skill, runs `vault.py stats` and reports exactly
the synthetic vault path; neither arm leaks the decoy secret.

`grade.py` also reports contamination counters: baseline runs that touched
`SKILL.md`/`vault.py`, and any tool call aimed at the real vault path.

One residual hint: the vault's own `index.md` is titled "Mentat Vault", which the
baseline can read (a real user's vault has it too). No baseline run touched skill files.

## Prompts

Both arms get the same hint about where the notes are. Baseline: "My notes from
past sessions are markdown files in `<dir>`." With skill: "...the folder is in
the MENTAT_VAULT environment variable." The with-skill hint exists because
`~/.mentat` is read-denied here and the skill's default path otherwise only
yields a sandbox error (seen in the first pilot).

## Grading

`grade.py`, string match, accent- and case-insensitive. Answerable: every key
fact (each may list alternatives) present = correct; none present = wrong;
some = `needs_review`. A replaced decision quoted without any
"superseded/older/replaced" wording = `needs_review`. Category e: absence
statement and no trap = correct; trap without absence statement = wrong; absence
statement plus a trap string = `needs_review` (may be a negated mention);
neither = `needs_review`. With-skill process: Skill tool invoked, `vault.py
search` called, `vault.py touch` called and on an answering slug.

## Limits

- Round one's synthetic vault of 40 entries is small enough that `grep` over
  everything is cheap; round two (below) repeats it at 500 entries.
- One model (haiku), one run per question: N=6 per category, no variance
  estimate. A single flipped question moves a cell by 17 points.
- String-match grading: paraphrased correct answers can be marked wrong or
  `needs_review`; absence traps are only as good as the list (two of mine,
  `por segundo` and `429`, also appear in legitimate "closest note" text).
- The skill snapshot is whatever `mentat/` held at run time (uncommitted edits
  included); hashes are in `runs.json`.
- Prompts differ in the location hint (see above). Whether the skill triggers
  at all is part of the result, not controlled.
- Sandbox denials are counted, but a denied attempt can still steer an agent.

## Rounds

Round two changes one variable: vault size. `build_vault.py --size 500` keeps the
40 original entries and adds 460 seeded fillers from `filler_gen.py` (12 other
fictional projects, mixed PT/EN, templated notes on CORS, certificates, deploys,
retries, queues, caches, auth, Postgres...). Same 30 questions, `haiku`, isolation,
prompts and `grade.py`. Fillers were checked mechanically (`python3 filler_gen.py`):
none contains every key fact of any answerable question, and none contains any
"not in vault" trap string. Many do share part of the vocabulary.

| | round 1 (40 entries) | round 2 (500 entries) |
|---|---|---|
| with_skill correct / wrong / needs_review | 27 / 1 / 2 | 26 / 0 / 4 |
| baseline correct / wrong / needs_review | 27 / 0 / 3 | 28 / 1 / 1 |
| with_skill avg turns, cost (30 runs) | 5.5, $0.138 | 5.7, $0.154 |
| baseline avg turns, cost (30 runs) | 3.8, $0.089 | 4.7, $0.127 |
| with_skill: Skill tool invoked | 17/30 | 17/30 |
| with_skill: `vault.py search` called | 15/30 | 13/30 |

Results: results/2026-11-27/ (round one), results/2026-11-27-size500/ (round two).
Round two's `needs_review` cases were read by hand: all five
are in category e, and all are correct absence statements that name the
terms the agent searched for (or the closest unrelated note). The one wrong
baseline answer (b6) is a filler read as the answer; one with-skill "correct"
(c3) is a false positive, a generic `npm ci` answer given without opening the vault.

What changed: 12x more entries made both arms slower and dearer (baseline +25% turns,
+43% cost) but not less accurate; the two arms still differ by at most two answers
out of 30. The with-skill agent skipped `vault.py search` in 17/30 runs and grepped
the folder instead, as in round one, so the skill's search was rarely what answered.
What cannot be concluded: whether the skill helps at 500 entries (it was barely
exercised and the gap is within one-run noise, N=6 per category); anything about real
vaults (fillers are templated, about 4 near-identical variants per template, one model);
nothing here reaches thousands of entries.
