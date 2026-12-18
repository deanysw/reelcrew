#!/usr/bin/env bash
# Install AI Content Team skills for Codex and/or Claude Code.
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
command -v ffmpeg >/dev/null || echo "!! 还需要安装 FFmpeg（macOS: brew install ffmpeg）"
