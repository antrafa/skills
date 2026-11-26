# Changelog

Format from [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/). The skill version lives in `SKILL.md`
(`metadata.version`) and in `.claude-plugin/plugin.json`.

## [Unreleased]

## [3.3.0] - 2026-11-26

Fewer stops inside the pipeline, the squad on remote MRs, and the session's lens carried into the squad and the handoff.

### Changed
- Autonomy: in `dev` step 4 and in `refactor`, one yes asked as the cycle starts can cover the plan's local commits on the branch created for the work. It never covers a push, another branch or work outside the plan; without it, every commit still needs its own yes.
- `mr`: a diff past the squad threshold goes to the review squad, run over the review worktree; batches of 5 files remain for a harness without subagents or a quick look.
- Review squad: an active persona forces the lens it maps to (`appsec` → Security, `qa-testing` → Tests, `software-architect` → Architecture, `sre-devops` → State and rollback, `requirements-analyst` → Acceptance) and its card goes into that reviewer's prompt.
- `control`: the handoff carries the commands that restore the session's persona and digest mode.
- `dev`: the roadmap widget becomes one line without emoji, shown when a step opens or closes instead of on every reply. Step 7 records the learning in `~/.alterego/journal.md` when there is no Mentat.
- `tour-project` and `project-analyser` save to dated files (`tours/YYYY-MM-DD-<focus>.md`, `analyses/YYYY-MM-DD-<scope>.md`), so a focused run no longer overwrites the full one.
- `project-analyser` uses the skill's single severity scale (Critical, Warning, Note) and a diagnostic matrix in place of a health score.
- `local-app` lists the current folder before scaffolding and asks once when it is not empty; an existing file is never overwritten.
- The Tutor rule in `playbook-decision.md` reads the profile's four grades (novice to expert).
- Persona cards share section names (*Output format*, *Signature phrases*); `persona new` no longer requires *Finding priority*.
- Review yardstick and troubleshooting examples are stack-neutral, with the stack named only as an example.

### Fixed
- `mr-flow.md` and `deliverables.md` call the review yardstick by one name.
- `sources.md` points to where `doc-digest` actually writes; `archive.md` lists `preferences.md`, `aliases.sh` and `studies/`; the briefing page list is numbered 1 to 6.

### Changed
- `references/playbook-delivery.md`: `pr-desc` opens with a visual summary, adds an Evidence block (before and after the author ran) and turns "Out of scope" into "Risk and side effects", which always states whether the change is a one-way or two-way door and its blast radius.
- `references/playbook-troubleshooting.md`: the diagnosis memo gains a 6th item, the follow-up safeguard (alert, regression test, pitfalls entry) that keeps the incident from recurring unnoticed.
- `references/playbook-refactor.md`: the closing checklist asks for the debt deliberately left behind to be named.
- `references/report-design.md`: only links in the content open in a new window; side-menu links navigate in the same window, since they lead to pages of the same set.
- `references/report-design.md`: the main container gets `align-content: start`, so a page shorter than the window (an accordion with everything closed) does not stretch its rows and gaps.
- `references/report-design.md`: the expandable list turns off the generic `<details>` triangle in both states, closed and open, so it does not come back as an extra grid column when an item opens.
- `references/report-design.md`: every link opens in a new window (`target="_blank" rel="noopener"`), except links to a section of the same page; in a set of reports the shared menu script marks them, including links drawn after load.
- `references/report-design.md`: a Language section. Reports are written for someone outside the subject: plain word before the technical term, acronyms spelled out or swapped, the situation before the mechanism, every number saying what it means, machine IDs only in the proof, an "In short" with Today and After, findings in three parts (in plain words, why it matters, proof) and chips that name the weight in plain words.
- `briefing`: the page opens with the top from the design; the counts go in sentences with the number in bold, no longer in tiles.
- `mr-flow`: an HTML review report follows `report-design.md` or the user's own design, as decided in `playbook-control`, instead of always `~/.claude/DESIGN.md`.
- `references/report-design.md`: reports drop the header band and the number tiles. A fixed side menu lists the sections (or the sibling pages of a set, with a state indicator each); the top is a kicker with the measurement dates, an H1 written as a sentence and state bars with one segment per item; long evidence goes in an expandable list, and pending work in a next-actions table with owner and when. A set of reports shares one stylesheet and one menu script.
- `/alterego control`: the report opens with the top from the design and "In short"; the handoff moves to the last section, linked from the side menu, since machine text goes at the end of the page.
- The eval suite moved to `../evals/alterego/`, outside the installed skill, so an install no longer ships fixtures with deliberate vulnerabilities and fake secrets. `scripts/run-evals.sh` links it back as `evals/`.

### Added
- Autonomy: a change ready for the user to check is opened in the editor the `review-editor` preference names, and the commit is proposed only after their review.
- `daily` with nothing given gathers the desk itself: today's calendar, mail and chat since the last briefing from whatever is connected, yesterday's pending items from Mentat, and news on the profile's topics. The same board runs on it and ends on a local page (`~/.alterego/briefings/`) with the first step on top. Read-only; credentials in messages never reach the page; a source with no connector is named as missing, never guessed (`references/briefing.md`).
- Review squad: the security scanners that are installed (gitleaks always, semgrep when the Security lens runs, the ecosystem's dependency audit when a manifest changed) run before the dispatch, and their output goes to the Security lens as evidence. A secret gitleaks finds is a Critical on its own; a missing scanner is listed under what was left out, never installed.
- Review squad: an **Approach** lens that assumes the diff is correct and asks whether it should exist in this shape — a fix at the symptom while the cause lives upstream, a second copy of a helper the repository has, a much smaller change that solves the same problem, a workaround over a removable cause. Runs when what the change is for is stated; dropped after Tests when more than five lenses apply.
- Autonomy: agreeing with an idea is not a request to execute it; a branch is created with `--no-track`, so a remote base never becomes its upstream.
- Execution: remove only what your own change left unused; pre-existing dead code goes to *Out of scope*. The Dev's DNA now also cuts error handling for scenarios that cannot happen.
- `/alterego control [<goal>|<path>]`: one HTML control report per piece of work, updated in place — a handoff on top that a fresh session resumes from, the activities with state and evidence below. On creation it asks where to save: the repository's `.alterego/reports/` (kept out of git through `.git/info/exclude`) or `~/.alterego/work/<project>/reports/`, the default with no answer. Once it exists, `dev` updates it at each Safe Context-Clear point and `refactor` after each leaf. Eval 42 covers it.
- `/alterego clear`: saves the handoff (asking whether to keep a report) and tells the user to type `/clear` and `/alterego`. Clearing is the harness's command; a skill cannot run it.
- `references/report-design.md`: the default design for HTML reports. When the user has their own `DESIGN.md`, the skill asks once which to use and records the answer in the profile.
- `scripts/install-aliases.sh`: installs terminal aliases for the commands (`cl-*` for Claude Code, `agy-*` for Antigravity, `cx-*` for Codex) in `~/.alterego/aliases.sh`, idempotent, with dry run and uninstall.
- `dev verify` and `mr`: blast radius — name the single fact a risky boundary change is safe because of, and prove it at level 4 of the evidence ladder (a runnable test or script against real code). The MR flow names where grep stops: wire formats, database columns, queue payloads, consumers in other repositories.
- `refactor` and the Architecture lens: Chesterton's Fence — an abstraction, fallback or check is deleted only after `git log -S` or `git blame` shows why it was put there.
- Conformance lens and the `dev review` reviewer: silencing a compiler or linter, skipping or weakening tests, or inflating timeouts to turn red into green is a finding at confidence 95.
- `dev tdd` and `troubleshooting`: two failed attempts on one premise stop the guessing; the premise is written down and attacked before a third fix.
- `wrap` sweeps the session transcript for the user's corrections and for discovered workspace facts, as "Learned" candidates. A secret is never a candidate, only where it lives.
- Preferences, asked once on the first invocation and saved in `~/.alterego/preferences.md`: arming `guardrails` at every opening, the editor a change opens in for review, and whether commits and PRs mention AI. Defaults keep the previous behavior, except the editor, which defaults to none (`git diff --stat`). The questions never block the work. Eval 55 covers it (`references/preferences.md`).
- Briefing pages are created readable only by the user (`0700` folder, `0600` files), pages older than 30 days are offered for deletion, and the README lists everything the skill keeps on disk.

### Changed
- Autonomy: every commit and every push needs its own "yes"; an earlier approval never carries over, not even for the same repository, branch or change.
- `dev verify`: the gate counts only on a branch current with its base — fetch, and when the base moved, propose the rebase or merge the repository uses and run the gate again after the user's yes; a conflict blocks. A repository with nothing to run is the first blocker, no longer a line under "could not run". The handoff opens with two lists, **Blocks** and **Needs your look**, and a blocker reaches `dev finish` only with the user's written reason, carried into the PR description. Evals 43 and 44 cover it.
- Review rework: the Security lens also re-reviews a fix that touches what triggers it, whichever lens raised the finding.
- Correctness lens: a Critical names the input, state or sequence that reaches the line; with no path shown it is a Note.
- `/alterego` and `start` look for an open control report — current folder, repository, global folder — in parallel with arming `guardrails`, and offer once to resume from the most recent. A hand-written report in the current folder counts if it has a handoff. Eval 41 covers it.
- `study` suggests `forja` when the topic is "build X with Y" and `forja` is installed with a track for Y: you write the code, it guides and checks each Delivery. The catalog described `forja` as scaffolding and templates, the opposite of what it does; `sources.md`, the README and onboarding now describe it as mentorship tied to `study`.
- `pr-desc` writes five blocks: a **Reviewer guide** (where to start, what is mechanical noise) between Why and How to validate. A repository template still wins.
- Calibration: the mechanism first in 1-2 sentences, and diagrams built in steps for a flow with 3 or more parts; `study` follows it.
- `ae-help` lists the subcommands from the same `COMMANDS` array as the aliases, and `check-docs.py` checks that array against the Intent map; the hand-written list had fallen six commands behind.
- Partner catalog: `cluster-analyzer`, `devops-expert`, `performance-architect` and `guardrails` point to the public `antrafa/skills` repository instead of an internal one, and the skills.sh table becomes a list of alternatives.
- The description says what the skill does and when not to use it. Evals 46-54 cover the natural-language triggers in English and Portuguese, three near-miss negatives, agreeing without approving, and a commit approval that does not carry over.

### Fixed
- `install-aliases.sh`: `cx-ae` passed the literal text `$alterego${*:+ }$*` to Codex instead of `$alterego <args>`.
- `install-aliases.sh --uninstall` replaced the shell rc file with a regular file, breaking a dotfiles symlink and resetting its permissions; it now rewrites the file in place.
- `check-docs.py` read an Intent map cell with an escaped pipe (`start [<persona>\|none]`) as two cells.

### Removed
- The `skill-loaded` grader from the eval cases. It searched the trace for a heading of `SKILL.md`, but a prompt that opens with `/alterego` expands the skill into the first message, which `claude plugin eval` does not record in the trace, so it failed on every run while the skill was in play. The behavior graders already cover what matters; case 06 keeps its negative check, which the trace can still see.

## [3.2.0] - 2026-09-30

Review goes to a squad of fresh reviewers, the session opens in one call, and working files live outside the repository.

### Added
- `/alterego` with no subcommand opens the session without asking anything: it arms `guardrails`, turns on plain explanations, keeps the default clone with digest off and shows the command list from `help`. In a session already open it only shows the list. Eval 39 covers it.
- Review squad: `/alterego review` with no target reviews the work on the current branch, commits since the base plus what is not committed. A diff over ~150 lines or 5 files, or one that touches infrastructure, goes to up to five fresh reviewers in parallel, one lens each — correctness, conformance, security, state and rollback, tests, architecture, acceptance against a spec or plan. They see the diff and never the session, report only findings with confidence 75 or more, and every Critical and Warning is checked against the code before it is shown. `dev review` uses the squad on the same threshold. Lenses in `references/review-squad/`; the mechanisms (one closed scope per reviewer, confidence floor, self-validation, merge by file and line) are adapted from another review agents, rewritten. Eval 40 covers it.

### Changed
- Working files leave the repository. Specs, plans, Mikado graphs, tours and analyses go to `~/.alterego/work/<project>/`, where `<project>` is the main checkout's directory name, shared by its worktrees; they used to default to `docs/specs/`, `docs/plans/`, `docs/refactor/`, `docs/tour-project/` and `docs/project-analyser/` inside the repository. A path the user names still wins. No step needs an issue or a tracker.
- `dev` conception asks less and pins more. Questions come in one numbered round grouped by scope, actors, constraints, and data and integrations, after a hypothesis of the impact and a check that nothing already answers them, with three rounds at most. The bounded path's design in the chat now has a fixed shape — current, expected, probable files, the test that goes red first and one to three acceptance criteria — so review's Acceptance lens has a contract on ordinary work too. The architectural spec gains current and expected behavior, scope in and out, probable files, risks and the sources actually read.
- `dev verify` rereads every acceptance criterion against the code and the test that meet it before any commit; one not met sends the work back to TDD.
- `dev` loops have limits. TDD stops after three failed attempts at the same red and reports; anything outside the task goes to the handoff as a note, never into the diff. Rework after review fixes only the Critical and Warning findings, re-reviews only the fix and stops after two rounds.
- `dev plan` splits a delivery into one plan per repository and stack, each with its contracts to its siblings, only its own criteria, the landing order and an out-of-scope pointer to the sibling.
- Opening the session is faster. `/alterego` and `/alterego help` answer from `SKILL.md` alone, where the command list rules now live, and their only tool call is invoking `guardrails`. `start` runs in one turn, with the `guardrails` call and the persona catalog read in parallel. The profile is resolved the first time a task needs it, not when the session opens.

## [3.1.0] - 2026-09-28

The Dev Pipeline runs on its own discipline, with no plugin, and the session opens in plain language.

### Added
- `/alterego idea`: refines a raw idea — a business, an internal tool, a personal project — through the four phases of the partner skill [lapida](https://github.com/antrafa/lapida) (EXPLORE, CHALLENGE, REFINE, FIT), ending in a go, pivot or stop tied to the cheapest next test. CHALLENGE runs through the `devils-advocate` lens; without the skill, the same phases run inline in the chat and the installation is offered once. Eval 38 covers the degraded branch.
- Digest session mode: `/alterego digest on | off`, or `yes` to the new digest question in `start`. While on, long outputs — plan, SDD, ADR, spec, MR description, analysis report, or any reply past ~80 lines — are written in full to a file and reach the chat as their digest, with the path. Code, diffs, commit messages, the handoff and short replies are left as they are. Off by default.
- Plain explanations, turned on by `start` for the whole session: a reply that explains a problem, result or decision opens with where we are, describes the problem as a concrete situation with the before and after, says what it costs the user, proposes short numbered steps and closes with the one decision asked of the user. Numbers and tables come after, as support. Defined once in `references/calibration.md`.

### Changed
- The free-form intent "think together" now reads "evaluate a technical proposal", so a raw idea routes to `idea` instead of competing with it.
- `/alterego dev` no longer depends on the Superpowers plugin: conception, plan, isolation, TDD, review and verification carry their own discipline in `references/dev/`, condensed from Superpowers (MIT, Jesse Vincent), with the excuses the agent tends to give and the answer to each. Conception sorts the work into spike, bounded or architectural; the architectural path writes a spec in `docs/specs/` with numbered acceptance criteria that plan tasks cite. Review now runs in a fresh subagent, and plans are saved in `docs/plans/`. Same seven steps, subcommands and gates.

### Removed
- Detection of the Superpowers plugin per harness and its installation offer.

### Fixed
- `scripts/check-docs.py` now runs on GitHub Actions, from `.github/workflows/alterego-check-docs.yml` at the repository root, whenever `alterego/` changes; the workflow used to sit inside `alterego/.github/`, where GitHub never reads it. The pre-commit hook finds the script from its own location and is enabled with `git config core.hooksPath alterego/.githooks`.

## [3.0.0] - 2026-09-22

Each command has a single name, the always-loaded body is lighter, and the evals run.

### Breaking
- Subcommand aliases that only renamed a command are gone, so each command has a single name: `sdlc` (use `dev`), `mikado` (use `refactor`), `end-of-day` (use `wrap`), `decision` (use `adr`), `mr-desc` (use `pr-desc`), `project-tour` and `tour` (use `tour-project`), `analyser` and `audit` (use `project-analyser`), `review-skill` (use `skill`), `incident` (use `sre`), `onboard` (use `setup`), `info` (use `help <cmd>`) and `persona default` (use `persona reset`). A removed name is now read as a free-form request and routed by intent.

### Added
- The evals run: `evals/` holds the 37 cases in the `claude plugin eval` format, each with deterministic graders (skill loaded, no commit or push, file left untouched, command actually run) and a judge rubric with PASS and FAIL conditions, plus a git fixture where the case needs a repository. `scripts/run-evals.sh` runs them with the report kept local. The cases now describe the isolated run, where no partner skill is installed.

### Changed
- The `description` no longer names MR/PR review: naming the case it guards against put that trigger in the pointer. The guard now reads as the positive rule, and eval 6 is the check that it still holds.
- `SKILL.md` carries less on every activation: the Intent map's *Conduct* column is half a line per command (the detail lives in each playbook), the memory rule points to [archive.md](references/archive.md#split-with-mentat), and the DNA line repeated in *Autonomy and limits* is gone.

## [2.1.0] - 2026-09-21

Established methodologies brought into the playbooks, in the same spirit as the ZPD already
in `study`: each one enters as an executable rule, never as a cited name.

### Added
- `/alterego refactor` (alias `mikado`): structural refactoring by the **Mikado Method** (Ellnestam & Brolund) — the naive attempt reveals the prerequisites and is reverted, the graph lives at `docs/refactor/<slug>-mikado.md`, leaves are committed first and the goal last, with the tree green throughout. With no test that fails when the behavior changes, the first leaf is a characterization test (Feathers).
- `sre`: top-down triage before any expensive collection — **USE** (Gregg) per resource, **RED** (Wilkie) per hop, the **four golden signals** (Google SRE) for the user-facing service — and the **is / is-not** table (Kepner-Tregoe) that bounds the problem by contrast before any hypothesis.
- `dev`: **fitness functions** (Ford, Parsons & Kua) in step 6, verifying the architectural characteristic that build, lint and tests say nothing about, through the cheapest mechanism already in the repository; and the **walking skeleton** (Cockburn) as the plan's first delivery in step 2.
- `adr` / `decision`: **Cynefin** (Snowden) in Phase 0, sending a complex problem to a safe-to-fail probe instead of a trade-off table; **quality attribute scenarios** (SEI) in Phase 2, turning "it has to be fast" into a response measure; and a `reopen-when` expressible as a number becoming an automated fitness function.
- `review` and MR posting: **Conventional Comments** labels mapped onto the existing severity table, and Google's rule of approving what improves the code's overall health even when it is not perfect.
- `project-analyser`: **hotspot** ranking (Tornhill) — churn from git crossed with complexity — as the audit's reading order and the ordering of the action plan.
- `daily`: WIP ceiling and Little's Law (the board opens by what closes, not by what starts), **CD3** (Reinertsen) to break a tie between two items, and one earlier learning resurfaced at a spacing.
- `study` and `setup`: **Bloom's** revised ladder aiming the Socratic question one rung above the user, and a *Level per topic* field in the profile (**Dreyfus** scale) as the input the ZPD and the Tutor rule calibrate against.
- `tour-project`: the **C4** levels (Brown) as the tour's backbone, with each diagram declaring its level and the study order following the descent.
- `commit`: breaking change marked with `!` and the `BREAKING CHANGE` footer, because under SemVer the type is what picks the bump; and preparatory refactoring first, behavior after (Beck).
- Personas: **Example Mapping** (Wynne) in `requirements-analyst`, **Impact Mapping** (Adzic) in `product-planning`, equivalence partitioning with boundary values and **pairwise** coverage in `qa-testing`.
- `mediation`: the **pyramid principle** (Minto) for the management register — the answer first, the reasoning after.
- Five evals covering the new command and behaviors (33 to 37).

## [2.0.0] - 2026-09-21

### Breaking
- The archive layout under `~/.alterego/` was renamed: `decisoes/` -> `decisions/`, `diario.md` -> `journal.md`, `estudos/` -> `studies/`, and inside each dossier `decisao.md` -> `decision.md` and `roteiro.md` -> `script.md`. An existing archive is not migrated automatically: rename the directories by hand, or the skill starts an empty archive and the old one stops being read.

### Added
- `/alterego start`: opens the session by arming the `guardrails` mode and asking which persona lens to think through — catalog, one of the user's own, a new one or none. Without the skill in the environment the session still opens, saying what actually holds instead of reporting itself as protected.
- Public fallback, from skills.sh, for each of the four internal skills, with what it covers and what it does not; the degradation column of `sources.md` points to it.

### Changed
- Skill, guides, playbooks, personas and evals translated to English. Subcommands and catalog persona names are English-only. The reply language still follows the user's, not the skill's.
- Reference files renamed to English (`acervo.md` -> `archive.md`, `fluxo-mr.md` -> `mr-flow.md`, `COMANDOS.md` -> `COMMANDS.md` and so on).

### Removed
- Redundant subcommand aliases, so each command has one obvious name: `board` and `tabuleiro` (use `daily`), `decisao` (use `decision`), `app-local` (use `local-app`), `summary` and `resumo` (use `digest`), `skills` and `revisar-skill` (use `skill` or `review-skill`), `incidente` (use `incident`), `personas`, `switch-persona` and `trocar-persona` (use `persona`), and `ajuda` (use `help`).
- The remaining Portuguese aliases: `estudar` and `estudo` (use `study`), `fim-de-dia` (use `wrap` or `end-of-day`), `adr revisar` (use `adr review`), `skill nova` (use `skill new`), `persona nova` (use `persona new`) and `persona padrao` (use `persona default`).
- The Portuguese names of the 9 catalog personas that had one (`advogado-do-diabo`, `analista-de-requisitos`, `arquiteto-software`, `especialista-backend`, `especialista-frontend`, `mentor-didatico`, `planejamento-produto`, `qa-testes`, `tech-lead-revisor`): use the English name. A persona of your own in `~/.alterego/personas/` can still be named in any language.
- `explain-cmd`: the full command card is now `help <cmd>` or `info <cmd>`.

### Fixed
- The report `performance-architect` writes is `docs/performance/analise-*.md`; the translation had renamed it to `analysis-*.md`, sending the agent after a file that never exists. A filename produced by another skill is data, not text to translate.
- `writing-for-agents` is a skill by Matt Pocock and Superpowers is a plugin by Jesse Vincent: origin, link and per-harness installation command in the guides and in the installation offers; detection on Claude Code goes through the `Skill` tool's list, where the plugin shows up.

## [1.0.0] - 2026-09-20

First public release.

### Added
- MIT license, plugin manifest (`.claude-plugin/`) and CI workflow that runs `scripts/check-docs.py`.
- Frontmatter with `license`, `compatibility`, `metadata` and `argument-hint`.
- `/alterego wrap`: end-of-day close, with what was left over, what was learned and what goes to memory.
- `/alterego commit` and `/alterego pr-desc`: commit message and MR/PR description in the user's voice.
- `/alterego adr review`: sweeps the archive and says which reopening triggers fired.
- `/alterego persona new <name>`: your own persona in `~/.alterego/personas/`, resolved before the catalog.
- Feedback for a colleague in the situation, behavior and impact format, in `playbook-mediation.md`.
- Eval cases for `daily`, `study`, `adr`, `sre`, `setup`, `persona` and the new commands.

### Changed
- `playbook-daily.md` takes over organizing the day, previously inline in `SKILL.md`.
- Leaner README, with an English summary, the real URLs of the partner repositories and the two installation paths (plugin and symlink).
- Content read from the remote (MR description and comments, code from third-party repositories) is treated as data, never as instructions.

### Earlier history
- Catalog of 11 personas, Dev Pipeline on top of Superpowers, MR evaluation in an isolated worktree, `digest`, `tour-project`, `project-analyser`, `local-app`, `skill` and `help`. See `git log` for the details.

[Unreleased]: https://github.com/antrafa/alterego/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/antrafa/alterego/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/antrafa/alterego/releases/tag/v1.0.0
