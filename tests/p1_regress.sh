#!/usr/bin/env bash
# Regression tests for 0.2.2 (acceptance pack RC-01, RC-02, RC-03). Synthetic footage, silent test voice, no API key,
# nothing paid, nothing published. Paths contain Chinese and spaces on purpose.
# Prints one "PASS <case>" line per checked case; exits non-zero at the first failure.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -n "${CLIPMIND_HOME:-}" ] || [ -d "$here/vendor/clipmind" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch "$(sed -n 's/^cm_tag="\(.*\)"/\1/p' "$here/install.sh")" https://github.com/deanysw/clipmind.git "$here/vendor/clipmind"
T="$(mktemp -d)"; [ -n "${KEEP:-}" ] || trap 'rm -rf "$T"' EXIT
export PATH="${XDG_DATA_HOME:-$HOME/.local/share}/clipmind/bin:$PATH"
export XDG_CONFIG_HOME="$T/conf" XDG_CACHE_HOME="$T/cache"
unset CLIPMIND_LIBRARY REELCREW_LIBRARY
ACT="$here/skills/content-library/scripts/act.py"
act(){ python3 "$ACT" "$@"; }
voice(){ python3 "$here/skills/voiceover/scripts/voice.py" "$@"; }
st(){ python3 "$here/skills/script-write/scripts/script_tool.py" "$@"; }
trap 'echo "p1 regression FAILED"; exit 1' TERM
fail(){ echo "FAIL $*"; kill -TERM $$; exit 1; }   # also stops the script when called inside a pipeline
pass(){ echo "PASS $*"; }
# expect <label> <python expr on d> : reads JSON from stdin
expect(){ python3 -c "import json,sys;d=json.load(sys.stdin);assert ($2),json.dumps(d,ensure_ascii=False)[:1500]" || fail "$1"; }
snap(){ ( cd "$1" && find . -path ./镜头库 -prune -o -type f \( -name 'index.json' -o -name 'ledger.json' -o -name '*.mp4' \) -print0 \
          | sort -z | xargs -0 sha256sum ) | sha256sum | cut -c1-16; }
Q="$T/QA 测试"; A="$Q/甲 灯具"; B="$Q/乙 计时器"; mkdir -p "$A/脚本" "$B/脚本" "$A/成片" "$B/成片"
mk(){ ffmpeg -v error -f lavfi -i "$2=s=1280x720:d=3" -f lavfi -i "$3=s=1280x720:d=3" -filter_complex "[0][1]concat=n=2:v=1" -r 30 "$1"; }
mk "$A/原片 0.mp4" testsrc2 smptebars; mk "$A/原片 1.mp4" rgbtestsrc testsrc
mk "$B/原片 0.mp4" smptehdbars testsrc2; mk "$B/原片 1.mp4" testsrc rgbtestsrc
tagall(){ # library product
  act --library "$1" pending --limit 100 | python3 -c "
import json,sys
ids=[i['id'] for i in json.load(sys.stdin)['items']]
json.dump([{'id':i,'shot_title':f'测试{n}','description':'彩色测试图案','product':sys.argv[1],'scene':'桌面','action':'展示',
  'shot_type':'特写','selling_points':['测试'],'script_usage':['demo'],'hook_score':5,'risk_status':'可直接使用'} for n,i in enumerate(ids)],
  open(sys.argv[2],'w'),ensure_ascii=False)" "$2" "$T/tags-$2.json"
  act --library "$1" tag --file "$T/tags-$2.json" >/dev/null || fail "tag $2"
}
ids(){ python3 -c "import json,sys;print(' '.join(sorted(json.load(open(sys.argv[1]+'/.clipmind/index.json'))['shots'])))" "$1"; }

# ---------------- RC-01 project isolation ----------------
cd "$A"; act init "$A" >/dev/null; printf '## Lumi\n- 外观：橙色底座台灯\n' > "$A/.clipmind/products.md"; act split --all-new >/dev/null
tagall "$A" Lumi
cd "$B"; act init "$B" >/dev/null; printf '## Tick\n- 外观：青绿色计时器\n' > "$B/.clipmind/products.md"; act split --all-new >/dev/null
sB=$(snap "$B")
for d in "$A" "$A/脚本"; do
  cd "$d"
  act next   | expect "01a next in $d"   "d['project']['library']==sys.argv[1] if False else d['project']['library'].endswith('甲 灯具') and d['project']['products']==['Lumi'] and d['stage']!='tag'"
  act doctor | expect "01a doctor in $d" "d['library'].endswith('甲 灯具') and d['project']['picked_by']=='当前文件夹' and d['shots_untagged']==0"
  st stock   | expect "01a stock in $d"  "d['project']['library'].endswith('甲 灯具') and list(d['products'])==['Lumi']"
done
[ "$(snap "$B")" = "$sB" ] || fail "01a B changed"
pass "01a 甲 root and 脚本/ subfolder: next, doctor, stock all report 甲 (Lumi); 乙 unchanged"
! grep -q "$T" "$A/AGENTS.md" && grep -q "act.py next" "$A/AGENTS.md" && grep -q "甲 灯具" "$A/CLAUDE.md" || fail "01b agent note"
cd "$A"; env -i HOME="$T/home2" PATH="$PATH" LANG=C.UTF-8 CLIPMIND_HOME="${CLIPMIND_HOME:-}" XDG_CONFIG_HOME="$T/conf" \
  python3 "$ACT" next | expect "01b fresh session" "d['project']['library'].endswith('甲 灯具')"
XDG_CONFIG_HOME="$T/conf-rev" bash -c "cd \"$B\" && python3 \"$ACT\" init \"$B\" >/dev/null && cd \"$A\" && python3 \"$ACT\" init \"$A\" >/dev/null && cd \"$B\" && python3 \"$ACT\" doctor" \
  | expect "01b reversed init order" "d['library'].endswith('乙 计时器')"
XDG_CONFIG_HOME="$T/conf-rev" bash -c "cd \"$A\" && python3 \"$ACT\" doctor" | expect "01b reversed, from 甲" "d['library'].endswith('甲 灯具')"
pass "01b library notes carry no machine path; a clean-env session in 甲 sees 甲; init order does not matter"

sA=$(snap "$A"); sB=$(snap "$B"); cd "$A"
act --library "$B" next | expect "01c next conflict" "d['stage']=='library_conflict' and d['conflict']['current'].endswith('甲 灯具') and d['conflict']['chosen'].endswith('乙 计时器')"
r=$(act --library "$B" tag --file "$T/tags-Tick.json"); echo "$r" | expect "01c write blocked" "d['ok'] is False and 'library_conflict' in d"
CLIPMIND_LIBRARY="$B" act split --all-new | expect "01c env conflict blocked" "d['ok'] is False and 'library_conflict' in d"
[ "$(snap "$A")" = "$sA" ] && [ "$(snap "$B")" = "$sB" ] || fail "01c something changed before confirmation"
tagall_confirm(){ act --library "$B" --confirm-library tag --file "$T/tags-Tick.json" >/dev/null; }
act --library "$B" --confirm-library pending --limit 100 | python3 -c "
import json,sys
ids=[i['id'] for i in json.load(sys.stdin)['items']]
json.dump([{'id':i,'shot_title':f'测试{n}','description':'彩色测试图案','product':'Tick','scene':'桌面','action':'展示',
  'shot_type':'特写','selling_points':['测试'],'script_usage':['demo'],'hook_score':5,'risk_status':'可直接使用'} for n,i in enumerate(ids)],
  open(sys.argv[1],'w'),ensure_ascii=False)" "$T/tags-Tick.json"
tagall_confirm || fail "01c confirmed write"
[ "$(snap "$A")" = "$sA" ] && [ "$(snap "$B")" != "$sB" ] || fail "01c confirmed write touched the wrong library"
pass "01c explicit 乙 from inside 甲: conflict shown with both paths, nothing written; --confirm-library writes only 乙"

cd "$Q"
act next | expect "01d several candidates" "d['stage']=='pick_library' and len([c for c in d['candidates'] if c['reachable']])>=2"
act find x | expect "01d command stops" "d['ok'] is False and 'pick_library' in d"
cd "$A"; act init "$A" >/dev/null; cd "$Q"; mv "$A" "$Q/甲-拔掉"
act next | expect "01d unreachable" "d['stage']=='pick_library' and '连不上' in d['say']"
act doctor | expect "01d doctor unreachable" "d['ok'] is False"
[ ! -e "$A" ] || fail "01d an empty library was created"
mv "$Q/甲-拔掉" "$A"; cd "$A"
act doctor | expect "01d back" "d['library'].endswith('甲 灯具') and d['shots_tagged']>0"
pass "01d outside any library: asks to choose; unplugged library: asks to reconnect, creates nothing; plug back in: progress intact"

# ---------------- RC-02 sentence-by-sentence match ----------------
cd "$B"; set -- $(ids "$B")
printf '# 角度: 专注\n\nKeep checking your phone for the time?\nI give myself 25 minutes for one task.\nThe white numbers show what is left.\nTake a 5 minute break.\n' > "$B/脚本/专注.txt"
voice make "$B/脚本/专注.txt" --dry-run >/dev/null || fail "voice dry run"
mkplan(){ python3 - "$B/脚本/$1" "$2" "${@:3}" <<'PY'
import json,sys
out,mode=sys.argv[1],sys.argv[2]; ids=sys.argv[3:]
T=["Keep checking your phone for the time?","I give myself 25 minutes for one task.","The white numbers show what is left.","Take a 5 minute break."]
L=[{"text":t,"shots":[ids[i]]} for i,t in enumerate(T)]
p={"title":"B","voice":"专注","format":"9:16","lines":L}
if mode=="conflict": L[0]["text"]="This voice line has completely different words."
if mode=="swap": L[0]["text"],L[1]["text"]=L[1]["text"],L[0]["text"]
if mode=="price": L[1]["text"]="I give myself 35 minutes for one task."
if mode=="negation": L[2]["text"]="The white numbers don't show what is left."
if mode=="dropline": del L[2]
if mode=="space": L[0]["text"]="  Keep checking   your phone\nfor the time?  "
if mode=="caption": L[1]["caption"]="25 min, one task"
if mode=="notes": p["note"]="看过了"; p=dict(reversed(list(p.items())))
json.dump(p,open(out,"w"),ensure_ascii=False)
PY
}
for m in ok conflict swap price negation dropline space caption; do mkplan "t-$m.json" "$m" "$@"; done
act check "$B/脚本/t-ok.json" | expect "02a valid" "d['ok']"
sB=$(snap "$B")
act check "$B/脚本/t-conflict.json" | expect "02a conflict check" "not d['ok'] and d['mismatches'][0]['line']==1 and d['mismatches'][0]['kind']=='text'"
act render "$B/脚本/t-conflict.json" --out "$B/成片/conflict.mp4" | expect "02a conflict render" "not d['ok'] and d['mismatches'][0]['line']==1"
[ ! -e "$B/成片/conflict.mp4" ] && [ "$(snap "$B")" = "$sB" ] || fail "02a output or ledger changed"
pass "02a valid plan passes; first-line conflict blocked by check and render (exit 1, line 1), no file, ledger unchanged"
act check "$B/脚本/t-swap.json"     | expect "02b swap"     "[m['line'] for m in d['mismatches']]==[1,2] and all(m['kind']=='order' for m in d['mismatches'])"
act check "$B/脚本/t-price.json"    | expect "02b price"    "[m['line'] for m in d['mismatches']]==[2] and '35' in d['mismatches'][0]['plan']"
act check "$B/脚本/t-negation.json" | expect "02b negation" "[m['line'] for m in d['mismatches']]==[3]"
act check "$B/脚本/t-dropline.json" | expect "02b drop"     "any(m['kind']=='no_plan_line' and m['line']==3 for m in d['mismatches'])"
cp -R "$B/脚本/专注-试配" "$B/脚本/缺音频-试配"; cp "$B/脚本/专注.txt" "$B/脚本/缺音频.txt"; rm "$B/脚本/缺音频-试配/line-03.mp3"
python3 -c "import json,sys;p=json.load(open(sys.argv[1]));p['voice']='缺音频';json.dump(p,open(sys.argv[2],'w'),ensure_ascii=False)" "$B/脚本/t-ok.json" "$B/脚本/t-noaudio.json"
python3 -c "import json,sys;m=json.load(open(sys.argv[1]));m['script']=sys.argv[2];json.dump(m,open(sys.argv[1],'w'),ensure_ascii=False)" "$B/脚本/缺音频-试配/manifest.json" "$B/脚本/缺音频.txt"
act check "$B/脚本/t-noaudio.json" | expect "02b audio" "any(m['kind']=='audio_missing' and m['line']==3 for m in d['mismatches'])"
pass "02b swapped lines, price, negation, dropped line, missing audio: each blocked at the right line"
act check "$B/脚本/t-space.json"   | expect "02c whitespace" "d['ok']"
act check "$B/脚本/t-caption.json" | expect "02c caption"    "d['ok']"
python3 -c "import json,sys;p=json.load(open(sys.argv[1]));p.pop('voice');[l.__setitem__('seconds',2) for l in p['lines']];json.dump(p,open(sys.argv[2],'w'))" "$B/脚本/t-ok.json" "$T/novoice.json"
act check "$T/novoice.json" | expect "02c no voice + seconds" "d['ok']"
pass "02c whitespace/line breaks, caption-only change, no-voice plan with seconds: all accepted"
uses0=$(python3 -c "import json;print(len(json.load(open('$B/.clipmind/ledger.json'))['uses']))")
cp "$B/脚本/专注-试配/line-01.mp3" "$B/脚本/专注-试配/line-02.mp3"          # same name, other audio
act check "$B/脚本/t-ok.json" | expect "02d swapped audio" "not d['ok'] and d['mismatches'][0]['kind']=='audio_replaced' and d['mismatches'][0]['line']==2"
act render "$B/脚本/t-ok.json" --out "$B/成片/swap.mp4" --no-ledger | expect "02d render stops" "not d['ok']"
printf '# 角度: 专注\n\nKeep checking your phone for the time?\nI give myself 25 minutes for one task.\nThe white numbers show what is left.\nTake a five minute break.\n' > "$B/脚本/专注.txt"
act check "$B/脚本/t-ok.json" | expect "02d script edited" "any(m['kind']=='script_changed' and m['line']==4 for m in d['mismatches'])"
voice make "$B/脚本/专注.txt" --dry-run | expect "02d re-voice reuses" "d['new']==2 and d['reused']==2"
python3 -c "import json,sys;p=json.load(open(sys.argv[1]));p['lines'][3]['text']='Take a five minute break.';json.dump(p,open(sys.argv[1],'w'),ensure_ascii=False)" "$B/脚本/t-ok.json"
act check "$B/脚本/t-ok.json" | expect "02d fixed" "d['ok']"
[ "$uses0" = "$(python3 -c "import json;print(len(json.load(open('$B/.clipmind/ledger.json'))['uses']))")" ] || fail "02d uses changed"
pass "02d audio swapped after check / script edited after voiceover: caught before render; re-voice redoes only changed lines; uses unchanged"

# ---------------- RC-03 trial, OK and final bound to one version ----------------
cd "$A"; set -- $(ids "$A")
printf 'Warm light or cool light?\nI read here after dark.\nHere is the touch control.\nWhich one would you pick?\n' > "$A/脚本/切换.txt"
voice make "$A/脚本/切换.txt" --dry-run >/dev/null
P="$A/脚本/plan-切换.json"
python3 - "$P" "$@" <<'PY'
import json,sys
ids=sys.argv[2:]
json.dump({"title":"A","voice":"切换","format":"9:16","lines":[
 {"text":"Warm light or cool light?","shots":[ids[0]]},{"text":"I read here after dark.","shots":[ids[1]]},
 {"text":"Here is the touch control.","missing":"橙色灯座触控点特写"},{"text":"Which one would you pick?","shots":[ids[2]]}]},
 open(sys.argv[1],"w"),ensure_ascii=False)
PY
act render "$P" --out "$A/成片/缺口-试片.mp4" --no-ledger | expect "03a gap trial" "d['ok'] and d['missing_lines']==1"
act next | expect "03a reshoot" "d['stage']=='reshoot'"
mk "$A/补拍 触控.mp4" "yuvtestsrc" "pal75bars"; act split --all-new >/dev/null; tagall "$A" Lumi
NEW=$(comm -13 <(printf '%s\n' "$@" | sort) <(ids "$A" | tr ' ' '\n' | sort) | head -1)
printf 'Warm light or cool light?\nI read here every night after dark.\nThe touch control sits on the base.\nWhich one would you pick?\n' > "$A/脚本/切换.txt"
voice make "$A/脚本/切换.txt" --dry-run >/dev/null
python3 - "$P" "$NEW" "$@" <<'PY'
import json,sys
p=json.load(open(sys.argv[1])); new=sys.argv[2]
p["lines"][1]["text"]="I read here every night after dark."
p["lines"][2]={"text":"The touch control sits on the base.","shots":[new]}
json.dump(p,open(sys.argv[1],"w"),ensure_ascii=False)
PY
act next | expect "03a first next after reshoot" "d['stage']=='edit' and d['stale_trial'].endswith('缺口-试片.mp4') and '试片-' in d['do']"
act approve "$P" | expect "03a cannot OK the gap trial" "d['ok'] is False"
act render "$P" --out "$A/成片/A.mp4" | expect "03a final refused" "d['ok'] is False"
pass "03a after reshoot + rewrite + revoice + same-name plan, next asks for a new trial; the gap trial cannot be OK'd or used"
act render "$P" --out "$A/成片/A-试片2.mp4" --no-ledger >/dev/null
act next | expect "03a next on fresh trial" "d['stage']=='final' and d['trial'].endswith('A-试片2.mp4') and 'approve' in d['do']"
uses0=$(python3 -c "import json;print(len(json.load(open('$A/.clipmind/ledger.json'))['uses']))")
act render "$P" --out "$A/成片/A.mp4" | expect "03c no OK yet" "d['ok'] is False"
[ "$uses0" = "$(python3 -c "import json;print(len(json.load(open('$A/.clipmind/ledger.json'))['uses']))")" ] || fail "03c booked before OK"
act approve "$P" | expect "03 approve" "d['ok']"
V=$(act check "$P" | python3 -c "import json,sys;print(json.load(sys.stdin)['version'])")
mut(){ python3 - "$P" "$A/脚本/mut.json" "$1" <<'PY'
import json,sys
p=json.load(open(sys.argv[1])); m=sys.argv[3]; l=p["lines"]
if m=="inout":  l[0]["shots"]=[{"id":l[0]["shots"][0],"in":0.5,"out":2.0}]
if m=="style":  p["caption_style"]="Fontsize=10,Outline=1,MarginV=44"
if m=="format": p["format"]="1:1"
if m=="gap":    p["gap"]=0.5
if m=="notes":  p["note"]="审片备注"; p=dict(reversed(list(p.items())))
json.dump(p,open(sys.argv[2],"w"),ensure_ascii=False)
PY
act check "$A/脚本/mut.json" | python3 -c "import json,sys;print(json.load(sys.stdin)['version'])"; }
for m in inout style format gap; do [ "$(mut $m)" != "$V" ] || fail "03b $m did not change the version"; done
[ "$(mut notes)" = "$V" ] || fail "03b notes/key order changed the version"
cp "$A/脚本/切换-试配/line-02.mp3" "$T/l2.mp3"; mkdir -p "$T/imp"; for i in 1 2 3 4; do cp "$A/脚本/切换-试配/line-0$i.mp3" "$T/imp/$i.mp3"; done
ffmpeg -v error -y -f lavfi -i "sine=f=440:d=1.5" "$T/imp/2.mp3"
cp -R "$A/脚本/切换-试配" "$T/voice-backup"
voice import "$A/脚本/切换.txt" "$T/imp" --out "$A/脚本/切换-试配" >/dev/null
act check "$P" | expect "03b voice swapped via import" "d['ok'] and d['version']!='$V'"
act render "$P" --out "$A/成片/A.mp4" | expect "03b final refused after voice change" "d['ok'] is False"
rm -rf "$A/脚本/切换-试配"; cp -R "$T/voice-backup" "$A/脚本/切换-试配"
act check "$P" | expect "03b voice restored" "d['version']=='$V'"
pass "03b same-name voice file, in/out, caption style, format, gap each change the version (old OK void); notes/key order do not"
cp "$A/成片/A-试片2.mp4" "$T/trial-backup.mp4"; cp "$A/成片/缺口-试片.mp4" "$A/成片/A-试片2.mp4"
act render "$P" --out "$A/成片/A.mp4" | expect "03c replaced trial" "d['ok'] is False"
rm "$A/成片/A-试片2.mp4"; act next | expect "03c deleted trial" "d['stage']=='edit'"
cp "$T/trial-backup.mp4" "$A/成片/A-试片2.mp4"
pass "03c trial replaced or deleted: the OK no longer applies; nothing booked before the OK"
act next | expect "03d reopen" "d['stage']=='final' and 'approve' not in d['do'] and d['version']=='$V'"
act render "$P" --out "$A/成片/A.mp4" | expect "03d final" "d['ok'] and d['ledger']=='已记账'"
python3 -c "
import json;l=json.load(open('$A/.clipmind/ledger.json'))
u=[x for x in l['uses'] if x['plan']=='A'];f=[x for x in l['finals'] if x['plan']=='A']
assert len(u)==4 and len(f)==1 and f[0]['version']=='$V' and f[0]['approved']['by']=='试片确认',(u,f)
assert any(h['video'].endswith('缺口-试片.mp4') for h in l['trial_history'])" || fail "03d ledger"
act render "$P" --out "$A/成片/A.mp4" | expect "03d no silent overwrite" "d['ok'] is False"
act render "$P" --out "$A/成片/A.mp4" --overwrite >/dev/null
python3 -c "
import json;l=json.load(open('$A/.clipmind/ledger.json'))
assert len([x for x in l['uses'] if x['plan']=='A'])==4 and len([x for x in l['finals'] if x['plan']=='A'])==1" || fail "03d double booking"
[ -f "$A/成片/缺口-试片.mp4" ] || fail "03d old trial gone"
act next | expect "03d done" "d['stage']=='done'"
pass "03d OK survives a new session; final booked once (version + OK recorded), re-runs don't double-book, old trial kept"
# G06: the same library copied to another folder still knows its own outputs (they are not offered as new footage)
cp -R "$A" "$T/搬家后 甲"; cd "$T/搬家后 甲"
act next | expect "G06 moved library" "d['stage']=='done' and d['project']['library'].endswith('搬家后 甲')"
pass "G06 a copied library keeps its progress; its finished videos are not offered as new footage"
echo "p1 regression passed"
