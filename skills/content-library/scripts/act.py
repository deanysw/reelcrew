#!/usr/bin/env python3
"""ReelCrew - one script behind every skill.

The shot library itself (init / scan / split / tag / find / show / use / usage / match / pack ...)
is ClipMind: https://github.com/deanysw/clipmind. This file adds what only an editing crew needs:
check and render a plan.json into a finished video. Every other command is passed to ClipMind.
"""
import argparse, json, math, os, re, shutil, subprocess, sys, tempfile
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
    print(json.dumps({"ok": False, "stop": "没找到 ClipMind 素材库（ReelCrew 用它管素材）。",
                      "explain": "没找到 ClipMind 素材库（ReelCrew 用它管素材）。",
                      "fix": "在 ReelCrew 文件夹里重新运行 ./install.sh，它会自动下载 ClipMind"}, ensure_ascii=False))
    sys.exit(2)


sys.path.insert(0, _find_clipmind())
import clipmind as cm  # noqa: E402
from clipmind import (Stop, Lock, now, load, save, library_root, data_dir, index_of, config_of,  # noqa: E402,F401
                      products_of, uses_of, need_ffmpeg, duration, USAGE, RISK)

cm.PROG = "act.py"  # ClipMind's hints name the command the user actually runs
VERSION = "0.2.1"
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


AGENT_NOTE = """# 这是 ReelCrew 素材库

1. 开工前先运行 `python3 "{act}" next`，看现在到哪一步。
2. 照返回里的 say 用大白话跟用户说，有 ask 就只问那一个问题，有 do 就替用户做。
3. 返回里有 warnings 时，先把它告诉用户，再做下一步。
"""


def out(obj):
    print(json.dumps(cm.hint_all(obj), ensure_ascii=False, indent=2))


# ---------- captions: a font that has Chinese, and line breaks libass won't make ----------

FONT_CANDIDATES = [  # (file, family) — first one present wins
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", "Hiragino Sans GB"),
    ("/System/Library/Fonts/STHeiti Medium.ttc", "Heiti SC"),
    ("/System/Library/Fonts/STHeiti Light.ttc", "Heiti SC"),
    ("/Library/Fonts/Arial Unicode.ttf", "Arial Unicode MS"),
    ("C:/Windows/Fonts/msyh.ttc", "Microsoft YaHei"),
    ("C:/Windows/Fonts/simhei.ttf", "SimHei"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "Noto Sans CJK SC"),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "Noto Sans CJK SC"),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "Noto Sans CJK SC"),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "WenQuanYi Zen Hei"),
    ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", "WenQuanYi Micro Hei"),
]


def caption_font(plan):
    """(font file, family). A static FFmpeg has no font lookup of its own, so without this Chinese shows as boxes.
    Override with plan caption_font + caption_fontfile, or env REELCREW_FONT=<file>|<family>."""
    if plan.get("caption_fontfile") and plan.get("caption_font"):
        return str(Path(plan["caption_fontfile"]).expanduser()), plan["caption_font"]
    env = os.environ.get("REELCREW_FONT", "")
    if "|" in env:
        fp, fam = env.split("|", 1)
        if Path(fp).expanduser().is_file():
            return str(Path(fp).expanduser()), fam
    for fp, fam in FONT_CANDIDATES:
        if Path(fp).is_file():
            return fp, fam
    if shutil.which("fc-match"):
        r = subprocess.run(["fc-match", "-f", "%{file}|%{family}", "sans:lang=zh-cn"], capture_output=True, text=True)
        fp, _, fam = r.stdout.partition("|")
        if fp and Path(fp).is_file() and fam:
            return fp, fam.split(",")[0]
    return None, None


def _tokens(text):
    """Break units: an English word stays whole, Chinese breaks between characters, punctuation sticks left."""
    toks = []
    for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9'%.,:+\-/$]*|\s+|.", text):
        t = m.group()
        if toks and t in "，。！？、；：”’）》,.!?;:)" and not t.isspace():
            toks[-1] += t
        else:
            toks.append(t)
    return toks


def _width(t):
    return sum(0.3 if c.isspace() else 0.58 if ord(c) < 0x2E80 else 1.0 for c in t)


AFTER_OK = set("的了着过吗呢吧啊呀个，。！？、；：,.!?;:")       # a line may end after these
BEFORE_OK = ("和", "跟", "与", "把", "被", "让", "给", "从", "就", "都", "也", "还", "又", "才", "但", "而", "所以",
             "因为", "如果", "只要", "一个", "这个", "那个", "不用", "不会", "可以", "直接")  # ... or start with these


# Words a caption should never be cut inside. Extend per project with plan "caption_words": [...].
KEEP_WORDS = ("充电器", "充电宝", "充电线", "数据线", "插头", "插座", "手机", "手表", "耳机", "电脑", "平板", "电池",
              "一整天", "出门", "出差", "旅行", "随身", "背包", "包里", "桌面", "车里", "同时", "一起", "直接", "不用",
              "再也", "其实", "真的", "终于", "所有", "每天", "每次", "几分钟", "小时", "快充", "无线", "磁吸", "便携")
_EXTRA_WORDS = []


def _inside_word(toks, j):
    left = "".join(toks[max(0, j - 3):j])
    right = "".join(toks[j:j + 3])
    try:
        import jieba  # optional: real word segmentation when installed
        pos, acc = len(left), 0
        for w in jieba.lcut(left + right):
            if acc < pos < acc + len(w) and len(w) > 1:
                return True
            acc += len(w)
        return False
    except ImportError:
        pass
    for w in KEEP_WORDS + tuple(_EXTRA_WORDS):
        for cut in range(1, len(w)):
            if left.endswith(w[:cut]) and right.startswith(w[cut:]):
                return True
    return False


def _break_score(toks, j):
    """How good it is to break between toks[j-1] and toks[j] (no dictionary, so prefer function words)."""
    if _inside_word(toks, j):
        return -5
    prev, nxt = toks[j - 1].rstrip(), "".join(toks[j:j + 2]).lstrip()
    if not prev or not nxt:
        return 3
    if toks[j - 1][-1:].isspace() or toks[j][:1].isspace():
        return 3  # between English words
    if prev[-1] in AFTER_OK:
        return 3
    if nxt.startswith(BEFORE_OK):
        return 2
    if ord(prev[-1]) < 0x2E80 or ord(nxt[0]) < 0x2E80:
        return 1  # between Chinese and a Latin word or number
    return 0


def _split_phrase(toks, room):
    """Split one too-wide phrase into balanced lines, nudging each cut to the nearest natural pause."""
    total = _width("".join(toks))
    n = math.ceil(total / room)
    out, start = [], 0
    for k in range(1, n):
        target = total * k / n
        best, acc = None, 0.0
        for j in range(1, len(toks)):
            acc = _width("".join(toks[:j]))
            if j <= start or _width("".join(toks[start:j])) > room:
                continue
            dist = abs(acc - target)
            if dist > 3:
                continue
            key = (_break_score(toks, j), -dist)
            if best is None or key > best[0]:
                best = (key, j)
        j = best[1] if best else max(start + 1, min(len(toks) - 1, round(len(toks) * k / n)))
        out.append("".join(toks[start:j]))
        start = j
    out.append("".join(toks[start:]))
    return [[x] for x in out]


def wrap_caption(text, W, H, fontsize):
    """libass wraps only at spaces, so a long Chinese line runs off the frame. Break it into balanced lines."""
    glyph = fontsize * H / 288           # SRT is laid out on a 288-high canvas, scaled to the video height
    room = (W - 2 * W * 10 / 384) / glyph * 0.92
    if _width(text) <= room:
        return text
    # phrases end at punctuation; pack whole phrases per line, split a phrase only when it alone is too wide
    phrases, cur = [], []
    for t in _tokens(text):
        cur.append(t)
        if t.rstrip()[-1:] in "，。！？、；：,.!?;:":
            phrases.append(cur); cur = []
    if cur:
        phrases.append(cur)
    lines, line = [], []
    for ph in phrases:
        if line and _width("".join(line + ph)) > room:
            lines.append(line); line = []
        if _width("".join(ph)) > room:
            for chunk in _split_phrase(line + ph, room):
                lines.append(chunk)
            line = lines.pop()  # the last piece can still take the next phrase
        else:
            line += ph
    if line:
        lines.append(line)
    lines = ["".join(l).strip() for l in lines]
    return "\n".join(l for l in lines if l)


# ---------- plan & render ----------

def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    base = Path(path).resolve().parent
    return plan, base


def shot_ref(x):
    """A plan shot is an id, or {"id", "in", "out"} to use only part of it (seconds from the shot's own start)."""
    if isinstance(x, dict):
        return x.get("id"), x.get("in"), x.get("out")
    return x, None, None


def shot_window(s, cin, cout):
    """Absolute (start, end) in the source for a shot, optionally trimmed to in/out."""
    a = s["start"] + float(cin or 0)
    b = s["start"] + float(cout) if cout is not None else s["end"]
    return a, min(b, s["end"])


def missing_of(ln):
    """A line marked as still missing footage: {"missing": "画面描述"} (shots may be empty)."""
    return ln.get("missing") if isinstance(ln.get("missing"), str) and ln.get("missing").strip() else None


def check_plan(root, plan, base, warns=None):
    """Problems that stop a render go in the returned list; things worth telling the user go in `warns`."""
    warns = [] if warns is None else warns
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
        trial = vdir.with_name(vdir.name + "-试配") / "manifest.json"
        if not man.is_file() and trial.is_file():
            vdir, man = trial.parent, trial  # 还没正式配音：先用试配（静音占位）出试片
        if not man.is_file():
            errs.append(f"找不到配音 manifest: {man}")
        else:
            voice = json.loads(man.read_text(encoding="utf-8"))
            voice["dir"] = vdir
    lines = plan.get("lines") or []
    if not isinstance(lines, list) or not all(isinstance(x, dict) for x in lines):
        return ["plan 的 lines 要写成列表，每句一个 {\"text\": ..., \"shots\": [...]}（格式见 script-match/plan-format.md）"], voice, idx
    if not lines:
        errs.append("plan 里没有 lines")
    if voice and len(voice["lines"]) != len(lines):
        errs.append(f"配音有 {len(voice['lines'])} 句，plan 有 {len(lines)} 句，要一一对应")
    count = {}
    for i, ln in enumerate(lines, 1):
        if "missing" in ln and not missing_of(ln) and ln.get("missing") not in (None, "", False):
            errs.append(f"第 {i} 句: missing 要写成一句话，说明缺什么画面，例如 \"missing\": \"手拿产品走在雪地里\"")
            continue
        if ln.get("shots") is not None and not isinstance(ln.get("shots"), list):
            errs.append(f"第 {i} 句: shots 要写成列表，例如 \"shots\": [\"镜头id\"]，缺镜头就删掉 shots、写 missing")
            continue
        if not ln.get("shots") and not missing_of(ln):
            errs.append(f"第 {i} 句没有选镜头（真的没有合适的，就写 \"missing\": \"缺什么画面\"）")
        if not voice and not ln.get("seconds"):
            errs.append(f"第 {i} 句没有配音，需要写 seconds")
        if missing_of(ln):
            continue  # 缺镜头的句子出字卡，不用镜头
        if voice and i <= len(voice["lines"]) and (voice["dir"] / voice["lines"][i - 1]["file"]).is_file():
            line_dur = duration(voice["dir"] / voice["lines"][i - 1]["file"]) + float(plan.get("gap", 0.15))
        else:
            line_dur = float(ln.get("seconds") or 0)
        each = line_dur / max(1, len(ln["shots"]))
        for ref in ln.get("shots", []):
            sid, cin, cout = shot_ref(ref)
            s = idx["shots"].get(sid)
            if not s:
                errs.append(f"第 {i} 句: 镜头 {sid} 不存在")
                continue
            length = s["end"] - s["start"]
            try:
                win = shot_window(s, cin, cout)
                short = each - (win[1] - win[0])
            except (TypeError, ValueError):
                short = 0  # bad in/out is reported below
            if short > 0.5:
                warns.append({"kind": "freeze", "line": i, "shot": sid,
                              "say": f"第 {i} 句台词要 {each:.1f} 秒，镜头 {sid} 只有 {win[1] - win[0]:.1f} 秒，"
                                     f"画面会定格 {short:.1f} 秒",
                              "do": "这句再加一个镜头，或换一个更长的镜头"})
            if cin is not None or cout is not None:
                try:
                    a0, b0 = float(cin or 0), float(cout) if cout is not None else length
                except (TypeError, ValueError):
                    a0, b0 = -1, -1
                if not (0 <= a0 < b0 <= length + 0.05) or b0 - a0 < 0.3:
                    errs.append(f"第 {i} 句: 镜头 {sid} 的入出点 in={cin} out={cout} 不对（镜头长 {length:.2f} 秒，至少用 0.3 秒）")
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
    warns = []
    errs, voice, _ = check_plan(root, plan, base, warns)
    out({"ok": not errs, "problems": errs, "warnings": warns, "has_voice": bool(voice)})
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
    plan_warns = []
    errs, voice, idx = check_plan(root, plan, base, plan_warns)
    if errs:
        out({"ok": False, "problems": errs})
        sys.exit(1)
    W, H = frame_size(a.format or plan.get("format"))
    FPS = int(a.fps or plan.get("fps", 30))
    dst = Path(a.out).expanduser().resolve()
    if dst.exists() and not a.overwrite:
        raise Stop(f"{dst} 已存在，换个名字或加 --overwrite")
    dst.parent.mkdir(parents=True, exist_ok=True)
    pid = plan.get("title") or Path(a.plan).stem
    # marker: if anything below breaks, `next` tells the user this output was never booked
    pending = data_dir(root) / "render-pending.json"
    save(pending, {"video": str(dst), "plan": pid, "plan_file": str(Path(a.plan).resolve()), "at": now()})
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
          f"setsar=1,format=yuv420p")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        parts, cues, audios, gaps, t = [], [], [], [], 0.0
        font_warning, family = None, None
        for i, ln in enumerate(plan["lines"]):
            if voice:
                vl = voice["lines"][i]
                audio = voice["dir"] / vl["file"]
                dur = duration(audio) + float(plan.get("gap", 0.15))
                audios.append((audio, dur))
            else:
                dur = float(ln["seconds"])
            miss = missing_of(ln)
            if miss:
                # 缺镜头：先出一张深色字卡占位，字幕标出缺什么，成片能看节奏，补拍后换掉
                part = td / f"p{i:03d}_00.mp4"
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                                f"color=c=0x1f2937:s={W}x{H}:r={FPS}:d={dur:.3f}", "-vf", "format=yuv420p",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(part)],
                               check=True, timeout=120)
                parts.append(part)
                gaps.append({"line": i, "text": ln.get("text", ""), "missing": miss})
                cues.append((t, t + dur, f"【待补拍】{miss}"))
                t += dur
                continue
            each = dur / len(ln["shots"])
            for j, ref in enumerate(ln["shots"]):
                sid, cin, cout = shot_ref(ref)
                s = idx["shots"][sid]
                start, end = shot_window(s, cin, cout)
                take = min(each, end - start)
                tpad = each - take
                part = td / f"p{i:03d}_{j:02d}.mp4"
                f = vf + (f",tpad=stop_mode=clone:stop_duration={tpad:.3f}" if tpad > 0.01 else "")
                # -t must be an input option: as an output option it would cut off the freeze padding
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}",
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
            style = plan.get("caption_style", "Fontsize=13,Outline=2,Shadow=0,MarginV=70,Bold=1")
            fs = float((re.search(r"Fontsize=([0-9.]+)", style) or [0, 16])[1])
            _EXTRA_WORDS[:] = [w for w in plan.get("caption_words", []) if isinstance(w, str)]
            srt.write_text("".join(f"{n}\n{srt_time(s)} --> {srt_time(e)}\n{wrap_caption(txt, W, H, fs)}\n\n"
                                   for n, (s, e, txt) in enumerate(cues, 1) if txt), encoding="utf-8")
            def esc(x):
                return str(x).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
            fontfile, family = caption_font(plan)
            extra_font = ""
            if fontfile:
                fdir = td / "fonts"
                fdir.mkdir()
                shutil.copyfile(fontfile, fdir / ("caption" + Path(fontfile).suffix))
                extra_font = f":fontsdir='{esc(fdir)}'"
                if "Fontname=" not in style:
                    style = f"Fontname={family}," + style
            elif any(ord(c) > 0x2E80 for c in "".join(c[2] for c in cues)):
                font_warning = "没找到中文字体，字幕可能显示成方块。在 plan 里写 caption_font 和 caption_fontfile 指定一个"
            vfin = ["-vf", f"subtitles='{esc(srt)}':force_style='{style}'{extra_font}"]
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video)] + inputs + filt
        if not filt:
            cmd += ["-map", "0:v"]
        cmd += vfin + ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                       "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-t", f"{t:.3f}", "-movflags", "+faststart",
                       str(dst)]
        subprocess.run(cmd, check=True, timeout=1800)
    final = duration(dst)
    vdur = cm.stream_duration(dst) or final
    if abs(final - t) > 0.5 or abs(vdur - t) > 0.5:
        raise Stop(f"成片时长 {final:.2f}s 与计划 {t:.2f}s 不符，请检查")
    shoot_list = None
    if gaps:
        shoot_list = dst.with_name(dst.stem + "-补拍清单.md")
        shoot_list.write_text(f"# 补拍清单：{plan.get('title') or Path(a.plan).stem}\n\n| 句子 | 台词 | 缺什么画面 |\n|---|---|---|\n"
                              + "".join(f"| 第 {g['line'] + 1} 句 | {g['text']} | {g['missing']} |\n" for g in gaps),
                              encoding="utf-8")
    final_cut = not a.no_ledger and not gaps  # 有缺镜头的只是样片，不记账、不算成片
    if final_cut:
        with Lock(root):
            led = load(data_dir(root) / "ledger.json", {"schema": SCHEMA, "uses": []})
            done = {(u["shot"], u.get("plan")) for u in led["uses"]}
            for ln in plan["lines"]:
                for sid in (shot_ref(r)[0] for r in ln.get("shots", [])):
                    if (sid, pid) not in done:
                        led["uses"].append({"shot": sid, "video": dst.name, "plan": pid, "at": now()})
                        done.add((sid, pid))
            save(data_dir(root) / "ledger.json", led)
    with Lock(root):
        led = load(data_dir(root) / "ledger.json", {"schema": SCHEMA, "uses": []})
        outs = led.setdefault("renders", [])          # every output, so it is never scanned as footage
        finals = led.setdefault("finals", [])         # only real cuts count as 成片
        if str(dst.resolve()) not in outs:
            outs.append(str(dst.resolve()))
        if not final_cut:  # a trial cut: next moves on to "make the real one" instead of asking for a trial again
            led.setdefault("trials", {})[pid] = str(dst.resolve())
        # one plan in several sizes (9:16 + 3:4) is one video, so each entry remembers its plan
        if final_cut and str(dst.resolve()) not in [x if isinstance(x, str) else x.get("video") for x in finals]:
            finals.append({"video": str(dst.resolve()), "plan": pid, "size": f"{W}x{H}"})
        save(data_dir(root) / "ledger.json", led)
    pending.unlink(missing_ok=True)
    out({"ok": True, "video": str(dst), "seconds": round(final, 2), "size": f"{W}x{H}@{FPS}",
         "shots_used": sum(len(l.get("shots") or []) for l in plan["lines"] if not missing_of(l)),
         "ai_shots": sum(1 for l in plan["lines"] if not missing_of(l) for r in l.get("shots") or []
                         if (idx["shots"][shot_ref(r)[0]]["tags"] or {}).get("ai_generated")),
         "missing_lines": len(gaps), "shoot_list": str(shoot_list) if shoot_list else None,
         "font": family if plan.get("captions", True) and cues else None,
         "warnings": [w["say"] for w in plan_warns] + [w for w in [font_warning] if w],
         "ledger": "已记账" if final_cut else ("未记账（有缺镜头，这是样片）" if gaps else "未记账（--no-ledger 试片）")})




def cmd_doctor(a):
    checks = cm.cmd_doctor(a)
    checks["keys"] = {
        "elevenlabs": "已配置" if os.environ.get("ELEVENLABS_API_KEY") or (CONF_DIR / "elevenlabs.key").is_file()
        else "没有（配音时会问你；也可用免费系统声音）",
        "seedance": "已配置" if os.environ.get("ARK_API_KEY") or (CONF_DIR / "seedance.key").is_file()
        else "没有（生成 AI 镜头时会问你；也可用 MCP 或手动导入）"}
    out(checks)


def _ident(x):
    return x


def _step(stage, say, do=None, ask=None, why=None, **extra):
    d = {"stage": stage, "say": say}
    if ask:
        d["ask"] = ask
    if do:
        d["do"] = do
    if why:
        d["why"] = why
    d.update(extra)
    return d


def _files_under(root, pattern):
    for f in sorted(root.rglob(pattern)):
        rel = f.relative_to(root)
        if not any(x.startswith(".") for x in rel.parts):
            yield f


def cmd_next(a):
    """制片：看一眼现在的情况，用大白话说下一步该做什么。一次只给一步；要先告诉用户的事放在 warnings。"""
    step = _next_step(a)
    warns = _warnings(a)
    step["warnings"] = warns
    if warns:
        step["say_first"] = "开始下一步之前，先跟你说 " + str(len(warns)) + " 件事：" + "；".join(w["say"] for w in warns)
    out(step)


def _finals_count(led):
    """成片按脚本算：同一份 plan 出 9:16 和 3:4 两个尺寸，还是一条成片。"""
    plans = {(x.get("plan") or x.get("video")) if isinstance(x, dict) else x for x in led.get("finals", [])}
    return len(plans), len(led.get("finals", []))


VOICE_STATUS = CONF_DIR / "voice-status.json"   # voice.py writes the ElevenLabs balance here after each paid run
LOW_VOICE_CHARS = 2000


def _warnings(a):
    """Things the user should hear about before the next step, whatever that step is."""
    w = []
    try:
        root = library_root(a.library)
    except Stop:
        return w
    d = data_dir(root)
    pend = load(d / "render-pending.json", None)
    if pend:
        w.append({"kind": "render_not_booked",
                  "say": f"上次出片（{Path(pend['video']).name}）中途出错，没有登记：补拍清单、素材使用记录都没写",
                  "do": f"重跑 act.py render \"{pend.get('plan_file', '')}\" --out \"{pend['video']}\" --overwrite"})
    led = load(d / "ledger.json", {"uses": []})
    booked = {u.get("plan") for u in led.get("uses", [])}
    idx = None
    for pf in _files_under(root, "plan*.json"):
        plan = load(pf, {})
        pid = plan.get("title") or pf.stem
        if pid in booked:
            continue
        lines = plan.get("lines", []) if isinstance(plan.get("lines"), list) else []
        gaps = [ln.get("missing") for ln in lines if isinstance(ln.get("missing"), str) and ln["missing"].strip()]
        if gaps:
            w.append({"kind": "missing_shots", "plan": pf.name,
                      "say": f"{pf.name} 有 {len(gaps)} 句缺镜头（{'；'.join(gaps[:3])}），出片会先放字卡，并生成补拍清单",
                      "do": "场景、氛围类交给 AI 摄影师补；产品特写只能补拍"})
        idx = idx or index_of(root)
        ids = [shot_ref(r)[0] for ln in lines for r in (ln.get("shots") or [])]
        tags = [(idx["shots"].get(i) or {}).get("tags") or {} for i in ids]
        if any(t.get("ai_generated") for t in tags) and any(not t.get("ai_generated") for t in tags):
            w.append({"kind": "ai_color", "plan": pf.name,
                      "say": f"{pf.name} 里 AI 镜头和实拍混用：AI 画面里如果出现产品，颜色、外形要和实拍一致",
                      "do": "出片后看一遍 AI 镜头；产品对不上就换镜头，或在 AI 镜头里不出现产品"})
    vs = load(VOICE_STATUS, None)
    if vs and isinstance(vs.get("left"), (int, float)) and vs["left"] < LOW_VOICE_CHARS:
        w.append({"kind": "voice_balance", "say": f"ElevenLabs 配音余额只剩 {int(vs['left'])} 字符（{vs.get('at', '')[:10]} 查的）",
                  "do": "充值，或这次先用 --provider system 免费系统声音"})
    return w


def _next_step(a):
    out = _ident  # noqa: F841  every branch below returns its step instead of printing it
    keys = {"elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY") or (CONF_DIR / "elevenlabs.key").is_file()),
            "seedance": bool(os.environ.get("ARK_API_KEY") or (CONF_DIR / "seedance.key").is_file())}
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return out(_step("setup", "先装一下视频处理工具 FFmpeg，我来装，大概一两分钟（没有 Homebrew 也行，会直接下载免安装版）。",
                         do="act.py setup", why="切镜头、剪片都要用它"))
    try:
        root = library_root(a.library)
    except Stop as e:
        return out(_step("init", "我们先定一个放素材的文件夹，以后拍的视频都丢进去就行。",
                         ask="你的视频素材放在哪个文件夹？（本机、移动硬盘、NAS 都可以；还没有就新建一个空文件夹）",
                         do="act.py init \"<文件夹>\"", detail=str(e)))
    d = data_dir(root)
    if products_of(root) in ([], ["示例产品"]):
        return out(_step("products", "素材库建好了。现在告诉我你卖的是什么，场记才能认出画面里的产品。",
                         ask="你的产品叫什么？长什么样（颜色、形状、有什么明显特征）？主要卖点是哪几个？",
                         do=f"把回答写进 {d / 'products.md'}（替换「示例产品」那一段）"))
    idx = index_of(root)
    videos = list(cm.walk_videos(root))
    if not videos and not idx["shots"]:
        return out(_step("footage", f"素材库还是空的。把拍好的视频（手机原片就行）放进 {root} 里，告诉我一声。",
                         ask="视频放进去了吗？"))
    new = [n["path"] for n in cm.discover(root, idx)[0]]  # 按内容判断：重复的、挪了位置的都不算新
    if new:
        return out(_step("split", f"有 {len(new)} 条新视频还没拆成镜头，我让剪辑助理处理。",
                         do="act.py split --all-new", skill="shot-split", new=new[:10]))
    untagged = [s for s in idx["shots"].values() if s["status"] == "待打标"]
    if untagged:
        return out(_step("tag", f"有 {len(untagged)} 个镜头还没记录，我让场记一个个看完写好。",
                         do="act.py pending → 看预览图写标签 → act.py tag", skill="shot-tag"))
    tagged = [s for s in idx["shots"].values() if s["status"] == "已打标"]
    usable = [s for s in tagged if (s.get("tags") or {}).get("risk_status") == "可直接使用"]
    scripts = [f for f in _files_under(root, "*.txt") if f.parent.name == "脚本"]
    if not scripts:
        return out(_step("script", f"素材都理好了（{len(tagged)} 个镜头，{len(usable)} 个能直接用）。下一步写脚本。",
                         ask="这条视频想突出哪个卖点？",
                         then_ask=["有想参考的爆款视频链接吗？（没有也行）", "发哪个平台？（不确定就先按抖音/TikTok 竖屏做）"],
                         skill="script-write"))
    voiced = {f.parent.name.removesuffix("-试配") for f in _files_under(root, "manifest.json")}
    todo_voice = [f for f in scripts if f.stem not in voiced]
    plans = list(_files_under(root, "plan*.json"))
    if not (set(f.stem for f in scripts) & voiced) and not plans:  # 一版都还没配音，才停在配音这步
        pick = todo_voice[-1]
        tip = "用 ElevenLabs 配（你已经配好 Key）" if keys["elevenlabs"] else \
            "还没有配音 Key：可以先用免费的系统声音试听，满意再换 ElevenLabs"
        return out(_step("voice", f"脚本写好了（{len(scripts)} 版）。挑一版来配音，{tip}。",
                         ask="用哪一版脚本？" if len(todo_voice) > 1 else None,
                         do=f"voice.py make \"{pick}\" --dry-run 先试，再正式配",
                         skill="voiceover", scripts=[f.name for f in todo_voice]))
    if not plans:
        return out(_step("match", "配音好了，我让分镜师给每句台词挑镜头。", skill="script-match"))
    led = load(d / "ledger.json", {"uses": []})
    done_plans = {u.get("plan") for u in led.get("uses", [])}
    todo = [p for p in plans if (load(p, {}).get("title") or p.stem) not in done_plans]
    if todo:
        plan = load(todo[0], {})
        gaps = [ln.get("missing") for ln in plan.get("lines", []) if isinstance(ln.get("missing"), str) and ln["missing"].strip()]
        extra = {"note": f"分镜里有 {len(gaps)} 句缺镜头（{'；'.join(gaps[:3])}）：会先出字卡占位并生成补拍清单；"
                         "场景类可以交给 ai-shot，产品特写只能补拍"} if gaps else {}
        pid = plan.get("title") or todo[0].stem
        fmt = plan.get("format")
        trial = (led.get("trials") or {}).get(pid)
        if trial and Path(trial).is_file():
            if gaps:
                return out(_step("reshoot", f"试片出过了（{Path(trial).name}），还有 {len(gaps)} 句缺镜头在用字卡占位。"
                                 "补拍或让 AI 摄影师补上之后，改 plan 再出正式版。",
                                 ask="缺的镜头打算补拍，还是先交给 AI 摄影师试试？", shoot_list=str(Path(trial).with_name(
                                     Path(trial).stem + "-补拍清单.md")), skill="ai-shot", **extra))
            return out(_step("final", f"试片出过了（{Path(trial).name}）。你看过没问题，我就出正式版（会记下用了哪些镜头）。",
                             ask="试片看过了吗？可以出正式版吗？",
                             do=f"act.py render \"{todo[0]}\" --out 成片/{pid}" + (f"-{fmt.replace(':', 'x')}" if fmt else "")
                                + ".mp4", skill="auto-edit", trial=trial))
        ask = None if fmt else "发哪个平台？（抖音/TikTok 竖屏 9:16，小红书 3:4，B 站/YouTube 横屏 16:9）"
        return out(_step("edit", "镜头配好了，可以出片了。先出一版试片给你看" + (f"（{fmt}）" if fmt else "") + "。",
                         ask=ask,
                         do=f"act.py check \"{todo[0]}\" → act.py render \"{todo[0]}\" --out 成片/{pid}-试片.mp4 --no-ledger",
                         skill="auto-edit", **extra))
    n_final, n_files = _finals_count(led)
    sizes = f"（{n_files} 个尺寸文件）" if n_files > n_final else ""
    return out(_step("done", f"这一轮都做完了：{n_final} 条成片{sizes}。想做下一条，就写新脚本；拍了新素材，丢进素材库再叫我。",
                     ask="接下来想做什么？", fresh=sum(1 for s in tagged if uses_of(root).get(s["id"], 0) == 0)))



def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = cm._library_first(argv)
    rest = argv[2:] if argv[:1] == ["--library"] else argv[1:] if argv and argv[0].startswith("--library=") else argv
    cmd = next((x for x in rest if not x.startswith("-")), None)
    if cmd not in ("check", "render", "doctor", "next"):
        if cmd == "init":
            # ReelCrew's product card also carries selling points and specs for the 编导
            try:
                res = cm.run(argv)
            except Stop as e:
                out(cm.stop_report(e)); sys.exit(2)
            pm = Path(res["data"]) / "products.md"
            if pm.read_text(encoding="utf-8") == cm.PRODUCTS_TEMPLATE:
                pm.write_text(PRODUCTS_TEMPLATE, encoding="utf-8")
            # any AI agent opened in this folder reads one of these first, even if the producer skill never triggers
            lib = Path(res["data"]).parent
            for name in ("AGENTS.md", "CLAUDE.md"):
                if not (lib / name).exists():
                    (lib / name).write_text(AGENT_NOTE.format(act=HERE), encoding="utf-8")
            out(res)
            return
        return cm.main(argv)
    p = argparse.ArgumentParser(prog="act.py", description="ReelCrew: doctor / next / check / render (other commands: ClipMind)")
    p.add_argument("--library")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("next", help="制片：看现在的情况，说下一步")
    s = sub.add_parser("check"); s.add_argument("plan")
    s = sub.add_parser("render"); s.add_argument("plan"); s.add_argument("--out", required=True)
    s.add_argument("--overwrite", action="store_true"); s.add_argument("--no-ledger", action="store_true")
    s.add_argument("--format", help="画幅：9:16（默认）3:4 4:5 1:1 16:9 4:3，或 1080x1440"); s.add_argument("--fps", type=int)
    a = p.parse_args(argv)
    try:
        globals()["cmd_" + a.cmd](a)
    except Stop as e:
        out(cm.stop_report(e))
        sys.exit(2)
    except subprocess.CalledProcessError as e:
        out(cm.ffmpeg_failed(e))
        sys.exit(3)


if __name__ == "__main__":
    main()
