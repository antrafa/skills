#!/usr/bin/env bash
# Copies the translated text to ~/lingo/last.txt and to the clipboard.
# Usage: copy.sh <file>
set -euo pipefail

f="$1"
cp "$f" ~/lingo/last.txt

if command -v pbcopy >/dev/null; then
  pbcopy < "$f"
elif command -v powershell.exe >/dev/null; then
  # Windows (Git Bash or WSL). clip.exe mangles accents; PowerShell reads the file as UTF-8.
  w=$(cygpath -w "$f" 2>/dev/null || wslpath -w "$f")
  powershell.exe -NoProfile -Command "Set-Clipboard -Value (Get-Content -Raw -Encoding UTF8 -LiteralPath '$w')"
elif [ -n "${WAYLAND_DISPLAY:-}" ]; then
  wl-copy < "$f"
else
  xclip -selection clipboard < "$f"
fi
