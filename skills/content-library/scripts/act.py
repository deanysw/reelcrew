#!/usr/bin/env python3
"""ReelCrew - one script behind every skill.

The shot library itself (init / scan / split / tag / find / show / use / usage / match / pack ...)
is ClipMind: https://github.com/deanysw/clipmind. This file adds what only an editing crew needs:
check and render a plan.json into a finished video. Every other command is passed to ClipMind.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile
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
VERSION = "0.3.1"
SCHEMA = cm.SCHEMA
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reelcrew"


# ---------- which library (project) this run is about ----------
# Order: --library for this run > CLIPMIND_LIBRARY / REELCREW_LIBRARY > nearest library above the current folder
# > the recently used list (only when none of the above, and only if it is unambiguous and reachable).
# "Last init wins" is never used while you stand inside a library: that sent 甲's next/doctor to 乙 (RC-01).

RECENT = CONF_DIR / "libraries.json"     # libraries this machine has used, newest first
SOURCE_NAMES = {"arg": "本次命令的 --library 参数", "env": "环境变量", "cwd": "当前文件夹", "recent": "最近使用记录"}
CONTEXT = {}                             # filled by library_root(): what this run resolved, for every output
_CONFIRMED = {"yes": False}              # --confirm-library: the user picked the explicit library on purpose
if "--confirm-library" in sys.argv:      # works for every script that imports act (script_tool, ai_shot ...)
    sys.argv = [x for x in sys.argv if x != "--confirm-library"]
    _CONFIRMED["yes"] = True


class LibraryChoice(Stop):
    """No current library can be picked safely: the user has to choose or reconnect. Never creates a library."""

    def __init__(self, msg, fix, ask, candidates=None, conflict=None):
        super().__init__(msg, fix=fix, ask=ask)
        self.candidates, self.conflict = candidates or [], conflict


def _norm(p):
    return Path(p).expanduser().resolve()


def _cwd_library():
    try:
        here = Path.cwd().resolve()
    except OSError:
        return None
    for d in (here,) + tuple(here.parents):
        if cm.find_data(d):
            return d
    return None


def _recent():
    """Recently used libraries, newest first. Old installs only have ClipMind's single library.txt."""
    rows = [r for r in load(RECENT, {"libraries": []}).get("libraries", []) if isinstance(r, dict) and r.get("path")]
    old = cm.remembered_library()
    if old and all(str(_norm(old)) != r["path"] for r in rows):
        rows.append({"path": str(_norm(old)), "at": ""})
    return rows


def remember_library(root):
    rows = [r for r in _recent() if r["path"] != str(root)]
    rows.insert(0, {"path": str(root), "at": now()})
    try:
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        save(RECENT, {"libraries": rows[:20]})
    except OSError:
        pass


def _reachable(p):
    p = Path(p)
    return p.is_dir() and cm.find_data(p) is not None


def _label(root):
    """'路径（产品: A、B）' so two libraries can be told apart at a glance."""
    try:
        prods = [x for x in products_of(Path(root)) if x != "示例产品"]
    except OSError:
        prods = []
    return f"{root}（产品：{'、'.join(prods) or '还没写'}）"


def library_root(arg=None):
    """The one library every role reads and writes in this run. Raises Stop / LibraryChoice when unsure."""
    env = os.environ.get("CLIPMIND_LIBRARY") or os.environ.get("REELCREW_LIBRARY")
    here = _cwd_library()
    if arg or env:
        source = "arg" if arg else "env"
        root = _norm(arg or env)
        if not root.is_dir():
            raise Stop(f"指定的素材库不存在或未连接：{root}（来自{SOURCE_NAMES[source]}）",
                       fix="接上移动硬盘或连上 NAS 后重试；路径写错了就改正。不会自动新建空库",
                       ask="素材所在的硬盘或 NAS 现在连着吗？")
        if not cm.find_data(root):
            raise Stop(f"{root} 还没初始化成素材库（来自{SOURCE_NAMES[source]}）",
                       fix=f"确认是这个文件夹再运行: act.py init \"{root}\"")
        if here and here != root and not _CONFIRMED["yes"]:
            conflict = {"current": str(here), "current_label": _label(here),
                        "chosen": str(root), "chosen_label": _label(root), "chosen_from": SOURCE_NAMES[source]}
            raise LibraryChoice(
                f"你现在在素材库 {_label(here)} 里，但{SOURCE_NAMES[source]}指向另一个库 {_label(root)}。"
                "为了不写错库，这次什么都没改。",
                fix=("要处理当前文件夹这个库：去掉 --library / 环境变量再运行；"
                     f"确实要处理另一个库：同一条命令加 --confirm-library，或先 cd \"{root}\""),
                ask=f"这次要处理哪个库？A. 当前文件夹 {here}  B. {root}", conflict=conflict)
        CONTEXT.update(library=str(root), source=source)
        return root
    if here:
        CONTEXT.update(library=str(here), source="cwd")
        return here
    rows = _recent()
    if not rows:
        raise Stop("还没有素材库。", fix="运行: act.py init <你的素材文件夹>",
                   ask="你的素材放在哪个文件夹？（移动硬盘、NAS 都可以）")
    live = [r for r in rows if _reachable(r["path"])]
    cands = [{"path": r["path"], "reachable": _reachable(r["path"]),
              "label": _label(r["path"]) if _reachable(r["path"]) else f"{r['path']}（现在连不上）"} for r in rows]
    if not _reachable(rows[0]["path"]):
        raise LibraryChoice(f"最近用的素材库现在连不上：{rows[0]['path']}。不会换到别的库，也不会新建空库。",
                            fix=("接上移动硬盘 / 连上 NAS 后重试，原来的进度都在；要换库，"
                                 "cd 进那个素材文件夹再运行，或加 --library \"<文件夹>\""),
                            ask="素材所在的硬盘或 NAS 现在连着吗？还是这次要用别的库？", candidates=cands)
    if len(live) > 1:
        raise LibraryChoice("这台电脑上有好几个素材库，当前文件夹不在任何一个里面，不能替你猜。",
                            fix="cd 进要做的那个素材文件夹再运行，或加 --library \"<文件夹>\"",
                            ask="这次做哪一个？" + "；".join(c["label"] for c in cands if c["reachable"]),
                            candidates=cands)
    root = _norm(live[0]["path"])
    CONTEXT.update(library=str(root), source="recent")
    return root


cm.library_root = library_root  # every ClipMind command run through act.py resolves the library the same way

_cm_walk_videos = cm.walk_videos


def _walk_videos(root):
    """ClipMind skips our own outputs by absolute path. A library copied or moved to another folder/computer
    would then offer its finished videos as new footage; match outputs by their path inside the library too."""
    tails = [str(r).replace("\\", "/") for r in cm.ledger_of(root).get("renders", [])]
    for p, rel in _cm_walk_videos(root):
        if any(t.endswith("/" + rel) for t in tails):
            continue
        yield p, rel


cm.walk_videos = _walk_videos


def project_info(root=None):
    """Who this output is about: library path, products, and how it was picked."""
    root = Path(root or CONTEXT.get("library") or ".")
    return {"library": str(root), "products": [x for x in products_of(root) if x != "示例产品"],
            "picked_by": SOURCE_NAMES.get(CONTEXT.get("source"), CONTEXT.get("source"))}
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


AGENT_NOTE = """# 这是 ReelCrew 素材库：{name}

这个文件夹（含所有子文件夹）就是素材库本身，库里的数据在 `.clipmind/`。产品写在 `.clipmind/products.md`。

1. 开工前，**在这个文件夹里**运行制片，看现在到哪一步：
   - Claude Code：`python3 ~/.claude/skills/content-library/scripts/act.py next`
   - Codex：`python3 ~/.codex/skills/content-library/scripts/act.py next`
   在库里运行时，act.py 只认这个库，不会跑到最近用过的别的库。返回里的 `project.library` 应该就是这个文件夹。
2. 照返回里的 say 用大白话跟用户说，有 ask 就只问那一个问题，有 do 就替用户做。
3. 返回里有 warnings 时，先把它告诉用户，再做下一步。
4. 返回 `library_conflict` 时，先问用户这次要处理哪个库，不要自己加 `--confirm-library`。
"""
_OLD_AGENT_NOTE = re.compile(r"\A# 这是 ReelCrew 素材库\n\n1\. 开工前先运行 `python3 \"[^`]*act\.py\" next`")


def write_agent_notes(lib, force_old=True):
    """AGENTS.md / CLAUDE.md for any AI opened in the library. No machine paths, so a copied or moved library
    still points at itself. Notes this tool wrote in 0.2.1 (absolute act.py path) are refreshed; others are kept."""
    for name in ("AGENTS.md", "CLAUDE.md"):
        f = lib / name
        if f.exists():
            try:
                stale = force_old and _OLD_AGENT_NOTE.match(f.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                stale = False
            if not stale:
                continue
        try:
            f.write_text(AGENT_NOTE.format(name=lib.name), encoding="utf-8")
        except OSError:
            pass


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


def shot_seconds(ln, line_dur):
    """How long each shot of a line stays on screen. A shot may fix its own time with {"id", "seconds": 1.0};
    the rest of the line is shared evenly by the shots without one. -> (list, problem or None)"""
    refs = ln.get("shots") or []
    fixed = []
    for r in refs:
        v = r.get("seconds") if isinstance(r, dict) else None
        try:
            fixed.append(None if v is None else float(v))
        except (TypeError, ValueError):
            return [line_dur / max(1, len(refs))] * len(refs), f"镜头的 seconds 要写数字：{v}"
    if any(v is not None and v <= 0 for v in fixed):
        return [line_dur / max(1, len(refs))] * len(refs), "镜头的 seconds 要大于 0"
    used = sum(v for v in fixed if v is not None)
    free = [i for i, v in enumerate(fixed) if v is None]
    if used > line_dur + 0.02 or (free and used >= line_dur - 0.05):
        return [line_dur / max(1, len(refs))] * len(refs), \
            f"指定的镜头秒数合计 {used:.2f} 秒，这句只有 {line_dur:.2f} 秒" + ("，其他镜头没时间了" if free else "")
    if not free and abs(used - line_dur) > 0.02:
        # every shot fixed but they don't add up: stretch the last one so the picture still covers the line
        fixed[-1] += line_dur - used
    rest = (line_dur - used) / len(free) if free else 0
    return [v if v is not None else rest for v in fixed], None


def shot_window(s, cin, cout):
    """Absolute (start, end) in the source for a shot, optionally trimmed to in/out."""
    a = s["start"] + float(cin or 0)
    b = s["start"] + float(cout) if cout is not None else s["end"]
    return a, min(b, s["end"])


def missing_of(ln):
    """A line marked as still missing footage: {"missing": "画面描述"} (shots may be empty)."""
    return ln.get("missing") if isinstance(ln.get("missing"), str) and ln.get("missing").strip() else None


def _clean(text):
    """Same sentence for matching purposes: line endings, surrounding and repeated spaces don't count.
    Words, numbers, negations and order all do."""
    return re.sub(r"\s+", " ", str(text or "")).strip()


def script_lines(path):
    """A script file as the voiceover reads it: one sentence per line, # comments and blank lines skipped."""
    rows = [_clean(x) for x in Path(path).read_text(encoding="utf-8").splitlines()]
    return [x for x in rows if x and not x.startswith("#")]


def sha256_file(p, _cache={}):
    p = Path(p)
    st = p.stat()
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _cache:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _cache[key] = h.hexdigest()
    return _cache[key]


def _short(t, n=40):
    t = _clean(t)
    return t if len(t) <= n else t[:n - 1] + "…"


def _script_of(voice):
    """The script the voiceover was made from: the path in the manifest, else <voice folder>.txt next to it."""
    vdir = voice["dir"]
    cands = []
    if voice.get("script"):
        cands.append(Path(voice["script"]))
    stem = vdir.name.removesuffix("-试配")
    cands.append(vdir.with_name(stem + ".txt"))
    for c in cands:
        if c.is_file():
            return c
    return None


def compare_voice(plan_lines, voice):
    """Sentence-by-sentence check of plan text vs the voice manifest vs the script and the audio files.
    Returns a list of mismatches: {line, kind, plan, voice, role, do}."""
    mism = []
    vlines = voice.get("lines") or []
    ptxt = [_clean(ln.get("text")) for ln in plan_lines]
    vtxt = [_clean(v.get("text")) for v in vlines]
    redo_voice = "这几句的稿子是新的：确认用新稿后让配音师重配（voice.py make 会复用没变的句子；付费配音先问用户）"
    fix_plan = "让分镜师把 plan 的 text 改成和配音一样；台词本身要改，就先改稿再重配这几句"
    if len(ptxt) == len(vtxt):
        bad = [i for i in range(len(ptxt)) if ptxt[i] != vtxt[i]]
        swapped = bad and sorted(ptxt[i] for i in bad) == sorted(vtxt[i] for i in bad)
        for i in bad:
            mism.append({"line": i + 1, "kind": "order" if swapped else "text",
                         "plan": ptxt[i], "voice": vtxt[i], "role": "分镜师 / 配音师",
                         "say": (f"第 {i + 1} 句顺序和配音对不上" if swapped else f"第 {i + 1} 句文字和配音不一样")
                                + f"：plan「{_short(ptxt[i])}」，配音「{_short(vtxt[i])}」",
                         "do": "按配音的顺序排 plan 的句子（或按新顺序重配）" if swapped else fix_plan})
    else:
        import difflib
        sm = difflib.SequenceMatcher(a=ptxt, b=vtxt, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == "equal":
                continue
            for k in range(max(i2 - i1, j2 - j1)):
                pi, vj = i1 + k, j1 + k
                p = ptxt[pi] if pi < i2 else None
                v = vtxt[vj] if vj < j2 else None
                if p is not None and v is not None:
                    mism.append({"line": pi + 1, "kind": "text", "plan": p, "voice": v, "role": "分镜师 / 配音师",
                                 "say": f"第 {pi + 1} 句文字和配音不一样：plan「{_short(p)}」，配音「{_short(v)}」",
                                 "do": fix_plan})
                elif p is not None:
                    mism.append({"line": pi + 1, "kind": "no_voice", "plan": p, "voice": None, "role": "配音师",
                                 "say": f"plan 第 {pi + 1} 句「{_short(p)}」没有对应的配音",
                                 "do": "删掉这句，或把它加进稿子后重配"})
                else:
                    mism.append({"line": vj + 1, "kind": "no_plan_line", "plan": None, "voice": v,
                                 "role": "分镜师",
                                 "say": f"配音第 {vj + 1} 句「{_short(v)}」在 plan 里缺了",
                                 "do": "让分镜师给这句补上镜头（或写 missing），不要删配音"})
    script = _script_of(voice)
    if script:
        stxt = script_lines(script)
        if stxt != vtxt:
            for i in range(max(len(stxt), len(vtxt))):
                s = stxt[i] if i < len(stxt) else None
                v = vtxt[i] if i < len(vtxt) else None
                if s != v:
                    mism.append({"line": i + 1, "kind": "script_changed", "script": s, "voice": v,
                                 "role": "编导 / 配音师",
                                 "say": f"稿子 {script.name} 第 {i + 1} 句在配音之后改过："
                                        f"稿子「{_short(s) if s else '（没有这句）'}」，配音「{_short(v) if v else '（没有这句）'}」",
                                 "do": redo_voice})
    for i, v in enumerate(vlines, 1):
        f = voice["dir"] / str(v.get("file") or "")
        if not v.get("file") or not f.is_file():
            mism.append({"line": i, "kind": "audio_missing", "file": v.get("file"), "role": "配音师",
                         "say": f"第 {i} 句的音频文件 {v.get('file')} 不在配音文件夹里",
                         "do": "重跑同一条 voice.py make 补回这句（没变的句子会直接复用）"})
        elif v.get("sha256") and sha256_file(f) != v["sha256"]:
            mism.append({"line": i, "kind": "audio_replaced", "file": v.get("file"), "role": "配音师",
                         "say": f"第 {i} 句的音频 {v.get('file')} 在配音之后被换过（和配音记录对不上）",
                         "do": "确认这段新音频读的是这句台词；是的话用 voice.py import 重新登记，不是就重跑 voice.py make"})
    return mism


VERSION_PLAN_KEYS = ("gap", "captions", "caption_style", "caption_font", "caption_fontfile", "caption_words",
                     "bgm_volume")     # plan fields that change the picture or sound; notes and key order don't


def captions_on(plan):
    """Captions are off unless the plan asks for them ("captions": true). Before 0.3.1 they were on by default."""
    return plan.get("captions") is True


def version_of(root, plan, base, voice, idx, size, fps):
    """A short id for everything that ends up in the video: shots (source file + in/out), each line's words,
    caption, audio file content, size, fps, gap, caption style, music. Same id = same video.
    Also returns per-part ids so `next` can say what changed."""
    parts = {"size": f"{size[0]}x{size[1]}@{fps}",
             "style": {k: plan.get(k) for k in VERSION_PLAN_KEYS if k in plan}}
    if "captions" not in plan:  # the default changed in 0.3.1: an OK given on a captioned trial doesn't cover it
        parts["style"]["captions_default"] = "off"
    if plan.get("bgm"):
        b = (base / plan["bgm"]).resolve()
        parts["style"]["bgm"] = sha256_file(b) if b.is_file() else f"missing:{plan['bgm']}"
    words, audio, shots = [], [], []
    vlines = (voice or {}).get("lines") or []
    for i, ln in enumerate(plan.get("lines") or []):
        words.append([_clean(ln.get("text")), ln.get("caption"), missing_of(ln),
                      None if voice else ln.get("seconds")])
        if voice and i < len(vlines):
            f = voice["dir"] / str(vlines[i].get("file") or "")
            audio.append(sha256_file(f) if f.is_file() else None)
        row = []
        for ref in (ln.get("shots") or []) if not missing_of(ln) else []:
            sid, cin, cout = shot_ref(ref)
            s = idx["shots"].get(sid) or {}
            src = root / s.get("source", "")
            st = src.stat() if s and src.is_file() else None
            fixed = ref.get("seconds") if isinstance(ref, dict) else None
            row.append(([sid, cin, cout] + ([{"seconds": fixed}] if fixed is not None else [])) + [s.get("start"), s.get("end"),
                        (idx.get("sources", {}).get(s.get("source")) or {}).get("sha256"),
                        st.st_size if st else None, st.st_mtime_ns if st else None])
        shots.append(row)
    parts.update(words=words, audio=audio, shots=shots)
    digest = {k: hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
              for k, v in parts.items()}
    vid = hashlib.sha256(json.dumps(digest, sort_keys=True).encode()).hexdigest()[:16]
    return vid, digest


PART_NAMES = {"size": "画幅/帧率", "style": "字幕样式、间隔或音乐", "words": "台词或字幕文字",
              "audio": "配音音频", "shots": "镜头或入出点"}


def _changed(old_parts, new_parts):
    if not isinstance(old_parts, dict):
        return ["没有版本记录（旧版本出的试片）"]
    return [PART_NAMES[k] for k in PART_NAMES if old_parts.get(k) != new_parts.get(k)]


def trial_state(root, led, pid, ver):
    """Is there a trial cut for exactly this version, still the same file? -> (record or None, reason).
    Looks at every trial of this plan (newest first), so a 9:16 and a 3:4 trial of one plan both stay valid."""
    latest = (led.get("trials") or {}).get(pid)
    if not latest:
        return None, "还没出过试片"
    hist = [latest] + [h for h in reversed(led.get("trial_history") or []) if h.get("plan") == pid]
    for rec in hist:
        if isinstance(rec, dict) and rec.get("version") == ver:
            f = Path(rec.get("video", ""))
            if f.is_file() and rec.get("sha256") and sha256_file(f) == rec["sha256"]:
                return rec, None
    if isinstance(latest, str):  # 0.2.1 ledgers: a path only, no version
        return None, f"旧试片 {Path(latest).name} 没有版本记录，不能代表当前计划"
    f = Path(latest.get("video", ""))
    if latest.get("version") == ver:
        if not f.is_file():
            return None, f"试片 {f.name} 已经不在了"
        return None, f"试片 {f.name} 出过之后被替换了"
    return None, f"试片 {f.name} 出过之后计划改了"


def approval_of(led, pid, ver, trial):
    a = (led.get("approvals") or {}).get(pid)
    if a and a.get("version") == ver and trial and a.get("trial_sha256") == trial.get("sha256"):
        return a
    return None


def check_plan(root, plan, base, warns=None, mism=None):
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
    if voice:
        # 逐句核对：plan 的台词 = 配音记录 = 稿子，音频文件还是配音时那一段（RC-02）。只比句数会放过换词、换序
        found = compare_voice(lines, voice)
        if mism is not None:
            mism.extend(found)
        errs += [m["say"] for m in found]
        if len(voice["lines"]) != len(lines):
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
        secs, why = shot_seconds(ln, line_dur)
        if why:
            errs.append(f"第 {i} 句: {why}")
        for ref, each in zip(ln.get("shots", []), secs):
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
    warns, mism = [], []
    errs, voice, idx = check_plan(root, plan, base, warns, mism)
    res = {"ok": not errs, "problems": errs, "warnings": warns, "has_voice": bool(voice), "project": project_info(root)}
    if mism:
        res["mismatches"] = mism
        res["fix"] = ("台词、配音和稿子要逐句一致才能出片。按每条 mismatches 的 do 处理；"
                      "不会自动重新配音，付费配音要先问用户")
    if not errs:
        try:
            size = frame_size(a.format or plan.get("format"))
            res["version"] = version_of(root, plan, base, voice, idx, size, int(a.fps or plan.get("fps", 30)))[0]
        except (Stop, OSError, ValueError):
            pass
    out(res)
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
    plan_warns, mism = [], []
    errs, voice, idx = check_plan(root, plan, base, plan_warns, mism)
    if errs:
        res = {"ok": False, "problems": errs, "project": project_info(root)}
        if mism:
            res["mismatches"] = mism
        out(res)
        sys.exit(1)
    W, H = frame_size(a.format or plan.get("format"))
    FPS = int(a.fps or plan.get("fps", 30))
    dst = Path(a.out).expanduser().resolve()
    if dst.exists() and not a.overwrite:
        raise Stop(f"{dst} 已存在，换个名字或加 --overwrite")
    pid = plan.get("title") or Path(a.plan).stem
    ver, ver_parts = version_of(root, plan, base, voice, idx, (W, H), FPS)
    has_gaps = any(missing_of(ln) for ln in plan["lines"])
    led0 = load(data_dir(root) / "ledger.json", {"uses": []})
    approved_by = None
    if not a.no_ledger and not has_gaps:
        # 正式版只认「当前版本的试片 + 用户确认」。出过试片的计划，改了任何会进成片的东西都要重新确认（RC-03）。
        # --overwrite 只是允许覆盖文件，不算确认；用户明确说不看试片直接出，才用 --no-trial。
        trial, why = trial_state(root, led0, pid, ver)
        ok = approval_of(led0, pid, ver, trial)
        in_flow = pid in (led0.get("trials") or {}) or pid in (led0.get("approvals") or {})
        if ok:
            approved_by = {"by": "试片确认", "trial": ok.get("trial"), "at": ok.get("at")}
        elif a.no_trial:
            approved_by = {"by": "用户要求不看试片直接出（--no-trial）"}
        elif in_flow:
            if trial:
                raise Stop(f"试片 {Path(trial['video']).name} 是当前版本，但还没确认，正式版先不出、不记用量。",
                           fix=f"用户看过试片说可以后：act.py approve \"{a.plan}\"，再重跑这条命令",
                           ask="试片看过了吗？可以出正式版吗？")
            old = (led0.get("trials") or {}).get(pid)
            what = "、".join(_changed(old.get("parts"), ver_parts)) if isinstance(old, dict) else ""
            raise Stop(f"{why}{'（变了：' + what + '）' if what else ''}，之前的确认不能用在新版本上。正式版先不出、不记用量。",
                       fix=f"先出新试片：act.py render \"{a.plan}\" --out 成片/{pid}-试片-{ver[:6]}.mp4 --no-ledger，"
                           "给用户看过后 act.py approve，再出正式版",
                       ask="计划改过了，先出一版新试片给你看可以吗？")
        else:
            approved_by = {"by": "直接出片（这个计划没出过试片）"}
    dst.parent.mkdir(parents=True, exist_ok=True)
    audio_sums = {}
    if voice:
        for vl in voice["lines"]:
            f = voice["dir"] / vl["file"]
            audio_sums[str(f)] = sha256_file(f)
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
                                f"color=c=0x1f2937:s={W}x{H}:r={FPS}:d={(round((t + dur) * FPS) - round(t * FPS)) / FPS:.4f}",
                                "-vf", "format=yuv420p",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(part)],
                               check=True, timeout=120)
                parts.append(part)
                gaps.append({"line": i, "text": ln.get("text", ""), "missing": miss})
                cues.append((t, t + dur, f"【待补拍】{miss}"))
                t += dur
                continue
            secs, _ = shot_seconds(ln, dur)
            tt = t
            for j, (ref, sec) in enumerate(zip(ln["shots"], secs)):
                sid, cin, cout = shot_ref(ref)
                s = idx["shots"][sid]
                start, end = shot_window(s, cin, cout)
                # cut on whole frames of the shared timeline, so cuts don't drift line after line
                each = (round((tt + sec) * FPS) - round(tt * FPS)) / FPS
                tt += sec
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
        if not captions_on(plan):  # 默认不加字幕（0.3.1 起）；缺镜头的字卡说明照常显示
            cues = [c for c in cues if c[2].startswith("【待补拍】")]
        if any(c[2] for c in cues):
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
    for f, h in audio_sums.items():  # a voice file swapped while we were rendering: don't book this output
        if not Path(f).is_file() or sha256_file(f) != h:
            dst.unlink(missing_ok=True)
            raise Stop(f"出片过程中配音文件 {Path(f).name} 被换掉了，这次的输出已删除，没有登记。",
                       fix="确认配音文件不再变动后，重新 check 再 render")
    final = duration(dst)
    vdur = cm.stream_duration(dst) or final
    if abs(final - t) > 0.5 or abs(vdur - t) > 0.5:
        raise Stop(f"成片时长 {final:.2f}s 与计划 {t:.2f}s 不符，请检查")
    shoot_list = None
    if gaps:
        shoot_list = dst.with_name(dst.stem + "-补拍清单.md")
        shoot_list.write_text(f"# 补拍清单：{plan.get('title') or Path(a.plan).stem}\n\n| 句子 | 台词 | 缺什么画面 |\n|---|---|---|\n"
                              + "".join(f"| 第 {g['line'] + 1} 句 | {g['text']} | {g['missing']} |\n" for g in gaps)
                              + reshoot_details(root, gaps), encoding="utf-8")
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
        vsum = sha256_file(dst)
        if not final_cut:  # a trial cut, bound to the exact version it shows (RC-03)
            rec = {"video": str(dst.resolve()), "sha256": vsum, "version": ver, "parts": ver_parts,
                   "gaps": len(gaps), "size": f"{W}x{H}", "plan_file": str(Path(a.plan).resolve()), "at": now()}
            led.setdefault("trials", {})[pid] = rec
            led.setdefault("trial_history", []).append({k: rec[k] for k in ("video", "sha256", "version", "gaps", "at")}
                                                       | {"plan": pid})
            appr = (led.get("approvals") or {}).get(pid)
            if appr and appr.get("version") != ver:
                led["approvals"].pop(pid, None)  # a new version: the old OK does not carry over
        # one plan in several sizes (9:16 + 3:4) is one video, so each entry remembers its plan
        if final_cut:
            entry = {"video": str(dst.resolve()), "plan": pid, "size": f"{W}x{H}", "version": ver, "sha256": vsum,
                     "approved": approved_by, "at": now()}
            vids = [x if isinstance(x, str) else x.get("video") for x in finals]
            if str(dst.resolve()) in vids:
                finals[vids.index(str(dst.resolve()))] = entry   # same file rendered again: one entry, not two
            else:
                finals.append(entry)
        save(data_dir(root) / "ledger.json", led)
    pending.unlink(missing_ok=True)
    out({"ok": True, "video": str(dst), "seconds": round(final, 2), "size": f"{W}x{H}@{FPS}",
         "version": ver, "project": project_info(root),
         "shots_used": sum(len(l.get("shots") or []) for l in plan["lines"] if not missing_of(l)),
         "ai_shots": sum(1 for l in plan["lines"] if not missing_of(l) for r in l.get("shots") or []
                         if (idx["shots"][shot_ref(r)[0]]["tags"] or {}).get("ai_generated")),
         "missing_lines": len(gaps), "shoot_list": str(shoot_list) if shoot_list else None,
         "font": family if captions_on(plan) and cues else None,
         "captions": captions_on(plan),
         "warnings": [w["say"] for w in plan_warns] + [w for w in [font_warning] if w],
         "ledger": "已记账" if final_cut else ("未记账（有缺镜头，这是样片）" if gaps else "未记账（--no-ledger 试片）")})




def cmd_approve(a):
    """用户看过当前版本的试片、说可以出正式版：把这个确认记在这一版上。计划再改，确认自动失效。"""
    root = library_root(a.library)
    plan, base = load_plan(a.plan)
    errs, voice, idx = check_plan(root, plan, base)
    if errs:
        out({"ok": False, "problems": errs, "project": project_info(root)})
        sys.exit(1)
    pid = plan.get("title") or Path(a.plan).stem
    fps = int(a.fps or plan.get("fps", 30))
    ver, parts = version_of(root, plan, base, voice, idx, frame_size(a.format or plan.get("format")), fps)
    if any(missing_of(ln) for ln in plan["lines"]):
        raise Stop("计划里还有缺镜头的句子（字卡占位），这只能算样片，不能确认出正式版。",
                   fix="补拍或换镜头，改好 plan 后重新出试片")
    with Lock(root):
        led = load(data_dir(root) / "ledger.json", {"schema": SCHEMA, "uses": []})
        trial, why = trial_state(root, led, pid, ver)
        if not trial:
            old = (led.get("trials") or {}).get(pid)
            what = "、".join(_changed(old.get("parts"), parts)) if isinstance(old, dict) else ""
            raise Stop(f"{why}{('（变了：' + what + '）') if what else ''}，现在没有能确认的试片。",
                       fix=f"先出当前版本的试片：act.py render \"{a.plan}\" --out 成片/{pid}-试片-{ver[:6]}.mp4 --no-ledger，"
                           "给用户看过再确认")
        if trial.get("gaps"):
            raise Stop("这版试片里有字卡占位，不能确认。", fix="补齐镜头后重新出试片")
        led.setdefault("approvals", {})[pid] = {"version": ver, "trial": trial["video"], "trial_sha256": trial["sha256"],
                                                "by": a.by or "用户", "at": now()}
        save(data_dir(root) / "ledger.json", led)
    out({"ok": True, "plan": pid, "version": ver, "trial": trial["video"], "project": project_info(root),
         "next": f"act.py render \"{a.plan}\" --out 成片/{pid}" + (f"-{str(plan.get('format')).replace(':', 'x')}" if plan.get("format") else "") + ".mp4"})


def cmd_doctor(a):
    checks = cm.cmd_doctor(a)
    checks["reelcrew"] = VERSION          # "version" stays ClipMind's (kept for old readers)
    checks["clipmind"] = cm.VERSION
    if CONTEXT.get("library"):
        checks["project"] = project_info()
    checks["keys"] = {
        "elevenlabs": "已配置" if os.environ.get("ELEVENLABS_API_KEY") or (CONF_DIR / "elevenlabs.key").is_file()
        else "没有（不影响：默认用免费的 Kokoro AI 配音）",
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


RESHOOT_FIELDS = (("framing", "构图"), ("start", "开始时"), ("action", "动作"), ("end", "结束时"),
                  ("hold", "前后留多久"), ("must_see", "必须看得见"))


def reshoot_details(root, gaps):
    """Copy the director's reshoot sheet (brief gaps[].reshoot) for the missing lines, matched by line text."""
    want = {_clean(g["text"]): g for g in gaps}
    out = []
    for bp in sorted((data_dir(root) / "director").glob("*/brief.json")):
        try:
            b = json.loads(bp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        text = {ln.get("id"): ln.get("text", "") for ln in b.get("lines") or []}
        for gp in b.get("gaps") or []:
            g = want.get(_clean(text.get(gp.get("line"), "")))
            rs = gp.get("reshoot") or {}
            if not g or not rs:
                continue
            out.append(f"\n## 第 {g['line'] + 1} 句怎么拍（来自编导单 {bp.parent.name}）\n\n"
                       + (f"- 要拍的：{gp['need']}\n" if gp.get("need") else "")
                       + "".join(f"- {zh}：{rs[k]}\n" for k, zh in RESHOOT_FIELDS if rs.get(k)))
            want.pop(_clean(g["text"]), None)
    return "".join(out)


def director_summary(root):
    """The newest director brief, boiled down so a new session can pick up without the old chat (D08)."""
    try:
        sys.path.insert(0, str(HERE.parents[2] / "script-write" / "scripts"))
        import director
    except ImportError:
        return None
    briefs = director.find_briefs(root)
    if not briefs:
        return None
    bp = max(briefs, key=lambda p: p.stat().st_mtime)
    try:
        b = json.loads(bp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"task": bp.parent.name, "file": str(bp), "problem": "brief.json 读不了"}
    sel = b.get("selected") or {}
    found = director.selected_script(root)
    goal = ((b.get("brief") or {}).get("goal") or {}).get("value")
    return {"task": b.get("task_id") or bp.parent.name, "file": str(bp), "product": b.get("product"), "goal": goal,
            "angles": [a.get("id") for a in b.get("angles") or []],
            "recommend": (b.get("recommend") or {}).get("angle"),
            "selected": sel.get("angle"), "selected_why": sel.get("why"), "selected_by": sel.get("by"),
            "selected_script": str(found[0]) if found and found[1] == bp else None,
            "selection_problem": found[2] if found and found[1] == bp else None,
            "unknown": [k for k, v in (b.get("brief") or {}).items() if isinstance(v, dict) and v.get("value") in (None, "")],
            "open_questions": b.get("open_questions") or [],
            "hypotheses": [c.get("text") for c in b.get("claims") or [] if c.get("type") == "hypothesis"],
            "gaps": [g.get("need") for g in b.get("gaps") or []]}


def cmd_next(a):
    """制片：看一眼现在的情况，用大白话说下一步该做什么。一次只给一步；要先告诉用户的事放在 warnings。"""
    try:
        library_root(a.library)
    except LibraryChoice as e:   # two libraries in play, or the last one is unplugged: ask, never guess or create
        st = _step("library_conflict" if e.conflict else "pick_library", str(e), ask=e.ask, do=e.fix)
        if e.conflict:
            st["conflict"] = e.conflict
        if e.candidates:
            st["candidates"] = e.candidates
        st["warnings"] = []
        out(st)
        return
    except Stop:
        pass  # no library yet: _next_step asks for one
    step = _next_step(a)
    if CONTEXT.get("library"):
        step["project"] = project_info()
        try:
            brief = director_summary(Path(CONTEXT["library"]))
        except (OSError, ValueError):
            brief = None
        if brief:
            step["brief"] = brief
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
    for name in ("AGENTS.md", "CLAUDE.md"):
        f = root / name
        try:
            if f.is_file() and _OLD_AGENT_NOTE.match(f.read_text(encoding="utf-8")):
                w.append({"kind": "old_agent_note", "say": f"{name} 是旧版写的，里面写死了生成时那台电脑上的路径",
                          "do": f"运行 act.py init \"{root}\" 更新它（不会动素材、标签和用量）"})
                break
        except (OSError, UnicodeDecodeError):
            pass
    vs = load(VOICE_STATUS, None)
    if vs and isinstance(vs.get("left"), (int, float)) and vs["left"] < LOW_VOICE_CHARS:
        w.append({"kind": "voice_balance", "say": f"ElevenLabs 配音余额只剩 {int(vs['left'])} 字符（{vs.get('at', '')[:10]} 查的）",
                  "do": "充值，或这次先用免费的 Kokoro 声音（voice.py make 加 --provider kokoro）"})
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
    brief = director_summary(root)
    if not scripts:
        if brief:
            return out(_step("script", f"简报在做了（{brief['task']}）。下一步：想三个角度、推荐一个、写台词。",
                             ask=(brief.get("open_questions") or [None])[0], skill="script-write",
                             do="按 script-write 的方法写角度和台词，写完跑 lint 和 brief-check"))
        return out(_step("script", f"素材都理好了（{len(tagged)} 个镜头，{len(usable)} 个能直接用）。"
                         "下一步编导先定简报：这条给谁看、什么时刻、凭什么信。",
                         ask="这条视频最想让观众知道什么？（不确定就说「你推荐」）",
                         then_ask=["有想参考的爆款视频链接吗？（没有也行）", "发哪个平台、什么语言、多长？"],
                         do="编导把回答和已有资料写进 .clipmind/director/<任务名>/brief.json",
                         skill="script-write"))
    voiced = {f.parent.name.removesuffix("-试配") for f in _files_under(root, "manifest.json")}
    todo_voice = [f for f in scripts if f.stem not in voiced]
    plans = list(_files_under(root, "plan*.json"))
    sel = brief.get("selected_script") if brief else None
    if brief and brief.get("selection_problem"):
        return out(_step("select", f"{brief['selection_problem']}，选稿要重新核对。",
                         do=f"script_tool.py brief-check \"{brief['file']}\" → 用户确认后重新 select",
                         skill="script-write"))
    if not (set(f.stem for f in scripts) & voiced) and not plans:  # 一版都还没配音，才停在配音这步
        if brief and brief.get("angles") and not sel:
            return out(_step("select", f"有 {len(brief['angles'])} 个角度等你挑"
                             + (f"，我推荐 {brief['recommend']}" if brief.get("recommend") else "") + "。没选定之前不配音。",
                             ask="用哪一版？", do=f"用户选定后：script_tool.py select \"{brief['file']}\" <角度>",
                             skill="script-write"))
        pick = Path(sel) if sel else todo_voice[-1]
        tip = "可以用 ElevenLabs 配（你已经配好 Key），也可以用免费的 Kokoro AI 声音" if keys["elevenlabs"] else \
            "用免费的 Kokoro AI 声音配（不用 Key、不花钱，第一次会下载约 350 MB）。先让你试听几个声音挑一个"
        return out(_step("voice", (f"选定的是 {pick.name}。" if sel else f"脚本写好了（{len(scripts)} 版）。挑一版来配音，")
                         + tip + "。",
                         ask="用哪一版脚本？" if len(todo_voice) > 1 and not sel else "喜欢哪个声音？",
                         do=(f"voice.py make \"{pick}\" --voice <ElevenLabs voice_id 或免费声音名>" if keys["elevenlabs"]
                             else f"voice.py samples 生成试听 → 用户选声音 → voice.py make \"{pick}\" --voice <声音名>"),
                         skill="voiceover", scripts=[f.name for f in todo_voice]))
    if not plans:
        return out(_step("match", "配音好了，我让分镜师给每句台词挑镜头。", skill="script-match"))
    led = load(d / "ledger.json", {"uses": []})
    done_plans = {u.get("plan") for u in led.get("uses", [])}
    todo = [p for p in plans if (load(p, {}).get("title") or p.stem) not in done_plans]
    if todo:
        plan_file = todo[0]
        plan = load(plan_file, {})
        gaps = [ln.get("missing") for ln in plan.get("lines", []) if isinstance(ln.get("missing"), str) and ln["missing"].strip()]
        extra = {"note": f"分镜里有 {len(gaps)} 句缺镜头（{'；'.join(gaps[:3])}）：会先出字卡占位并生成补拍清单；"
                         "场景类可以交给 ai-shot，产品特写只能补拍"} if gaps else {}
        pid = plan.get("title") or plan_file.stem
        fmt = plan.get("format")
        # 先确认计划本身还成立（台词=配音=稿子、镜头都在），再看试片是不是这一版的（RC-02 / RC-03）
        mism = []
        errs, voice, idx = check_plan(root, plan, plan_file.resolve().parent, [], mism)
        if errs:
            return out(_step("fix_plan", f"{plan_file.name} 现在不能出片：" + "；".join(errs[:3])
                             + (f"（共 {len(errs)} 处）" if len(errs) > 3 else ""),
                             do="按 problems / mismatches 逐条处理后再运行 next；台词改了要重配的，付费配音先问用户",
                             skill="script-match", problems=errs, mismatches=mism, plan=str(plan_file)))
        try:
            ver, parts = version_of(root, plan, plan_file.resolve().parent, voice, idx, frame_size(fmt),
                                    int(plan.get("fps", 30)))
        except Stop as e:
            return out(_step("fix_plan", str(e), skill="script-match", plan=str(plan_file)))
        trial, why = trial_state(root, led, pid, ver)
        old = (led.get("trials") or {}).get(pid)
        trial_out = f"成片/{pid}-试片.mp4" if not old else f"成片/{pid}-试片-{ver[:6]}.mp4"  # keep old trials
        if trial and gaps:
            return out(_step("reshoot", f"试片出过了（{Path(trial['video']).name}），还有 {len(gaps)} 句缺镜头在用字卡占位。"
                             "补拍或换镜头之后，改 plan 再出新试片。",
                             ask="缺的镜头打算补拍，还是先交给 AI 摄影师试试？", shoot_list=str(Path(trial["video"]).with_name(
                                 Path(trial["video"]).stem + "-补拍清单.md")), skill="ai-shot", version=ver, **extra))
        if trial:
            ok = approval_of(led, pid, ver, trial)
            final_do = f"act.py render \"{plan_file}\" --out 成片/{pid}" + (f"-{fmt.replace(':', 'x')}" if fmt else "") + ".mp4"
            if ok:
                return out(_step("final", f"试片 {Path(trial['video']).name} 你已经确认过了，现在出正式版（会记下用了哪些镜头）。",
                                 do=final_do, skill="auto-edit", trial=trial["video"], version=ver))
            return out(_step("final", f"试片出过了（{Path(trial['video']).name}，就是现在这一版）。你看过没问题，我就出正式版（会记下用了哪些镜头）。",
                             ask="试片看过了吗？可以出正式版吗？",
                             do=f"用户说可以后：act.py approve \"{plan_file}\" → {final_do}",
                             skill="auto-edit", trial=trial["video"], version=ver))
        if old:   # there was a trial, but for another version: never ask the user to OK that one (RC-03)
            what = "、".join(_changed(old.get("parts"), parts)) if isinstance(old, dict) else ""
            ask = None if fmt else "发哪个平台？（抖音/TikTok 竖屏 9:16，小红书 3:4，B 站/YouTube 横屏 16:9）"
            return out(_step("edit", f"{why}{'（变了：' + what + '）' if what else ''}，旧试片不能拿来确认。先按现在的计划出一版新试片给你看。",
                             ask=ask, do=f"act.py render \"{plan_file}\" --out {trial_out} --no-ledger",
                             skill="auto-edit", stale_trial=old.get("video") if isinstance(old, dict) else old,
                             changed=what, version=ver, **extra))
        ask = None if fmt else "发哪个平台？（抖音/TikTok 竖屏 9:16，小红书 3:4，B 站/YouTube 横屏 16:9）"
        return out(_step("edit", "镜头配好了，可以出片了。先出一版试片给你看" + (f"（{fmt}）" if fmt else "") + "。",
                         ask=ask,
                         do=f"act.py check \"{plan_file}\" → act.py render \"{plan_file}\" --out {trial_out} --no-ledger",
                         skill="auto-edit", version=ver, **extra))
    n_final, n_files = _finals_count(led)
    sizes = f"（{n_files} 个尺寸文件）" if n_files > n_final else ""
    return out(_step("done", f"这一轮都做完了：{n_final} 条成片{sizes}。想做下一条，就写新脚本；拍了新素材，丢进素材库再叫我。",
                     ask="接下来想做什么？", fresh=sum(1 for s in tagged if uses_of(root).get(s["id"], 0) == 0)))



def _choice_report(e):
    rep = cm.stop_report(e)
    rep["library_conflict" if e.conflict else "pick_library"] = e.conflict or e.candidates
    rep["changed"] = "没有改动任何素材库"
    return rep


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = cm._library_first(argv)
    rest = argv[2:] if argv[:1] == ["--library"] else argv[1:] if argv and argv[0].startswith("--library=") else argv
    cmd = next((x for x in rest if not x.startswith("-")), None)
    if "--confirm-library" in argv:
        argv = [x for x in argv if x != "--confirm-library"]
        _CONFIRMED["yes"] = True
    if cmd not in ("check", "render", "doctor", "next", "approve"):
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
            write_agent_notes(lib)
            remember_library(lib)
            res["project"] = project_info(lib)
            out(res)
            return
        if cmd not in (None, "setup", "mcp"):
            # resolve the library once, up front, so a mix-up stops here with both paths instead of inside ClipMind
            lib_arg = argv[1] if argv[:1] == ["--library"] else argv[0].split("=", 1)[1] if argv and argv[0].startswith("--library=") else None
            try:
                library_root(lib_arg)
            except LibraryChoice as e:
                out(_choice_report(e)); sys.exit(2)
            except Stop:
                pass  # ClipMind reports its own message for "no library" etc.
        return cm.main(argv)
    p = argparse.ArgumentParser(prog="act.py", description="ReelCrew: doctor / next / check / render (other commands: ClipMind)")
    p.add_argument("--library")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("next", help="制片：看现在的情况，说下一步")
    s = sub.add_parser("render"); s.add_argument("plan"); s.add_argument("--out", required=True)
    s.add_argument("--overwrite", action="store_true"); s.add_argument("--no-ledger", action="store_true")
    s.add_argument("--format", help="画幅：9:16（默认）3:4 4:5 1:1 16:9 4:3，或 1080x1440"); s.add_argument("--fps", type=int)
    s.add_argument("--no-trial", action="store_true",
                   help="用户明确说不看试片、直接出正式版时才用（会记在成片记录里）")
    s = sub.add_parser("check"); s.add_argument("plan")
    s.add_argument("--format"); s.add_argument("--fps", type=int)
    s = sub.add_parser("approve", help="用户看过当前版本的试片、同意出正式版")
    s.add_argument("plan"); s.add_argument("--by", default=""); s.add_argument("--format"); s.add_argument("--fps", type=int)
    a = p.parse_args(argv)
    try:
        globals()["cmd_" + a.cmd](a)
    except LibraryChoice as e:
        out(_choice_report(e))
        sys.exit(2)
    except Stop as e:
        out(cm.stop_report(e))
        sys.exit(2)
    except subprocess.CalledProcessError as e:
        out(cm.ffmpeg_failed(e))
        sys.exit(3)


if __name__ == "__main__":
    main()
