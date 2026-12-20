#!/usr/bin/env bash
# 0.3.2 regression: each plan gets a stable id (two plans with one title no longer share trials/OKs/uses),
# the plan remembers which director task it came from, and the library rule is ClipMind's own.
# Synthetic footage, silent test voice, no API key, nothing paid or published. Prints one PASS line per case.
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
CM="${CLIPMIND_HOME:-$here/vendor/clipmind/skills/clipmind/scripts}/clipmind.py"
trap 'echo "plan id regression FAILED"; exit 1' TERM
fail(){ echo "FAIL $*"; kill -TERM $$; exit 1; }
pass(){ echo "PASS $*"; }
expect(){ python3 -c "import json,sys;d=json.load(sys.stdin);assert ($2),json.dumps(d,ensure_ascii=False)[:1500]" || fail "$1"; }
jget(){ python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(eval(sys.argv[2]))" "$1" "$2"; }
L="$T/素材 库"; mkdir -p "$L/脚本/甲" "$L/脚本/乙" "$L/成片"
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

# ---- S0-1 the library rule lives in ClipMind: clipmind.py and act.py agree inside a subfolder ----
L2="$T/另一个库"; mkdir -p "$L2"; act init "$L2" >/dev/null     # the most recent init is now the other library
cd "$L/脚本"
act doctor | expect "S0-1 act" "d['library'].endswith('素材 库') and d['project']['picked_by']=='当前文件夹'"
python3 "$CM" doctor | expect "S0-1 clipmind" "d['library'].endswith('素材 库') and d['project']['picked_by']=='当前文件夹'"
python3 "$CM" --library "$L2" scan | expect "S0-1 clipmind conflict" "d['ok'] is False and 'library_conflict' in d"
pass "S0-1 act.py and clipmind.py pick the same library by the same rule (folder you are in beats the last init; a mix-up stops)"

# ---- S0-2 a plan from a selected director task records its task; the id is written once and keeps the version ----
D="$L/.clipmind/director/tick-focus"; mkdir -p "$D"
printf 'Still checking your phone for the time?\nTick counts down 25 minutes of focus.\n' > "$L/脚本/甲/20261220-专注.txt"
python3 - "$D/brief.json" <<'PY'
import json,sys
json.dump({"schema":"reelcrew/brief-1","task_id":"tick-focus","revision":1,"product":"Tick",
 "brief":{"goal":{"value":"了解产品","source":"user"}},
 "claims":[{"id":"F1","type":"product_fact","text":"25 分钟专注","quote":"25分钟专注倒计时"},{"id":"H1","type":"hypothesis","text":"看手机会分心"}],
 "angles":[{"id":"A","core":"别再看手机","script":"脚本/甲/20261220-专注.txt","makeable":"ready","shots":[]},
           {"id":"B","core":"桌面小物","script":"脚本/甲/20261220-专注.txt","makeable":"ready","shots":[],"moment":"x","want":"y"}],
 "recommend":{"angle":"A","why":"t"},
 "lines":[{"id":"L1","text":"Still checking your phone for the time?","claims":["H1"]},
          {"id":"L2","text":"Tick counts down 25 minutes of focus.","claims":["F1"]}]},open(sys.argv[1],"w"),ensure_ascii=False)
PY
st select "$D/brief.json" A --by user --why "用户选 A" | expect "S0-2 select" "d['ok']"
cd "$L/脚本/甲"; voice make "20261220-专注.txt" --dry-run >/dev/null
mkplan(){ python3 - "$1" "$2" "$3" "$4" <<'PY'
import json,sys
out,title,a,b=sys.argv[1:]
json.dump({"title":title,"voice":"20261220-专注-试配","lines":[{"text":"Still checking your phone for the time?","shots":[a]},
 {"text":"Tick counts down 25 minutes of focus.","shots":[b]}]},open(out,"w"),ensure_ascii=False)
PY
}
ls "$L/脚本/甲" | grep -q "20261220-专注-试配" || fail "S0-2 dry-run voice folder name changed: $(ls "$L/脚本/甲")"
mkplan "$L/脚本/甲/plan.json" "tick" "$S0" "$S1"
v0=$(act check "$L/脚本/甲/plan.json" | python3 -c "import json,sys;print(json.load(sys.stdin)['version'])")
act render "$L/脚本/甲/plan.json" --out "$L/成片/甲-试片.mp4" --no-ledger | expect "S0-2 render" "d['ok'] and d['version']=='$v0'"
[ "$(jget "$L/脚本/甲/plan.json" "d.get('plan_id'),d.get('task')")" = "('tick', 'tick-focus')" ] || fail "S0-2 plan_id/task: $(cat "$L/脚本/甲/plan.json")"
act check "$L/脚本/甲/plan.json" | expect "S0-2 version kept" "d['version']=='$v0'"
pass "S0-2 first render writes plan_id (old title kept) and the director task into plan.json; the version id does not change"

# ---- S0-3 a second plan with the same title in another folder gets its own id and its own records ----
cp "$L/脚本/甲/20261220-专注.txt" "$L/脚本/乙/"; cp -R "$L/脚本/甲/20261220-专注-试配" "$L/脚本/乙/"
mkplan "$L/脚本/乙/plan.json" "tick" "$S2" "$S3"
act render "$L/脚本/乙/plan.json" --out "$L/成片/乙-试片.mp4" --no-ledger | expect "S0-3 warn" "d['ok'] and any('同一个标题' in w for w in d['warnings'])"
p2=$(jget "$L/脚本/乙/plan.json" "d['plan_id']")
[ "$p2" != "tick" ] && [ "${p2#tick-}" != "$p2" ] || fail "S0-3 second id $p2"
python3 - "$L/.clipmind/ledger.json" "$p2" <<'PY' || fail "S0-3 records"
import json,sys
l=json.load(open(sys.argv[1])); p2=sys.argv[2]
assert l["trials"]["tick"]["video"].endswith("甲-试片.mp4"), l["trials"]["tick"]
assert l["trials"][p2]["video"].endswith("乙-试片.mp4"), l["trials"][p2]
assert l["plans"]["tick"]["plan_file"].endswith("甲/plan.json") and l["plans"][p2]["plan_file"].endswith("乙/plan.json")
PY
act approve "$L/脚本/甲/plan.json" | expect "S0-3 approve 甲" "d['ok'] and d['plan']=='tick'"
act render "$L/脚本/乙/plan.json" --out "$L/成片/乙.mp4" | expect "S0-3 乙 still needs its own OK" "d['ok'] is False"
act render "$L/脚本/甲/plan.json" --out "$L/成片/甲.mp4" | expect "S0-3 甲 final" "d['ok']"
python3 - "$L/.clipmind/ledger.json" "$S0" "$S2" <<'PY' || fail "S0-3 uses"
import json,sys
l=json.load(open(sys.argv[1])); used={u["shot"] for u in l["uses"]}
assert sys.argv[2] in used and sys.argv[3] not in used, l["uses"]
PY
pass "S0-3 two plans titled 'tick': separate trial, OK and shot uses; the OK for 甲 does not let 乙 render a final"

# ---- S0-4 a plan from before 0.3.2 (no plan_id, records under its title) keeps matching its old records ----
python3 - "$L/脚本/甲/plan.json" <<'PY'
import json,sys;p=json.load(open(sys.argv[1]));p.pop("plan_id");p.pop("task");json.dump(p,open(sys.argv[1],"w"),ensure_ascii=False)
PY
act render "$L/脚本/甲/plan.json" --out "$L/成片/甲.mp4" --overwrite | expect "S0-4 re-render" "d['ok']"
[ "$(jget "$L/脚本/甲/plan.json" "d['plan_id']")" = "tick" ] || fail "S0-4 id changed"
pass "S0-4 an old plan without plan_id gets its title back as id, so its old trials, OK and uses still apply"
echo "plan id regression passed"
