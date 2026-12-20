#!/usr/bin/env bash
# 合成一条已知答案的样片：静止 1s → 推近 2s → 闪白 0.1s → 平移 1.5s → 拉远 1.5s → 静止 2s，切点上有咔哒声
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd); td=$(mktemp -d); cd "$td"
F="-v error -y"; enc="-c:v libx264 -preset veryfast -pix_fmt yuv420p -r 30"
ffmpeg $F -f lavfi -i "mandelbrot=s=1080x1920:start_scale=0.8" -frames:v 1 m.png
ffmpeg $F -f lavfi -i "mandelbrot=s=1600x1920:start_scale=0.3:start_x=-0.75:start_y=0.1" -frames:v 1 c.png
ffmpeg $F -f lavfi -i "testsrc2=s=1080x1920" -frames:v 1 t.png
ffmpeg $F -f lavfi -i "smptehdbars=s=1080x1920" -frames:v 1 b.png
ffmpeg $F -loop 1 -t 1.0 -i t.png $enc s1.mp4
ffmpeg $F -loop 1 -i m.png -vf "zoompan=z='1+0.004*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30" -frames:v 60 $enc s2.mp4
ffmpeg $F -f lavfi -i "color=white:s=1080x1920:d=0.1:r=30" $enc s3.mp4
ffmpeg $F -loop 1 -i c.png -vf "crop=1080:1920:x='t*250':y=0" -t 1.5 $enc s4.mp4
ffmpeg $F -loop 1 -i m.png -vf "zoompan=z='1.3-0.006*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30" -frames:v 45 $enc s5.mp4
ffmpeg $F -loop 1 -t 2.0 -i b.png $enc s6.mp4
printf "file s%d.mp4\n" 1 2 3 4 5 6 > l.txt
ffmpeg $F -f concat -i l.txt -c copy v.mp4
ffmpeg $F -f lavfi -i "sine=f=220:d=8.1" -f lavfi -i "sine=f=2000:d=0.05" -filter_complex "[0]volume=0.05[b];[1]volume=0.9,asplit=5[a][c][d][e][f];[a]adelay=1000[a1];[c]adelay=3000[c1];[d]adelay=4600[d1];[e]adelay=6100[e1];[f]adelay=7000[f1];[b][a1][c1][d1][e1][f1]amix=6:normalize=0" a.wav
mkdir -p 合成 && ffmpeg $F -i v.mp4 -i a.wav -c:v copy -c:a aac -shortest 合成/样片.mp4
python3 "$here/study.py" analyze 合成/样片.mp4 --out out >/dev/null
python3 - out/合成/样片/analysis.json <<'PY'
import json, sys
r = json.load(open(sys.argv[1], encoding="utf-8"))
moves = [s["move"] for s in r["shots"]]
want = ["静止", "推近", "平移/摇镜", "拉远", "静止"]
cuts = [s["start"] for s in r["shots"][1:]]
ok = (moves == want and all(abs(a - b) < 0.05 for a, b in zip(cuts, [1.0, 3.0, 4.6, 6.1]))
      and any(e["kind"] == "闪白" for e in r["transitions"]["events"]) and r["audio"]["hits_on_cuts"] == 4)
print("PASS" if ok else f"FAIL moves={moves} cuts={cuts} events={r['transitions']['events']} hits={r['audio']['hits_on_cuts']}")
sys.exit(0 if ok else 1)
PY
