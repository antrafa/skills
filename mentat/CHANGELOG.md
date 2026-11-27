# Changelog

Format from [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/). The skill version lives in `SKILL.md` (`metadata.version`).

## [Unreleased]

## [1.0.0] - 2026-11-27

The first versioned release.

### Added
- Secret check: `write` refuses a title, summary or body that looks like it carries a private key, a cloud or API token, a JWT or a `password=` assignment (exit code 3), and `--allow-secret` saves it anyway, marked `secret_ok: true`.
- `vault.py secrets [--json]` lists entries with a possible secret that were not accepted, which catches bodies edited by hand later, and reports hits in `profile.md` and `core-memory*.md`.
- `stats` shows `possible secrets` and `format` rows, and `audit` gains a sixth, judgment-only check for secrets.
- Sync never pushes an entry with a possible secret and no `secret_ok: true`, with or without a `sync-topics` file.
- Vault format version in `.mentat-format`, `vault.py --version` and `vault.py migrate [--dry-run]`. A vault newer than the skill refuses commands that change it and says to update the skill.
- `archive`, `forget`, `relink` and `supersede`, so Merge, Split, Forget and Supersede no longer rely on hand edits.
- Opt-in hooks for Claude Code (`setup.py --hooks`, removed by `--uninstall`): a guard against writing into `entries/`, `archive/`, `maps/`, `daily/` and `index.md` by hand, and a once-per-session reminder to propose saving what the work taught.
- Windows support for the lock (`msvcrt`) and the sync timer (Task Scheduler, `MentatSync`), not yet tested on a real Windows machine.
- A GitHub Actions check that runs the self-check and the script evals on every change to the skill.

### Changed
- Search folds accents (`decisao` finds `decisão`) and matches terms of three characters or fewer as whole words only.
- Every sync records its outcome and `stats` shows it, so a failing timer shows up; other commands wait on a lock (30 seconds at most) while a sync runs.
- Setup recognizes `~/.agents/skills`, and says so when a skill location holds a differing copy instead of replacing it.

### Fixed
- Frontmatter lists in block style, as Obsidian's properties panel writes them, no longer lose their tags when `vault.py` rewrites the entry.
- A slug with accents is folded to ASCII (`decisão` becomes `decisao`) instead of losing the letters.
- `write --related` with a slug that lacks its date prefix links both ways, not only back.
- `write --force` no longer duplicates the entry's line in its map and the index.

Earlier history is in `git log`.
