#!/usr/bin/env bash
# 0.4.0 regression: every render leaves an archive (plan, script, voice manifest, director brief, real timeline)
# named by the video's content, so a published version can be traced even after the same file name is re-cut.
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
trap 'echo "archive regression FAILED"; exit 1' TERM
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

# director task, selected script, dry-run voice
D="$L/.clipmind/director/tick-focus"; mkdir -p "$D"
SC="$L/脚本/20261220-专注.txt"
printf 'Still checking your phone for the time?\nTick counts down 25 minutes of focus.\n' > "$SC"
mkbrief(){ python3 - "$D/brief.json" "$1" "$2" <<'PY'
import json,sys
out,rev,l2=sys.argv[1:]
json.dump({"schema":"reelcrew/brief-1","task_id":"tick-focus","revision":int(rev),"product":"Tick",
 "brief":{"goal":{"value":"了解产品","source":"user"}},
 "claims":[{"id":"F1","type":"product_fact","text":"25 分钟专注","quote":"25分钟专注倒计时"},{"id":"H1","type":"hypothesis","text":"看手机会分心"}],
 "angles":[{"id":"A","core":"别再看手机","script":"脚本/20261220-专注.txt","makeable":"ready","shots":[]},
           {"id":"B","core":"桌面小物","script":"脚本/20261220-专注.txt","makeable":"ready","shots":[],"moment":"x","want":"y"}],
 "recommend":{"angle":"A","why":"t"},
 "lines":[{"id":"L1","text":"Still checking your phone for the time?","claims":["H1"]},
          {"id":"L2","text":l2,"claims":["F1"]}]},open(out,"w"),ensure_ascii=False)
PY
}
mkbrief 1 "Tick counts down 25 minutes of focus."
st select "$D/brief.json" A --by user --why "用户选 A" | expect "select" "d['ok']"
ls "$D/history" | grep -c '^brief-r1-' && ls "$D/history" | grep -c '^script-' || fail "S1-7 selection history files"
voice make "$SC" --dry-run >/dev/null
VO=$(ls -d "$L/脚本/"*试配 | head -1); VO=$(basename "$VO")
mkplan(){ python3 - "$L/脚本/plan.json" "$VO" "$1" "$2" "$3" <<'PY'
import json,sys
out,vo,a,b,l2=sys.argv[1:]
p=json.load(open(out)) if __import__("os").path.exists(out) else {}
p.update({"title":"tick","voice":vo,"lines":[{"text":"Still checking your phone for the time?","shots":[a]},
 {"text":l2,"shots":[b]}]})
json.dump(p,open(out,"w"),ensure_ascii=False,indent=2)
PY
}
final(){ # trial -> approve -> final at 成片/tick.mp4
  act render "$L/脚本/plan.json" --out "$L/成片/tick-试片-$1.mp4" --no-ledger >/dev/null || fail "trial $1"
  act approve "$L/脚本/plan.json" >/dev/null || fail "approve $1"
  act render "$L/脚本/plan.json" --out "$L/成片/tick.mp4" --overwrite > "$T/final-$1.json" || { cat "$T/final-$1.json"; fail "final $1"; }
}

# ---- S1-1 version A: final has a full archive; the timeline matches the plan and the source shots ----
mkplan "$S0" "$S1" "Tick counts down 25 minutes of focus."
final A
cp "$L/成片/tick.mp4" "$T/已发布/A.mp4"          # what got published
A_SHA=$(sha256sum "$T/已发布/A.mp4" | cut -c1-64)
ARC="$L/.clipmind/outputs/${A_SHA:0:12}"
for f in manifest.json plan.json voice-manifest.json script.txt brief.json timeline.json; do [ -f "$ARC/$f" ] || fail "S1-1 archive lacks $f"; done
python3 - "$ARC" "$L/.clipmind/index.json" "$S0" "$S1" <<'PY' || fail "S1-1 timeline"
import json,sys
d,idx,s0,s1=sys.argv[1:]
tl=json.load(open(d+"/timeline.json")); m=json.load(open(d+"/manifest.json")); idx=json.load(open(idx))["shots"]
assert tl["schema"]=="reelcrew/timeline-1" and m["kind"]=="final" and m["task"]=="tick-focus" and m["plan_id"]=="tick", m
assert m["brief"]["revision"]==1 and m["brief"]["script_matches_selection"] is True, m["brief"]
seg=tl["segments"]; assert [x["shot"] for x in seg]==[s0,s1], seg
assert seg[0]["t_in"]==0 and abs(seg[0]["t_out"]-seg[1]["t_in"])<1e-6, seg
assert abs(seg[-1]["t_out"]-tl["video"]["seconds"])<0.1, (seg[-1], tl["video"])
for x in seg:
    assert abs(x["src_in"]-idx[x["shot"]]["start"])<1e-3 and x["source"]==idx[x["shot"]]["source"] and x["source_sha256"]
    assert x["speed"]==1.0 and x["crop"]=={"x":0.5,"y":0.5,"zoom":1.0} and x["transition"]=={"in":None,"out":None}
    assert abs((x["t_out"]-x["t_in"])-(x["src_take"]+x["freeze"]))<0.05, x
assert [l["text"] for l in tl["lines"]]==["Still checking your phone for the time?","Tick counts down 25 minutes of focus."]
assert all(l["audio_sha256"] for l in tl["lines"]) and tl["template"] is None and tl["overlays"]==[]
PY
act trace "$T/已发布/A.mp4" | expect "S1-1 trace" "d['level']=='archive' and d['kind']=='final' and d['task']=='tick-focus' and d['lines'][0]['shots'][0]['shot']=='$S0' and not d['changed_since']"
pass "S1-1 a final leaves plan, script, voice manifest, brief and timeline; cut points match the shots' source seconds; trace finds it by content"

# ---- S1-2 re-cut B over the same file name: A is still traceable to A's shots, words and brief revision ----
printf 'Still checking your phone for the time?\nTick gives you 25 minutes of focus.\n' > "$SC"
mkbrief 2 "Tick gives you 25 minutes of focus."
st select "$D/brief.json" A --by user --why "改第二句" >/dev/null || fail "S1-2 reselect"
voice make "$SC" --dry-run >/dev/null
mkplan "$S2" "$S1" "Tick gives you 25 minutes of focus."
final B
B_SHA=$(sha256sum "$L/成片/tick.mp4" | cut -c1-64); [ "$A_SHA" != "$B_SHA" ] || fail "S1-2 B is identical to A"
act trace "$T/已发布/A.mp4" | expect "S1-2 trace A" "d['level']=='archive' and d['lines'][0]['shots'][0]['shot']=='$S0' and d['script_lines'][1]=='Tick counts down 25 minutes of focus.' and d['brief']['revision']==1 and set(d['changed_since'])>={'计划','稿子','编导单'}"
act trace "$L/成片/tick.mp4" | expect "S1-2 trace B" "d['lines'][0]['shots'][0]['shot']=='$S2' and d['brief']['revision']==2 and not d['changed_since']"
grep -q "counts down" "$L/.clipmind/outputs/${A_SHA:0:12}/script.txt" || fail "S1-2 A's script text"
python3 - "$L/.clipmind/ledger.json" "$A_SHA" "$B_SHA" <<'PY' || fail "S1-2 finals history"
import json,sys
l=json.load(open(sys.argv[1]))
assert [f["sha256"] for f in l["finals"] if f["video"].endswith("tick.mp4")]==[sys.argv[3]]
assert any(f["sha256"]==sys.argv[2] for f in l.get("finals_history",[]))
PY
ls "$D/history" | grep -c '^brief-r2-' && [ "$(ls "$D/history" | grep -c '^script-')" = 2 ] || fail "S1-2 selection history"
rm "$T/已发布/A.mp4"
act trace "$A_SHA" | expect "S1-2 A file gone" "d['level']=='archive' and d['lines'][0]['shots'][0]['shot']=='$S0'"
pass "S1-2 B re-cut over A's file name: A still traces to A's shot, A's words and brief revision 1 (even with A's file deleted); B to its own; changes since are named"

# ---- S1-3 one plan in two sizes: two archives, one creative; shot uses counted once ----
act render "$L/脚本/plan.json" --out "$L/成片/tick-3x4.mp4" --format 3:4 --no-trial | expect "S1-3 3:4" "d['ok']"
C_SHA=$(sha256sum "$L/成片/tick-3x4.mp4" | cut -c1-64)
act trace "$L/成片/tick-3x4.mp4" | expect "S1-3 trace" "d['plan_id']=='tick' and d['size']=='1080x1440'"
python3 - "$L/.clipmind/ledger.json" "$S2" <<'PY' || fail "S1-3 uses"
import json,sys
l=json.load(open(sys.argv[1])); assert sum(1 for u in l["uses"] if u["shot"]==sys.argv[2])==1, l["uses"]
PY
pass "S1-3 the same plan as 9:16 and 3:4: two archives under one plan id, shot uses counted once"

# ---- S1-4 a file changed after render (re-encoded / edited elsewhere) is not matched to any timeline ----
ffmpeg -v error -i "$L/成片/tick.mp4" -c:v libx264 -crf 30 -c:a copy "$T/外部改过.mp4"
act trace "$T/外部改过.mp4" | expect "S1-4 unknown" "d['ok'] is False and d['level']=='unknown'"
pass "S1-4 a re-encoded copy is reported as an outside video, never matched to the original timeline"

# ---- S1-5 a final from before 0.4.0 (ledger record, no archive): only what was recorded ----
python3 - "$L/.clipmind/ledger.json" <<'PY'
import json,sys
p=sys.argv[1]; l=json.load(open(p))
l["finals"].append({"video":"/old/成片/旧片.mp4","plan":"old-plan","size":"1080x1920","version":"abcd","sha256":"f"*64,"at":"2026-12-19"})
json.dump(l,open(p,"w"),ensure_ascii=False)
PY
act trace "$(printf 'f%.0s' $(seq 64))" | expect "S1-5 ledger only" "d['level']=='ledger_only' and d['plan_id']=='old-plan' and '不能还原' in d['say']"
pass "S1-5 an old final with only a ledger entry: plan and version are shown, script and cuts are said to be unrecoverable"

# ---- S1-6 freeze and missing shots are on the timeline; a plan with no voice and no brief still archives ----
python3 - "$L/脚本/plan-静音.json" "$S3" <<'PY'
import json,sys
json.dump({"title":"silent","lines":[{"text":"x","seconds":5.0,"shots":[{"id":sys.argv[2],"in":0,"out":1.0}]},
 {"text":"y","seconds":1.0,"missing":"休息模式画面"}]},open(sys.argv[1],"w"),ensure_ascii=False)
PY
act render "$L/脚本/plan-静音.json" --out "$L/成片/silent.mp4" | expect "S1-6 render" "d['ok'] and d['archive']"
act trace "$L/成片/silent.mp4" | expect "S1-6 trace" "d['kind']=='sample' and d['lines'][0]['shots'][0]['freeze']>=3.9 and d['lines'][1]['shots'][0]['missing']=='休息模式画面' and d['task'] is None and d['brief'] is None"
pass "S1-6 a 1 s shot held for a 5 s line records ~4 s freeze; a missing shot is a placeholder; no voice, no brief still archives"
echo "archive regression passed"
