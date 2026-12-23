#!/usr/bin/env bash
# Install ReelCrew skills for Codex and/or Claude Code.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# ClipMind is the shot library every role uses: https://github.com/deanysw/clipmind
# Pinned: each ReelCrew version is tested against one ClipMind release. Change together with the check in act.py.
cm_tag="v0.4.0"
cm="$here/vendor/clipmind"
if [ -d "$cm/.git" ]; then
  { git -C "$cm" fetch -q --depth 1 origin tag "$cm_tag" && git -C "$cm" -c advice.detachedHead=false checkout -q "$cm_tag"; } \
    || echo "ClipMind 没能切到 $cm_tag（网络问题？），继续用现有版本；act.py 版本不够时会提示"
else mkdir -p "$here/vendor"; git -c advice.detachedHead=false clone -q --depth 1 --branch "$cm_tag" https://github.com/deanysw/clipmind.git "$cm"; fi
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
