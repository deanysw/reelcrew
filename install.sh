#!/usr/bin/env bash
# Install ReelCrew skills for Codex and/or Claude Code.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# ClipMind is the shot library every role uses: https://github.com/deanysw/clipmind
cm="$here/vendor/clipmind"
if [ -d "$cm/.git" ]; then git -C "$cm" pull -q --ff-only || echo "ClipMind 没能更新，继续用现有版本"
else mkdir -p "$here/vendor"; git clone -q --depth 1 https://github.com/deanysw/clipmind.git "$cm"; fi
targets=()
[ -d "$HOME/.codex" ] && targets+=("$HOME/.codex/skills")
[ -d "$HOME/.claude" ] && targets+=("$HOME/.claude/skills")
[ ${#targets[@]} -eq 0 ] && targets+=("$HOME/.codex/skills" "$HOME/.claude/skills")
for t in "${targets[@]}"; do
  mkdir -p "$t"
  for s in "$cm"/skills/*/ "$here"/skills/*/; do
    name="$(basename "$s")"
    rm -rf "$t/$name"
    cp -R "$s" "$t/$name"
  done
  echo "installed -> $t"
done
command -v ffmpeg >/dev/null || python3 "$here/skills/content-library/scripts/act.py" setup || echo "FFmpeg 稍后会由 Skill 自动安装"
cat <<'MSG'

装好了。打开 Codex 或 Claude Code，复制下面这句话开始：

  用 ReelCrew 帮我做短视频：先运行 act.py next 看现在到哪一步，照它说的一步步带我做。

MSG
