#!/usr/bin/env bash
# End-to-end check with generated test videos. No API key needed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "${CLIPMIND_HOME:-}" ] || [ -d "$here/vendor/clipmind" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch "$(sed -n 's/^cm_tag="\(.*\)"/\1/p' "$here/install.sh")" https://github.com/deanysw/clipmind.git "$here/vendor/clipmind"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export PATH="${XDG_DATA_HOME:-$HOME/.local/share}/clipmind/bin:$PATH"   # FFmpeg from `act.py setup`
export XDG_CONFIG_HOME="$T/conf" XDG_CACHE_HOME="$T/cache"
A="python3 $here/skills/content-library/scripts/act.py"
V="python3 $here/skills/voiceover/scripts/voice.py"
mkdir -p "$T/lib/raw" "$T/work"
ffmpeg -v error -f lavfi -i "testsrc2=s=1920x1080:d=3" -f lavfi -i "smptebars=s=1920x1080:d=3" \
  -filter_complex "[0][1]concat=n=2:v=1" -r 30 "$T/lib/raw/a.mp4"
$A init "$T/lib" >/dev/null
$A split --all-new >/dev/null
ids=$($A pending | python3 -c "import json,sys;print(' '.join(i['id'] for i in json.load(sys.stdin)['items']))")
python3 - "$T" $ids <<'PY'
import json,sys
T,ids=sys.argv[1],sys.argv[2:]
tags=[{"id":i,"shot_title":f"测试{n}","description":"彩色测试图案","product":"示例产品","scene":"测试","action":"静止",
       "shot_type":"全景","selling_points":["测试"],"script_usage":["demo"],"hook_score":5,"risk_status":"可直接使用"}
      for n,i in enumerate(ids)]
json.dump(tags,open(f"{T}/work/tags.json","w"),ensure_ascii=False)
json.dump({"voice":"script","lines":[{"text":"First line.","shots":[ids[0]]},{"text":"Second line.","shots":[ids[-1]]}]},
          open(f"{T}/work/plan.json","w"))
PY
$A tag --file "$T/work/tags.json" >/dev/null
printf "First line.\nSecond line.\n" > "$T/work/script.txt"
W="python3 $here/skills/script-write/scripts/script_tool.py"
$W stock >/dev/null
$W lint "$T/work/script.txt" >/dev/null
printf "The best charger ever.\nOnly 99 dollars.\n" > "$T/work/bad.txt"
if $W lint "$T/work/bad.txt" >/dev/null; then echo "lint should fail"; exit 1; fi
$V make "$T/work/script.txt" --voice demo --dry-run >/dev/null
$A check "$T/work/plan.json" >/dev/null
$A render "$T/work/plan.json" --out "$T/work/out.mp4" >/dev/null
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/out.mp4" | grep -c "1080,1920"
$A render "$T/work/plan.json" --out "$T/work/xhs.mp4" --format 3:4 --no-ledger >/dev/null
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/xhs.mp4" | grep -c "1080,1440"
$A render "$T/work/plan.json" --out "$T/work/wide.mp4" --format 16:9 --no-ledger >/dev/null
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/wide.mp4" | grep -c "1920,1080"
[ -f "$T/lib/.clipmind/products.md" ] && grep -q "适合谁" "$T/lib/.clipmind/products.md"   # ReelCrew product card
$A find "测试" | grep -c '"found"'                                                        # library commands go to ClipMind
# shot in/out points and a line still missing footage: renders with a placeholder card + shoot list, no ledger
python3 - "$T" $ids <<'PY2'
import json,sys
T,ids=sys.argv[1],sys.argv[2:]
json.dump({"title":"gap-test","lines":[{"text":"One.","seconds":1.5,"shots":[{"id":ids[0],"in":0.5,"out":2.0}]},
                                      {"text":"Two.","seconds":1.5,"missing":"手拿产品走在雪地里"}]},open(f"{T}/work/gap.json","w"),ensure_ascii=False)
json.dump({"lines":[{"text":"x","seconds":1,"shots":[{"id":ids[0],"in":2,"out":1}]}]},open(f"{T}/work/badcut.json","w"))
PY2
$A check "$T/work/gap.json" >/dev/null
if $A check "$T/work/badcut.json" >/dev/null; then echo "bad in/out should fail"; exit 1; fi
r=$($A render "$T/work/gap.json" --out "$T/work/gap.mp4")
echo "$r" | grep -c '"missing_lines": 1'
grep -q "雪地" "$T/work/gap-补拍清单.md"
! grep -q '"gap-test"' "$T/lib/.clipmind/ledger.json"
grep -q "第 2 句" "$T/work/gap-补拍清单.md"                       # sentences counted from 1
# a dry run never overwrites real audio: it goes to its own folder
mkdir -p "$T/work/real"; printf 'One.\n' > "$T/work/real.txt"
echo '{"provider":"elevenlabs","dry_run":false,"lines":[]}' > "$T/work/real/manifest.json"
$V make "$T/work/real.txt" --dry-run --out "$T/work/real" >/dev/null
grep -q '"dry_run": false' "$T/work/real/manifest.json" && [ -f "$T/work/real-试配/line-01.mp3" ]
# same plan in two sizes = one finished video; next lists warnings
# (a 3:4 trial was made above, so since 0.2.2 the 3:4 final needs the user's OK on that trial first)
if $A render "$T/work/plan.json" --out "$T/work/out-34.mp4" --format 3:4 >/dev/null; then echo "final without OK"; exit 1; fi
$A approve "$T/work/plan.json" --format 3:4 >/dev/null
$A render "$T/work/plan.json" --out "$T/work/out-34.mp4" --format 3:4 >/dev/null
$A next | python3 -c "import json,sys;d=json.load(sys.stdin);assert isinstance(d['warnings'],list),d"
python3 - "$here/skills/content-library/scripts" "$T" <<'PY'
import sys,json; sys.argv=[sys.argv[0]]+sys.argv[1:]; sys.path.insert(0,sys.argv[1]); import act
led=json.load(open(sys.argv[2]+"/lib/.clipmind/ledger.json"))
assert act._finals_count(led)[0]==1, led["finals"]
w=act.wrap_caption("这是一句很长很长的中文字幕，需要自动换行才能放得下", 1080, 1920, 13)
assert "\n" in w and all(len(x)<=12 for x in w.split("\n")), w
assert act.wrap_caption("Short line.", 1080, 1920, 13)=="Short line."
PY
# an interrupted render is reported by next
echo '{"video":"/x/broken.mp4","plan":"p","plan_file":"/x/p.json"}' > "$T/lib/.clipmind/render-pending.json"
$A next | grep -c render_not_booked
# AI agents opened in the library are pointed at next
grep -q "act.py\" next" "$T/lib/AGENTS.md" && [ -f "$T/lib/CLAUDE.md" ]
# a shot shorter than its line is flagged (picture would freeze); wrong field types get a plain message
python3 - "$T" $ids <<'PY3'
import json,sys
T,ids=sys.argv[1],sys.argv[2:]
json.dump({"lines":[{"text":"Long line.","seconds":9,"shots":[ids[0]]}]},open(f"{T}/work/freeze.json","w"))
json.dump({"lines":[{"text":"x","seconds":1,"shots":"abc"},{"text":"y","seconds":1,"missing":["雪地"]}]},open(f"{T}/work/badtype.json","w"))
PY3
$A check "$T/work/freeze.json" | grep -c '"freeze"'
r=$($A check "$T/work/badtype.json" || true); echo "$r" | grep -c "shots 要写成列表" && echo "$r" | grep -c "missing 要写成一句话"
! echo "$r" | grep -c '镜头 a 不存在'
printf "Charges twice as fast.\n" > "$T/work/twice.txt"
if $W lint "$T/work/twice.txt" >/dev/null; then echo "lint should flag twice"; exit 1; fi
# after a trial cut, next moves on to the real one and does not ask the platform again when the plan says it
rm -f "$T/lib/.clipmind/render-pending.json"
python3 - "$T" $ids <<'PY4'
import json,sys
T,ids=sys.argv[1],sys.argv[2:]
import os
open(f"{T}/lib/.clipmind/products.md","a").write("\n## 演示产品\n- 外观：测试\n")
os.makedirs(f"{T}/lib/脚本/trial", exist_ok=True); open(f"{T}/lib/脚本/trial.txt","w").write("Hi.\n")
json.dump({"dry_run":True,"lines":[]},open(f"{T}/lib/脚本/trial/manifest.json","w"))
json.dump({"title":"trial-test","format":"3:4","lines":[{"text":"Hi.","seconds":1.5,"shots":[ids[0]]}]},
          open(f"{T}/lib/plan-trial.json","w"))
PY4
$A next | python3 -c "import json,sys;d=json.load(sys.stdin);assert d['stage']=='edit' and not d.get('ask'),d"
$A render "$T/lib/plan-trial.json" --out "$T/work/trial.mp4" --no-ledger >/dev/null
$A next | python3 -c "import json,sys;d=json.load(sys.stdin);assert d['stage']=='final',d"
# the newest CHANGELOG section is the version act.py reports (it becomes the GitHub Release)
v=$(grep -m1 -oE '^## [0-9]+\.[0-9]+\.[0-9]+' "$here/CHANGELOG.md" | cut -c4-)
grep -q "^VERSION = \"$v\"" "$here/skills/content-library/scripts/act.py"
# install.sh pins the ClipMind release act.py requires
t=$(sed -n 's/^cm_tag="v\(.*\)"/\1/p' "$here/install.sh")
grep -q "< ($(echo "$t" | tr . ,| sed 's/,/, /g'))" "$here/skills/content-library/scripts/act.py" || { echo "install.sh cm_tag $t != act.py check"; exit 1; }
echo "smoke test passed (shots: $(echo $ids | wc -w))"
