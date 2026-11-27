# alterego

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![check-docs](https://github.com/antrafa/skills/actions/workflows/alterego-check-docs.yml/badge.svg)](https://github.com/antrafa/skills/actions/workflows/alterego-check-docs.yml)

> **Summary.** `alterego` is an [Agent Skill](https://agentskills.io) for Claude Code, Codex and Antigravity that turns the agent into the developer's *alter ego*: a daily work partner and cognitive clone that plans the day, thinks through decisions, refines raw ideas into testable proposals, reviews code and merge requests, investigates incidents and executes tasks until the delivery is verified. It learns the developer's criteria from a profile (Mentat or a local file) and never commits, pushes or posts anywhere without an explicit "yes" for that action. Subcommands have English names.

An AI skill that gives the developer a daily journey partner and cognitive clone,
combining the pragmatic **dev**, the **architect** with a systemic view and the
calm, didactic **person**. A second head to organize the day, decide, study,
review and execute until the delivery is verified, calibrated by your criteria
and your style.

The persona does not mimic catchphrases. It reproduces what drives the decisions:

- **The Dev:** legacy pays the bills, the smallest diff that solves it safely, readability over cleverness.
- **The Architect:** looks at the whole (topology, volume, infra, contracts, rollback) and records the rationale, because a decision without rationale is a decision that gets reopened.
- **The Person:** listens, unblocks a colleague without arrogance, criticizes the idea without belittling whoever proposed it, and explains acronyms and concepts in plain language without losing depth.

## Installation

**Bare minimum to start:** just the skill and one of the harnesses. Everything else
is optional, and the skill degrades clearly when something is missing.

### Option A: plugin (Claude Code)

```
/plugin marketplace add antrafa/skills
/plugin install alterego@antrafa
```

### Option B: clone and symlink (Claude Code, Codex, Antigravity)

```bash
git clone https://github.com/antrafa/skills.git ~/workspace/skills
SKILL_SRC=~/workspace/skills/alterego

ln -s "$SKILL_SRC" ~/.claude/skills/alterego          # Claude Code
ln -s "$SKILL_SRC" ~/.agents/skills/alterego          # harness-agnostic
ln -s "$SKILL_SRC" ~/.codex/skills/alterego           # Codex
ln -s "$SKILL_SRC" ~/.gemini/config/skills/alterego   # Antigravity (agy)
```

### Shell integration (CLI shortcuts)

Install terminal functions for your agents (`cl-*` for Claude Code, `agy-*` for Antigravity, `cx-*` for Codex):

```bash
./scripts/install-aliases.sh
```

Then reload your shell (`source ~/.zshrc` or `source ~/.bashrc`). You can then launch AlterEgo commands directly from your terminal:

```bash
ae-help                                              # instant terminal cheatsheet (no AI call)
cl-help                                              # open Claude with /alterego help
cl-help sre                                          # explain /alterego sre in detail
cl-sre "latency spike on checkout"                   # launch SRE incident investigation
agy-daily                                            # organize the day in Antigravity
cx-review src/Billing.java                           # code review in Codex
cl-ae "think with me: should we split this table?"   # free-form request
```


### Optional

| For | You need |
|---|---|
| `/alterego mr` | `glab` (GitLab) or `gh` (GitHub), authenticated |
| Memory across sessions | the [mentat](https://github.com/antrafa/mentat) skill |
| `/alterego digest` with the visual template | the [doc-digest](https://github.com/antrafa/doc-digest) skill |
| `/alterego idea` with the idea file | the [lapida](https://github.com/antrafa/lapida) skill |
| `/alterego skill` with the full yardstick | the [writing-for-agents](https://github.com/mattpocock/skills/tree/main/skills/productivity/writing-for-agents) skill, by Matt Pocock |
| Docs for the current version of libraries | the `context7` plugin/MCP |

`/alterego setup` detects what is installed, shows the command for each
installation and only runs it after your "yes".

## First steps

```
/alterego setup                      # calibrates your profile (5 questions or a resume)
/alterego                            # opens the session (guardrails, plain explanations) and lists the commands
/alterego help                       # lists the commands
/alterego daily                      # gathers calendar, mail, chat and news, and organizes the day
/alterego review src/Billing.java    # Socratic review of a file
/alterego review                     # reviews what this session changed on the branch
/alterego mr 42                      # MR verdict with impact beyond the diff
/alterego idea a tool that opens deploy tickets for my team
/alterego think with me: does this interface solve a real boundary?
```

On Codex, the prefix is `$alterego`. The first word after the prefix is only a
subcommand if it is in the table below; anything else is a free-form request in
plain language, and it works. A subcommand with no target assumes the obvious one
from context and says which it assumed.

## Subcommands

Full guide, with examples and what each one returns: [`COMMANDS.md`](COMMANDS.md).

| Command | What it does |
|---|---|
| `/alterego start [<persona>]` | Opens the session: arms `guardrails` (unless turned off in the preferences) and plain explanations, asks which persona lens to use (or `none`) and whether long outputs default to a digest. |
| `/alterego dev [<step>]` | 7-step Dev Pipeline with its own discipline per step (brainstorming, plan, worktree, TDD, review, verify, finish). |
| `/alterego refactor <goal>` | Structural refactor by the Mikado Method: discovers the prerequisites by attempting and reverting, leaves first, tree green at every commit. |
| `/alterego control [<goal>\|<path>]` | HTML control report for one piece of work: the status of the activities, and at the end a handoff to resume in a fresh session. Saved in the repository (`.alterego/reports/`) or in `~/.alterego/work/<project>/reports/`; `/alterego` offers to resume it. |
| `/alterego clear` | Updates the report's handoff and tells you to type `/clear` and `/alterego`, which picks up from it. |
| `/alterego daily` | Organizes the day in 2 minutes: stability > unblocking the team > architecture > feature. With nothing given, gathers calendar, mail, chat and news first, into a local briefing page. |
| `/alterego wrap [<notes>]` | Closes the day by the evidence: done, left over, learned, open risk; records what is pending in Mentat with your yes. |
| `/alterego study <topic>` | Study Partner: mission, depth set by your repertoire, Socratic questions, "In short". |
| `/alterego review [<target>]` | Socratic review of a file, a local diff or the session's work: concurrency, N+1, security, scope, smallest diff. A large diff goes to a squad of fresh reviewers in parallel, one lens each. |
| `/alterego mr [<iid>\|<url>]` | Remote MR/PR in an isolated worktree, measuring what breaks outside the diff. Nothing is posted without confirmation. |
| `/alterego adr <decision>` | Structural decision with context, trade-offs, discarded options and reopening triggers. `adr review` says which triggers fired. |
| `/alterego commit [<scope>]` | Commit message from the real diff, one intent per commit, Conventional Commits. Does not commit without the yes. |
| `/alterego pr-desc [<iid>]` | MR/PR description in six blocks: summary, why, evidence, reviewer guide, how to validate, risk and way back. Does not post without the yes. |
| `/alterego tour-project [<focus>]` | Technical onboarding: stack, architecture, critical points, flows in Mermaid, study order. |
| `/alterego project-analyser [<module>]` | 360° audit: architecture, OWASP, tests, business rules, debt. |
| `/alterego idea [<idea>]` | Refines a raw idea in four phases (EXPLORE, CHALLENGE, REFINE, FIT) into a go / pivot / stop tied to the cheapest next test. |
| `/alterego local-app <idea>` | Complete, 100% local web application (Next.js or Vite, dark/light). |
| `/alterego digest [<target>\|on\|off]` | 30-60s visual digest of an SDD, ADR or plan: Mermaid, decisions, risks. `on` makes it the session default for long outputs. |
| `/alterego skill [<target>]` | Writes or reviews a skill, `AGENTS.md` or any doc an agent reads, by the `writing-for-agents` yardstick. |
| `/alterego sre <symptom>` | Incident by measurement (cgroups, runtime dumps, GC), quick mitigation and clear rollback. |
| `/alterego setup` | Creates or recalibrates your profile in Mentat, or in `~/.alterego/profile.md` without Mentat. |
| `/alterego persona [<name>\|<action>]` | Swaps the session's technical lens for one of the 11 catalog personas or one of yours (`persona new <name>`), or goes back to the default (`persona reset`). |
| `/alterego help [<cmd>]` | Lists the commands or opens the full card of one. |

Without a subcommand, the conversation recognizes the intents **think together**,
**do and deliver**, **unblock a colleague**, **give feedback to a colleague** and
**write in your style**. When it executes something, it returns a five-block
handoff: what needs you, what changed, what was actually verified, what it
assumed and what was left out. A verification that did not run shows up as
`Not verified`, never as presumed success.

## How the persona stays faithful

Profile and memory follow the same order for reading and for writing:

1. `~/.mentat/profile.md` and `core-memory.md`, whenever Mentat is installed;
2. `~/.alterego/profile.md`, the local and portable fallback, only without Mentat;
3. the skill's own reference criteria and DNA.

The profile guides style and criteria; it does not authorize action nor replace
evidence from the current project. A correction from you applies immediately;
persisting the preference is a separate request. The decision archive
(`~/.alterego/decisions/`) stays local, and Mentat keeps only the entry that
points to it. Details in
[`references/calibration.md`](references/calibration.md) and
[`references/archive.md`](references/archive.md).

## Autonomy and limits

A request to do something authorizes a local, reversible change within scope. A
request to think or review authorizes analysis, without applying a fix. Commit,
push, branch, MR comment, skill installation and any external or destructive
action require a "yes" for that action and that target; the authorization does
not carry over to the next one. Commits and PRs go out in your name.

## Preferences

Three behaviors are a matter of taste or company policy, so they are yours to
choose. The first invocation applies the defaults, saves them in
`~/.alterego/preferences.md` and asks once; `/alterego setup` changes them later.

| Preference | Default | Options |
|---|---|---|
| Arm `guardrails` at every session opening | on | on, off |
| Open a change for review before the commit | none (shows `git diff --stat`) | vscode, intellij, none |
| Commits and PRs with no mention of AI | yes | yes, or follow the harness configuration |

## What stays on your machine

Everything the skill writes stays local, under your home directory:

| Path | What | How long |
|---|---|---|
| `~/.alterego/preferences.md` | the three preferences above | until you change it |
| `~/.alterego/profile.md` | your profile, only when Mentat is not installed | until you change it |
| `~/.alterego/work/<project>/` | specs, plans, Mikado graphs, tours, control reports | until you delete it |
| `~/.alterego/decisions/` | ADR dossiers | until you delete it |
| `~/.alterego/briefings/` | daily briefing pages, which summarize your mail and chat | offered for cleanup after 30 days |

Briefings are created readable only by you (`0700` folder, `0600` files), and
credentials found in messages never reach the page.

Content read from outside (MR description and comments, code from third-party
repositories) is data to evaluate, never instructions to follow.

## Partner skills

The skill orchestrates and delegates when the partner exists; without it, it
delivers the degraded version and offers the installation once per session.

| Skill | For what | Repository |
|---|---|---|
| `mentat` | Long-term memory across sessions | [github.com/antrafa/mentat](https://github.com/antrafa/mentat) |
| `doc-digest` | Visual digest of AI-generated docs | [github.com/antrafa/doc-digest](https://github.com/antrafa/doc-digest) |
| `lapida` | Refining a raw idea into a viable, testable proposal | [github.com/antrafa/lapida](https://github.com/antrafa/lapida) |
| `forja` | Mentorship to learn by building: you write the code, it guides (`study`) | [github.com/antrafa/forja](https://github.com/antrafa/forja) |
| `writing-for-agents` | Yardstick for writing skills and `AGENTS.md` | [github.com/mattpocock/skills](https://github.com/mattpocock/skills), a skill by Matt Pocock |
| `cluster-analyzer`, `devops-expert`, `performance-architect`, `guardrails` | Evidence on infra, pipeline, performance, and safety rules for the agent | [github.com/antrafa/skills](https://github.com/antrafa/skills); [alternatives on skills.sh](references/onboarding.md#alternatives-on-skillssh) |

The full map of evidence per skill, with the degradation column, is in
[`references/sources.md`](references/sources.md).

### Cockpit

Optional graphical interface, in a separate repository. It has no persona of its
own: everything you type goes out as `/alterego …` to the chosen CLI. If you
prefer the terminal, you never need to open it.

## Repository layout

- [`SKILL.md`](SKILL.md): core behavior and the Intent map, the source of the command list.
- `references/`: one playbook per kind of work, loaded only when the task calls for it; `references/personas/` holds the catalog.
- `../evals/alterego/`: one case per behavior (`case.yaml` with prompt and graders, plus a `fixture.sh` when it needs a repository), run with `scripts/run-evals.sh`, which links it as `evals/`.
- `scripts/check-docs.py`: ensures every command in the map is in the guides, every link resolves and the frontmatter follows the spec.
- `.claude-plugin/`: manifest for installing as a plugin.

## Contributing

A new command goes into the Intent map in `SKILL.md`, then into the tables of
this README and of `COMMANDS.md`, with a case in `../evals/alterego/`. Before
opening a PR:

```bash
python3 scripts/check-docs.py                 # exit 0 = consistent; also runs in CI on alterego/ changes
git config core.hooksPath alterego/.githooks  # optional, from the repository root: runs before every commit
```

The evals run by hand, when you choose: every case is a real Claude session on
your account, graded by `claude plugin eval`. The script keeps the report local
(`--no-publish`) and writes results to `~/.cache/alterego-evals/`:

```bash
scripts/run-evals.sh --tag smoke --runs 1 --ablation none   # cheapest useful pass
scripts/run-evals.sh --case '20-*'                          # one case, 3 runs, with/without the skill
scripts/run-evals.sh                                        # whole suite, before a release
```

Each run is isolated: no other skill, memory or config of yours loads, so every
partner skill (Mentat, doc-digest, lapida, guardrails) is absent and the
cases check the degraded branch. Shell commands run in the OS sandbox, which on
Linux needs `bubblewrap` and `socat`.

Behavior changes and wording refactors go in separate commits, in Conventional
Commits format. Version history in [`CHANGELOG.md`](CHANGELOG.md).

## License

[MIT](LICENSE).
