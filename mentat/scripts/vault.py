#!/usr/bin/env python3
"""Bookkeeping for the Mentat vault.

The agent owns judgment (what is worth remembering, how to phrase it, what to
link). This script owns arithmetic and cross-file consistency, because those are
deterministic and an LLM editing frontmatter by hand gets them wrong.

Every tunable number lives here and nowhere else — SKILL.md and OPERATIONS.md
reference this file instead of restating values, so they cannot drift apart.

Subcommands: write | search | touch | relate | reindex | groom | restore
             | archive | forget | relink | supersede
             | stats | tags | audit | sync | topics | merge-entry | check-staged
             | secrets | migrate
Run `python3 vault.py --selfcheck` to verify the decay model and index editing.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fnmatch
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

# --- Tunables (single source of truth) ---------------------------------------

PERMANENT_TYPES = {"bug", "decision", "learning", "schema", "snippet", "feature"}
FADEABLE_TYPES = {"note", "idea", "journal", "episodic"}
ALL_TYPES = sorted(PERMANENT_TYPES | FADEABLE_TYPES)

SALIENCE_NEW = 100
SALIENCE_NEW_SCHEMA = 200
SALIENCE_MAX = 500
SALIENCE_BOOST = 10
ARCHIVE_AT = 10  # fadeable entries at or below this are archived by groom
FADE_WARN_AT = 30  # "approaching archive" band reported by stats
GROOM_SUGGEST_AT = 10  # stats suggests groom above this many warn-band entries
DECAY_RATE = 0.98  # per idle day
INDEX_RECENT_MAX = 10

RESOLVED_BY_DEFAULT = {"bug", "feature", "episodic"}

SKILL_VERSION = "1.0.0"  # must equal metadata.version in SKILL.md; --selfcheck holds them together
FORMAT_VERSION = 1  # bump when the entry or vault layout changes, and register a migration
FORMAT_FILE = ".mentat-format"
# N -> function that upgrades a vault from format N-1 to N. Empty: format 1 is the first.
MIGRATIONS: dict[int, callable] = {}
SECRET_EXIT = 3  # `write` refused: possible secret, the caller must ask the person

VAULT = Path(os.environ.get("MENTAT_VAULT", Path.home() / ".mentat"))

# --- Frontmatter -------------------------------------------------------------

_FM_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")
_DATED_SLUG_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")
# Obsidian's properties panel rewrites `tags: [a, b]` as indented `- a` lines.
_BLOCK_ITEM_RE = re.compile(r"^\s+-\s+(.*\S)\s*$")
# An index bullet: `- [[slug]] — summary` with the daily note's optional `(type)`.
_LABEL_RE = re.compile(r"^(\s*- .*?\]\]\s+—\s+)(.*?)(\s+\([a-z]+\))?$")


def parse_entry(path: Path) -> tuple[dict[str, str] | None, str]:
    """Split a markdown file into (frontmatter, body).

    Values stay as raw strings and key order is preserved so that rewriting an
    entry only changes the fields we touched — no reformatting churn, no lost
    keys we do not know about.
    """
    return split_front(path.read_text(encoding="utf-8"))


def split_front(text: str) -> tuple[dict[str, str] | None, str]:
    match = _FM_RE.match(text)
    if not match:
        return None, text
    front: dict[str, str] = {}
    open_key, items = None, []  # a key with an empty value may own `  - item` lines
    for line in match.group(1).splitlines():
        item = _BLOCK_ITEM_RE.match(line)
        if item and open_key:
            items.append(item.group(1))
            front[open_key] = "[" + ", ".join(items) + "]"
            continue
        if not line.strip() or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        front[key] = value
        open_key, items = (None if value else key), []
    return front, text[match.end():]


def dump_entry(path: Path, front: dict[str, str], body: str) -> None:
    path.write_text(render_entry(front, body), encoding="utf-8")


def render_entry(front: dict[str, str], body: str) -> str:
    rendered = "\n".join(
        f"{key}: {value}" if value else f"{key}:" for key, value in front.items()
    )
    return f"---\n{rendered}\n---\n{body}"


def fold(text: str) -> str:
    """Lowercase without accents, so `decisao` and `decisão` are the same word."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def read_int(front: dict[str, str], key: str, default: int = 0) -> int:
    try:
        return int(str(front.get(key, default)).strip())
    except (TypeError, ValueError):
        return default


def read_str(front: dict[str, str], key: str) -> str:
    return (front.get(key) or "").strip().strip("\"'")


def yaml_str(value: str) -> str:
    """Quote a free-text scalar so a `:` or `#` inside it cannot break the block.

    `summary: fixed CORS: only on 502` is not valid YAML, and Obsidian drops an
    entry whose frontmatter fails to parse from every tag query — the same
    failure mode the `#`-in-tags rule exists to prevent.
    """
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def read_date(front: dict[str, str], *keys: str) -> dt.date | None:
    for key in keys:
        raw = (front.get(key) or "").strip().strip("\"'")
        try:
            return dt.date.fromisoformat(raw)
        except ValueError:
            continue
    return None


# --- Markdown section editing ------------------------------------------------


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _write_lines(path: Path, lines: list[str]) -> None:
    """Write markdown back, keeping a blank line before every heading.

    Inserting or deleting bullets otherwise eats the separator between a list and
    the heading that follows it.
    """
    out: list[str] = []
    for line in lines:
        if line.startswith("#") and out and out[-1].strip():
            out.append("")
        out.append(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def insert_under(path: Path, heading: str, line: str, limit: int | None = None) -> None:
    """Insert `line` as the first bullet under `heading`, creating it if absent."""
    lines = _read_lines(path)
    try:
        at = next(i for i, l in enumerate(lines) if l.strip() == heading)
    except StopIteration:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(heading)
        at = len(lines) - 1
    cursor = at + 1
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    # Replace the blank run after the heading with exactly one blank plus the new
    # bullet, so repeated inserts stay a tight list instead of double-spacing.
    lines[at + 1:cursor] = ["", line]
    _write_lines(path, lines)
    if limit is not None:
        trim_under(path, heading, limit)


def trim_under(path: Path, heading: str, limit: int) -> None:
    """Keep at most `limit` bullets under `heading` (oldest are last, so drop tail)."""
    lines = _read_lines(path)
    out, inside, kept = [], False, 0
    for line in lines:
        stripped = line.strip()
        if stripped == heading:
            inside, kept = True, 0
            out.append(line)
            continue
        if inside and stripped.startswith("#"):
            inside = False
        if inside and stripped.startswith("- "):
            kept += 1
            if kept > limit:
                continue
        out.append(line)
    _write_lines(path, out)


def links_to(line: str, slug: str) -> bool:
    """Does this line carry a wiki-link whose target is exactly `slug`?

    Comparing link targets rather than searching for the slug as a substring is
    what keeps archiving `2026-01-01-cors` from also deindexing
    `2026-01-01-cors-fix`: any slug that is a prefix of another used to delete
    its neighbour's line from the MOC, the daily note and the index — silently,
    since the surviving entry then looks like an orphan rather than a victim.
    """
    return any(target.strip() == slug for target in _WIKILINK_RE.findall(line))


def drop_lines_mentioning(path: Path, slug: str) -> int:
    """Remove every bullet linking to `slug`. Returns how many were removed."""
    if not path.exists():
        return 0
    lines = _read_lines(path)
    kept = [l for l in lines if not (l.strip().startswith("- ") and links_to(l, slug))]
    removed = len(lines) - len(kept)
    if removed:
        _write_lines(path, kept)
    return removed


def all_index_files() -> list[Path]:
    """Every file that lists entries as bullets: index, maps and daily notes."""
    files = [VAULT / "index.md"]
    for folder in ("maps", "daily"):
        files += sorted((VAULT / folder).glob("*.md"))
    return [f for f in files if f.exists()]


def count_index_lines(slug: str) -> int:
    return sum(
        1 for path in all_index_files() for line in _read_lines(path)
        if line.strip().startswith("- ") and links_to(line, slug)
    )


def deindex(slug: str) -> int:
    """Take an entry out of the MOC, the daily notes and the index."""
    return sum(drop_lines_mentioning(path, slug) for path in all_index_files())


def relabel_lines_linking(path: Path, slug: str, summary: str) -> int:
    """Rewrite the one-line summary on every bullet linking to `slug`.

    Position and any trailing annotation are preserved — the daily note's
    `(type)` marker and the ordering of `## Recent` carry meaning, so a summary
    change should not reorder the index or drop the type.
    """
    if not path.exists():
        return 0
    lines = _read_lines(path)
    changed = 0
    for index, line in enumerate(lines):
        if not (line.strip().startswith("- ") and links_to(line, slug)):
            continue
        match = _LABEL_RE.match(line)
        if not match:
            continue
        relabeled = f"{match.group(1)}{summary}{match.group(3) or ''}"
        if relabeled != line:
            lines[index] = relabeled
            changed += 1
    if changed:
        _write_lines(path, lines)
    return changed


# --- Vault paths -------------------------------------------------------------


def entries_dir() -> Path:
    return VAULT / "entries"


def archive_dir() -> Path:
    return VAULT / "archive"


def moc_path(entry_type: str) -> Path:
    return VAULT / "maps" / f"{entry_type}s.md"


def daily_path(day: dt.date) -> Path:
    return VAULT / "daily" / f"{day.isoformat()}.md"


def iter_entries(directory: Path | None = None):
    directory = directory or entries_dir()
    if not directory.exists():
        return
    for path in sorted(directory.glob("*.md")):
        front, body = parse_entry(path)
        yield path, front, body


def match_entries(query: str, directory: Path | None = None) -> list[Path]:
    """Candidates for a slug-ish query: exact path, then exact slug, then substring."""
    directory = directory or entries_dir()
    candidate = Path(query)
    if candidate.is_file():
        return [candidate]
    for name in (query, f"{query}.md"):
        direct = directory / name
        if direct.is_file():
            return [direct]
    return [p for p in directory.glob("*.md") if query.lower() in p.stem.lower()]


def resolve_entry(query: str) -> Path:
    """Find exactly one entry, or exit — for commands that must hit a single file."""
    hits = match_entries(query)
    if len(hits) == 1:
        return hits[0]
    if not hits:
        sys.exit(f"error: no entry matching {query!r}")
    sys.exit("error: ambiguous, matches:\n  " + "\n  ".join(p.stem for p in hits))


def resolve_anywhere(query: str) -> Path:
    """Like resolve_entry, but also looks in archive/ — an exact slug wins over substrings."""
    hits = list(dict.fromkeys(match_entries(query) + match_entries(query, archive_dir())))
    hits = [p for p in hits if p.stem == Path(query).stem] or hits
    if len(hits) == 1:
        return hits[0]
    if not hits:
        sys.exit(f"error: no entry matching {query!r}")
    sys.exit("error: ambiguous, matches:\n  " + "\n  ".join(p.stem for p in hits))


def link_targets(text: str) -> list[str]:
    return [t.strip() for t in _WIKILINK_RE.findall(text)]


def resolve_stems(raw: str, own: str) -> list[str]:
    """Turn comma-separated slugs into real entry stems; an unresolved one stays as given.

    `alvo-cors` without its date prefix must land as the same link the backlink
    is written against, or the two sides point at different names.
    """
    stems: list[str] = []
    for item in (t.strip() for t in raw.split(",")):
        if not item:
            continue
        hits = match_entries(item)
        stem = hits[0].stem if len(hits) == 1 else item
        if stem != own and stem not in stems:
            stems.append(stem)
    return stems


def entry_summary(front: dict[str, str], body: str, stem: str) -> str:
    """The entry's one-line summary, falling back for entries written by hand."""
    return read_str(front, "summary") or next(
        (l[2:].strip() for l in body.splitlines() if l.startswith("# ")), stem
    )


def render_related(targets: list[str]) -> str:
    return "[" + ", ".join(f'"[[{t.strip().strip("[]")}]]"' for t in targets) + "]"


# --- secret check ------------------------------------------------------------

# Few patterns, each precise: a false alarm costs one question to the person, a
# secret pushed to a remote cannot be taken back.
_SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github token", re.compile(r"\b(?:gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("gitlab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("api key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")),
]
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?<![a-z])(?:password|passwd|senha|secret|token|api[_-]?key|apikey)[\"']?\s*[:=]\s*[\"']?(\S{8,})"
)
_PLACEHOLDER_RE = re.compile(r"(?i)^[<{$]|xxx|\*\*\*|changeme|example")
_ROOT_SECRET_FILES = ("profile.md", "core-memory*.md")


def mask_secret(value: str) -> str:
    """Enough to recognise the secret, never enough to use it."""
    return f"{value[:4]}… ({len(value)} chars)"


def find_secrets(text: str) -> list[tuple[str, int, str]]:
    """(kind, line number, masked value) for each line that looks like a secret."""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in _SECRET_PATTERNS:
            found = pattern.search(line)
            if found:
                hits.append((kind, number, mask_secret(found.group(0))))
                break
        else:
            found = _SECRET_ASSIGNMENT.search(line)
            value = found.group(1).rstrip("\"',;") if found else ""
            if found and not _PLACEHOLDER_RE.search(value):
                hits.append(("assigned secret", number, mask_secret(value)))
    return hits


def unreviewed_secrets(text: str) -> list[tuple[str, int, str]]:
    """Secrets in an entry's text, unless the person already said they are fine."""
    front, _ = split_front(text)
    if front is not None and read_str(front, "secret_ok") == "true":
        return []
    return find_secrets(text)


def secret_slugs() -> set[str]:
    return {
        path.stem
        for directory in (entries_dir(), archive_dir()) if directory.exists()
        for path in directory.glob("*.md")
        if unreviewed_secrets(path.read_text(encoding="utf-8"))
    }


def refuse_secrets(hits: list[tuple[str, int, str]]) -> None:
    for kind, number, masked in hits:
        print(f"secret check: {kind} at line {number}: {masked}", file=sys.stderr)
    print("nothing was written. Ask the person whether this is a real secret; if it is fine to keep, "
          "re-run with --allow-secret.", file=sys.stderr)
    sys.exit(SECRET_EXIT)


def cmd_secrets(args: argparse.Namespace) -> None:
    """Report possible secrets in entries and in the files that never carry `secret_ok`."""
    found = []
    for directory in (entries_dir(), archive_dir()):
        for path in sorted(directory.glob("*.md")) if directory.exists() else []:
            found += [(f"{directory.name}/{path.name}", *hit)
                      for hit in unreviewed_secrets(path.read_text(encoding="utf-8"))]
    for pattern in _ROOT_SECRET_FILES:
        for path in sorted(VAULT.glob(pattern)):
            found += [(path.name, *hit) for hit in find_secrets(path.read_text(encoding="utf-8"))]
    if args.json:
        import json

        print(json.dumps([dict(zip(("file", "kind", "line", "masked"), row)) for row in found], indent=2))
        return
    if not found:
        print("no possible secrets")
        return
    for name, kind, number, masked in found:
        print(f"{name}: {kind} at line {number}: {masked}")


# --- vault format ------------------------------------------------------------


def vault_format() -> int:
    """The format that wrote this vault. No file means 1: every vault from before it."""
    path = VAULT / FORMAT_FILE
    if not path.exists():
        return 1
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        sys.exit(f"error: {path} does not hold a format number — fix or delete it")


def require_writable_format() -> None:
    """A newer vault may have a layout this skill would damage by writing to it."""
    found = vault_format()
    if found > FORMAT_VERSION:
        sys.exit(f"error: this vault is format {found}, this skill writes format {FORMAT_VERSION} "
                 "— update the skill before changing the vault")


def stamp_format(version: int) -> None:
    VAULT.mkdir(parents=True, exist_ok=True)
    (VAULT / FORMAT_FILE).write_text(f"{version}\n", encoding="utf-8")


def cmd_migrate(args: argparse.Namespace) -> None:
    current = vault_format()
    steps = range(current + 1, FORMAT_VERSION + 1)
    if not steps:
        if not args.dry_run and not (VAULT / FORMAT_FILE).exists():
            stamp_format(current)
        print(f"vault is at format {current}, nothing to migrate")
        return
    for version in steps:
        if version not in MIGRATIONS:
            sys.exit(f"error: no migration registered for format {version}")
        if args.dry_run:
            print(f"would migrate format {version - 1} -> {version}")
            continue
        MIGRATIONS[version]()
        stamp_format(version)  # per step, so a failure leaves the vault at the last good format
        print(f"migrated format {version - 1} -> {version}")


# --- write -------------------------------------------------------------------


def normalize_tags(raw: str, entry_type: str) -> list[str]:
    """Strip `#` from frontmatter tags — a `#` there is invalid YAML.

    Obsidian's `tags` property takes bare paths (`type/bug`); the `#` prefix only
    belongs in inline tags and in search/graph queries.
    """
    tags = [t.strip().lstrip("#") for t in raw.split(",") if t.strip()]
    type_tag = f"type/{entry_type}"
    return [type_tag] + [t for t in tags if t != type_tag]


def make_slug(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", fold(raw)).strip("-")
    return _DATED_SLUG_RE.sub("", slug)


CORE_TAG_CATEGORIES = {"type", "lang", "framework", "infra", "pattern", "domain", "tool"}


def new_tag_categories(tags: list[str]) -> list[str]:
    """Categories no entry uses yet and the core vocabulary does not name."""
    known = {t.split("/")[0] for t in collect_tags() if "/" in t} | CORE_TAG_CATEGORIES
    return sorted({t.split("/")[0] for t in tags if "/" in t} - known)


def read_body(value: str | None) -> str:
    """Resolve the entry body from the flag, or from stdin when something piped it.

    The old default of `-` meant a call without a heredoc blocked forever on an
    interactive stdin. Deciding by whether stdin is a terminal fails safe in both
    directions: piped input is read even if the flag was forgotten, and a bare
    invocation at a prompt writes an empty body instead of hanging the session.
    """
    if value == "-":
        return sys.stdin.read()
    if value is not None:
        return value
    return "" if sys.stdin.isatty() else sys.stdin.read()


def cmd_write(args: argparse.Namespace) -> None:
    if args.type not in ALL_TYPES:
        sys.exit(f"error: type must be one of {', '.join(ALL_TYPES)}")
    today = dt.date.today()
    slug = make_slug(args.slug)
    stem = f"{today.isoformat()}-{slug}"
    path = entries_dir() / f"{stem}.md"
    if path.exists() and not args.force:
        sys.exit(f"error: {path} already exists (use --force to overwrite)")

    salience = SALIENCE_NEW_SCHEMA if args.type == "schema" else SALIENCE_NEW
    status = args.status or ("resolved" if args.type in RESOLVED_BY_DEFAULT else "open")
    related = resolve_stems(args.related or "", stem)
    tags = normalize_tags(args.tags or "", args.type)
    for category in new_tag_categories(tags):
        print(f"note: tag category {category!r} is new to this vault — run `tags` to reuse an existing one",
              file=sys.stderr)
    summary = args.summary or args.title or slug
    front = {
        "type": args.type,
        "date": today.isoformat(),
        "tags": "[" + ", ".join(tags) + "]",
        "project": args.project or "",
        # The summary lives with the entry so `reindex` has one source of truth to
        # push out to the MOC, the daily note and the index — three copies with no
        # original is how a summary ends up describing an entry that changed.
        "summary": yaml_str(summary),
        "salience": str(salience),
        "usage_count": "0",
        "last_accessed": today.isoformat(),
        "decayed_at": today.isoformat(),
        "status": status,
        "related": render_related(related),
    }
    body = read_body(args.body).strip("\n")
    if args.title and not body.lstrip().startswith("# "):
        body = f"# {args.title}\n\n{body}"
    body = f"\n{body}\n"
    hits = find_secrets(render_entry(front, body))
    if hits and not args.allow_secret:
        refuse_secrets(hits)
    if hits:
        front["secret_ok"] = "true"  # the person saw the hit; sync and `secrets` stop flagging it
    entries_dir().mkdir(parents=True, exist_ok=True)
    dump_entry(path, front, body)

    deindex(stem)  # an overwrite must not leave the old bullets behind
    insert_under(moc_path(args.type), "## Recent", f"- [[{stem}]] — {summary}")
    daily = daily_path(today)
    if not daily.exists():
        daily.parent.mkdir(parents=True, exist_ok=True)
        daily.write_text(f"# {today.isoformat()}\n\n## Entries\n", encoding="utf-8")
    insert_under(daily, "## Entries", f"- [[{stem}]] — {summary} ({args.type})")
    insert_under(
        VAULT / "index.md", "## Recent Entries", f"- [[{stem}]] — {summary}",
        limit=INDEX_RECENT_MAX,
    )
    print(path)
    for target, linked in thread_backlinks(stem, related):
        print(f"backlink: {target} <- {stem}" if linked else f"backlink: {target} (no such entry yet)")


def add_related(path: Path, stem: str) -> bool:
    """Append `stem` to an entry's `related` list, unless it is already there."""
    front, body = parse_entry(path)
    if front is None:
        return False
    existing = re.findall(r"\[\[([^\]|#]+)", front.get("related", "") or "")
    if any(t.strip() == stem for t in existing):
        return False
    front["related"] = render_related([t.strip() for t in existing] + [stem])
    dump_entry(path, front, body)
    return True


def thread_backlinks(stem: str, related: list[str]) -> list[tuple[str, bool]]:
    """Add the reverse link on every related entry that exists.

    A one-way link is invisible in Obsidian from the other side, so the graph
    quietly stops connecting. Which entries to relate is judgment and stays with
    the agent; writing the mirror of that choice is frontmatter arithmetic.

    A target with no file yet is reported, not an error — an unresolved link is
    Obsidian showing a knowledge gap.
    """
    results = []
    for target in related:
        hits = match_entries(target)
        results.append((target, len(hits) == 1 and add_related(hits[0], stem)))
    return results


# --- relate ------------------------------------------------------------------


def cmd_relate(args: argparse.Namespace) -> None:
    """Thread an existing entry to siblings, both directions.

    `write` already mirrors `--related` onto its targets; amending an entry used
    to mean doing that by hand on two files and remembering which side was
    missing. A link only one side can see is a link the graph does not have.
    """
    path = resolve_entry(args.slug)
    targets = resolve_stems(args.related, path.stem)
    if not targets:
        sys.exit("error: --related listed nothing to link")
    for stem in targets:
        added = add_related(path, stem)
        print(f"{path.stem} -> {stem}" + ("" if added else " (already linked)"))
    for target, linked in thread_backlinks(path.stem, targets):
        print(
            f"backlink: {target} <- {path.stem}" if linked
            else f"backlink: {target} (no such entry yet)"
        )


# --- touch (reconsolidate) ---------------------------------------------------


def reconsolidate(path: Path) -> tuple[int, int]:
    front, body = parse_entry(path)
    if front is None:
        sys.exit(f"error: {path} has no frontmatter")
    before = read_int(front, "salience")
    after = min(before + SALIENCE_BOOST, SALIENCE_MAX)
    front["salience"] = str(after)
    front["usage_count"] = str(read_int(front, "usage_count") + 1)
    front["last_accessed"] = dt.date.today().isoformat()
    dump_entry(path, front, body)
    return before, after


def cmd_touch(args: argparse.Namespace) -> None:
    for query in args.entries:
        path = resolve_entry(query)
        before, after = reconsolidate(path)
        print(f"{path.stem}: salience {before} -> {after}")


# --- search ------------------------------------------------------------------

# Where a term matches says how much it means. A slug hit is what past-you chose
# to call the entry; a frontmatter hit is a deliberate classification; a body hit
# might be an aside. Terms are OR-ed because the caller is expected to pass
# synonyms — the user's wording rarely matches what past-you wrote — so entries
# matching more of them rank first.
MATCH_WEIGHTS = {"slug": 4, "meta": 2, "body": 1}


SHORT_TERM = 3  # up to this length a term must be a whole word: `ci` is not in `decisão`


def term_in(needle: str, haystack: str) -> bool:
    if len(needle) <= SHORT_TERM:
        return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None
    return needle in haystack


def search_entries(
    terms: list[str],
    *,
    project: str | None = None,
    entry_type: str | None = None,
    include_archived: bool = False,
) -> list[dict]:
    needles = [fold(t) for t in terms if t.strip()]
    candidates = [(path, front, body, False) for path, front, body in iter_entries()]
    if include_archived:
        candidates += [(p, f, b, True) for p, f, b in iter_entries(archive_dir())]
    hits = []
    for path, front, body, archived in candidates:
        if front is None:
            continue
        # Scoping is opt-in so an unfiltered search keeps ranking the whole
        # vault — a filter that silently hides the one matching entry is worse
        # than the noise it removes.
        if project and read_str(front, "project").lower() != project.lower():
            continue
        if entry_type and front.get("type") != entry_type:
            continue
        haystacks = {
            "slug": fold(path.stem),
            "meta": fold(" ".join(
                front.get(k, "") for k in ("tags", "project", "related", "summary", "status")
            )),
            "body": fold(body),
        }
        score = matched = 0
        for needle in needles:
            weight = max(
                (w for field, w in MATCH_WEIGHTS.items() if term_in(needle, haystacks[field])),
                default=0,
            )
            if weight:
                matched += 1
                score += weight
        if matched:
            hits.append({
                "slug": path.stem,
                "type": front.get("type", "?"),
                "salience": read_int(front, "salience"),
                "summary": entry_summary(front, body, path.stem),
                "path": str(path),
                "status": read_str(front, "status"),
                "archived": archived,
                "terms_matched": matched,
                "score": score,
            })
    hits.sort(key=lambda h: (-h["terms_matched"], -h["score"], -h["salience"]))
    return hits


def search_flags(hit: dict) -> str:
    """Mark what a caller must not read past the summary.

    A superseded entry ranks like any other — it matched the same terms — so
    presenting it unmarked is how last year's decision gets quoted as current.
    Same for an archived hit: it is real knowledge, but it is not in the vault's
    working set until `restore` puts it back.
    """
    marks = []
    if hit.get("archived"):
        marks.append("archived")
    if hit.get("status") and hit["status"] not in ("open", "resolved"):
        marks.append(hit["status"])
    return "".join(f"  [{m}]" for m in marks)


def cmd_search(args: argparse.Namespace) -> None:
    hits = search_entries(
        args.terms,
        project=args.project,
        entry_type=args.type,
        include_archived=args.include_archived,
    )[: args.limit]
    if args.json:
        import json

        print(json.dumps(hits, indent=2))
        return
    if not hits:
        print("no matches — the vault has nothing on these terms")
        return
    width = max(len(h["type"]) for h in hits)
    for hit in hits:
        print(
            f"{hit['salience']:>4}  {hit['type'].ljust(width)}  "
            f"{hit['slug']} — {hit['summary']}{search_flags(hit)}"
        )


# --- reindex -----------------------------------------------------------------


def cmd_reindex(args: argparse.Namespace) -> None:
    path = resolve_entry(args.slug)
    front, body = parse_entry(path)
    if front is None:
        sys.exit(f"error: {path} has no frontmatter")
    if args.summary:
        front["summary"] = yaml_str(args.summary)
        dump_entry(path, front, body)
    summary = entry_summary(front, body, path.stem)
    targets = [moc_path(front.get("type", "")), VAULT / "index.md"]
    targets += sorted((VAULT / "daily").glob("*.md"))
    changed = sum(relabel_lines_linking(p, path.stem, summary) for p in targets)
    print(f"{path.stem}: {changed} index lines relabeled")
    if not changed:
        print("nothing pointed at it — run audit --fix to re-index an orphan")


# --- groom -------------------------------------------------------------------


def decayed_salience(salience: int, idle_days: int) -> int:
    if idle_days <= 0:
        return salience
    return max(0, math.floor(salience * DECAY_RATE**idle_days))


def archive_entry(path: Path) -> Path:
    """Move an entry to archive/ and out of every index — what groom does to a spent one."""
    archive_dir().mkdir(parents=True, exist_ok=True)
    deindex(path.stem)
    return Path(shutil.move(str(path), str(archive_dir() / path.name)))


def cmd_groom(args: argparse.Namespace) -> None:
    today = dt.date.today()
    faded = archived = 0
    for path, front, body in iter_entries():
        if front is None or front.get("type") not in FADEABLE_TYPES:
            continue
        # Decay accrues only over days the entry sat unused, measured from
        # whichever happened later: the last decay pass or the last access.
        # Anchoring on decayed_at is what makes groom cadence-insensitive —
        # decaying from last_accessed alone re-applies the same idle window on
        # every run and destroys the vault when groom is run often.
        created = read_date(front, "date") or today
        floor_date = read_date(front, "decayed_at") or created
        accessed = read_date(front, "last_accessed") or created
        idle_days = (today - max(floor_date, accessed)).days
        before = read_int(front, "salience")
        after = decayed_salience(before, idle_days)
        if after == before and "decayed_at" in front:
            continue
        if args.dry_run:
            print(f"{path.stem}: {before} -> {after} ({idle_days}d idle)")
            continue
        front["salience"] = str(after)
        front["decayed_at"] = today.isoformat()
        dump_entry(path, front, body)
        faded += 1
        if after <= ARCHIVE_AT:
            archive_entry(path)
            archived += 1
            print(f"archived {path.stem} (salience {after})")
    if not args.dry_run:
        print(f"groom: {faded} entries faded, {archived} archived")


# --- restore -----------------------------------------------------------------


def cmd_restore(args: argparse.Namespace) -> None:
    """Bring an archived entry back into the working set and re-index it.

    Groom archives rather than deletes precisely so this is possible, but until
    now the way back was `mv` plus three index edits by hand. Restoring at the
    salience it faded to would also be pointless — the next groom would archive
    it again the same day — so the idle clock is reset with it.
    """
    hits = match_entries(args.slug, archive_dir())
    if not hits:
        sys.exit(f"error: no archived entry matching {args.slug!r}")
    if len(hits) > 1:
        sys.exit("error: ambiguous, matches:\n  " + "\n  ".join(p.stem for p in hits))
    path = hits[0]
    front, body = parse_entry(path)
    if front is None or front.get("type") not in ALL_TYPES:
        sys.exit(f"error: {path} has no usable frontmatter — restore it by hand")
    target = entries_dir() / path.name
    if target.exists():
        sys.exit(f"error: {target} already exists — merge the two by hand")

    today = dt.date.today()
    entry_type = front["type"]
    front["salience"] = str(SALIENCE_NEW_SCHEMA if entry_type == "schema" else SALIENCE_NEW)
    front["last_accessed"] = today.isoformat()
    front["decayed_at"] = today.isoformat()
    entries_dir().mkdir(parents=True, exist_ok=True)
    dump_entry(target, front, body)
    path.unlink()

    summary = entry_summary(front, body, target.stem)
    insert_under(moc_path(entry_type), "## Recent", f"- [[{target.stem}]] — {summary}")
    insert_under(
        VAULT / "index.md", "## Recent Entries", f"- [[{target.stem}]] — {summary}",
        limit=INDEX_RECENT_MAX,
    )
    created = read_date(front, "date")
    daily = daily_path(created) if created else None
    if daily is not None and daily.exists():
        insert_under(daily, "## Entries", f"- [[{target.stem}]] — {summary} ({entry_type})")
    print(target)
    print(f"restored at salience {front['salience']}, re-indexed into {moc_path(entry_type).name}")


# --- archive, forget, relink, supersede --------------------------------------


def cmd_archive(args: argparse.Namespace) -> None:
    path = resolve_entry(args.slug)
    if (archive_dir() / path.name).exists():
        sys.exit(f"error: archive/{path.name} already exists — settle the two by hand")
    print(archive_entry(path))


def referrers(stem: str) -> tuple[list[Path], list[Path]]:
    """Entries listing `stem` in `related`, and entries whose body links to it."""
    in_related, in_body = [], []
    for directory in (entries_dir(), archive_dir()):
        for path, front, body in iter_entries(directory):
            if front is None or path.stem == stem:
                continue
            if stem in link_targets(front.get("related", "")):
                in_related.append(path)
            if stem in link_targets(body):
                in_body.append(path)
    return in_related, in_body


def remove_related(path: Path, stem: str) -> None:
    front, body = parse_entry(path)
    front["related"] = render_related([t for t in link_targets(front["related"]) if t != stem])
    dump_entry(path, front, body)


def cmd_forget(args: argparse.Namespace) -> None:
    """Permanent delete. Without --yes it only reports what would go."""
    path = resolve_anywhere(args.slug)
    in_related, in_body = referrers(path.stem)
    names = lambda paths: ", ".join(p.stem for p in paths) or "none"
    if not args.yes:
        print(f"would delete: {path}")
        print(f"index lines: {count_index_lines(path.stem)}")
        print(f"listed in related of: {names(in_related)}")
        print(f"linked from the body of: {names(in_body)}")
        print("nothing changed — re-run with --yes to delete")
        return
    path.unlink()
    lines = deindex(path.stem)
    for other in in_related:
        remove_related(other, path.stem)
    print(f"deleted {path.stem}: {lines} index lines dropped, removed from related of {names(in_related)}")
    if in_body:
        print(f"still linked from the body, left for judgment: {names(in_body)}")


def repoint(text: str, source: str, target: str) -> tuple[str, int]:
    """Aim every wiki-link to `source` at `target`, keeping `|alias` and `#heading`."""
    return re.subn(rf"\[\[\s*{re.escape(source)}\s*(?=[\]|#])", f"[[{target}", text)


def cmd_relink(args: argparse.Namespace) -> None:
    """After a merge: links to the absorbed entry follow the one that absorbed it."""
    source, target = resolve_anywhere(args.source).stem, resolve_anywhere(args.target).stem
    if source == target:
        sys.exit("error: --from and --to are the same entry")
    entries = links = 0
    for directory in (entries_dir(), archive_dir()):
        for path, front, body in iter_entries(directory):
            if front is None:
                continue
            body, in_body = repoint(body, source, target)
            related, in_related = repoint(front.get("related", ""), source, target)
            if not (in_body or in_related):
                continue
            unique = [t for t in dict.fromkeys(link_targets(related)) if t != path.stem]
            front["related"] = render_related(unique)
            dump_entry(path, front, body)
            entries, links = entries + 1, links + in_body + in_related
    dropped = sum(drop_lines_mentioning(p, source) for p in all_index_files())
    print(f"relink: {links} links repointed in {entries} entries, {dropped} index lines dropped; "
          f"{source} file kept")


def cmd_supersede(args: argparse.Namespace) -> None:
    old, new = resolve_entry(args.slug), resolve_entry(args.by)
    front, body = parse_entry(old)
    if front is None:
        sys.exit(f"error: {old} has no frontmatter")
    changes = []
    if front.get("status") != "superseded":
        front["status"] = "superseded"
        dump_entry(old, front, body)
        changes.append(f"{old.stem}: status superseded")
    if add_related(old, new.stem):
        changes.append(f"{old.stem} -> {new.stem}")
    if add_related(new, old.stem):
        changes.append(f"{new.stem} -> {old.stem}")
    print("\n".join(changes) or "already superseded and linked, nothing to change")


# --- stats -------------------------------------------------------------------


def collect_stats() -> dict:
    by_type: dict[str, int] = {}
    links: set[str] = set()
    unresolved: set[str] = set()
    warn: list[str] = []
    invalid: list[str] = []
    slugs = {p.stem for p in entries_dir().glob("*.md")} if entries_dir().exists() else set()
    archived_slugs = (
        {p.stem for p in (VAULT / "archive").glob("*.md")}
        if (VAULT / "archive").exists()
        else set()
    )
    moc_text = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted((VAULT / "maps").glob("*.md"))
    ) if (VAULT / "maps").exists() else ""
    # Indexed-ness is decided on link targets, never on substrings: `...-cors`
    # appears inside `...-cors-fix`, so a substring test declared a genuinely
    # un-indexed entry healthy whenever a longer sibling was indexed. Same
    # failure `links_to` exists to prevent, one layer up.
    moc_links = {t.strip() for t in _WIKILINK_RE.findall(moc_text)}

    orphans: list[str] = []
    secrets: list[str] = []
    for path, front, body in iter_entries():
        if unreviewed_secrets(path.read_text(encoding="utf-8")):
            secrets.append(path.stem)
        if front is None or "type" not in front:
            invalid.append(path.stem)
            continue
        entry_type = front["type"]
        by_type[entry_type] = by_type.get(entry_type, 0) + 1
        for target in _WIKILINK_RE.findall(body + " " + front.get("related", "")):
            target = target.strip()
            links.add(target)
            if _DATED_SLUG_RE.match(target) and target not in slugs | archived_slugs:
                unresolved.add(target)
        if entry_type in FADEABLE_TYPES and read_int(front, "salience") <= FADE_WARN_AT:
            warn.append(path.stem)
        if path.stem not in moc_links:
            orphans.append(path.stem)

    size = sum(f.stat().st_size for f in VAULT.rglob("*") if f.is_file()) if VAULT.exists() else 0
    return {
        "sync": sync_state(),
        "vault": str(VAULT),
        "format": vault_format(),
        "possible_secrets": sorted(secrets),
        "total_entries": len(slugs),
        # An entry whose frontmatter no longer parses has no type to count, so
        # by_type cannot sum to the total on its own. Reporting `classified`
        # alongside it keeps the arithmetic checkable — classified + invalid is
        # the total, always — instead of leaving a silent gap between two numbers
        # that look like they should agree.
        "classified": sum(by_type.values()),
        "by_type": dict(sorted(by_type.items())),
        "archived": len(archived_slugs),
        "unique_link_targets": len(links),
        "unresolved_links": sorted(unresolved),
        "fade_warning": sorted(warn),
        "orphans": sorted(orphans),
        "invalid_frontmatter": sorted(invalid),
        "disk_bytes": size,
        "suggest_groom": len(warn) > GROOM_SUGGEST_AT,
        "suggest_audit": bool(orphans or unresolved or invalid or secrets),
    }


def sync_state() -> dict:
    """What the 30-minute timer cannot say on its own: did the last sync work, and what waits."""
    blocker = sync_blocker()
    if blocker:
        return {"off": blocker}
    ahead = git("rev-list", "--count", "@{u}..HEAD")  # local refs only, no network
    return {
        "off": None,
        "last": read_sync_status(),
        "merge_pending": (VAULT / ".git" / "MERGE_HEAD").exists(),
        "ahead": int(ahead.stdout) if ahead.returncode == 0 else None,
    }


def sync_row(sync: dict) -> str:
    if sync["off"]:
        return f"off ({sync['off']})"
    last = sync["last"]
    parts = [f"{last['at'][:10]} {last['outcome']}" if last else "never synced"]
    if sync["merge_pending"]:
        parts.append("merge to resolve")
    if sync["ahead"]:
        parts.append(f"{sync['ahead']} commits ahead")
    return ", ".join(parts)


def sync_needs_attention(sync: dict) -> bool:
    return bool(sync.get("last")) and sync["last"]["outcome"] in ("stopped", "error")


def cmd_stats(args: argparse.Namespace) -> None:
    data = collect_stats()
    if args.json:
        import json

        print(json.dumps(data, indent=2))
        return
    mib = data["disk_bytes"] / 1048576
    rows = [
        ("vault", data["vault"]),
        ("total entries", str(data["total_entries"])),
        ("archived", str(data["archived"])),
        ("unique link targets", str(data["unique_link_targets"])),
        ("disk size", f"{mib:.1f} MiB"),
        ("format", str(data["format"])),
        ("sync" + (" ⚠️" if sync_needs_attention(data["sync"]) else ""), sync_row(data["sync"])),
    ]
    for entry_type, count in data["by_type"].items():
        rows.append((f"  {entry_type}", str(count)))
    unclassified = data["total_entries"] - data["classified"]
    if unclassified:
        rows.append(("  (unclassified) ⚠️", str(unclassified)))
    if data["fade_warning"]:
        mark = " ⚠️" if data["suggest_groom"] else ""
        rows.append((f"fading (≤{FADE_WARN_AT}){mark}", str(len(data["fade_warning"]))))
    if data["orphans"]:
        rows.append(("orphans ⚠️", str(len(data["orphans"]))))
    if data["unresolved_links"]:
        rows.append(("unresolved links", str(len(data["unresolved_links"]))))
    if data["invalid_frontmatter"]:
        rows.append(("invalid frontmatter ⚠️", str(len(data["invalid_frontmatter"]))))
    if data["possible_secrets"]:
        rows.append(("possible secrets ⚠️", str(len(data["possible_secrets"]))))
    width = max(len(label) for label, _ in rows)
    for label, value in rows:
        print(f"{label.ljust(width)}  {value}")
    if data["suggest_groom"]:
        print(f"\n⚠️  {len(data['fade_warning'])} entries near the archive threshold — run groom.")
    if data["suggest_audit"]:
        print("⚠️  Integrity issues found — run audit.")
    if sync_needs_attention(data["sync"]):
        last = data["sync"]["last"]
        print(f"⚠️  Last sync {last['outcome']}: {last['message']}")


# --- tags --------------------------------------------------------------------


def collect_tags() -> dict[str, int]:
    counts: dict[str, int] = {}
    for _, front, _ in iter_entries():
        if front is None:
            continue
        for tag in (t.strip().lstrip("#") for t in front.get("tags", "").strip("[]").split(",")):
            if tag:
                counts[tag] = counts.get(tag, 0) + 1
    return counts


def cmd_tags(args: argparse.Namespace) -> None:
    """List the vocabulary already in use, so a new entry can join it.

    A category used two ways is worse than no category — `infra/nginx` and
    `tool/nginx` split the same knowledge into two tag queries that each look
    complete. Reading the existing counts before writing is what keeps that from
    happening, and it is cheaper than noticing it a hundred entries later.
    """
    counts = collect_tags()
    if args.json:
        import json

        print(json.dumps(dict(sorted(counts.items())), indent=2))
        return
    if not counts:
        print("no tags yet — the vocabulary starts with this entry")
        return
    width = max(len(tag) for tag in counts)
    for tag, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"{tag.ljust(width)}  {count}")


# --- audit -------------------------------------------------------------------


def cmd_audit(args: argparse.Namespace) -> None:
    slugs = {p.stem for p in entries_dir().glob("*.md")} if entries_dir().exists() else set()
    archived = (
        {p.stem for p in (VAULT / "archive").glob("*.md")}
        if (VAULT / "archive").exists()
        else set()
    )
    known = slugs | archived
    data = collect_stats()

    broken_moc: list[tuple[Path, str]] = []
    for path in sorted((VAULT / "maps").glob("*.md")):
        for target in _WIKILINK_RE.findall(path.read_text(encoding="utf-8")):
            target = target.strip()
            if _DATED_SLUG_RE.match(target) and target not in known:
                broken_moc.append((path, target))

    stale_daily: list[tuple[Path, str]] = []
    for path in sorted((VAULT / "daily").glob("*.md")):
        for target in _WIKILINK_RE.findall(path.read_text(encoding="utf-8")):
            target = target.strip()
            if _DATED_SLUG_RE.match(target) and target not in known:
                stale_daily.append((path, target))

    # Only bookkeeping damage is mechanically fixable. A body wiki-link pointing
    # at a deleted entry, or frontmatter that no longer parses, needs a decision
    # about what the text meant — that stays with the agent.
    findings = [
        ("orphan entries (in no MOC)", data["orphans"], True),
        ("broken MOC references", [f"{p.name}: {t}" for p, t in broken_moc], True),
        ("stale daily references", [f"{p.name}: {t}" for p, t in stale_daily], True),
        ("broken wiki-links in entries", data["unresolved_links"], False),
        ("invalid frontmatter", data["invalid_frontmatter"], False),
        ("possible secrets in entries", data["possible_secrets"], False),
    ]
    print(f"{'check'.ljust(30)}  count")
    for label, items, _ in findings:
        print(f"{label.ljust(30)}  {len(items)}")
    for label, items, _ in findings:
        if items:
            print(f"\n{label}:")
            for item in items:
                print(f"  - {item}")

    manual = [label for label, items, fixable in findings if items and not fixable]
    if not args.fix:
        if any(items for _, items, fixable in findings if fixable):
            print("\nRe-run with --fix to remove broken references and re-index orphans.")
        if manual:
            print(f"\nNeeds a judgment call, not --fix: {', '.join(manual)}.")
        return

    for path, target in broken_moc + stale_daily:
        drop_lines_mentioning(path, target)
    for stem in data["orphans"]:
        front, body = parse_entry(entries_dir() / f"{stem}.md")
        if front and front.get("type") in ALL_TYPES:
            # Re-index under the entry's own summary rather than a placeholder: the
            # MOC line is what recall reads, so a re-indexed orphan should be as
            # findable as one that was never lost.
            summary = entry_summary(front, body, stem)
            insert_under(moc_path(front["type"]), "## Recent", f"- [[{stem}]] — {summary}")
    print(f"\nfixed: {len(broken_moc) + len(stale_daily)} broken references removed, "
          f"{len(data['orphans'])} orphans re-indexed")
    if manual:
        print(f"still needs a judgment call: {', '.join(manual)}.")


# --- sync --------------------------------------------------------------------

# Index files only ever gain bullets on each machine, so a git `union` merge
# keeps both sides' lines instead of raising a conflict nobody needs to judge.
# Entries go through `merge-entry`, which knows how to reconcile the counters
# `touch` and `relate` change on every use. profile.md and core-memory.md are
# prose: a real conflict there stops the sync and waits for a decision.
GITATTRIBUTES = """\
# Written by Mentat. The merge driver is defined per machine in .git/config.
maps/*.md merge=union
daily/*.md merge=union
index.md merge=union
entries/*.md merge=mentat-entry
archive/*.md merge=mentat-entry
"""
ENTRY_DRIVER = "mentat-entry"
PRE_COMMIT_HOOK = """\
#!/bin/sh
# Written by Mentat: refuses a commit that would carry a local-only entry off this machine.
MENTAT_VAULT="$(git rev-parse --show-toplevel)" exec "{python}" "{vault_py}" check-staged
"""
_MAX_KEYS = ("salience",)
_LATEST_KEYS = ("last_accessed", "decayed_at")


def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", "-C", str(VAULT), *args], capture_output=True, text=True)
    if check and done.returncode:
        sys.exit(f"error: git {' '.join(args)} failed: {done.stderr.strip()}")
    return done


def sync_blocker() -> str | None:
    """Why this vault cannot sync, or None when it can.

    Mentat works fine as a single-machine memory, so a vault with no repository
    is a supported setup, not an error: sync says so and changes nothing.
    """
    if not (VAULT / ".git").exists():
        return f"{VAULT} is not a git repository — memory stays on this machine"
    if not git("remote").stdout.strip():
        return "the vault repository has no remote — nowhere to sync to"
    if git("rev-parse", "--abbrev-ref", "@{u}").returncode:
        branch = git("branch", "--show-current").stdout.strip() or "main"
        return f"branch has no upstream — push it once with: git -C {VAULT} push -u origin {branch}"
    return None


def ensure_sync_config() -> list[str]:
    """Install the merge rules. Returns what changed, empty when already in place.

    `.gitattributes` travels with the repository, but git never versions the
    driver it names — each clone needs `merge.mentat-entry.driver` in its own
    config, or the attribute silently falls back to a plain text merge.
    """
    changed = []
    attributes = VAULT / ".gitattributes"
    if not attributes.exists() or "merge=mentat-entry" not in attributes.read_text(encoding="utf-8"):
        attributes.write_text(GITATTRIBUTES, encoding="utf-8")
        changed.append(".gitattributes")
    driver = f'"{sys.executable}" "{Path(__file__).resolve()}" merge-entry %O %A %B'
    if git("config", f"merge.{ENTRY_DRIVER}.driver").stdout.strip() != driver:
        git("config", f"merge.{ENTRY_DRIVER}.name", "Mentat entry merge", check=True)
        git("config", f"merge.{ENTRY_DRIVER}.driver", driver, check=True)
        changed.append(f"merge.{ENTRY_DRIVER}.driver")
    hook = VAULT / ".git" / "hooks" / "pre-commit"
    script = PRE_COMMIT_HOOK.format(python=sys.executable, vault_py=Path(__file__).resolve())
    existing = hook.read_text(encoding="utf-8") if hook.exists() else ""
    if existing != script and (not existing or "Written by Mentat" in existing):
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(script, encoding="utf-8")
        hook.chmod(0o755)
        changed.append("pre-commit hook")
    return changed


def merge_front(base: dict, ours: dict, theirs: dict) -> tuple[dict, list[str]]:
    """Three-way merge of entry frontmatter. Returns (merged, conflicting keys).

    The counters have one right answer, so they never conflict: the stronger
    salience, every use counted once from each side, the latest date and the
    union of links. Any other field changed differently on both sides is a
    real disagreement and is reported, not guessed.
    """
    merged, conflicts = dict(ours), []
    for key in dict.fromkeys([*ours, *theirs]):
        mine, other, old = ours.get(key), theirs.get(key), base.get(key)
        if key == "usage_count" and mine != old and other != old:
            # Equal counts on both sides are two uses each, not one shared edit.
            merged[key] = str(read_int(ours, key) + read_int(theirs, key) - read_int(base, key))
            continue
        if mine == other or other == old:
            continue
        if other is None and mine == old:
            del merged[key]
        elif mine == old or mine is None:
            merged[key] = other
        elif key in _MAX_KEYS:
            merged[key] = str(max(read_int(ours, key), read_int(theirs, key)))
        elif key in _LATEST_KEYS:
            merged[key] = max(read_str(ours, key), read_str(theirs, key))
        elif key == "related":
            links = _WIKILINK_RE.findall(mine) + _WIKILINK_RE.findall(other)
            merged[key] = render_related(list(dict.fromkeys(t.strip() for t in links)))
        else:
            conflicts.append(key)
    return merged, conflicts


def cmd_merge_entry(args: argparse.Namespace) -> None:
    """git merge driver: reconcile frontmatter by rule, bodies with merge-file.

    Writes the result over %A and exits non-zero only when something needs a
    person — git then reports the file as conflicted, markers included.
    """
    import tempfile

    paths = [Path(args.base), Path(args.ours), Path(args.theirs)]
    (base, base_body), (ours, our_body), (theirs, their_body) = (
        parse_entry(p) if p.stat().st_size else ({}, "") for p in paths
    )
    if ours is None or theirs is None:
        sys.exit(subprocess.run(["git", "merge-file", *map(str, (paths[1], paths[0], paths[2]))]).returncode)
    merged, conflicts = merge_front(base or {}, ours, theirs)
    if conflicts:
        # Markers inside frontmatter break the YAML, so a field conflict falls
        # back to a whole-file text merge the person can read and settle.
        sys.exit(subprocess.run(["git", "merge-file", *map(str, (paths[1], paths[0], paths[2]))]).returncode)
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, text in (("ours", our_body), ("base", base_body), ("theirs", their_body)):
            files.append(Path(tmp) / name)
            files[-1].write_text(text, encoding="utf-8")
        body = subprocess.run(
            ["git", "merge-file", "-p", *map(str, files)], capture_output=True, text=True,
        )
    dump_entry(paths[1], merged, body.stdout)
    sys.exit(1 if body.returncode else 0)


def dedupe_bullets(path: Path) -> bool:
    """Drop repeated bullets for the same entry within one section.

    A union merge keeps both sides' version of a bullet that `reindex` relabeled
    on one machine, so the entry shows up twice under the same heading.
    """
    lines, out, seen, changed = _read_lines(path), [], set(), False
    for line in lines:
        if line.startswith("#"):
            seen = set()
        targets = _WIKILINK_RE.findall(line) if line.strip().startswith("- ") else []
        if targets and _DATED_SLUG_RE.match(targets[0].strip()):
            if targets[0].strip() in seen:
                changed = True
                continue
            seen.add(targets[0].strip())
        out.append(line)
    if changed:
        _write_lines(path, out)
    return changed


def reconcile_indexes() -> int:
    """Undo what a union merge leaves behind: duplicate bullets, an overfull index."""
    files = [VAULT / "index.md", *sorted((VAULT / "maps").glob("*.md")), *sorted((VAULT / "daily").glob("*.md"))]
    fixed = sum(dedupe_bullets(p) for p in files if p.exists())
    if (VAULT / "index.md").exists():
        trim_under(VAULT / "index.md", "## Recent Entries", INDEX_RECENT_MAX)
    return fixed


# --- selective sync ----------------------------------------------------------

# Without this file every entry syncs, as before topics existed. With it, an
# entry leaves the machine only when its project or one of its tags matches an
# allow line and no `!` line; anything unmatched stays local. Forgetting to allow
# a topic costs one sync; leaking one cannot be taken back.
TOPICS_FILE = "sync-topics"
LOCAL_LINK_TEXT = "local entry"
_LINK_RE = re.compile(r"\[\[([^\]|#]+)[^\]]*\]\]")
_SNAPSHOT_DIR = "mentat-local"  # under .git, so the full text never syncs
_EXCLUDE_START, _EXCLUDE_END = "# mentat:local:start", "# mentat:local:end"
_ENTRY_DIRS = ("entries/", "archive/")


def parse_topic_rules(text: str) -> tuple[list[str], list[str]]:
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
    allow = [l for l in lines if not l.startswith("!")]
    deny = [l[1:].strip() for l in lines if l.startswith("!")]
    return allow, deny


def topic_rule_sets() -> list[tuple[list[str], list[str]]]:
    """The rules in force: this machine's file and the one on the remote.

    An entry syncs only when every set allows it. A topic the other machine
    stopped sharing arrives as a deletion in the same merge as its new rules;
    judged by the local file alone, this machine would still track the entry and
    the merge would delete it from disk instead of leaving it local.
    """
    sets = []
    if (VAULT / TOPICS_FILE).exists():
        sets.append(parse_topic_rules((VAULT / TOPICS_FILE).read_text(encoding="utf-8")))
    remote = git("show", f"@{{u}}:{TOPICS_FILE}")
    if remote.returncode == 0:
        sets.append(parse_topic_rules(remote.stdout))
    return sets


def entry_topics(front: dict[str, str]) -> list[str]:
    tags = (t.strip().strip("\"'").lstrip("#") for t in front.get("tags", "").strip("[]").split(","))
    return [t for t in (read_str(front, "project"), *tags) if t]


def topics_allow(rules: tuple[list[str], list[str]], topics: list[str]) -> bool:
    allow, deny = rules
    matches = lambda patterns: any(fnmatch.fnmatchcase(t, p) for p in patterns for t in topics)
    return matches(allow) and not matches(deny)


def local_slugs(rule_sets: list[tuple[list[str], list[str]]]) -> set[str]:
    """Entries that never leave this machine: held by the rules, or holding a secret.

    An unparseable entry counts as local under rules. A possible secret keeps an
    entry home even with no sync-topics file at all, so callers cannot skip this
    on an empty rule list.
    """
    by_rules = {
        path.stem
        for directory in (entries_dir(), archive_dir())
        for path, front, _ in iter_entries(directory)
        if front is None or not all(topics_allow(r, entry_topics(front)) for r in rule_sets)
    } if rule_sets else set()
    return by_rules | secret_slugs()


def local_files(rule_sets: list[tuple[list[str], list[str]]]) -> set[str]:
    """Vault-root files a `!name.md` line keeps on this machine, like core-memory.md.

    profile.md and core-memory.md are prose with no project or tags to match, so
    they need naming to stay local: work context on a personal remote is exactly
    what the topics exist to prevent.
    """
    return {p for _, deny in rule_sets for p in deny if p.endswith(".md") and "/" not in p}


def shared_text(rel: str, text: str, local: set[str]) -> str:
    """`rel` as it may leave the machine: no bullet, link or slug of a local entry.

    The summary of a local entry is in its index bullets and its slug is in every
    link to it, so leaving only the entry file behind would still publish what it
    is about.
    """
    if rel == "index.md" or rel.startswith(("maps/", "daily/")):
        text = "".join(
            line for line in text.splitlines(keepends=True)
            if not (line.strip().startswith("- ") and any(t.strip() in local for t in _WIKILINK_RE.findall(line)))
        )
    match = _FM_RE.match(text) if rel.startswith(_ENTRY_DIRS) else None
    if match:
        def drop_local(found: re.Match) -> str:
            targets = [t.strip() for t in _WIKILINK_RE.findall(found.group(0))]
            if not any(t in local for t in targets):
                return found.group(0)
            return "related: " + render_related([t for t in targets if t not in local])

        text = re.sub(r"(?m)^related:.*$", drop_local, match.group(0)) + text[match.end():]
    return _LINK_RE.sub(lambda m: LOCAL_LINK_TEXT if m.group(1).strip() in local else m.group(0), text)


def snapshot_dir() -> Path:
    return VAULT / ".git" / _SNAPSHOT_DIR


def write_exclude(local: set[str], files: set[str]) -> None:
    """List what stays local in .git/info/exclude, which git reads but never shares."""
    path = VAULT / ".git" / "info" / "exclude"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    kept = re.sub(rf"{_EXCLUDE_START}.*?{_EXCLUDE_END}\n?", "", text, flags=re.DOTALL).rstrip("\n")
    if local or files:
        lines = "".join(f"/{d}{slug}.md\n" for slug in sorted(local) for d in _ENTRY_DIRS)
        lines += "".join(f"/{name}\n" for name in sorted(files))
        kept = (kept + "\n" if kept else "") + f"{_EXCLUDE_START}\n{lines}{_EXCLUDE_END}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(kept + "\n" if kept else "", encoding="utf-8")


def hide_local(local: set[str], files: set[str]) -> int:
    """Leave the local entries out of what git sees, keeping the full text aside.

    The full version of every file this strips goes to .git/mentat-local, next
    to the stripped one, so `restore_local` can merge the local lines back after
    git rewrote the file. The first snapshot is kept: a later strip in the same
    sync must not lose what the first one set aside.
    """
    write_exclude(local, files)
    for slug in sorted(local):
        git("rm", "-q", "--cached", "--ignore-unmatch", *(f"{d}{slug}.md" for d in _ENTRY_DIRS))
    for name in sorted(files):
        git("rm", "-q", "--cached", "--ignore-unmatch", name)
    if not local:
        return 0
    hidden = 0
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md", check=True)
    for rel in filter(None, listed.stdout.split("\0")):
        path = VAULT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        shared = shared_text(rel, text, local)
        if shared == text:
            continue
        full = snapshot_dir() / rel
        if not full.exists():
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(text, encoding="utf-8")
            full.with_name(full.name + ".shared").write_text(shared, encoding="utf-8")
        path.write_text(shared, encoding="utf-8")
        hidden += 1
    return hidden


def merge_union(ours: str, base: str, theirs: str) -> str:
    """Three-way text merge that keeps both sides where they overlap."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            files.append(Path(tmp) / name)
            files[-1].write_text(text, encoding="utf-8")
        return subprocess.run(
            ["git", "merge-file", "-p", "--union", *map(str, files)], capture_output=True, text=True,
        ).stdout


def merge_back(rel: str, current: str, shared: str, full: str) -> str:
    """Re-apply what `hide_local` stripped onto whatever git left in the file."""
    if current == shared:
        return full
    if rel.startswith(_ENTRY_DIRS):
        (now, now_body), (was, was_body), (old, old_body) = map(split_front, (current, full, shared))
        if now is not None and was is not None and old is not None:
            links = lambda front: [t.strip() for t in _WIKILINK_RE.findall(front.get("related", ""))]
            hidden = [t for t in links(was) if t not in links(old)]
            now["related"] = render_related(list(dict.fromkeys(links(now) + hidden)))
            return render_entry(now, merge_union(now_body, old_body, was_body))
    return merge_union(current, shared, full)


def restore_local() -> int:
    """Put the local entries' lines back into the files git holds without them."""
    root = snapshot_dir()
    if not root.exists():
        return 0
    restored = 0
    for full in sorted(root.rglob("*.md")):
        rel, path = full.relative_to(root).as_posix(), VAULT / full.relative_to(root)
        shared = full.with_name(full.name + ".shared")
        if path.exists() and shared.exists():
            path.write_text(merge_back(rel, *(f.read_text(encoding="utf-8") for f in (path, shared, full))), encoding="utf-8")
            restored += 1
    shutil.rmtree(root)
    if restored:
        reconcile_indexes()
    return restored


def cmd_topics(args: argparse.Namespace) -> None:
    """Show which entries sync and which stay local, before anything moves."""
    sets = topic_rule_sets() if (VAULT / ".git").exists() else (
        [parse_topic_rules((VAULT / TOPICS_FILE).read_text(encoding="utf-8"))]
        if (VAULT / TOPICS_FILE).exists() else []
    )
    local = local_slugs(sets)
    if not sets and not local:
        print(f"no {TOPICS_FILE} file: every entry syncs")
        return
    every = sorted(p.stem for d in (entries_dir(), archive_dir()) if d.exists() for p in d.glob("*.md"))
    print(f"{len(every) - len(local)} entries sync, {len(local)} stay on this machine")
    for name in sorted(local_files(sets)):
        print(f"  local  {name} (whole file)")
    for label, group in (("syncs", [s for s in every if s not in local]), ("local", sorted(local))):
        for slug in group:
            print(f"  {label:5}  {slug}")


def cmd_check_staged(args: argparse.Namespace) -> None:
    """pre-commit hook: refuse a commit that would carry a local entry off the machine.

    `sync` strips local entries before it commits; a commit made by hand, or by
    an editor plugin, does not, and would push their summaries and slugs.
    """
    sets = topic_rule_sets()
    local, files = local_slugs(sets), local_files(sets)
    if not local and not files:
        return
    leaks = []
    staged = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").stdout
    for rel in filter(None, staged.split("\0")):
        if rel in files or rel.startswith(_ENTRY_DIRS) and Path(rel).stem in local:
            leaks.append(rel)
        elif rel.endswith(".md") and any(
            t.strip() in local for t in _WIKILINK_RE.findall(git("show", f":{rel}").stdout)
        ):
            leaks.append(rel)
    if leaks:
        sys.exit(
            "refusing to commit: these files carry entries that stay on this machine:\n  - "
            + "\n  - ".join(leaks)
            + f"\nunstage them and run `{Path(__file__).resolve()} sync`, which commits without the local parts"
        )


def commit_all(message: str) -> bool:
    """Commit everything this machine may share; local entries are left out here,
    so no caller can commit without applying sync-topics."""
    sets = topic_rule_sets()
    hide_local(local_slugs(sets), local_files(sets))
    git("add", "-A", check=True)
    if not git("diff", "--cached", "--quiet").returncode:
        return False
    git("commit", "-q", "-m", message, check=True)
    return True


SYNC_STATUS_FILE = "mentat-sync-status"


class SyncExit(SystemExit):
    """A sync that ends early; `outcome` is what the status file records."""

    def __init__(self, outcome: str, message: str):
        super().__init__(message)
        self.outcome = outcome


def read_sync_status() -> dict | None:
    path = VAULT / ".git" / SYNC_STATUS_FILE
    if not path.exists():
        return None
    at, _, rest = path.read_text(encoding="utf-8").strip().partition(" ")
    outcome, _, message = rest.partition(" ")
    return {"at": at, "outcome": outcome, "message": message}


def record_sync_status(outcome: str, message: str) -> None:
    """One line per vault, rewritten every run: the timer has no log to read."""
    if not (VAULT / ".git").is_dir():
        return
    line = f"{dt.datetime.now().isoformat(timespec='seconds')} {outcome} {' '.join(message.split())}"
    (VAULT / ".git" / SYNC_STATUS_FILE).write_text(line + "\n", encoding="utf-8")


def cmd_sync(args: argparse.Namespace) -> None:
    try:
        outcome, message = run_sync()
    except BaseException as exc:  # sys.exit included: a failed run is what must be recorded
        outcome = getattr(exc, "outcome", "error")
        message = str(exc.code) if isinstance(exc, SystemExit) else repr(exc)
        raise
    finally:
        record_sync_status(outcome, message)


def run_sync() -> tuple[str, str]:
    """Print as it goes; returns (outcome, message) for the status file."""
    blocker = sync_blocker()
    if blocker:
        print(f"sync off: {blocker}")
        return "off", blocker
    if (VAULT / ".git" / "MERGE_HEAD").exists():
        raise SyncExit("stopped", "error: a previous sync left a merge to resolve — settle the "
                       "conflicted files, `git commit`, then sync again")
    restore_local()  # a sync that stopped midway left local lines set aside
    for item in ensure_sync_config():
        print(f"configured {item}")
    for slug in sorted(secret_slugs()):
        print(f"kept local, possible secret: {slug}")
    fetched = git("fetch", "--quiet")
    if fetched.returncode:
        raise SyncExit("error", f"error: fetch failed, nothing was committed: {fetched.stderr.strip()}")
    host = platform.node() or "unknown-host"
    if commit_all(f"chore(memory): sync from {host}"):
        print(f"committed local changes from {host}")

    before = git("rev-parse", "HEAD").stdout.strip()
    pulled = git("merge", "--no-edit", "-m", "chore(memory): merge memory from another machine", "@{u}")
    if pulled.returncode:
        conflicted = git("diff", "--name-only", "--diff-filter=U").stdout.split()
        if not conflicted:
            restore_local()
            raise SyncExit("error", f"error: merge failed, local commits are safe: "
                           f"{pulled.stderr.strip() or pulled.stdout.strip()}")
        print("sync stopped: these files changed differently on two machines:")
        for name in conflicted:
            print(f"  - {name}")
        raise SyncExit("stopped", f"conflicts in {', '.join(conflicted)} — resolve them, "
                       "`git commit`, then sync again; local-only lines come back on that sync")

    if git("rev-parse", "HEAD").stdout.strip() != before:
        fixed = reconcile_indexes()
        if commit_all("chore(memory): reconcile indexes after sync"):
            print(f"reconciled indexes after merge ({fixed} files deduplicated)")

    pushed = git("push")
    if pushed.returncode:
        restore_local()
        raise SyncExit("error", f"error: push failed, local commits are safe: {pushed.stderr.strip()}")
    local = local_slugs(topic_rule_sets())
    restore_local()
    kept = f", {len(local)} entries kept on this machine" if local else ""
    message = f"vault matches the remote{kept}"
    print(f"sync ok: {message}")
    return "ok", message


# --- self-check --------------------------------------------------------------


def selfcheck() -> None:
    """Guard the decay model: how often groom runs must barely affect the result.

    The original formula decayed from last_accessed without recording that it had
    run, so every pass re-applied the whole idle window. Fourteen daily grooms
    took a fresh entry from 100 down to ~12 — past the archive threshold — while
    a single pass on day 14 left it at 75. Cadence, not time, decided what the
    vault forgot.

    Anchoring on decayed_at bounds that spread to the rounding error alone.
    """
    single = decayed_salience(SALIENCE_NEW, 14)
    assert single == 75, single

    daily = SALIENCE_NEW
    for _ in range(14):
        daily = decayed_salience(daily, 1)
    weekly = decayed_salience(decayed_salience(SALIENCE_NEW, 7), 7)

    # Salience is a strength heuristic, not a ledger, so bounded agreement is the
    # invariant worth holding — floor() truncates on every pass, which costs up
    # to 1 point per run.
    # ponytail: drift ceiling ~1/run; store salience as a float if it matters.
    for label, value, runs in (("weekly", weekly, 2), ("daily", daily, 14)):
        assert value <= single, (label, value, single)
        assert single - value <= runs, f"{label} cadence drifted {single - value} (max {runs})"
        assert value > ARCHIVE_AT, f"{label} groom archived a 14-day-old entry: {value}"

    assert decayed_salience(SALIENCE_NEW, 0) == SALIENCE_NEW, "no idle days must not decay"
    assert decayed_salience(SALIENCE_NEW, -3) == SALIENCE_NEW, "clock skew must not decay"
    assert decayed_salience(5, 999) == 0, "decay must bottom out at 0"

    assert normalize_tags("#lang/python, infra/docker", "bug") == [
        "type/bug", "lang/python", "infra/docker",
    ], "frontmatter tags must not carry '#' — it is invalid YAML"
    assert normalize_tags("type/bug", "bug") == ["type/bug"], "type tag must not duplicate"

    assert PERMANENT_TYPES.isdisjoint(FADEABLE_TYPES), "a type cannot be both permanent and fadeable"

    check_index_editing()
    check_text_helpers()
    check_orphan_detection()
    check_stats_accounting()
    check_front_merge()
    check_secret_detection()
    check_versions()
    print(f"selfcheck ok (100 salience, 14 idle days: 1 run={single}, 2 runs={weekly}, 14 runs={daily})")


def check_index_editing() -> None:
    """Guard the index editors against prefix collisions and label churn.

    Matching a slug as a substring meant archiving `...-cors` also deleted the
    bullet for `...-cors-fix` from the MOC, the daily note and the index. The
    victim then read as an orphan, so audit --fix would re-index it under a
    placeholder summary — losing the original wording too.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        moc = Path(tmp) / "notes.md"
        moc.write_text(
            "# Notes\n\n## Recent\n\n"
            "- [[2026-01-01-cors-fix]] — the sibling\n"
            "- [[2026-01-01-cors]] — the victim\n"
            "- [[2026-01-01-cors|aliased]] — alias form\n",
            encoding="utf-8",
        )
        assert drop_lines_mentioning(moc, "2026-01-01-cors") == 2, "alias form must also be dropped"
        assert "cors-fix" in moc.read_text(), "prefix collision deindexed a sibling entry"

        daily = Path(tmp) / "2026-01-01.md"
        daily.write_text(
            "# 2026-01-01\n\n## Entries\n\n- [[2026-01-01-cors]] — old wording (bug)\n",
            encoding="utf-8",
        )
        assert relabel_lines_linking(daily, "2026-01-01-cors", "new wording") == 1
        assert daily.read_text().rstrip().endswith("— new wording (bug)"), (
            "relabel must keep the daily note's type marker"
        )

        entry = Path(tmp) / "2026-01-01-target.md"
        entry.write_text('---\ntype: bug\nrelated: []\n---\n\n# T\n', encoding="utf-8")
        assert add_related(entry, "2026-01-02-source") is True
        assert add_related(entry, "2026-01-02-source") is False, "backlink must not duplicate"
        assert 'related: ["[[2026-01-02-source]]"]' in entry.read_text()

    assert yaml_str('fixed CORS: only on "502"') == '"fixed CORS: only on \\"502\\""'


def check_text_helpers() -> None:
    """Block lists, accent folding, whole-word short terms, slugs, relinking, sync row."""
    front, _ = split_front('---\ntype: bug\ntags:\n  - type/bug\n  - "lang/c++"\nrelated:\n  - "[[2026-01-01-a]]"\nstatus: open\nproject:\n---\nx')
    assert front["tags"] == '[type/bug, "lang/c++"]', front["tags"]
    assert front["related"] == '["[[2026-01-01-a]]"]' and front["status"] == "open" and front["project"] == ""

    assert fold("Decisão Memória") == "decisao memoria"
    assert term_in(fold("decisão"), fold("A DECISAO foi tomada")), "accents must not matter"
    assert not term_in("ci", fold("decisão")), "a short term must not match inside a word"
    assert term_in("ci", "the ci pipeline") and term_in("ci", "2026-01-01-ci-fix")
    assert term_in("cors", "cors-fix"), "longer terms keep substring matching"

    assert make_slug("decisão-de-memória") == "decisao-de-memoria"
    assert make_slug("2026-01-01-Foo Bar") == "foo-bar"

    text = "see [[old]], [[old|alias]], [[old#h]] and [[older]]"
    assert repoint(text, "old", "new") == ("see [[new]], [[new|alias]], [[new#h]] and [[older]]", 3)

    assert sync_row({"off": "no remote"}) == "off (no remote)"
    row = sync_row({"off": None, "last": {"at": "2026-01-02T10:00:00", "outcome": "ok"}, "merge_pending": True, "ahead": 2})
    assert row == "2026-01-02 ok, merge to resolve, 2 commits ahead", row
    assert sync_needs_attention({"last": {"outcome": "error"}}) and not sync_needs_attention({"last": {"outcome": "ok"}})


def check_orphan_detection() -> None:
    """An entry is indexed only if a MOC links to it — not if its slug appears.

    Deciding that by substring meant `...-cors` counted as indexed because
    `...-cors-fix` had a line: stats reported zero orphans, audit had nothing to
    re-index, and the entry stayed unreachable from every MOC with no signal at
    all. The same prefix collision `links_to` already guards against, one layer
    up, and the quieter of the two failures.
    """
    global VAULT
    import tempfile

    original = VAULT
    with tempfile.TemporaryDirectory() as tmp:
        VAULT = Path(tmp)
        try:
            entries_dir().mkdir(parents=True)
            (VAULT / "maps").mkdir(parents=True)
            for stem in ("2026-01-01-cors", "2026-01-01-cors-fix"):
                (entries_dir() / f"{stem}.md").write_text(
                    '---\ntype: note\nsalience: 100\nsummary: "s"\n---\n\n# S\n',
                    encoding="utf-8",
                )
            moc_path("note").write_text(
                "# Notes\n\n## Recent\n\n- [[2026-01-01-cors-fix]] — the indexed one\n",
                encoding="utf-8",
            )
            orphans = collect_stats()["orphans"]
            assert orphans == ["2026-01-01-cors"], f"prefix collision hid an orphan: {orphans}"
        finally:
            VAULT = original


def check_secret_detection() -> None:
    """High-precision hits, quiet placeholders, and a mask that never leaks the value."""
    # Built by concatenation so this file does not trip a secret scanner itself.
    hits = {
        "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
        "aws access key": "key AKIA" + "ABCDEFGHIJKLMNOP here",
        "github token": "ghp_" + "a1b2c3d4e5f6a1b2c3d4e5f6",
        "gitlab token": "glpat-" + "a1b2c3d4e5f6a1b2c3d4",
        "slack token": "xoxb-" + "123456789012-abcdefgh",
        "api key": "sk-" + "proj-a1b2c3d4e5f6a1b2c3d4",
        "jwt": "eyJhbGciOi" + ".eyJzdWIiOiIx" + ".SflKxwRJSMeKKF2QT4",
        "assigned secret": "password: hunter2hunter2",
    }
    for kind, text in hits.items():
        found = find_secrets(f"ok\n{text}")
        assert [(k, n) for k, n, _ in found] == [(kind, 2)], (kind, found)
        value = text.split(": ")[-1] if kind == "assigned secret" else text
        assert all(value not in masked for _, _, masked in found), f"{kind}: mask leaked the value"
    assert find_secrets('API_KEY = "abcd1234efgh"')[0][2].startswith("abcd"), "mask keeps the first 4 characters"
    assert "(12 chars)" in find_secrets("token=abcdefghijkl")[0][2], "mask reports the length"

    quiet = [
        "password: <your-password>", "token = {token}", "api_key=$GITHUB_TOKEN_VALUE",
        "secret: xxxxxxxxxxxx", "password = ***********", "senha: changeme123",
        "token: example-token-value", "password: short", "the token is expired",
        "sk-learn is a library", "ghp_ is the prefix", "eyJ alone is not a jwt",
    ]
    for text in quiet:
        assert not find_secrets(text), f"false alarm on {text!r}"

    assert unreviewed_secrets("---\ntype: bug\n---\n" + hits["github token"]), "an unreviewed secret must be reported"
    assert not unreviewed_secrets("---\ntype: bug\nsecret_ok: true\n---\n" + hits["github token"]), (
        "secret_ok must silence the check"
    )


def check_versions() -> None:
    """The skill version agrees with SKILL.md, and the format registry has no gap."""
    assert set(MIGRATIONS) == set(range(2, FORMAT_VERSION + 1)), "every format after 1 needs a migration"
    skill_md = Path(__file__).resolve().parent.parent / "SKILL.md"
    if skill_md.exists():
        block = _FM_RE.match(skill_md.read_text(encoding="utf-8"))
        declared = re.search(r"(?m)^metadata:\s*\n(?:[ \t]+.*\n)*?[ \t]+version:\s*[\"']?([^\"'\s]+)",
                             block.group(1) + "\n") if block else None
        if declared:
            assert declared.group(1) == SKILL_VERSION, (
                f"SKILL.md metadata.version {declared.group(1)} != SKILL_VERSION {SKILL_VERSION}"
            )
    init_script = Path(__file__).resolve().parent / "init-vault.sh"
    if init_script.exists():
        assert f"echo {FORMAT_VERSION} > " in init_script.read_text(encoding="utf-8"), (
            "init-vault.sh must stamp the current FORMAT_VERSION"
        )


def check_front_merge() -> None:
    """Counters changed on two machines merge by rule; anything else is reported.

    Without the rule every `touch` of the same entry on two machines was a
    conflict, so sync would stop on bookkeeping no person should have to judge.
    """
    base = {"salience": "100", "usage_count": "2", "last_accessed": "2026-01-01",
            "related": '["[[2026-01-01-a]]"]', "status": "open"}
    ours = {**base, "salience": "110", "usage_count": "3", "last_accessed": "2026-01-05",
            "related": '["[[2026-01-01-a]]", "[[2026-01-02-b]]"]'}
    theirs = {**base, "salience": "120", "usage_count": "4", "last_accessed": "2026-01-03",
              "related": '["[[2026-01-01-a]]", "[[2026-01-03-c]]"]'}
    merged, conflicts = merge_front(base, ours, theirs)
    assert not conflicts, conflicts
    assert merged["salience"] == "120", "the stronger salience must win"
    assert merged["usage_count"] == "5", "each side's uses must be counted once"
    assert merged["last_accessed"] == "2026-01-05", "the latest access must win"
    assert merged["related"] == '["[[2026-01-01-a]]", "[[2026-01-02-b]]", "[[2026-01-03-c]]"]'
    merged, _ = merge_front(base, {**base, "usage_count": "3"}, {**base, "usage_count": "3"})
    assert merged["usage_count"] == "4", "one use on each side is two uses, even when the counts match"

    _, conflicts = merge_front(base, {**base, "status": "resolved"}, {**base, "status": "superseded"})
    assert conflicts == ["status"], "a field changed two ways must be reported, not guessed"
    merged, _ = merge_front(base, base, {k: v for k, v in base.items() if k != "status"})
    assert "status" not in merged, "a field removed on one side must not come back"


def check_stats_accounting() -> None:
    """Every file in entries/ is either classified by type or reported as invalid.

    `total_entries` counts files on disk while `by_type` can only count entries
    whose frontmatter parses, so the two are not meant to match. Holding
    classified + invalid == total is what makes the gap a reported number rather
    than a discrepancy the reader has to explain.
    """
    global VAULT
    import tempfile

    original = VAULT
    with tempfile.TemporaryDirectory() as tmp:
        VAULT = Path(tmp)
        try:
            entries_dir().mkdir(parents=True)
            (entries_dir() / "2026-01-01-ok.md").write_text(
                "---\ntype: bug\nsalience: 100\n---\n\n# Ok\n", encoding="utf-8"
            )
            (entries_dir() / "2026-01-02-typo.md").write_text(
                "---\ntpye: bug\n---\n\n# Typo in the key\n", encoding="utf-8"
            )
            (entries_dir() / "2026-01-03-none.md").write_text("no frontmatter\n", encoding="utf-8")
            data = collect_stats()
            assert data["total_entries"] == 3, data["total_entries"]
            assert data["classified"] == 1, data["classified"]
            assert len(data["invalid_frontmatter"]) == 2, data["invalid_frontmatter"]
            assert data["classified"] + len(data["invalid_frontmatter"]) == data["total_entries"]
        finally:
            VAULT = original

    assert read_body("inline") == "inline"
    # Substituting stdin rather than reading the real one: under CI or a
    # background shell the process inherits an open pipe nobody ever closes, and
    # asserting against it hung the whole selfcheck instead of checking anything.
    import io

    real_stdin, sys.stdin = sys.stdin, io.StringIO("piped body\n")
    try:
        assert read_body(None) == "piped body\n", "piped stdin must be read without --body"
    finally:
        sys.stdin = real_stdin


# --- CLI ---------------------------------------------------------------------

# git runs these two in the middle of a sync, which already holds the lock.
UNLOCKED_COMMANDS = {"merge-entry", "check-staged"}
LOCK_WAIT_SECONDS = 30
READ_ONLY_COMMANDS = {"search", "stats", "tags", "topics", "secrets"}


def changes_vault(args: argparse.Namespace) -> bool:
    if args.command == "audit":
        return args.fix
    if args.command == "migrate":
        return not args.dry_run
    return args.command not in READ_ONLY_COMMANDS | UNLOCKED_COMMANDS


def try_lock_once(handle) -> bool:
    """One non-blocking attempt at the exclusive lock: the only per-platform step.

    The Windows branch is untested (written on macOS).
    """
    if os.name == "nt":
        import msvcrt

        try:
            handle.seek(0)  # msvcrt locks from the current position
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl

    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def vault_lock():
    """One command at a time: sync briefly strips local-only lines from working files."""
    if not (VAULT / ".git").is_dir():
        yield
        return
    with open(VAULT / ".git" / "mentat-lock", "w") as handle:
        # A sync stuck on the network must not freeze every recall: wait a
        # bounded time, then go ahead and say so.
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while not try_lock_once(handle):
            if time.monotonic() >= deadline:
                print(f"note: another vault command held the lock for {LOCK_WAIT_SECONDS}s — "
                      "going ahead without it; check `stats` for the sync state", file=sys.stderr)
                break
            time.sleep(0.2)
        yield


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--selfcheck", action="store_true", help="verify the decay model and exit")
    parser.add_argument("--version", action="store_true", help="print the skill and vault format versions")
    sub = parser.add_subparsers(dest="command")

    write = sub.add_parser("write", help="create an entry and index it everywhere")
    write.add_argument("--type", required=True, choices=ALL_TYPES)
    write.add_argument("--slug", required=True, help="kebab-case, max 6 words, no date prefix")
    write.add_argument("--title")
    write.add_argument("--summary", help="one line for the MOC, daily note and index")
    write.add_argument("--project", default="")
    write.add_argument("--tags", default="", help="comma-separated, no '#'")
    write.add_argument("--related", default="", help="comma-separated entry slugs")
    write.add_argument("--status")
    write.add_argument("--body", help="entry body; '-' forces stdin, piped stdin is read anyway")
    write.add_argument("--force", action="store_true")
    write.add_argument("--allow-secret", action="store_true",
                       help="write although the text looks like a secret, after the person agreed")
    write.set_defaults(func=cmd_write)

    touch = sub.add_parser("touch", help="reconsolidate entries that proved useful")
    touch.add_argument("entries", nargs="+")
    touch.set_defaults(func=cmd_touch)

    search = sub.add_parser("search", help="rank entries matching any of the given terms")
    search.add_argument("terms", nargs="+", help="key terms plus likely synonyms")
    search.add_argument("--project", help="restrict to one project slug")
    search.add_argument("--type", choices=ALL_TYPES, help="restrict to one entry type")
    search.add_argument(
        "--include-archived", action="store_true",
        help="also rank entries groom has archived (marked [archived])",
    )
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_search)

    relate = sub.add_parser("relate", help="link an entry to siblings, both directions")
    relate.add_argument("--slug", required=True)
    relate.add_argument("--related", required=True, help="comma-separated entry slugs")
    relate.set_defaults(func=cmd_relate)

    reindex = sub.add_parser("reindex", help="push an entry's summary back out to every index")
    reindex.add_argument("--slug", required=True)
    reindex.add_argument("--summary", help="new one-line summary; omit to re-push the current one")
    reindex.set_defaults(func=cmd_reindex)

    groom = sub.add_parser("groom", help="fade idle transient entries, archive the spent ones")
    groom.add_argument("--dry-run", action="store_true")
    groom.set_defaults(func=cmd_groom)

    restore = sub.add_parser("restore", help="bring an archived entry back and re-index it")
    restore.add_argument("slug")
    restore.set_defaults(func=cmd_restore)

    archive = sub.add_parser("archive", help="move one entry to archive/ and out of every index")
    archive.add_argument("slug")
    archive.set_defaults(func=cmd_archive)

    forget = sub.add_parser("forget", help="permanently delete an entry (report only without --yes)")
    forget.add_argument("slug")
    forget.add_argument("--yes", action="store_true", help="actually delete")
    forget.set_defaults(func=cmd_forget)

    relink = sub.add_parser("relink", help="after a merge: repoint links from one entry to another")
    relink.add_argument("--from", dest="source", required=True)
    relink.add_argument("--to", dest="target", required=True)
    relink.set_defaults(func=cmd_relink)

    supersede = sub.add_parser("supersede", help="mark an entry superseded and link it both ways")
    supersede.add_argument("--slug", required=True, help="the old entry")
    supersede.add_argument("--by", required=True, help="the entry that replaces it")
    supersede.set_defaults(func=cmd_supersede)

    stats = sub.add_parser("stats", help="counts and health signals")
    stats.add_argument("--json", action="store_true")
    stats.set_defaults(func=cmd_stats)

    tags = sub.add_parser("tags", help="the tag vocabulary already in use, with counts")
    tags.add_argument("--json", action="store_true")
    tags.set_defaults(func=cmd_tags)

    secrets = sub.add_parser("secrets", help="entries and root files that look like they hold a secret")
    secrets.add_argument("--json", action="store_true")
    secrets.set_defaults(func=cmd_secrets)

    migrate = sub.add_parser("migrate", help="bring the vault up to the format this skill writes")
    migrate.add_argument("--dry-run", action="store_true")
    migrate.set_defaults(func=cmd_migrate)

    audit = sub.add_parser("audit", help="integrity checks across entries, MOCs and daily notes")
    audit.add_argument("--fix", action="store_true")
    audit.set_defaults(func=cmd_audit)

    sync = sub.add_parser("sync", help="commit, pull, merge and push the vault, when it has a remote")
    sync.set_defaults(func=cmd_sync)

    topics = sub.add_parser("topics", help=f"which entries {TOPICS_FILE} lets sync and which stay local")
    topics.set_defaults(func=cmd_topics)

    check_staged = sub.add_parser("check-staged", help="pre-commit hook: refuse local entries (called by git)")
    check_staged.set_defaults(func=cmd_check_staged)

    merge_entry = sub.add_parser("merge-entry", help="git merge driver for entries (called by git)")
    merge_entry.add_argument("base")
    merge_entry.add_argument("ours")
    merge_entry.add_argument("theirs")
    merge_entry.set_defaults(func=cmd_merge_entry)

    args = parser.parse_args()
    if args.version:
        print(f"mentat skill {SKILL_VERSION}, vault format {FORMAT_VERSION}")
        return
    if args.selfcheck:
        selfcheck()
        return
    if not getattr(args, "func", None):
        parser.print_help()
        sys.exit(1)
    if changes_vault(args):
        require_writable_format()
    with contextlib.nullcontext() if args.command in UNLOCKED_COMMANDS else vault_lock():
        args.func(args)


if __name__ == "__main__":
    main()
