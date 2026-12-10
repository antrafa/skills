---
name: lingo
description: Rewrites what you want to say in another language, the way a native speaker would put it, and leaves the result on the clipboard and in ~/lingo/.
disable-model-invocation: true
argument-hint: <language> [formal|casual] <text>
license: MIT
metadata:
  author: Antonio Rafael Ortega
  version: 1.0.0
  category: productivity
  product: all
  stack: all
---

# Lingo

The user writes what they mean in their own language, and you deliver it the
way a native speaker of the target language would write it: an
**adaptation**, not a word-for-word translation.

## Arguments

`$ARGUMENTS` arrives as `<language> [tone] <text>`:

- **language**: a code or a name (`en`, `es`, `fr`, `de`, `pt`, `english`...).
  When the target is the user's own language, the direction is reversed: the
  text came from someone else and the user wants to understand it.
- **tone** (optional): `formal` or `casual`. Without it, keep the register of
  the original: a quick chat message stays quick, a careful email stays
  careful.
- **text**: everything after that. If it is missing, ask for it and stop.

## Steps

1. Read `~/lingo/glossary.md`. If it does not exist, create `~/lingo/` and
   copy `assets/glossary-template.md` there as `glossary.md`, and mention it
   in one line so the user knows where to add their terms. Terms under "Keep
   as is" come out exactly as written; the preferences apply to the target
   language.
2. Write the text in the target language:
   - same intent, same level of formality (or the requested tone);
   - the target language's idioms in place of the source's;
   - typos and broken sentences from the original fixed;
   - line breaks, lists, greeting and signature preserved;
   - proper names, code, commands, paths and URLs untouched.
3. Save the text, and only the text, to
   `~/lingo/<YYYY-MM-DD_HHMMSS>_<language>.txt` (timestamp from
   `date +%Y-%m-%d_%H%M%S`).
4. Copy it to `~/lingo/last.txt` and to the clipboard (the script picks the
   right command for macOS, Windows or Linux):
   `bash scripts/copy.sh ~/lingo/<file>.txt`
   If copying fails, say so in one line; the saved file is enough.
5. Reply in the user's language, in this format:
   - the final text in a code block;
   - **What I adjusted**: one to three lines on the tone choices and what
     changed compared with a literal translation (in the reverse direction:
     the tone and intent of whoever wrote the original);
   - the file path and "copied to the clipboard".

When the text has an ambiguity that changes the meaning (who "you" is, a
vague deadline, irony), pick the most likely reading and name the
alternative under **What I adjusted**.
