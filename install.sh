#!/usr/bin/env bash
# Install ReelCrew skills for Codex and/or Claude Code.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
targets=()
[ -d "$HOME/.codex" ] && targets+=("$HOME/.codex/skills")
[ -d "$HOME/.claude" ] && targets+=("$HOME/.claude/skills")
[ ${#targets[@]} -eq 0 ] && targets+=("$HOME/.codex/skills" "$HOME/.claude/skills")
for t in "${targets[@]}"; do
  mkdir -p "$t"
  for s in "$here"/skills/*/; do
    name="$(basename "$s")"
    rm -rf "$t/$name"
    cp -R "$s" "$t/$name"
  done
  echo "installed -> $t"
done
command -v ffmpeg >/dev/null || python3 "$here/skills/content-library/scripts/act.py" setup || echo "FFmpeg 稍后会由 Skill 自动安装"
