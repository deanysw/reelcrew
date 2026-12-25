#!/usr/bin/env bash
# Regression tests for the director (编导) upgrade: fact/number/unit binding, risky claims, angle selection bound to
# the script, next following the selection, makeable re-check, per-shot seconds with frame-accurate cuts.
# Synthetic footage, silent test voice, no API key, nothing paid or published.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "${CLIPMIND_HOME:-}" ] || [ -d "$here/vendor/clipmind" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch "$(sed -n 's/^cm_tag="\(.*\)"/\1/p' "$here/install.sh")" https://github.com/deanysw/clipmind.git "$here/vendor/clipmind"
T="$(mktemp -d)"; [ -n "${KEEP:-}" ] || trap 'rm -rf "$T"' EXIT
export PATH="${XDG_DATA_HOME:-$HOME/.local/share}/clipmind/bin:$PATH"
export XDG_CONFIG_HOME="$T/conf" XDG_CACHE_HOME="$T/cache"
unset CLIPMIND_LIBRARY REELCREW_LIBRARY
act(){ python3 "$here/skills/content-library/scripts/act.py" "$@"; }
voice(){ python3 "$here/skills/voiceover/scripts/voice.py" "$@"; }
st(){ python3 "$here/skills/script-write/scripts/script_tool.py" "$@"; }
trap 'echo "director regression FAILED"; exit 1' TERM
fail(){ echo "FAIL $*"; kill -TERM $$; exit 1; }
pass(){ echo "PASS $*"; }
expect(){ python3 -c "import json,sys;d=json.load(sys.stdin);assert ($2),json.dumps(d,ensure_ascii=False)[:1500]" || fail "$1"; }
L="$T/素材 库"; mkdir -p "$L/脚本"
mk(){ ffmpeg -v error -f lavfi -i "$2=s=1280x720:d=3" -f lavfi -i "$3=s=1280x720:d=3" -filter_complex "[0][1]concat=n=2:v=1" -r 30 "$1"; }
mk "$L/原片 0.mp4" testsrc2 smptebars; mk "$L/原片 1.mp4" rgbtestsrc testsrc
cd "$L"; act init "$L" >/dev/null
cat > "$L/.clipmind/products.md" <<'MD'
## Tick
虚构电子计时器，青绿色矩形外壳黑底白字。25分钟专注倒计时，显示剩余分钟数，休息模式5分钟。
## Lumi
虚构测试台灯，橙色底座、白色灯杆。暖光与冷光可切换，底座有触控点。
MD
act split --all-new >/dev/null
act pending --limit 100 | python3 -c "
import json,sys
ids=sorted(i['id'] for i in json.load(sys.stdin)['items'])
tags=[{'id':i,'shot_title':f'测试{n}','description':'彩色测试图案','product':'Tick' if n<3 else 'Lumi','scene':'桌面','action':'展示',
  'shot_type':'特写','selling_points':[],'script_usage':['demo'] if n else ['hook'],'hook_score':5,'risk_status':'可直接使用'} for n,i in enumerate(ids)]
json.dump(tags,open(sys.argv[1],'w'),ensure_ascii=False)" "$T/tags.json"
act tag --file "$T/tags.json" >/dev/null
set -- $(python3 -c "import json;print(' '.join(sorted(json.load(open('$L/.clipmind/index.json'))['shots'])))")
T0=$1; T1=$2; T2=$3; LUMI=$4

# ---- lint: number+unit vs product card, risky claims as warnings, long lines no longer block ----
printf 'Focus for 25 hours.\n' > "$T/u.txt"
st lint "$T/u.txt" | expect "lint unit" "not d['ok'] and any('单位' in p['issue'] for p in d['problems'])"
printf 'Tap once and your eyes will never feel tired.\n' > "$T/r.txt"
st lint "$T/r.txt" | expect "lint risky" "any(w.get('code')=='NEEDS_REVIEW' for w in d['warnings'])"
printf 'This is a deliberately long single sentence that keeps going for a one shot format the user asked for on purpose today.\n' > "$T/l.txt"
st lint "$T/l.txt" | expect "lint long is a warning" "d['ok'] and d['warnings']"
printf 'Focus for 25 minutes, then a 5 minute break.\n' > "$T/ok.txt"
st lint "$T/ok.txt" | expect "lint ok" "d['ok']"
pass "lint: 25 hours blocked (unit), health/one-tap claims flagged for review, long line only a warning, card numbers pass"

# ---- brief: facts, numbers bound to the right claim, risky claims ----
D="$L/.clipmind/director/tick-focus"; mkdir -p "$D"
printf '# 角度: 专注\n# 参考: 无\nStill checking your phone for the time?\nTick counts down 25 minutes of focus.\nThen you get a 5 minute break.\n' > "$L/脚本/20261220-专注.txt"
printf '# 角度: 外形\n# 参考: 无\nA small teal timer for your desk.\nWhite numbers on a dark screen.\n' > "$L/脚本/20261220-外形.txt"
mkbrief(){ python3 - "$D/brief.json" "$1" "$T0" "$T1" "$T2" "$LUMI" <<'PY'
import json,sys
out,mode,t0,t1,t2,lumi=sys.argv[1:]
b={"schema":"reelcrew/brief-1","task_id":"tick-focus","revision":1,"product":"Tick",
 "brief":{"market":{"value":"US","source":"user"},"language":{"value":"en-US","source":"user"},
          "goal":{"value":"了解产品","source":"user"},"price":{"value":None,"source":None}},
 "open_questions":[],
 "claims":[{"id":"F1","type":"product_fact","text":"25 分钟专注","quote":"25分钟专注倒计时"},
           {"id":"F2","type":"product_fact","text":"休息 5 分钟","quote":"休息模式5分钟"},
           {"id":"H1","type":"hypothesis","text":"总看手机看时间的人会分心"}],
 "angles":[{"id":"A","core":"别再看手机看时间","moment":"工作中想看时间","want":"不被手机打断","viewpoint":"问答",
            "proof":"倒计时数字","ending":"观察提示","hook":{"first_frame":"计时器数字"},"shots":[t0,t1],"makeable":"ready",
            "script":"脚本/20261220-专注.txt"},
           {"id":"B","core":"桌面小物","moment":"布置桌面","want":"好看","viewpoint":"产品演示","proof":"外形特写",
            "ending":"选择题","hook":{"first_frame":"青绿外壳"},"shots":[t2],"makeable":"ready","script":"脚本/20261220-外形.txt"}],
 "recommend":{"angle":"A","why":"有倒计时画面","switch_if":"只想展示外观时选 B"},
 "lines":[{"id":"L1","text":"Still checking your phone for the time?","claims":["H1"]},
          {"id":"L2","text":"Tick counts down 25 minutes of focus.","claims":["F1"]},
          {"id":"L3","text":"Then you get a 5 minute break.","claims":["F2"]}],
 "beats":[{"id":"B1","lines":["L2"],"shot":t1,"role":"proof","proves":"F1 数字可见"}]}
if mode=="swap": b["lines"][2]["text"]="Then you get a 25 minute break."
if mode=="hours": b["lines"][1]["text"]="Tick counts down 25 hours of focus."
if mode=="autoloop": b["claims"].append({"id":"F3","type":"product_fact","text":"自动循环","quote":"自动循环"}); b["lines"][2]["claims"]=["F2","F3"]
if mode=="dot": b["claims"][0]["quote"]+="。"
if mode=="near": b["claims"][0]["quote"]="虚构电子计时器，青绿色外壳黑底白字。25分钟专注倒计时，显示剩余分钟数，休息5分钟"
if mode=="nofact": b["lines"][1]["claims"]=["H1"]
if mode=="risky": b["lines"][0]["text"]="Boost your productivity, guaranteed."
if mode=="wrongshot": b["beats"][0]["shot"]=lumi
if mode=="similar": b["angles"][1].update({k:b["angles"][0][k] for k in ("moment","want","viewpoint","proof","ending","hook")})
json.dump(b,open(out,"w"),ensure_ascii=False,indent=1)
PY
}
mkbrief ok;       st brief-check "$D/brief.json" | expect "brief ok" "d['ok']"
mkbrief swap;     st brief-check "$D/brief.json" | expect "swap 25/5" "any(e['code']=='NUMBER_UNIT_MISMATCH' and e['line']==3 for e in d['errors'])"
mkbrief hours;    st brief-check "$D/brief.json" | expect "25 hours" "any(e['code']=='NUMBER_UNIT_MISMATCH' and e['line']==2 for e in d['errors'])"
mkbrief autoloop; st brief-check "$D/brief.json" | expect "no source" "any(e['code']=='FACT_SOURCE_MISSING' and e.get('claim')=='F3' and e.get('lines')==[3] for e in d['errors'])"
mkbrief dot;      st brief-check "$D/brief.json" | expect "full stop at the end of a quote" "d['ok']"
mkbrief near;     st brief-check "$D/brief.json" | expect "closest card line" "any(e['code']=='FACT_SOURCE_MISSING' and '最接近' in e['do'] for e in d['errors'])"
mkbrief nofact;   st brief-check "$D/brief.json" | expect "number w/o fact" "any(e['code']=='FACT_SOURCE_MISSING' and e.get('line')==2 for e in d['errors'])"
mkbrief risky;    st brief-check "$D/brief.json" | expect "risky" "any(w['code']=='NEEDS_REVIEW' and w.get('line')==1 for w in d['warnings'])"
mkbrief wrongshot; st brief-check "$D/brief.json" | expect "wrong product shot" "any(e['code']=='SHOT_WRONG_PRODUCT' for e in d['errors'])"
mkbrief similar;  st brief-check "$D/brief.json" | expect "similar angles" "any(w['code']=='ANGLES_TOO_SIMILAR' for w in d['warnings'])"
pass "D03 brief: 25/5 swap and 25 hours blocked at the line, 'auto loop' not in the card blocked and the one line using it named (D03.3), unbound number blocked, risky claims and look-alike angles flagged, Lumi shot in a Tick brief blocked"

# ---- every tool also runs in python's isolated mode (-I), which some AI apps always add ----
mkbrief ok
python3 -I -B "$here/skills/script-write/scripts/script_tool.py" brief-check "$D/brief.json" | expect "script_tool -I" "d['ok']"
A="$(act next)"; B="$(python3 -I -B "$here/skills/content-library/scripts/act.py" next)"
[ -n "$A" ] && [ "$A" = "$B" ] || fail "act.py next says something else under -I"
pass "same answers with python3 -I"

# ---- D05.2 makeable re-check when a key shot is used up ----
mkbrief ok
python3 -c "
import json;p='$L/.clipmind/ledger.json';l=json.load(open(p))
l['uses']+=[{'shot':'$T0','video':'x.mp4','plan':f'old{i}','at':''} for i in range(3)];json.dump(l,open(p,'w'))"
st brief-check "$D/brief.json" | expect "makeable stale" "any(e['code']=='MAKEABLE_STALE' and e.get('angle')=='A' for e in d['errors'])"
python3 -c "
import json;p='$L/.clipmind/ledger.json';l=json.load(open(p));l['uses']=[u for u in l['uses'] if not u['plan'].startswith('old')];json.dump(l,open(p,'w'))"
pass "D05.2 an angle marked ready is re-checked when its key shot is used up"

# ---- D08 selection: next follows it (not the file name order); edits make it stale ----
act next | expect "select stage" "d['stage']=='select' and d['brief']['recommend']=='A'"
st select "$D/brief.json" A --by assistant | expect "why required" "d['ok'] is False"
st select "$D/brief.json" A --by user --why "用户选 A" | expect "select A" "d['ok'] and d['selected']['angle']=='A'"
act next | expect "voice picks A" "d['stage']=='voice' and d['do'].count('20261220-专注.txt')==1 and d['brief']['selected']=='A'"
env -i HOME="$T/h2" PATH="$PATH" LANG=C.UTF-8 CLIPMIND_HOME="${CLIPMIND_HOME:-}" XDG_CONFIG_HOME="$T/conf" \
  python3 "$here/skills/content-library/scripts/act.py" next | expect "new session" "d['brief']['selected']=='A' and d['brief']['product']=='Tick' and d['brief']['selected_why']=='用户选 A'"
printf 'Then you get a five minute break.\n' >> "$L/脚本/20261220-专注.txt"
act next | expect "stale selection" "d['stage']=='select' and '改过' in d['say']"
st brief-check "$D/brief.json" | expect "stale in check" "any(e['code'] in ('STALE_SELECTION','SCRIPT_TEXT_MISMATCH') for e in d['errors'])"
printf '# 角度: 专注\n# 参考: 无\nStill checking your phone for the time?\nTick counts down 25 minutes of focus.\nThen you get a 5 minute break.\n' > "$L/脚本/20261220-专注.txt"
st select "$D/brief.json" A --why "改回原稿" >/dev/null
[ "$(wc -l < "$D/selections.jsonl")" = 2 ] || fail "selection history"
pass "D08 next waits for a pick, then voices the selected script; a new session sees product, pick and reason; editing the script makes the pick stale; history kept"

# ---- D07.2 one line, two shots, first fixed at 1 s ----
voice make "$L/脚本/20261220-专注.txt" --dry-run >/dev/null
python3 - "$L/脚本/plan-专注.json" "$T0" "$T1" "$T2" <<'PY'
import json,sys
out,t0,t1,t2=sys.argv[1:]
json.dump({"title":"tick","format":"9:16","voice":"20261220-专注","gap":0.15,"lines":[
 {"text":"Still checking your phone for the time?","shots":[{"id":t0,"seconds":1.0},t1]},
 {"text":"Tick counts down 25 minutes of focus.","shots":[t2]},
 {"text":"Then you get a 5 minute break.","missing":"休息模式画面"}]},open(out,"w"))
PY
act check "$L/脚本/plan-专注.json" | expect "seconds ok" "d['ok']"
python3 -c "
import json;p=json.load(open('$L/脚本/plan-专注.json'));p['lines'][0]['shots'][0]['seconds']=99;json.dump(p,open('$T/bad.json','w'))"
cp "$T/bad.json" "$L/脚本/bad-seconds.json"; act check "$L/脚本/bad-seconds.json" | expect "seconds too long" "not d['ok'] and any('秒数合计' in x for x in d['problems'])"; rm "$L/脚本/bad-seconds.json"
mkdir -p "$L/.clipmind/director/zz-gap"
cat > "$L/.clipmind/director/zz-gap/brief.json" <<'J'
{"schema":"reelcrew/brief-1","task_id":"zz-gap","product":"Tick","lines":[{"id":"L3","text":"Then you get a 5 minute break."}],
 "gaps":[{"line":"L3","need":"休息模式画面","reshoot":{"framing":"屏幕特写","action":"按下切换，屏幕变成 05","must_see":"屏幕上的 05"}}]}
J
act render "$L/脚本/plan-专注.json" --out "$T/cut.mp4" --no-ledger >"$T/render.json" 2>&1 || { cat "$T/render.json"; fail "render"; }
# first cut should be at 1.000 s: compare frames around it with the scene detector of ffmpeg
cut=$(ffmpeg -hide_banner -v info -i "$T/cut.mp4" -vf "select='gt(scene,0.3)',showinfo" -an -f null - 2>&1 | grep -oE 'pts_time:[0-9.]+' | head -1 | cut -d: -f2)
python3 -c "c=float('$cut');assert abs(c-1.0)<=1/30+0.001, c" || fail "D07.2 cut at $cut s"
grep -q "按下切换，屏幕变成 05" "$T/cut-补拍清单.md" && grep -q "必须看得见：屏幕上的 05" "$T/cut-补拍清单.md" || fail "D06 reshoot sheet not copied into the shoot list"
pass "D06 the director's reshoot sheet (framing, action, must-see) is copied into the shoot list"
pass "D07.2 a shot fixed at 1 s inside a line is cut at ${cut} s (target 1.000, one frame = 0.033); too many fixed seconds rejected"
python3 -c "import json;d=json.load(open('$T/render.json'));assert d['captions'] is False and d['font'] is None, d" || fail "captions should be off by default"
python3 - "$L/脚本/plan-专注.json" <<'PY2'
import json,sys
p=json.load(open(sys.argv[1])); p["captions"]=True; json.dump(p,open(sys.argv[1],"w"))
PY2
act render "$L/脚本/plan-专注.json" --out "$T/cap.mp4" --no-ledger > "$T/cap.json" 2>&1 || { cat "$T/cap.json"; fail "render with captions"; }
python3 -c "import json;d=json.load(open('$T/cap.json'));assert d['captions'] is True and d['font'], d" || fail "captions: true turns them on"
pass "captions are off by default (the missing-shot card still says what's missing); \"captions\": true turns them on"
echo "director regression passed"
