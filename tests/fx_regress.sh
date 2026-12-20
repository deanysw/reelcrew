#!/usr/bin/env bash
# 0.5.0 regression: editing effects (fit slow, crop, push/punch, flash, hook title, sfx, bgm ducking) are off by default,
# do what the plan asks, land in timeline.json, and change the version so an old OK does not cover them.
# Synthetic footage, silent test voice, no API key, nothing paid or published. Prints one PASS line per case.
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
trap 'echo "fx regression FAILED"; exit 1' TERM
fail(){ echo "FAIL $*"; kill -TERM $$; exit 1; }
pass(){ echo "PASS $*"; }
expect(){ python3 -c "import json,sys;d=json.load(sys.stdin);assert ($2),json.dumps(d,ensure_ascii=False)[:1800]" || fail "$1"; }
L="$T/素材 库"; mkdir -p "$L/脚本" "$L/成片" "$T/已发布"
mk(){ ffmpeg -v error -f lavfi -i "$2=s=1280x720:d=3" -f lavfi -i "$3=s=1280x720:d=3" -filter_complex "[0][1]concat=n=2:v=1" -r 30 "$1"; }
mk "$L/原片 0.mp4" testsrc2 smptebars; mk "$L/原片 1.mp4" rgbtestsrc testsrc
cd "$L"; act init "$L" >/dev/null
printf '## Tick\n虚构电子计时器。25分钟专注倒计时，休息模式5分钟。\n' > "$L/.clipmind/products.md"
act split --all-new >/dev/null
act pending --limit 100 | python3 -c "
import json,sys
ids=sorted(i['id'] for i in json.load(sys.stdin)['items'])
json.dump([{'id':i,'shot_title':f'测试{n}','description':'彩色测试图案','product':'Tick','scene':'桌面','action':'展示',
  'shot_type':'特写','selling_points':[],'script_usage':['demo'],'hook_score':5,'risk_status':'可直接使用'} for n,i in enumerate(ids)],
  open(sys.argv[1],'w'),ensure_ascii=False)" "$T/tags.json"
act tag --file "$T/tags.json" >/dev/null
set -- $(python3 -c "import json;print(' '.join(sorted(json.load(open('$L/.clipmind/index.json'))['shots'])))")
S0=$1; S1=$2; S2=$3; S3=$4
ffmpeg -v error -f lavfi -i "sine=f=330:d=20" -ac 2 "$L/bgm.wav"
# no-voice plans: every line says how long it is
plan(){ python3 - "$L/脚本/$1.json" "$S0" "$S1" "$S2" "$2" <<'PY'
import json,sys
out,a,b,c,extra=sys.argv[1:]
p={"title":out.split("/")[-1][:-5],"lines":[{"text":"One","seconds":5,"shots":[a]},
   {"text":"Two","seconds":2,"shots":[b,c]}],"bgm":"../bgm.wav"}
p.update(json.loads(extra))
json.dump(p,open(out,"w"),ensure_ascii=False,indent=2)
PY
}
render(){ act render "$L/脚本/$1.json" --out "$L/成片/$1.mp4" --no-ledger > "$T/$1.json" || { cat "$T/$1.json"; fail "render $1"; }; }
tl(){ python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(json.load(open(d['archive']+'/timeline.json')) and d['archive']+'/timeline.json')" "$T/$1.json"; }
yavg(){ ffmpeg -v error -ss "$2" -i "$1" -frames:v 1 -vf signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=- -f null - | sed -n "s/.*YAVG=//p" | head -1; }

# ---- FX-1 defaults unchanged: nothing asked, nothing applied ----
plan base '{}'; render base
python3 -c "import json;print(json.dumps(json.load(open('$(tl base)'))))" | expect "FX-1" \
  "all(s['speed']==1.0 and s['crop']=={'x':0.5,'y':0.5,'zoom':1.0} and s['motion'] is None and s['transition']=={'in':None,'out':None} for s in d['segments']) and d['overlays']==[] and d['audio']['sfx']==[] and d['audio']['bgm']['ducking'] is None"
pass "FX-1 a plan without effects renders as before: normal speed, centred, hard cuts, no overlays, no sound effects"

# ---- FX-2 fit slow: a 3 s shot on a 5 s line is slowed to 0.7x, the rest is a short freeze ----
plan slow '{"fit":"slow"}'; render slow
python3 -c "import json;print(json.dumps(json.load(open('$(tl slow)'))))" | expect "FX-2" \
  "abs(d['segments'][0]['speed']-0.7)<1e-6 and d['segments'][0]['freeze']<1.0 and abs(d['segments'][0]['t_out']-5.0)<0.05 and abs(d['video']['seconds']-7.0)<0.1"
F0=$(python3 -c "import json;print(json.load(open('$(tl base)'))['segments'][0]['freeze'])")
python3 -c "assert $F0>1.9, $F0" || fail "FX-2 baseline freeze"
pass "FX-2 fit slow: the short shot plays at 0.7x, freeze drops from ${F0}s to under 1s, total length unchanged"

# ---- FX-3 crop, push and punch land in the timeline; picture really changes ----
plan move "{\"motion\":\"push\",\"lines\":[{\"text\":\"One\",\"seconds\":5,\"shots\":[{\"id\":\"$S0\",\"crop\":{\"x\":0.3,\"y\":0.5,\"zoom\":1.2}}]},{\"text\":\"Two\",\"seconds\":2,\"shots\":[{\"id\":\"$S1\",\"motion\":\"punch\"},\"$S2\"]}]}"
render move
python3 -c "import json;print(json.dumps(json.load(open('$(tl move)'))))" | expect "FX-3" \
  "d['segments'][0]['crop']['zoom']==1.2 and d['segments'][0]['motion']['zoom_from']==1.2 and abs(d['segments'][0]['motion']['zoom_to']-1.32)<1e-3 and d['segments'][1]['motion']['zoom_from']==1.12 and d['segments'][2]['motion_type']=='push'"
a=$(ffmpeg -v error -ss 5.5 -i "$L/成片/base.mp4" -frames:v 1 -f rawvideo -pix_fmt gray - | md5sum); b=$(ffmpeg -v error -ss 5.5 -i "$L/成片/move.mp4" -frames:v 1 -f rawvideo -pix_fmt gray - | md5sum)
[ "$a" != "$b" ] || fail "FX-3 punch frame identical to plain frame"
pass "FX-3 crop (x 0.3, 1.2x), slow push (+10%) on every shot, punch-in on one shot: recorded per segment and visible in the picture"

# ---- FX-4 flash on each new line: the frame right after the cut is much brighter ----
plan flash '{"transition":"flash-lines"}'; render flash
python3 -c "import json;print(json.dumps(json.load(open('$(tl flash)'))))" | expect "FX-4" \
  "d['segments'][1]['transition']['in']=={'type':'flash','seconds':0.1} and d['segments'][0]['transition']['out'] is not None and d['segments'][2]['transition']['in'] is None"
yb=$(yavg "$L/成片/base.mp4" 5.01); yf=$(yavg "$L/成片/flash.mp4" 5.01)
python3 -c "assert $yf > $yb + 40, ($yf, $yb)" || fail "FX-4 flash not bright ($yf vs $yb)"
pass "FX-4 flash-lines: white flash at the start of line 2 only (brightness $yb -> $yf), recorded as out/in on both sides of the cut"

# ---- FX-5 hook title: drawn in the first seconds only, recorded as an overlay ----
plan hook '{"hook_title":{"text":"One tiny dot charges my Apple Watch","seconds":2}}'; render hook
python3 -c "import json;print(json.dumps(json.load(open('$(tl hook)'))))" | expect "FX-5" \
  "d['overlays'][0]['type']=='title' and d['overlays'][0]['t_out']==2.0 and d['overlays'][0]['text']=='One tiny dot charges my Apple Watch' and d['overlays'][0]['style']['lines']==2"
band(){ ffmpeg -v error -ss "$2" -i "$1" -frames:v 1 -vf "crop=iw:ih*0.15:0:ih*0.19,signalstats,metadata=print:key=lavfi.signalstats.YMAX:file=-" -f null - | sed -n "s/.*YMAX=//p" | head -1; }
python3 -c "assert $(band "$L/成片/hook.mp4" 1) >= 230 and $(band "$L/成片/base.mp4" 1) < 200 and abs($(band "$L/成片/hook.mp4" 3) - $(band "$L/成片/base.mp4" 3)) < 15" \
  || fail "FX-5 title should show (white text) at 1 s and be gone at 3 s"
pass "FX-5 hook title in at most 2 balanced lines, shows at 1 s, gone at 3 s; recorded in overlays"

# ---- FX-6 sound effects on cuts, loud enough to hear over the music ----
plan sfx '{"sfx":{"on":"cuts","sound":"pop","volume":1.0}}'; render sfx
python3 -c "import json;print(json.dumps(json.load(open('$(tl sfx)'))))" | expect "FX-6" \
  "[x['t'] for x in d['audio']['sfx']]==[5.0,6.0] and d['audio']['sfx'][0]['file']=='builtin:pop'"
peak(){ ffmpeg -v error -ss "$2" -t 0.08 -i "$1" -af astats=metadata=1:reset=0,ametadata=print:key=lavfi.astats.Overall.Peak_level:file=- -f null - | sed -n 's/.*Peak_level=//p' | tail -1; }
pb=$(peak "$L/成片/base.mp4" 5.0); ps=$(peak "$L/成片/sfx.mp4" 5.0)
python3 -c "assert $ps > $pb + 3, ($ps, $pb)" || fail "FX-6 pop not audible ($ps vs $pb dB)"
pass "FX-6 a pop on each of the 2 cuts (peak $pb -> $ps dB at 5.0 s)"

# ---- FX-7 music steps back under the voice; records the ducking ----
VS="$L/脚本/v.txt"; printf 'Still checking your phone for the time?\nTick counts down 25 minutes of focus.\n' > "$VS"
voice make "$VS" --dry-run >/dev/null; VO=$(basename "$(ls -d "$L/脚本/v"*试配 | head -1)")
python3 - "$L/脚本/duck.json" "$VO" "$S0" "$S1" <<'PY'
import json,sys
out,vo,a,b=sys.argv[1:]
json.dump({"title":"duck","voice":vo,"bgm":"../bgm.wav","bgm_duck":True,"sfx":[{"on":"lines","sound":"whoosh"}],
 "lines":[{"text":"Still checking your phone for the time?","shots":[a]},{"text":"Tick counts down 25 minutes of focus.","shots":[b]}]},
 open(out,"w"),ensure_ascii=False)
PY
render duck
python3 -c "import json;print(json.dumps(json.load(open('$(tl duck)'))))" | expect "FX-7" \
  "d['audio']['bgm']['ducking']=={'to':0.35,'attack':0.015,'release':0.35} and len(d['audio']['sfx'])==1 and d['audio']['sfx'][0]['file']=='builtin:whoosh'"
pass "FX-7 bgm_duck with a voice: ducking recorded; whoosh lands on line 2"

# ---- FX-8 effects are part of the version: an OK on the plain trial does not cover the punched-in one ----
v1=$(python3 -c "import json;print(json.load(open('$T/base.json'))['version'])"); v2=$(python3 -c "import json;print(json.load(open('$T/move.json'))['version'])")
plan base '{"motion":"punch"}'
act check "$L/脚本/base.json" >/dev/null || fail "FX-8 check"
act render "$L/脚本/base.json" --out "$L/成片/base2.mp4" --no-ledger > "$T/base2.json" || fail "FX-8 render"
v3=$(python3 -c "import json;print(json.load(open('$T/base2.json'))['version'])")
[ "$v1" != "$v3" ] && [ "$v1" != "$v2" ] || fail "FX-8 version did not change"
pass "FX-8 adding an effect changes the version ($v1 -> $v3)"

# ---- FX-9 wrong values are stopped with a plain explanation ----
plan bad '{"motion":"spin","fit":"fast","sfx":{"on":"beats"}}'
act check "$L/脚本/bad.json" | expect "FX-9" "not d['ok'] and len([p for p in d['problems'] if 'motion' in p or 'fit' in p or 'sfx' in p])==3"
pass "FX-9 bad motion / fit / sfx values are refused by check"
# ---- FX-10 a template fills in the effects; the plan's own fields win; roles add emphasis ----
python3 - "$L/脚本/tpl.json" "$S0" "$S1" "$S2" <<'PY2'
import json,sys
out,a,b,c=sys.argv[1:]
json.dump({"title":"tpl","template":"pop","hook_title":"50% off today","caption_color":"00FF00","bgm":"../bgm.wav",
 "lines":[{"text":"Price drop on the tiny charger.","seconds":3,"role":"hook","shots":[a]},{"text":"Now twenty dollars","seconds":2,"role":"proof","shots":[b]},
          {"text":"Tap the link","seconds":2,"role":"cta","shots":[c]}]},open(out,"w"),ensure_ascii=False)
PY2
render tpl
python3 -c "import json;print(json.dumps(json.load(open('$(tl tpl)'))))" | expect "FX-10" \
  "d['template']=={'id':'pop','version':'1'} and d['overlays'][0]['text']=='50% off today' and d['overlays'][0]['t_out']==3.0 and any(o['type']=='caption_style' and o['style']['mode']=='pop' and o['style']['color']=='00FF00' for o in d['overlays']) and d['segments'][1]['motion_type']=='punch' and d['segments'][0]['motion'] is None and [x['file'] for x in d['audio']['sfx']]==['builtin:pop']"
band "$L/成片/tpl.mp4" 1 >/dev/null
lo(){ ffmpeg -v error -ss "$2" -i "$1" -frames:v 1 -vf "crop=iw:ih*0.1:0:ih*0.61,signalstats,metadata=print:key=lavfi.signalstats.YMAX:file=-" -f null - | sed -n "s/.*YMAX=//p" | head -1; }
python3 -c "assert $(lo "$L/成片/tpl.mp4" 4) >= 230 and $(lo "$L/成片/base.mp4" 4) < 200" || fail "FX-10 pop captions not drawn in the lower middle"
plan nope '{"template":"nope"}'
act check "$L/脚本/nope.json" | expect "FX-10b" "not d['ok'] and any('找不到模板' in p for p in d['problems'])"
pass "FX-10 template pop: big word-by-word captions in the lower middle, title text from the plan, caption colour overridden by the plan, punch on the proof line; unknown template refused"

# ---- FX-11 beat: picture pulses inside a long shot, flash + whoosh on lines, punchy look recorded ----
plan beat '{"template":"beat","hook_title":"Watch this"}'; render beat
python3 -c "import json;print(json.dumps(json.load(open('$(tl beat)'))))" | expect "FX-11" \
  "len(d['segments'][0].get('pulse') or [])>=3 and {p['zoom'] for p in d['segments'][0]['pulse']}=={1.0,1.12} and d['segments'][1]['transition']['in']['type']=='flash' and any(o['type']=='look' and o['style']['look']=='punchy' for o in d['overlays']) and sorted(x['file'] for x in d['audio']['sfx'])==['builtin:pop','builtin:whoosh']"
pass "FX-11 template beat: the 5 s shot pulses 1.0/1.12 on the beat, flash + whoosh on line 2, punchy look"

# ---- FX-12 clean: slow push, soft dip on every cut, warm look, thin title at the bottom ----
plan clean '{"template":"clean","hook_title":"A calmer desk"}'; render clean
python3 -c "import json;print(json.dumps(json.load(open('$(tl clean)'))))" | expect "FX-12" \
  "all(s['motion_type']=='push' for s in d['segments']) and [s['transition']['in'] and s['transition']['in']['type'] for s in d['segments']]==[None,'dip','dip'] and d['overlays'][0]['style']['look']=='thin' and d['overlays'][0]['style']['position']=='bottom' and d['audio']['sfx']==[]"
pass "FX-12 template clean: push on every shot, soft dip on both cuts, warm look, thin title at the bottom, no sound effects"

# ---- FX-13 split: a line with two shots plays them top and bottom with labels ----
python3 - "$L/脚本/split.json" "$S0" "$S1" "$S2" <<'PY2'
import json,sys
out,a,b,c=sys.argv[1:]
json.dump({"title":"split","template":"split","hook_title":"Before and after","bgm":"../bgm.wav",
 "lines":[{"text":"Messy cables","seconds":3,"shots":[a]},{"text":"Old way, new way","seconds":3,"labels":["Before","After"],"shots":[b,c]}]},
 open(out,"w"),ensure_ascii=False)
PY2
render split
python3 -c "import json;print(json.dumps(json.load(open('$(tl split)'))))" | expect "FX-13" \
  "[s.get('layout',{}).get('cell') for s in d['segments']]==[None,'top','bottom'] and d['segments'][1]['t_in']==d['segments'][2]['t_in'] and d['segments'][2]['layout']['label']=='After' and abs(d['video']['seconds']-6.0)<0.1"
pass "FX-13 template split: line 2 shows both shots at once, top/bottom with Before/After labels; length unchanged"
echo "fx regression passed"
