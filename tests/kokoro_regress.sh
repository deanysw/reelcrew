#!/usr/bin/env bash
# Free Kokoro voice (0.3.1). Needs network the first time (~350 MB model + pip). Skip with SKIP_KOKORO=1.
set -u
[ "${SKIP_KOKORO:-}" = 1 ] && { echo "kokoro test skipped"; exit 0; }
here="$(cd "$(dirname "$0")/.." && pwd)"
V="python3 $here/skills/voiceover/scripts/voice.py"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export REELCREW_KOKORO_DIR="${REELCREW_KOKORO_DIR:-$HOME/.local/share/reelcrew/kokoro}"
fail(){ echo "FAIL $*"; exit 1; }
pass(){ echo "PASS $*"; }
j(){ python3 -c "import json,sys;d=json.load(sys.stdin);sys.exit(0 if ($1) else 1)"; }
cd "$T"
printf 'My bag used to look like this.\nNow I just carry this one.\nWould you swap your cable mess for this?\n' > s.txt
$V make s.txt 2>/dev/null | j "d['ok'] and d['provider']=='kokoro' and d['voice']=='heart' and d['new']==3" || fail "default is free Kokoro, voice heart"
for f in s/line-0{1,2,3}.mp3; do d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f"); python3 -c "assert float('$d')>0.8" || fail "$f too short ($d)"; done
pass "no key: make uses Kokoro (heart), 3 real audio lines"
a1=$(sha256sum s/line-01.mp3 | cut -c1-16); a3=$(sha256sum s/line-03.mp3 | cut -c1-16)
printf 'A brand new first line.\nMy bag used to look like this.\nNow I just carry this one.\nWould you swap your cable mess for this?\n' > s.txt
$V make s.txt 2>/dev/null | j "d['new']==1 and d['reused']==3" || fail "only the new line is made"
[ "$(sha256sum s/line-02.mp3 | cut -c1-16)" = "$a1" ] && [ "$(sha256sum s/line-04.mp3 | cut -c1-16)" = "$a3" ] || fail "moved lines kept their own audio"
pass "adding a line makes only that line; moved lines keep their audio"
$V make s.txt --voice michael 2>/dev/null | j "d['voice']=='michael' and d['new']==4" || fail "voice switch"
$V make s.txt --voice nobody 2>/dev/null | j "not d['ok'] and 'heart' in d['stop']" || fail "unknown voice lists choices"
$V voices --provider kokoro | j "len(d)>=5 and any(v['default'] for v in d)" || fail "voice list"
$V samples --out samp 2>/dev/null | j "len(d['samples'])==5" || fail "samples"
pass "voice choice: switch voice, unknown name lists the 5 choices, samples for listening"
REELCREW_KOKORO_DIR="$T/broken" PIP_INDEX_URL=http://127.0.0.1:9/simple PIP_NO_CACHE_DIR=1 $V make s.txt --out fb 2>/dev/null \
  | j "d['ok'] and d['provider']=='system' and d.get('fallback')" || fail "auto falls back to system voice"
REELCREW_KOKORO_DIR="$T/broken2" PIP_INDEX_URL=http://127.0.0.1:9/simple PIP_NO_CACHE_DIR=1 $V make s.txt --out fb2 --provider kokoro 2>/dev/null \
  | j "not d['ok']" || fail "explicit kokoro stops"
pass "Kokoro can't install: default falls back to the system voice and says why; --provider kokoro stops instead"
echo "kokoro test passed"
