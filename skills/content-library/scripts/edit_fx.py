"""剪辑手法（0.5.0 起）：变速补时长、裁切与推拉、闪白转场、开头大字、背景音乐自动让位、音效。

全部默认关闭：plan 里不写这些字段，出片和 0.4.0 完全一样。新手模板以后只是把这些字段预先填好。
每个效果实际怎么用的，都会写进成片档案的 timeline.json（speed / crop / motion / transition / overlays / audio）。
只用 Python 标准库和 FFmpeg。
"""
import json
import math
import subprocess
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[2] / "auto-edit" / "templates"

PLAN_KEYS = ("fit", "motion", "transition", "hook_title", "bgm_duck", "sfx", "_template",
             "caption_mode", "caption_color", "pulse", "look", "layout")   # 进版本号：改了就要重新确认试片
SHOT_KEYS = ("crop", "motion", "transition", "speed")
MOTIONS = {"push": (1.0, 1.1), "pull": (1.1, 1.0), "punch": (1.12, 1.12)}
SOUNDS = ("whoosh", "pop", "click", "ding")
SOUND_LEAD = {"whoosh": 0.25}     # 嗖声在切点前开始，切点时最响
MIN_SLOW = 0.7                    # fit=slow 最多慢到 0.7 倍，再慢就定格补
DUCK = {"to": 0.35, "attack": 0.015, "release": 0.35}


# ---------- 模板 ----------
def template_list():
    out = []
    for p in sorted(TEMPLATES.glob("*.json")):
        try:
            t = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": p.stem, "name": t.get("name"), "version": t.get("version"), "for": t.get("for")})
        except ValueError:
            continue
    return out


def apply_template(plan):
    """plan 里写 "template": "<id>"：模板里的剪辑手法当缺省值，plan 自己写了的以 plan 为准。
    开头大字的文字由 plan 给（"hook_title": "文字" 或 {"text": ...}），样式和秒数来自模板。"""
    ht = plan.get("hook_title")
    if isinstance(ht, str):
        plan = dict(plan, hook_title={"text": ht})
    tid = plan.get("template")
    if not tid:
        return plan
    p = TEMPLATES / f"{tid}.json"
    if not p.is_file():
        return dict(plan, _template_error=f"找不到模板 {tid}。现有模板：" + "、".join(t["id"] for t in template_list()))
    tpl = json.loads(p.read_text(encoding="utf-8"))
    merged = dict(plan)
    for k, v in (tpl.get("plan") or {}).items():
        if k == "hook_title":
            user = merged.get("hook_title")
            if isinstance(user, dict) and user.get("text"):
                merged[k] = {**v, **user}
            continue
        merged.setdefault(k, v)
    merged["_template"] = {"id": tid, "version": tpl.get("version"), "roles": tpl.get("roles") or {}}
    return merged


def template_of(plan):
    t = plan.get("_template")
    return {"id": t["id"], "version": t["version"]} if t else None


def _role_rule(plan, ln):
    return ((plan.get("_template") or {}).get("roles") or {}).get((ln or {}).get("role")) or {}


# ---------- 检查 ----------
def problems(plan, n_lines):
    errs = [plan["_template_error"]] if plan.get("_template_error") else []
    fit = plan.get("fit")
    if fit not in (None, "freeze", "slow"):
        errs.append('fit 只能是 "freeze"（镜头不够长就定格，默认）或 "slow"（先放慢，最多到 0.7 倍，还不够再定格）')
    if plan.get("motion") not in (None, "none", *MOTIONS):
        errs.append('motion 只能是 "push"（慢慢推近）、"pull"（慢慢拉远）、"punch"（直接放大）或 "none"')
    tr = plan.get("transition")
    if tr not in (None, "none", "flash-lines", "dip"):
        errs.append('transition 只能是 "flash-lines"（每句开头闪白一下）、"dip"（每次换镜头柔和地过一下白）或 "none"；单个镜头可以写 "transition": "flash"')
    t = plan.get("hook_title")   # "title" is already the plan's name
    if t is not None:
        if not isinstance(t, dict) or not str(t.get("text") or "").strip():
            errs.append('hook_title 写成 {"text": "开头大字", "seconds": 2.5}')
        else:
            if not 0.5 <= float(t.get("seconds", 2.5)) <= 6:
                errs.append("hook_title 的 seconds 要在 0.5 到 6 秒之间")
            if t.get("position") not in (None, "top", "middle", "bottom"):
                errs.append('hook_title 的 position 只能是 "top"（默认，画面上方）、"middle" 或 "bottom"；大字挡住产品时换个位置')
            if t.get("style") not in (None, "outline", "box", "thin"):
                errs.append('hook_title 的 style 只能是 "outline"（白字黑边，默认）、"box"（白底黑字）或 "thin"（细字小标题）')
    if plan.get("transition") == "dip":
        pass
    if plan.get("caption_mode") not in (None, "line", "pop"):
        errs.append('caption_mode 只能是 "line"（一句一行，默认）或 "pop"（大字一个词一个词跳出来）')
    if plan.get("pulse") not in (None, False, "beat") and not isinstance(plan.get("pulse"), (int, float)):
        errs.append('pulse 写 "beat"（跟着背景音乐节拍放大缩小）或秒数（比如 1.0）')
    if plan.get("look") not in (None, "none", *LOOKS):
        errs.append("look 只能是 " + " / ".join(LOOKS) + " 或 none")
    if plan.get("layout") not in (None, "full", "split"):
        errs.append('layout 只能是 "full"（默认）或 "split"（有两个镜头的句子上下分屏）')
    if plan.get("bgm_duck") not in (None, True, False):
        errs.append("bgm_duck 写 true 或 false")
    for k, s in enumerate(sfx_rules(plan)):
        snd = s.get("sound", "whoosh")
        if snd not in SOUNDS and not str(snd).lower().endswith((".wav", ".mp3", ".m4a", ".aac")):
            errs.append(f'sfx 第 {k + 1} 条: sound 用 {" / ".join(SOUNDS)}，或自己的音效文件路径')
        if s.get("on") not in (None, "cuts", "lines", "title") and s.get("t") is None and s.get("line") is None:
            errs.append(f'sfx 第 {k + 1} 条: 写 "on": "cuts"（每次换镜头）/ "lines"（每句开头）/ "title"（开头大字出现时），或 "t": 秒数，或 "line": 第几句')
        if s.get("line") is not None and not 1 <= int(s["line"]) <= n_lines:
            errs.append(f"sfx 第 {k + 1} 条: line 要在 1 到 {n_lines} 之间")
        if not 0 < float(s.get("volume", 0.5)) <= 2:
            errs.append(f"sfx 第 {k + 1} 条: volume 在 0 到 2 之间")
    for i, ln in enumerate(plan.get("lines") or [], 1):
        for ref in ln.get("shots") or []:
            if not isinstance(ref, dict):
                continue
            c = ref.get("crop")
            if c is not None:
                if not isinstance(c, dict) or not all(0 <= float(c.get(k, 0.5)) <= 1 for k in ("x", "y")) \
                        or not 1 <= float(c.get("zoom", 1)) <= 3:
                    errs.append(f'第 {i} 句: crop 写成 {{"x": 0.5, "y": 0.4, "zoom": 1.2}}，x/y 在 0–1，zoom 在 1–3')
            if ref.get("motion") not in (None, "none", *MOTIONS):
                errs.append(f"第 {i} 句: 镜头 motion 只能是 push / pull / punch / none")
            if ref.get("transition") not in (None, "none", "flash"):
                errs.append(f'第 {i} 句: 镜头 transition 只能是 "flash" 或 "none"')
            if ref.get("speed") is not None and not 0.5 <= float(ref["speed"]) <= 2:
                errs.append(f"第 {i} 句: speed 在 0.5 到 2 之间")
    return errs


def version_part(plan):
    return {k: plan.get(k) for k in PLAN_KEYS if k in plan}


def shot_version_part(ref):
    return {k: ref[k] for k in SHOT_KEYS if isinstance(ref, dict) and k in ref}


# ---------- 每个镜头 ----------
def shot_plan(plan, ref, each, avail, first_in_line, line_no, ln=None):
    """一个镜头怎么放：返回 dict(speed, take, freeze, crop, motion, transition_in)。
    each = 这个镜头在成片里要占的秒数；avail = 原片可用秒数。"""
    r = ref if isinstance(ref, dict) else {}
    sp = r.get("speed")
    if sp is not None:
        sp = float(sp)
    elif plan.get("fit") == "slow" and avail < each - 0.01:
        sp = max(MIN_SLOW, avail / each)
    else:
        sp = 1.0
    take = min(avail, each * sp)                 # 原片取多少秒
    out_len = take / sp
    freeze = max(0.0, each - out_len)
    c = r.get("crop") or {}
    crop = {"x": float(c.get("x", 0.5)), "y": float(c.get("y", 0.5)), "zoom": float(c.get("zoom", 1.0))}
    role = _role_rule(plan, ln) if first_in_line else {}
    m = r.get("motion", role.get("motion", plan.get("motion")))
    motion = None
    if m in MOTIONS:
        z0, z1 = MOTIONS[m]
        motion = {"type": m, "zoom_from": round(crop["zoom"] * z0, 3), "zoom_to": round(crop["zoom"] * z1, 3),
                  "x_from": crop["x"], "y_from": crop["y"], "x_to": crop["x"], "y_to": crop["y"]}
    t = r.get("transition", role.get("transition"))
    if t is None and plan.get("transition") == "flash-lines" and first_in_line and line_no > 0:
        t = "flash"
    if t is None and plan.get("transition") == "dip" and not (first_in_line and line_no == 0):
        t = "dip"
    tin = {"type": "flash", "seconds": 0.1} if t == "flash" else ({"type": "dip", "seconds": 0.3} if t == "dip" else None)
    return {"speed": round(sp, 4), "take": take, "out_len": out_len, "freeze": freeze, "crop": crop,
            "motion": motion, "transition_in": tin}


def shot_vf(sp, W, H, FPS, seconds):
    """镜头的 -vf。默认（原速、居中、不放大、不推拉）就是 0.4.0 原样。seconds = 这段在成片里的秒数（含定格）。"""
    base = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p"
    c, m, speed = sp["crop"], sp["motion"], sp["speed"]
    pulse = sp.get("pulse") if len(sp.get("pulse") or []) > 1 else None
    if pulse and not m:   # 节拍放大：用 zoompan 按帧号切换放大倍数
        terms = "+".join(f"between(on,{round(o * FPS)},{round((o + L) * FPS) - 1})*{z - 1:.3f}"
                         for o, L, z in pulse if z != 1.0) or "0"
        m = {"type": "pulse", "zoom_from": 1.0, "zoom_to": 1.0, "_z": f"{c['zoom']}*(1+{terms})"}
    if speed == 1.0 and c == {"x": 0.5, "y": 0.5, "zoom": 1.0} and not m:
        f = base
    else:
        chain = []
        if speed != 1.0:
            chain.append(f"setpts=(PTS-STARTPTS)/{speed}")
        z = c["zoom"] if not m else 1.0
        zw, zh = int(round(W * z / 2) * 2), int(round(H * z / 2) * 2)
        chain.append(f"scale={zw}:{zh}:force_original_aspect_ratio=increase")
        chain.append(f"crop={W}:{H}:x='(iw-{W})*{c['x']}':y='(ih-{H})*{c['y']}'" if not m else f"crop={W}:{H}")
        chain.append(f"fps={FPS}")
        if m:
            # 推拉：先放大两倍再 zoompan，减少整数取整造成的抖动
            n = max(1, round(sp["out_len"] * FPS))
            z0, z1 = m["zoom_from"], m["zoom_to"]
            cx, cy = c["x"], c["y"]
            zexpr = m.get("_z") or f"{z0}+({z1}-{z0})*min(on/{n},1)"
            chain.append(f"scale={W * 2}:{H * 2}")
            chain.append(f"zoompan=z='{zexpr}':d=1:s={W}x{H}:fps={FPS}"
                         f":x='(iw-iw/zoom)*{cx}':y='(ih-ih/zoom)*{cy}'")
        chain += ["setsar=1", "format=yuv420p"]
        f = ",".join(chain)
    if sp["freeze"] > 0.01:
        f += f",tpad=stop_mode=clone:stop_duration={sp['freeze']:.3f}"
    return f


# ---------- 叠加：闪白、开头大字 ----------
def flash_filters(times, FPS):
    """切点闪白：切点前一帧淡白，切点后三帧由亮到暗。"""
    out = []
    fr = 1.0 / FPS
    for t in times:
        for k, a in ((-1, 0.35), (0, 0.85), (1, 0.55), (2, 0.25)):
            s = t + k * fr
            if s < 0:
                continue
            out.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@{a}:t=fill:enable='between(t,{s:.4f},{s + fr - 0.0005:.4f})'")
    return out


def _wrap(text, per_line):
    """最多两行，两行长度尽量一样（不留孤零零一个词）。放不下两行时返回 None，调用方缩小字号再试。"""
    words = text.split()
    if len(words) <= 1:                                  # 中文等不靠空格分词的，按字数对半断
        if len(text) <= per_line:
            return [text]
        half = (len(text) + 1) // 2
        return [text[:half], text[half:]] if half <= per_line else None
    if len(text) <= per_line:
        return [text]
    best = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        if len(a) <= per_line and len(b) <= per_line:
            score = abs(len(a) - len(b))
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else None


BOLD_LATIN = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def title_font(text, fallback):
    """英文标题用粗体（醒目），含中日韩文字时用字幕字体（保证能显示）。"""
    if sum(1 for ch in text if ord(ch) > 0x2E80) == 0:
        for f in BOLD_LATIN:
            if Path(f).is_file():
                return f
    return fallback


def title_filter(title, W, H, fontfile, td, regular=None):
    """开头大字：画面上方约 1/5 处（避开平台顶部按钮），默认白字黑边。返回 (filter, overlay 记录)。"""
    text = str(title["text"]).strip()
    fontfile = regular if (title.get("style") == "thin" and regular) else title_font(text, fontfile)
    secs = float(title.get("seconds", 2.5))
    style = title.get("style") or "outline"
    cjk = sum(1 for ch in text if ord(ch) > 0x2E80) > len(text) / 3
    fs = int(W * (0.085 if not cjk else 0.075))
    if (title.get("style") or "outline") == "thin":
        fs = int(W * 0.062)
    while True:   # 两行放不下就缩小字号，最小到画面宽度的 5%
        per = max(6, int(W * 0.86 / (fs * (1.0 if cjk else 0.56))))
        lines = _wrap(text, per)
        if lines or fs <= int(W * 0.05):
            break
        fs = int(fs * 0.9)
    lines = lines or _wrap(text, 10 ** 6)
    pos = title.get("position") or "top"
    y0 = {"top": 0.17, "middle": 0.42, "bottom": 0.66}[pos]
    def esc(x):
        return str(x).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    look = {"outline": "fontcolor=white:borderw=%d:bordercolor=black" % max(4, fs // 12),
            "box": "fontcolor=black:box=1:boxcolor=white@0.92:boxborderw=%d" % (fs // 3),
            "thin": "fontcolor=white:shadowcolor=black@0.6:shadowx=3:shadowy=3:box=1:boxcolor=black@0.25:boxborderw=%d" % (fs // 3)}[style]
    parts = []
    for k, line in enumerate(lines):   # one drawtext per line, so every line is centred on its own
        tf = Path(td) / f"title-{k}.txt"
        tf.write_text(line, encoding="utf-8")
        parts.append(f"drawtext=fontfile='{esc(fontfile)}':textfile='{esc(tf)}':expansion=none:fontsize={fs}:{look}"
                     f":x=(w-text_w)/2:y={int(H * y0) + k * int(fs * 1.3)}:enable='lt(t,{secs:.3f})'")
    f = ",".join(parts)
    rec = {"type": "title", "t_in": 0.0, "t_out": round(secs, 3), "text": text,
           "style": {"look": style, "fontsize": fs, "position": pos, "lines": len(lines)}, "segment": None}
    return f, rec


# ---------- 声音：音效、背景音乐让位 ----------
def sfx_rules(plan):
    s = plan.get("sfx")
    if not s:
        return []
    if isinstance(s, dict):
        return [s]
    return [x for x in s if isinstance(x, dict)]


def sfx_events(plan, segs, lines_t):
    """把 sfx 规则展开成具体时间点。segs = 成片里的镜头段，lines_t = 每句的开始秒数。"""
    ev = []
    for r in sfx_rules(plan):
        snd, vol = r.get("sound", "whoosh"), float(r.get("volume", 0.5))
        if r.get("t") is not None:
            ts = [float(r["t"])]
        elif r.get("line") is not None:
            ts = [lines_t[int(r["line"]) - 1]]
        elif r.get("on") == "lines":
            ts = lines_t[1:]
        elif r.get("on") == "title":
            ts = [0.0]
        else:  # cuts
            ts = sorted({round(s["t_in"], 4) for s in segs if s["t_in"] > 0.01})
        for t in ts:
            ev.append({"sound": snd, "t": round(t, 4), "volume": vol})
    for k, ln in enumerate(plan.get("lines") or []):   # 模板按句子的作用（role）加的音效
        rr = _role_rule(plan, ln).get("sfx")
        if rr and k < len(lines_t):
            ev.append({"sound": rr.get("sound", "pop"), "t": round(lines_t[k], 4), "volume": float(rr.get("volume", 0.5))})
    return ev


SYNTH = {  # 用 FFmpeg 现场合成的音效，没有版权问题
    "whoosh": ["-f", "lavfi", "-i", "anoisesrc=d=0.4:c=pink:a=0.7:r=48000",
               "-af", "highpass=f=500,lowpass=f=6000,afade=t=in:d=0.25:curve=exp,afade=t=out:st=0.25:d=0.15"],
    "pop": ["-f", "lavfi", "-i", "sine=f=520:d=0.09:sample_rate=48000",
            "-af", "afade=t=out:st=0.005:d=0.085:curve=exp,volume=1.6"],
    "click": ["-f", "lavfi", "-i", "sine=f=2300:d=0.03:sample_rate=48000",
              "-af", "afade=t=out:st=0.002:d=0.028,volume=0.9"],
    "ding": ["-f", "lavfi", "-i", "sine=f=1318:d=0.7:sample_rate=48000",
             "-af", "afade=t=out:st=0.02:d=0.68:curve=exp,volume=0.8"],
}


def sound_file(name, td, base):
    if name in SYNTH:
        f = Path(td) / f"sfx-{name}.wav"
        if not f.is_file():
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + SYNTH[name] + ["-ac", "2", str(f)],
                           check=True, timeout=60)
        return f, f"builtin:{name}"
    p = (Path(base) / name).expanduser().resolve()
    return p, str(name)


def audio_graph(n_inputs_before, has_voice, has_bgm, bgm_volume, duck, sfx_inputs, norm):
    """拼混音 filter_complex。输入顺序：0 视频，1 配音（有的话），然后 BGM（有的话），然后每个音效。
    sfx_inputs = [(输入号, 秒, 音量, 提前秒)]。返回 (filter 字符串, ducking 记录)。"""
    g, mix = [], []
    vi = 1 if has_voice else None
    bi = (2 if has_voice else 1) if has_bgm else None
    if has_voice and has_bgm and duck:
        g.append(f"[{vi}:a]asplit=2[vo][vk]")
        g.append(f"[{bi}:a]volume={bgm_volume}[b0]")
        g.append(f"[b0][vk]sidechaincompress=threshold=0.02:ratio=8:attack={DUCK['attack'] * 1000:g}"
                 f":release={DUCK['release'] * 1000:g}:makeup=1[b]")
        mix += ["[vo]", "[b]"]
    else:
        if has_voice:
            mix.append(f"[{vi}:a]")
        if has_bgm:
            g.append(f"[{bi}:a]volume={bgm_volume}[b]")
            mix.append("[b]")
    for k, (idx, t, vol, lead) in enumerate(sfx_inputs):
        ms = max(0, int(round((t - lead) * 1000)))
        g.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={vol},adelay={ms}|{ms}[s{k}]")
        mix.append(f"[s{k}]")
    if len(mix) == 1 and not g:
        g.append(f"{mix[0]}anull{norm}[aout]")
    else:
        dur = "first" if (has_voice or has_bgm) else "longest"   # 配音或 BGM 打底时以它为准；只有音效就等最长的
        g.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration={dur}:normalize=0{norm}[aout]")
    return ";".join(g), (dict(DUCK) if (has_voice and has_bgm and duck) else None)


# ---------- 0.5.0 剪辑风格：调色、柔和转场、节拍放大、大字幕、分屏 ----------
LOOKS = {  # 调色：都是 FFmpeg 自带滤镜
    "warm": "eq=contrast=1.04:saturation=1.08:gamma=1.02,colorbalance=rs=0.05:gs=0.01:bs=-0.05:rm=0.03:bm=-0.03,vignette=angle=PI/9",
    "cool": "eq=contrast=1.05:saturation=0.95,colorbalance=rs=-0.04:bs=0.05,vignette=angle=PI/9",
    "punchy": "eq=contrast=1.12:saturation=1.22,unsharp=5:5:0.5",
}


def grade_filter(plan):
    return LOOKS.get(plan.get("look") or "")


def dip_filters(times, FPS, seconds=0.3, peak=0.55):
    """柔和转场：切点前后 0.15 秒过一下白，比闪白轻。"""
    out, fr, half = [], 1.0 / FPS, seconds / 2
    n = max(1, int(round(half * FPS)))
    for t in times:
        for k in range(-n, n + 1):
            a = round(peak * (1 - abs(k) / (n + 1)), 3)
            s = t + k * fr
            if s >= 0 and a > 0.02:
                out.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@{a}:t=fill:enable='between(t,{s:.4f},{s + fr - 0.0005:.4f})'")
    return out


def bgm_beat(path):
    """背景音乐的节拍（秒）和第一个重拍的位置。估不出来返回 (None, 0)。"""
    import array
    import math
    try:
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-t", "30", "-i", str(path), "-ac", "1", "-ar", "8000",
                              "-f", "s16le", "-"], capture_output=True, check=True, timeout=120).stdout
    except (subprocess.SubprocessError, OSError):
        return None, 0.0
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    win = 160  # 20 ms
    env = []
    for i in range(0, len(a) - win + 1, win):
        seg = a[i:i + win]
        r = math.sqrt(sum(x * x for x in seg) / win) / 32768
        env.append(20 * math.log10(r) if r > 1e-6 else -120.0)
    flux = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
    if len(flux) < 200:
        return None, 0.0
    m = sum(flux) / len(flux)
    f = [x - m for x in flux]
    best, lag = -1, None
    for L in range(17, 51):     # 60–180 BPM
        c = sum(f[i] * f[i + L] for i in range(len(f) - L)) / (len(f) - L)
        if c > best:
            best, lag = c, L
    if not lag or best <= 0:
        return None, 0.0
    beat = lag * 0.02
    phase = max(range(lag), key=lambda p: sum(flux[i] for i in range(p, len(flux), lag))) * 0.02
    return beat, phase


def pulse_cuts(t_in, length, interval, phase):
    """镜头里面按节拍放大/还原：返回 [(镜头内起点, 长度, 放大倍数)]。"""
    if not interval or length < interval * 0.9:
        return [(0.0, length, 1.0)]
    marks, k = [], 0
    first = phase + interval * math.ceil(max(0.0, t_in - phase) / interval) if phase is not None else t_in
    t = first
    while t < t_in + length - interval * 0.5:
        if t - t_in > interval * 0.35:
            marks.append(t - t_in)
        t += interval
    edges = [0.0] + marks + [length]
    out = []
    for i in range(len(edges) - 1):
        out.append((edges[i], edges[i + 1] - edges[i], 1.0 if i % 2 == 0 else 1.12))
    return out


def word_times(text, start, speech):
    """没有逐词时间戳时，按每个词的长度把这句的配音时长分下去（长词念得久）。"""
    words = text.split()
    if not words:
        return []
    w = [len(x.strip(".,!?;:\"'")) + 2 for x in words]
    tot = sum(w)
    out, t = [], start
    for x, n in zip(words, w):
        d = speech * n / tot
        out.append((x, t, t + d))
        t += d
    return out


def _ass_time(t):
    h, r = divmod(max(0.0, t), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def pop_ass(lines, W, H, family, color="00D7FF", per_chunk=3):
    """大字幕：画面中下方，一次 1–3 个词，正在念的词变色并轻微弹一下。lines = [(开始秒, 念完要几秒, 文字)]。"""
    fs = int(W * 0.078)
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 2\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Pop,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,%d,2,5,40,40,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            % (W, H, family or "Arial", fs, max(4, fs // 11)))
    ev = []
    y = int(H * 0.66)
    for start, speech, text in lines:
        ws = word_times(text, start, speech)
        chunks, cur = [], []
        for w in ws:
            cur.append(w)
            if len(cur) >= per_chunk or w[0][-1:] in ".,!?;:":
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for ch in chunks:
            for k, (word, a, b) in enumerate(ch):
                end = ch[k + 1][1] if k + 1 < len(ch) else b
                parts = []
                for j, (w2, _, _) in enumerate(ch):
                    w2 = w2.upper().replace("{", "(").replace("}", ")")
                    parts.append("{\\c&H%s&\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}%s{\\r}" % (color, w2) if j == k else w2)
                pop = "{\\fscx85\\fscy85\\t(0,80,\\fscx100\\fscy100)}" if k == 0 else ""
                ev.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(end)},Pop,,0,0,0,,{{\\pos({W // 2},{y})}}{pop}" + " ".join(parts))
    return head + "\n".join(ev) + "\n"


def split_vf(W, H, FPS, label, fontfile, top):
    """分屏的一半：填满 W x H/2，左上角可选小标签（Before / After）。"""
    h2 = H // 2
    f = f"scale={W}:{h2}:force_original_aspect_ratio=increase,crop={W}:{h2},fps={FPS},setsar=1,format=yuv420p"
    if label and fontfile:
        def esc(x):
            return str(x).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        fs = int(W * 0.05)
        f += (f",drawtext=fontfile='{esc(fontfile)}':text='{esc(label)}':expansion=none:fontsize={fs}:fontcolor=black"
              f":box=1:boxcolor=white@0.9:boxborderw={fs // 3}:x={fs // 2}:y={int(H * 0.09) if top else fs // 2}")
    return f
