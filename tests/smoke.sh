#!/usr/bin/env bash
# End-to-end check with generated test videos. No API key needed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "${CLIPMIND_HOME:-}" ] || [ -d "$here/vendor/clipmind" ] || git clone -q --depth 1 https://github.com/deanysw/clipmind.git "$here/vendor/clipmind"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export XDG_CONFIG_HOME="$T/conf"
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
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/out.mp4" | grep -q "1080,1920"
$A render "$T/work/plan.json" --out "$T/work/xhs.mp4" --format 3:4 --no-ledger >/dev/null
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/xhs.mp4" | grep -q "1080,1440"
$A render "$T/work/plan.json" --out "$T/work/wide.mp4" --format 16:9 --no-ledger >/dev/null
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "$T/work/wide.mp4" | grep -q "1920,1080"
[ -f "$T/lib/.clipmind/products.md" ] && grep -q "适合谁" "$T/lib/.clipmind/products.md"   # ReelCrew product card
$A find "测试" | grep -q '"found"'                                                        # library commands go to ClipMind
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
echo "$r" | grep -q '"missing_lines": 1'
grep -q "雪地" "$T/work/gap-补拍清单.md"
! grep -q '"gap-test"' "$T/lib/.clipmind/ledger.json"
echo "smoke test passed (shots: $(echo $ids | wc -w))"
