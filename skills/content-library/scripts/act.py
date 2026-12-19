#!/usr/bin/env python3
"""ReelCrew - one script behind every skill.

The shot library itself (init / scan / split / tag / find / show / use / usage / match / pack ...)
is ClipMind: https://github.com/deanysw/clipmind. This file adds what only an editing crew needs:
check and render a plan.json into a finished video. Every other command is passed to ClipMind.
"""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()


def _find_clipmind():
    """ClipMind lives next to ReelCrew's skills once installed; in a checkout it is fetched into vendor/."""
    cands = [os.environ.get("CLIPMIND_HOME"),
             HERE.parents[2] / "clipmind" / "scripts",
             HERE.parents[3] / "vendor" / "clipmind" / "skills" / "clipmind" / "scripts"]
    for c in cands:
        if c and (Path(c) / "clipmind.py").is_file():
            return str(c)
    print(json.dumps({"ok": False, "stop": "没找到 ClipMind 素材库。在 ReelCrew 文件夹里重新运行 ./install.sh"},
                     ensure_ascii=False))
    sys.exit(2)


sys.path.insert(0, _find_clipmind())
import clipmind as cm  # noqa: E402
from clipmind import (Stop, Lock, now, load, save, library_root, data_dir, index_of, config_of,  # noqa: E402,F401
                      products_of, uses_of, need_ffmpeg, duration, USAGE, RISK)

VERSION = "0.2.0"
SCHEMA = cm.SCHEMA
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reelcrew"
FORMATS = {"9:16": (1080, 1920), "3:4": (1080, 1440), "4:5": (1080, 1350), "1:1": (1080, 1080),
           "16:9": (1920, 1080), "4:3": (1440, 1080)}

PRODUCTS_TEMPLATE = """# 产品识别卡

每个产品写一个 `## 产品名`，下面写场记要看的识别特征，和编导能用的卖点事实。
打标时 product 只能填这里的名字，认不出就填「未识别」。
编导写台词时，参数、价格、数字只能来自这里。

## 示例产品
- 外观：白色方形，正面有圆形指示灯
- 常见动作：手拿、插线、放进包里
- 容易混淆：同色的竞品（侧面没有指示灯）
- 卖点：自带线，不用另带充电线；能直接插墙充电
- 参数：容量 10000mAh，重量 200g
- 适合谁：经常出门、包里东西多的人
"""


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------- plan & render ----------

def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    base = Path(path).resolve().parent
    return plan, base


def check_plan(root, plan, base):
    idx = index_of(root)
    cap = config_of(root)["max_uses"]
    used = uses_of(root)
    errs = []
    try:
        frame_size(plan.get("format"))
    except Stop as e:
        errs.append(str(e))
    voice = None
    if plan.get("voice"):
        vdir = (base / plan["voice"]).resolve()
        man = vdir / "manifest.json"
        if not man.is_file():
            errs.append(f"找不到配音 manifest: {man}")
        else:
            voice = json.loads(man.read_text(encoding="utf-8"))
            voice["dir"] = vdir
    lines = plan.get("lines") or []
    if not lines:
        errs.append("plan 里没有 lines")
    if voice and len(voice["lines"]) != len(lines):
        errs.append(f"配音有 {len(voice['lines'])} 句，plan 有 {len(lines)} 句，要一一对应")
    count = {}
    for i, ln in enumerate(lines, 1):
        if not ln.get("shots"):
            errs.append(f"第 {i} 句没有选镜头")
        if not voice and not ln.get("seconds"):
            errs.append(f"第 {i} 句没有配音，需要写 seconds")
        for sid in ln.get("shots", []):
            s = idx["shots"].get(sid)
            if not s:
                errs.append(f"第 {i} 句: 镜头 {sid} 不存在")
                continue
            if s["status"] != "已打标":
                errs.append(f"第 {i} 句: 镜头 {sid} 还没打标")
            elif s["tags"]["risk_status"] == "画面不可用":
                errs.append(f"第 {i} 句: 镜头 {sid} 标为画面不可用")
            count[sid] = count.get(sid, 0) + 1
            if count[sid] > 1:
                errs.append(f"镜头 {sid} 在同一条视频里用了两次")
            if used.get(sid, 0) >= cap:
                errs.append(f"镜头 {sid} 已用满 {cap} 次")
            if not (root / s["source"]).is_file():
                errs.append(f"镜头 {sid} 的原片不在了: {s['source']}")
    return errs, voice, idx


def cmd_check(a):
    root = library_root(a.library)
    plan, base = load_plan(a.plan)
    errs, voice, _ = check_plan(root, plan, base)
    out({"ok": not errs, "problems": errs, "has_voice": bool(voice)})
    if errs:
        sys.exit(1)


def frame_size(fmt):
    """'9:16' / '3:4' / '1:1' / '16:9' ... or explicit '1080x1440'."""
    fmt = str(fmt or "9:16").strip().lower()
    if fmt in FORMATS:
        return FORMATS[fmt]
    m = re.fullmatch(r"(\d{3,4})x(\d{3,4})", fmt)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        if w % 2 == 0 and h % 2 == 0:
            return w, h
    raise Stop(f"画幅 {fmt} 不认识。可用: {', '.join(FORMATS)}，或写成 1080x1440（偶数）")


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"


def cmd_render(a):
    need_ffmpeg()
    root = library_root(a.library)
    plan, base = load_plan(a.plan)
    errs, voice, idx = check_plan(root, plan, base)
    if errs:
        out({"ok": False, "problems": errs})
        sys.exit(1)
    W, H = frame_size(a.format or plan.get("format"))
    FPS = int(a.fps or plan.get("fps", 30))
    dst = Path(a.out).expanduser().resolve()
    if dst.exists() and not a.overwrite:
        raise Stop(f"{dst} 已存在，换个名字或加 --overwrite")
    dst.parent.mkdir(parents=True, exist_ok=True)
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
          f"setsar=1,format=yuv420p")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        parts, cues, audios, t = [], [], [], 0.0
        for i, ln in enumerate(plan["lines"]):
            if voice:
                vl = voice["lines"][i]
                audio = voice["dir"] / vl["file"]
                dur = duration(audio) + float(plan.get("gap", 0.15))
                audios.append((audio, dur))
            else:
                dur = float(ln["seconds"])
            each = dur / len(ln["shots"])
            for j, sid in enumerate(ln["shots"]):
                s = idx["shots"][sid]
                avail = s["end"] - s["start"]
                take = min(each, avail)
                tpad = each - take
                part = td / f"p{i:03d}_{j:02d}.mp4"
                f = vf + (f",tpad=stop_mode=clone:stop_duration={tpad:.3f}" if tpad > 0.01 else "")
                # -t must be an input option: as an output option it would cut off the freeze padding
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{s['start']:.3f}",
                                "-t", f"{take:.3f}", "-i", str(root / s["source"]), "-an", "-vf", f,
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(part)],
                               check=True, timeout=600)
                parts.append(part)
            cues.append((t, t + dur, ln.get("caption", ln.get("text", ""))))
            t += dur
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
        video = td / "video.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", str(video)], check=True, timeout=600)
        # audio track: voice lines laid end to end, optional bgm underneath
        inputs, filt = [], []
        if audios:
            alst = []
            for k, (aud, dur) in enumerate(audios):
                pad = td / f"a{k:03d}.wav"
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(aud), "-af",
                                f"apad,atrim=0:{dur:.3f}", "-ar", "48000", "-ac", "2", str(pad)],
                               check=True, timeout=120)
                alst.append(pad)
            (td / "alist.txt").write_text("".join(f"file '{p}'\n" for p in alst), encoding="utf-8")
            vo = td / "voice.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i",
                            str(td / "alist.txt"), str(vo)], check=True, timeout=300)
            inputs += ["-i", str(vo)]
        bgm = plan.get("bgm")
        if bgm:
            inputs += ["-stream_loop", "-1", "-i", str((base / bgm).resolve())]
        norm = "" if (voice or {}).get("dry_run") else ",loudnorm=I=-14:TP=-1.5"
        if audios and bgm:
            filt = ["-filter_complex", f"[2:a]volume={plan.get('bgm_volume', 0.12)}[b];[1:a][b]amix=inputs=2:duration=first:normalize=0{norm}[aout]",
                    "-map", "0:v", "-map", "[aout]"]
        elif audios:
            filt = ["-filter_complex", f"[1:a]anull{norm}[aout]", "-map", "0:v", "-map", "[aout]"]
        elif bgm:
            filt = ["-filter_complex", f"[1:a]volume={plan.get('bgm_volume', 0.5)}[aout]", "-map", "0:v", "-map", "[aout]"]
        vfin = []
        if plan.get("captions", True) and any(c[2] for c in cues):
            srt = td / "captions.srt"
            srt.write_text("".join(f"{n}\n{srt_time(s)} --> {srt_time(e)}\n{txt}\n\n"
                                   for n, (s, e, txt) in enumerate(cues, 1) if txt), encoding="utf-8")
            style = plan.get("caption_style", "Fontsize=13,Outline=2,Shadow=0,MarginV=70,Bold=1")
            esc = str(srt).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
            vfin = ["-vf", f"subtitles='{esc}':force_style='{style}'"]
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video)] + inputs + filt
        if not filt:
            cmd += ["-map", "0:v"]
        cmd += vfin + ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                       "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-t", f"{t:.3f}", "-movflags", "+faststart",
                       str(dst)]
        subprocess.run(cmd, check=True, timeout=1800)
    final = duration(dst)
    vdur = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                 "stream=duration", "-of", "csv=p=0", str(dst)],
                                capture_output=True, text=True).stdout.strip() or final)
    if abs(final - t) > 0.5 or abs(vdur - t) > 0.5:
        raise Stop(f"成片时长 {final:.2f}s 与计划 {t:.2f}s 不符，请检查")
    if not a.no_ledger:
        with Lock(root):
            led = load(data_dir(root) / "ledger.json", {"schema": SCHEMA, "uses": []})
            pid = plan.get("title") or Path(a.plan).stem
            done = {(u["shot"], u.get("plan")) for u in led["uses"]}
            for ln in plan["lines"]:
                for sid in ln["shots"]:
                    if (sid, pid) not in done:
                        led["uses"].append({"shot": sid, "video": dst.name, "plan": pid, "at": now()})
                        done.add((sid, pid))
            save(data_dir(root) / "ledger.json", led)
    with Lock(root):
        led = load(data_dir(root) / "ledger.json", {"schema": SCHEMA, "uses": []})
        outs = led.setdefault("renders", [])
        if str(dst.resolve()) not in outs:
            outs.append(str(dst.resolve()))
            save(data_dir(root) / "ledger.json", led)
    out({"ok": True, "video": str(dst), "seconds": round(final, 2), "size": f"{W}x{H}@{FPS}",
         "shots_used": sum(len(l["shots"]) for l in plan["lines"]),
         "ai_shots": sum(1 for l in plan["lines"] for sid in l["shots"] if (idx["shots"][sid]["tags"] or {}).get("ai_generated")),
         "ledger": "未记账（--no-ledger 试片）" if a.no_ledger else "已记账"})




def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = cm._library_first(argv)
    rest = argv[2:] if argv[:1] == ["--library"] else argv[1:] if argv and argv[0].startswith("--library=") else argv
    cmd = next((x for x in rest if not x.startswith("-")), None)
    if cmd not in ("check", "render"):
        if cmd == "init":
            # ReelCrew's product card also carries selling points and specs for the 编导
            try:
                res = cm.run(argv)
            except Stop as e:
                out({"ok": False, "stop": str(e)}); sys.exit(2)
            pm = Path(res["data"]) / "products.md"
            if pm.read_text(encoding="utf-8") == cm.PRODUCTS_TEMPLATE:
                pm.write_text(PRODUCTS_TEMPLATE, encoding="utf-8")
            out(res)
            return
        return cm.main(argv)
    p = argparse.ArgumentParser(prog="act.py", description="ReelCrew: check / render a plan (other commands: ClipMind)")
    p.add_argument("--library")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("check"); s.add_argument("plan")
    s = sub.add_parser("render"); s.add_argument("plan"); s.add_argument("--out", required=True)
    s.add_argument("--overwrite", action="store_true"); s.add_argument("--no-ledger", action="store_true")
    s.add_argument("--format", help="画幅：9:16（默认）3:4 4:5 1:1 16:9 4:3，或 1080x1440"); s.add_argument("--fps", type=int)
    a = p.parse_args(argv)
    try:
        globals()["cmd_" + a.cmd](a)
    except Stop as e:
        out({"ok": False, "stop": str(e)})
        sys.exit(2)
    except subprocess.CalledProcessError as e:
        out({"ok": False, "stop": f"FFmpeg 出错: {e}"})
        sys.exit(3)


if __name__ == "__main__":
    main()
