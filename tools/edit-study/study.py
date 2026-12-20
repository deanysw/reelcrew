#!/usr/bin/env python3
"""拆片工具：把一条剪得好的短视频拆成可量化的剪辑数据，用来总结模板。

只用 Python 标准库 + FFmpeg。程序量能量的（切点、镜头长度、推拉摇、闪白黑场、
响度、疑似音效点、节拍），看图才知道的（字幕样式、开头大字、产品第几秒出现、色调）
交给会看图的 AI：它看 sheet.jpg / hook.jpg 填进拆片卡的「看图部分」。

用法：
  python3 study.py analyze 参考片.mp4 [更多.mp4 ...] --out 拆片结果/
  python3 study.py summary 拆片结果/            # 多条汇总，按文件夹名（类型）分组出模板草稿
"""
import argparse
import array
import json
import math
import re
import shutil
import statistics as st
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "0.1"
SW = 48            # 推拉摇估计用的小图宽度
FPS_SMALL = 10     # 小图采样帧率
SR = 8000          # 音频分析采样率
WIN = 0.02         # 音频窗口 20ms


def run(cmd, binary=False):
    r = subprocess.run(cmd, capture_output=True, check=False)
    if r.returncode != 0:
        raise SystemExit(f"FFmpeg 出错：{' '.join(map(str, cmd[:6]))} …\n{r.stderr.decode(errors='replace')[-800:]}")
    return r.stdout if binary else r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")


def probe(path):
    out = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    j = json.loads(out[out.index("{"):])
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise SystemExit(f"{path} 里没有画面")
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den or 1) if float(num) else 30.0
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        rot = int(sd.get("rotation", 0) or 0)
    if abs(rot) in (90, 270):
        w, h = h, w
    has_audio = any(s["codec_type"] == "audio" for s in j["streams"])
    return {"seconds": float(j["format"]["duration"]), "width": w, "height": h, "fps": round(fps, 3),
            "has_audio": has_audio}


# ---------- 画面：切点 ----------
def scene_scores(path):
    """逐帧场景变化分数（0–1），整帧率。"""
    out = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-an", "-vf",
               "scale=160:-2,select='gte(scene,0)',metadata=print:file=-", "-f", "null", "-"])
    t, res = None, []
    for line in out.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            t = float(m.group(1))
        m = re.search(r"lavfi\.scene_score=([0-9.]+)", line)
        if m and t is not None:
            res.append((t, float(m.group(1))))
    return res


def small_frames(path, width):
    """按 FPS_SMALL 抽灰度小图，返回 (宽, 高, [bytes...])。"""
    out = run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-an", "-vf",
               f"fps={FPS_SMALL},scale={width}:-2:flags=area,format=gray", "-f", "rawvideo", "-"], binary=True)
    info = probe(path)
    h = int(round(width * info["height"] / info["width"] / 2) * 2)
    n = len(out) // (width * h)
    return width, h, [out[i * width * h:(i + 1) * width * h] for i in range(n)]


def luma_track(frames):
    return [sum(f) / len(f) for f in frames]


def find_cuts(scores, luma, seconds):
    """切点：场景分数明显高于周围的帧。闪白、黑场单独标出。"""
    if not scores:
        return [], []
    vals = [s for _, s in scores]
    cuts, events = [], []
    for i, (t, s) in enumerate(scores):
        if t < 0.05 or t > seconds - 0.05:
            continue
        local = vals[max(0, i - 15):i] + vals[i + 1:i + 16]
        base = st.median(local) if local else 0
        if s >= 0.28 and s > base * 3 + 0.08:
            if cuts and t - cuts[-1] < 0.12:      # 相邻两帧都跳：算一刀
                continue
            cuts.append(round(t, 3))
    # 闪白 / 黑场 / 淡入淡出：看小图亮度
    for i, y in enumerate(luma):
        t = i / FPS_SMALL
        prev = luma[max(0, i - 3):i]
        if not prev:
            continue
        p = sum(prev) / len(prev)
        if y > 215 and y - p > 45:
            events.append({"at": round(t, 2), "kind": "闪白"})
        elif y < 18 and p - y > 30:
            events.append({"at": round(t, 2), "kind": "黑场"})
    # 合并相邻的同类事件
    merged = []
    for e in events:
        if merged and merged[-1]["kind"] == e["kind"] and e["at"] - merged[-1]["at"] < 0.5:
            continue
        merged.append(e)
    return cuts, merged


# ---------- 画面：镜头内的推拉摇 ----------
def _diff(a, b, w, h, s, dx, dy):
    """b 看作 a 以中心放大 s 倍再平移 (dx,dy) 的结果，比较中间 70% 区域的平均差。"""
    cx, cy = w / 2, h / 2
    x0, x1, y0, y1 = int(w * 0.15), int(w * 0.85), int(h * 0.15), int(h * 0.85)
    tot = n = 0
    for y in range(y0, y1, 2):
        sy = int(cy + (y - cy) / s + dy)
        if sy < 0 or sy >= h:
            continue
        row_a = sy * w
        row_b = y * w
        for x in range(x0, x1, 2):
            sx = int(cx + (x - cx) / s + dx)
            if 0 <= sx < w:
                tot += abs(a[row_a + sx] - b[row_b + x])
                n += 1
    return tot / n if n else 255


def camera_move(a, b, w, h):
    """估计两帧之间的缩放和平移。返回 (缩放, dx, dy, 残差, 不动时的差)。"""
    still = _diff(a, b, w, h, 1.0, 0, 0)
    best = (still, 1.0, 0, 0)
    for dx in range(-6, 7, 2):
        for dy in range(-6, 7, 2):
            d = _diff(a, b, w, h, 1.0, dx, dy)
            if d < best[0]:
                best = (d, 1.0, dx, dy)
    _, _, bx, by = best
    for s in (0.8, 0.85, 0.9, 0.94, 0.97, 1.03, 1.06, 1.1, 1.15, 1.2, 1.25, 1.3):
        d = _diff(a, b, w, h, s, bx, by)
        if d < best[0]:
            best = (d, s, bx, by)
    d, s, bx, by = best
    for dx in (bx - 1, bx, bx + 1):        # 缩放定了再细调平移
        for dy in (by - 1, by, by + 1):
            dd = _diff(a, b, w, h, s, dx, dy)
            if dd < d:
                d, bx, by = dd, dx, dy
    return s, bx, by, d, still


def classify_move(s, dx, dy, resid, still, dur, w):
    if still < 3:
        return "静止"
    if resid > still * 0.8 and resid > 12:
        return "画面内容在动/手持晃动"
    pan = math.hypot(dx, dy) / w
    if s >= 1.04:
        return "推近" if dur > 0.6 else "推近（快）"
    if s <= 0.96:
        return "拉远"
    if pan > 0.05:
        return "平移/摇镜"
    return "基本固定（轻微晃动）"


# ---------- 声音 ----------
def audio_env(path):
    raw = run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR),
               "-f", "s16le", "-"], binary=True)
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    n = int(SR * WIN)
    env = []
    for i in range(0, len(a) - n + 1, n):
        seg = a[i:i + n]
        rms = math.sqrt(sum(x * x for x in seg) / n) / 32768
        env.append(20 * math.log10(rms) if rms > 1e-6 else -120.0)
    return env


def loudness(path):
    out = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?[0-9.]+) LUFS", out)
    return float(m[-1]) if m else None


def onsets(env):
    """响度突然跳高的点：可能是音效、鼓点、重音。"""
    res, last = [], -1
    for i in range(5, len(env)):
        prev = sum(env[i - 5:i]) / 5
        if env[i] > -40 and env[i] - prev > 8 and (i - last) * WIN > 0.1:
            res.append(round(i * WIN, 2))
            last = i
    return res


def tempo(env):
    """从响度起伏的自相关估节拍（60–180 BPM）。可信度低就不报。"""
    flux = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    if len(flux) < 200:
        return None, 0
    m = sum(flux) / len(flux)
    f = [x - m for x in flux]
    best, best_lag, vals = -1, None, []
    for lag in range(int(60 / 180 / WIN), int(60 / 60 / WIN) + 1):
        c = sum(f[i] * f[i + lag] for i in range(len(f) - lag)) / (len(f) - lag)
        vals.append(c)
        if c > best:
            best, best_lag = c, lag
    pos = [v for v in vals if v > 0]
    conf = best / (sum(pos) / len(pos)) if pos else 0
    if not best_lag or conf < 1.8:
        return None, round(conf, 2)
    return round(60 / (best_lag * WIN), 1), round(conf, 2)


def pauses(env, min_len=0.25, floor=-45):
    res, start = [], None
    for i, e in enumerate(env + [0]):
        if e < floor and start is None:
            start = i
        elif e >= floor and start is not None:
            if (i - start) * WIN >= min_len:
                res.append([round(start * WIN, 2), round(i * WIN, 2)])
            start = None
    return res


# ---------- 看图用的拼图 ----------
def _font():
    for f in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arial.ttf"):
        if Path(f).is_file():
            return f
    return None


def sheet(path, times, dst, cols, width=240):
    with tempfile.TemporaryDirectory() as td:
        font = _font()
        for k, t in enumerate(times):
            vf = f"scale={width}:-2"
            if font:
                vf += (f",drawtext=fontfile='{font}':text='{t:.1f}s':x=6:y=6:fontsize={width // 10}:"
                       "fontcolor=yellow:box=1:boxcolor=black@0.6")
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                 "-vf", vf, str(Path(td) / f"f{k:03d}.png")])
        n = len(times)
        if not n:
            return None
        rows = math.ceil(n / cols)
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-framerate", "1", "-i", str(Path(td) / "f%03d.png"),
             "-vf", f"tile={min(cols, n)}x{rows}:padding=4:color=white", "-frames:v", "1", "-q:v", "3", str(dst)])
    return str(dst)


# ---------- 拆一条 ----------
def analyze_one(path, outdir):
    path = Path(path)
    info = probe(path)
    dur = info["seconds"]
    scores = scene_scores(path)
    w, h, frames = small_frames(path, SW)
    luma = luma_track(frames)
    cuts, events = find_cuts(scores, luma, dur)
    bounds = [0.0] + cuts + [dur]
    shots = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        d = e - s
        a_i = min(len(frames) - 1, int((s + d * 0.15) * FPS_SMALL))
        b_i = min(len(frames) - 1, int((e - d * 0.15) * FPS_SMALL))
        move = "太短，不判断"
        zoom = 1.0
        if d >= 0.4 and b_i > a_i:
            sc, dx, dy, resid, still = camera_move(frames[a_i], frames[b_i], w, h)
            move = classify_move(sc, dx, dy, resid, still, d, w)
            zoom = sc
        ys = luma[int(s * FPS_SMALL):max(int(s * FPS_SMALL) + 1, int(e * FPS_SMALL))]
        shots.append({"n": i + 1, "start": round(s, 2), "end": round(e, 2), "seconds": round(d, 2),
                      "move": move, "zoom": round(zoom, 2),
                      "brightness": round(sum(ys) / len(ys)) if ys else None})
    lens = [x["seconds"] for x in shots]
    pace = {
        "shots": len(shots),
        "avg_shot": round(sum(lens) / len(lens), 2),
        "median_shot": round(st.median(lens), 2),
        "shortest": round(min(lens), 2),
        "longest": round(max(lens), 2),
        "cuts_first_3s": sum(1 for c in cuts if c <= 3.0),
        "first_cut_at": cuts[0] if cuts else None,
        "cuts_per_10s": round(len(cuts) / dur * 10, 1) if dur else 0,
        "pace_by_third": [round(sum(1 for c in cuts if dur * k / 3 <= c < dur * (k + 1) / 3) / (dur / 3) * 10, 1)
                          for k in range(3)],
    }
    moves = {}
    for x in shots:
        moves[x["move"]] = moves.get(x["move"], 0) + 1
    audio = {"has_audio": info["has_audio"]}
    if info["has_audio"]:
        env = audio_env(path)
        ons = onsets(env)
        bpm, conf = tempo(env)
        on_cut = sum(1 for c in cuts if any(abs(c - o) <= 0.08 for o in ons))
        audio.update({
            "lufs": loudness(path),
            "hits": ons,
            "hits_on_cuts": on_cut,
            "cuts_with_hit_ratio": round(on_cut / len(cuts), 2) if cuts else None,
            "bpm": bpm, "bpm_confidence": conf,
            "pauses": pauses(env),
        })
        if bpm:
            beat = 60 / bpm
            near = 0
            for c in cuts:  # 切点离最近的一个响度突跳（拍点候选）不超过 1/8 拍
                if ons and min(abs(c - o) for o in ons) <= beat / 8:
                    near += 1
            audio["cuts_on_beat_ratio"] = round(near / len(cuts), 2) if cuts else None
    outdir.mkdir(parents=True, exist_ok=True)
    mids = [round((x["start"] + x["end"]) / 2, 2) for x in shots]
    hook_t = [round(t * 0.5, 1) for t in range(0, 7) if t * 0.5 < dur]
    res = {
        "tool": f"reelcrew edit-study {VERSION}",
        "file": str(path.resolve()), "name": path.stem,
        "type": path.parent.name,
        "video": info, "pace": pace, "moves": moves,
        "transitions": {"hard_cuts": max(0, len(cuts) - sum(1 for e in events if e["kind"] == "闪白")),
                        "events": events},
        "audio": audio, "shots": shots,
        "sheet": sheet(path, mids, outdir / "sheet.jpg", cols=6),
        "hook_sheet": sheet(path, hook_t, outdir / "hook.jpg", cols=7, width=200),
        "look": {"_说明": "看 hook.jpg 和 sheet.jpg 填写，不确定写 null",
                 "hook_text": None, "hook_text_seconds": None, "product_first_seen": None,
                 "captions": None, "caption_position": None, "caption_highlight": None,
                 "text_overlays": None, "color_look": None, "cta_end": None, "face_on_camera": None,
                 "why_it_works": None},
    }
    (outdir / "analysis.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "拆片卡.md").write_text(card(res), encoding="utf-8")
    return res


def card(r):
    p, a, v = r["pace"], r["audio"], r["video"]
    lines = [f"# 拆片卡：{r['name']}", "",
             f"- 类型（文件夹名）：{r['type']}",
             f"- 时长 {v['seconds']:.1f} 秒，{v['width']}×{v['height']}，{v['fps']:g} 帧/秒", "",
             "## 节奏",
             f"- 一共 {p['shots']} 个镜头，平均每个 {p['avg_shot']} 秒（中位 {p['median_shot']} 秒，最短 {p['shortest']}，最长 {p['longest']}）",
             f"- 第一刀在 {p['first_cut_at']} 秒；前 3 秒切了 {p['cuts_first_3s']} 刀",
             f"- 每 10 秒切 {p['cuts_per_10s']} 刀；开头、中段、结尾分别是 {' / '.join(map(str, p['pace_by_third']))} 刀每 10 秒", "",
             "## 镜头运动",
             "- " + "；".join(f"{k} {n} 个" for k, n in sorted(r["moves"].items(), key=lambda x: -x[1])), "",
             "## 转场",
             f"- 硬切 {r['transitions']['hard_cuts']} 处" + "".join(
                 f"；{e['kind']} @ {e['at']}s" for e in r["transitions"]["events"]), ""]
    lines.append("## 声音")
    if not a["has_audio"]:
        lines.append("- 没有音轨")
    else:
        lines.append(f"- 整体响度 {a['lufs']} LUFS")
        lines.append(f"- 响度突跳（可能是音效、鼓点或重读）{len(a['hits'])} 处；{p['shots'] - 1} 个切点里有 {a['hits_on_cuts']} 个正好卡在突跳上")
        if a.get("bpm"):
            lines.append(f"- 估计节拍约 {a['bpm']} BPM（可信度 {a['bpm_confidence']}），切点卡拍比例 {a.get('cuts_on_beat_ratio')}")
        else:
            lines.append("- 节拍不明显（可能以人声为主，或音乐被压得很低）")
        lines.append(f"- 安静停顿 {len(a['pauses'])} 处" + ("（几乎不留空，声音从头铺到尾）" if not a["pauses"] else ""))
    lines += ["", "## 镜头表", "", "| # | 起 | 止 | 秒 | 运动 | 亮度 |", "|---|---|---|---|---|---|"]
    lines += [f"| {s['n']} | {s['start']} | {s['end']} | {s['seconds']} | {s['move']} | {s['brightness']} |"
              for s in r["shots"]]
    lines += ["", "## 看图部分（AI 看 hook.jpg、sheet.jpg 后填）", "",
              "- 开头有没有大字标题，写的什么，停留几秒：",
              "- 产品第几秒第一次出现：",
              "- 字幕：有没有、在哪个位置、一次几个词、有没有高亮关键词：",
              "- 其他叠加（箭头、贴纸、价格、对比分屏）：",
              "- 色调（暖/冷/高对比/原色）：",
              "- 结尾有没有行动号召（字卡/口播/手指评论区）：",
              "- 有没有真人出镜：",
              "- 这条剪得好在哪（一句话）：", "",
              "> 程序量出的数字是估计：推拉摇用小图比对，快速运动或手持可能判错；响度突跳不一定是音效。"]
    return "\n".join(lines) + "\n"


# ---------- 多条汇总 ----------
def summary(root):
    root = Path(root)
    items = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(root.rglob("analysis.json"))]
    if not items:
        raise SystemExit(f"{root} 下没有 analysis.json，先跑 analyze")
    groups = {}
    for it in items:
        groups.setdefault(it.get("type") or "未分类", []).append(it)

    def med(xs):
        xs = [x for x in xs if x is not None]
        return round(st.median(xs), 2) if xs else None

    out, md = {}, ["# 参考片汇总", ""]
    for g, its in groups.items():
        moves = {}
        for it in its:
            for k, n in it["moves"].items():
                moves[k] = moves.get(k, 0) + n
        total = sum(moves.values()) or 1
        d = {
            "videos": len(its),
            "seconds": med([i["video"]["seconds"] for i in its]),
            "avg_shot": med([i["pace"]["avg_shot"] for i in its]),
            "first_cut_at": med([i["pace"]["first_cut_at"] for i in its]),
            "cuts_first_3s": med([i["pace"]["cuts_first_3s"] for i in its]),
            "cuts_per_10s": med([i["pace"]["cuts_per_10s"] for i in its]),
            "move_share": {k: round(n / total, 2) for k, n in sorted(moves.items(), key=lambda x: -x[1])},
            "flash_per_video": med([sum(1 for e in i["transitions"]["events"] if e["kind"] == "闪白") for i in its]),
            "cuts_with_hit_ratio": med([i["audio"].get("cuts_with_hit_ratio") for i in its]),
            "lufs": med([i["audio"].get("lufs") for i in its]),
        }
        out[g] = d
        md += [f"## {g}（{d['videos']} 条）",
               f"- 时长中位 {d['seconds']} 秒，平均镜头 {d['avg_shot']} 秒，第一刀 {d['first_cut_at']} 秒，前 3 秒 {d['cuts_first_3s']} 刀，每 10 秒 {d['cuts_per_10s']} 刀",
               "- 镜头运动占比：" + "，".join(f"{k} {int(v * 100)}%" for k, v in d["move_share"].items()),
               f"- 每条闪白 {d['flash_per_video']} 次；切点带音效/重拍的比例 {d['cuts_with_hit_ratio']}；响度 {d['lufs']} LUFS", ""]
    (root / "汇总.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "汇总.md").write_text("\n".join(md), encoding="utf-8")
    return out


def main(argv=None):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise SystemExit("需要 FFmpeg：Mac 上 brew install ffmpeg")
    ap = argparse.ArgumentParser(description="拆片工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze")
    a.add_argument("videos", nargs="+")
    a.add_argument("--out", default="拆片结果")
    s = sub.add_parser("summary")
    s.add_argument("root")
    args = ap.parse_args(argv)
    if args.cmd == "analyze":
        res = []
        for v in args.videos:
            p = Path(v)
            od = Path(args.out) / p.parent.name / p.stem
            r = analyze_one(p, od)
            res.append({"video": str(p), "out": str(od), "shots": r["pace"]["shots"],
                        "avg_shot": r["pace"]["avg_shot"]})
            print(f"拆完 {p.name}：{r['pace']['shots']} 个镜头 → {od}", file=sys.stderr)
        print(json.dumps({"ok": True, "done": res}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"ok": True, "summary": summary(args.root)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
