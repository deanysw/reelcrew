#!/usr/bin/env python3
"""ReelCrew - one script behind every skill.

Turns any folder of raw videos into a searchable shot library:
split -> tag -> find -> plan -> render. Needs Python 3.9+ and FFmpeg only.
Original videos are never modified, moved or copied.
"""
import argparse, datetime, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
VERSION = "0.1.0"
SCHEMA = "reelcrew/v1"
DATA = ".reelcrew"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reelcrew"
RISK = ["可直接使用", "需要人工确认", "产品形态存疑", "画面不可用"]
USAGE = ["hook", "pain", "demo", "proof", "scene", "cta"]
REQUIRED = ["shot_title", "description", "product", "scene", "action", "shot_type",
            "selling_points", "script_usage", "hook_score", "risk_status"]
FORMATS = {"9:16": (1080, 1920), "3:4": (1080, 1440), "4:5": (1080, 1350), "1:1": (1080, 1080),
           "16:9": (1920, 1080), "4:3": (1440, 1080)}
BANNED_WORDS = ["可能", "无法确认", "maybe", "possibly"]


class Stop(Exception):
    pass


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------- library location ----------

def library_root(arg=None):
    raw = arg or os.environ.get("REELCREW_LIBRARY")
    if not raw and (CONF_DIR / "library.txt").is_file():
        raw = (CONF_DIR / "library.txt").read_text(encoding="utf-8").strip()
    if not raw:
        raise Stop("还没有素材库。先运行: act.py init --library <你的素材文件夹>")
    root = Path(raw).expanduser().resolve()
    if not root.is_dir():
        raise Stop(f"素材文件夹不存在或未连接: {root}")
    if not (root / DATA).is_dir():
        raise Stop(f"{root} 还没初始化。运行: act.py init --library \"{root}\"")
    return root


def data_dir(root):
    return root / DATA


def load(path, default):
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


class Lock:
    """Directory lock so two people/AIs never write the index at once."""

    def __init__(self, root):
        self.p = data_dir(root) / "write.lock"

    def __enter__(self):
        try:
            self.p.mkdir()
        except FileExistsError:
            raise Stop(f"有人正在写素材库（{self.p} 存在）。等对方结束；确认无人使用后可手动删除该文件夹。")
        (self.p / "owner.txt").write_text(f"{os.getpid()} {now()}", encoding="utf-8")
        return self

    def __exit__(self, *a):
        shutil.rmtree(self.p, ignore_errors=True)


def index_of(root):
    return load(data_dir(root) / "index.json", {"schema": SCHEMA, "shots": {}, "sources": {}})


def config_of(root):
    return load(data_dir(root) / "config.json", {"max_uses": 3, "split_max_seconds": 600, "split_max_shots": 60})


def products_of(root):
    p = data_dir(root) / "products.md"
    if not p.is_file():
        return []
    return [m.strip() for m in re.findall(r"^##\s+(.+)$", p.read_text(encoding="utf-8"), re.M)]


# ---------- ffmpeg helpers ----------

def need_ffmpeg():
    for b in ("ffmpeg", "ffprobe"):
        if not shutil.which(b):
            raise Stop("缺 FFmpeg。运行 act.py setup 自动安装")


def install_plan():
    if shutil.which("brew"):
        return ["brew", "install", "ffmpeg"]
    if shutil.which("winget"):
        return ["winget", "install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements", "--accept-package-agreements"]
    if shutil.which("choco"):
        return ["choco", "install", "-y", "ffmpeg"]
    for pm, args in (("apt-get", ["install", "-y", "ffmpeg"]), ("dnf", ["install", "-y", "ffmpeg"]),
                     ("pacman", ["-S", "--noconfirm", "ffmpeg"])):
        if shutil.which(pm):
            return (["sudo"] if os.geteuid() != 0 and shutil.which("sudo") else []) + [pm] + args
    return None


def cmd_setup(a):
    """Install what the crew needs (FFmpeg). Python itself is already running."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        out({"ok": True, "ffmpeg": "已安装", "python": sys.version.split()[0]})
        return
    plan = install_plan()
    if not plan:
        if sys.platform == "darwin":
            raise Stop("Mac 上没有 Homebrew。先在终端运行 https://brew.sh 首页那行安装命令，再运行 act.py setup")
        raise Stop("没找到包管理器，请从 https://ffmpeg.org/download.html 下载安装 FFmpeg")
    print("正在安装 FFmpeg: " + " ".join(plan), file=sys.stderr)
    r = subprocess.run(plan)
    ok = r.returncode == 0 and bool(shutil.which("ffmpeg"))
    out({"ok": ok, "ran": " ".join(plan),
         "note": "装好了" if ok else "安装没完成；Windows 装完需要重开终端，其他情况按上面的报错处理"})


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, timeout=60)
    try:
        d = float(r.stdout.strip())
    except ValueError:
        raise Stop(f"读不出时长: {path}")
    if not math.isfinite(d) or d <= 0:
        raise Stop(f"时长异常: {path}")
    return d


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scene_edges(path, length, threshold):
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                        f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
                       capture_output=True, timeout=900)
    edges = [0.0]
    for t in re.findall(rb"pts_time:\s*([0-9.]+)", r.stderr):
        v = float(t)
        if edges[-1] + 0.8 < v < length - 0.5:
            edges.append(v)
    edges.append(length)
    return edges


def contact_sheet(src, a, b, dst):
    """Three frames side by side (start / middle / end) for the tagger to look at."""
    with tempfile.TemporaryDirectory() as td:
        frames = []
        for i, ratio in enumerate((0.12, 0.5, 0.88)):
            ts = a + (b - a) * ratio
            f = Path(td) / f"{i}.jpg"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{ts:.3f}", "-i", str(src),
                            "-frames:v", "1", "-vf", "scale=-2:480", str(f)], check=True, timeout=60)
            frames.append(f)
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
        for f in frames:
            args += ["-i", str(f)]
        args += ["-filter_complex", "[0][1][2]hstack=inputs=3", "-q:v", "4", str(dst)]
        subprocess.run(args, check=True, timeout=60)


# ---------- commands ----------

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


def cmd_init(a):
    root = Path(a.library).expanduser().resolve()
    if not root.is_dir():
        raise Stop(f"文件夹不存在: {root}")
    d = data_dir(root)
    (d / "sheets").mkdir(parents=True, exist_ok=True)
    if not (d / "products.md").exists():
        (d / "products.md").write_text(PRODUCTS_TEMPLATE, encoding="utf-8")
    if not (d / "config.json").exists():
        save(d / "config.json", config_of(root))
    if not (d / "index.json").exists():
        save(d / "index.json", {"schema": SCHEMA, "shots": {}, "sources": {}})
    if not (d / "ledger.json").exists():
        save(d / "ledger.json", {"schema": SCHEMA, "uses": []})
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    (CONF_DIR / "library.txt").write_text(str(root), encoding="utf-8")
    out({"ok": True, "library": str(root), "next": f"编辑 {d / 'products.md'} 写清你的产品，然后运行 split"})


def cmd_doctor(a):
    checks = {"python": sys.version.split()[0], "ffmpeg": bool(shutil.which("ffmpeg")),
              "ffprobe": bool(shutil.which("ffprobe"))}
    try:
        root = library_root(a.library)
        idx = index_of(root)
        shots = idx["shots"].values()
        checks.update(library=str(root), products=products_of(root),
                      shots_total=len(idx["shots"]),
                      shots_untagged=sum(1 for s in shots if s["status"] == "待打标"),
                      shots_tagged=sum(1 for s in shots if s["status"] == "已打标"),
                      locked=(data_dir(root) / "write.lock").exists())
    except Stop as e:
        checks["library"] = str(e)
    checks["keys"] = {
        "elevenlabs": "已配置" if os.environ.get("ELEVENLABS_API_KEY") or (CONF_DIR / "elevenlabs.key").is_file()
        else "没有（配音时会问你；也可用免费系统声音）",
        "seedance": "已配置" if os.environ.get("ARK_API_KEY") or (CONF_DIR / "seedance.key").is_file()
        else "没有（生成 AI 镜头时会问你；也可用 MCP 或手动导入）"}
    checks["ok"] = checks["ffmpeg"] and checks["ffprobe"] and "shots_total" in checks
    if not (checks["ffmpeg"] and checks["ffprobe"]):
        checks["fix"] = "运行 act.py setup 自动安装 FFmpeg"
    elif checks.get("products") in ([], ["示例产品"]):
        checks["ok"] = False
        checks["fix"] = "products.md 还是示例：先把「示例产品」换成你自己的产品名、外观和卖点，再开工"
    out(checks)


def walk_videos(root):
    rendered = set(load(data_dir(root) / "ledger.json", {}).get("renders", []))
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] == DATA or any(x.startswith(".") for x in rel.parts):
            continue
        if p.is_file() and p.suffix.lower() in VIDEO_EXT:
            if (p.parent / "request.json").exists() or str(p.resolve()) in rendered:
                continue  # AI 摄影师的需求文件夹、自己剪出来的成片，都不是素材
            yield p, rel.as_posix()


def cmd_scan(a):
    root = library_root(a.library)
    idx = index_of(root)
    new = []
    for p, rel in walk_videos(root):
        known = idx["sources"].get(rel)
        if not known or known["size"] != p.stat().st_size:
            new.append({"path": rel, "mb": round(p.stat().st_size / 1e6, 1)})
    out({"library": str(root), "new_videos": len(new), "items": new[: a.limit]})


def cmd_split(a):
    need_ffmpeg()
    root = library_root(a.library)
    cfg = config_of(root)
    if a.all_new:
        idx = index_of(root)
        targets = [rel for p, rel in walk_videos(root)
                   if rel not in idx["sources"] or idx["sources"][rel]["size"] != p.stat().st_size]
    else:
        targets = a.paths
    if not targets:
        out({"ok": True, "split": 0, "note": "没有新视频"})
        return
    targets = targets[: a.max_files]
    report = []
    for rel in targets:
        p = (root / rel).resolve()
        try:
            if root not in p.parents or not p.is_file() or p.suffix.lower() not in VIDEO_EXT:
                raise Stop("只接受素材库里的视频文件（相对路径）")
            rel = p.relative_to(root).as_posix()
            before = (p.stat().st_size, p.stat().st_mtime_ns)
            length = duration(p)
            if length > cfg["split_max_seconds"]:
                raise Stop(f"超过 {cfg['split_max_seconds']} 秒，请先手动剪短或调大 config.json")
            digest = sha256(p)
            edges = scene_edges(p, length, a.threshold)
            if len(edges) - 1 > cfg["split_max_shots"]:
                raise Stop(f"切出 {len(edges)-1} 个镜头，超过上限 {cfg['split_max_shots']}，调高 --threshold 再试")
            shots = []
            for i, (s, e) in enumerate(zip(edges, edges[1:]), 1):
                sid = f"{digest[:10]}-{i:02d}"
                sheet = data_dir(root) / "sheets" / f"{sid}.jpg"
                contact_sheet(p, s, e, sheet)
                shots.append({"id": sid, "source": rel, "source_sha256": digest, "start": round(s, 3),
                              "end": round(e, 3), "sheet": sheet.relative_to(root).as_posix(),
                              "status": "待打标", "tags": None, "created": now()})
            if (p.stat().st_size, p.stat().st_mtime_ns) != before:
                raise Stop("拆条过程中文件被改动，本次作废")
            with Lock(root):
                idx = index_of(root)
                for s in shots:
                    old = idx["shots"].get(s["id"])
                    if old and old["status"] == "已打标":
                        continue
                    idx["shots"][s["id"]] = s
                idx["sources"][rel] = {"size": before[0], "sha256": digest, "seconds": round(length, 2),
                                       "shots": len(shots), "split_at": now()}
                save(data_dir(root) / "index.json", idx)
            report.append({"path": rel, "shots": len(shots)})
        except (Stop, subprocess.SubprocessError) as e:
            report.append({"path": rel, "error": str(e)})
    out({"ok": all("error" not in r for r in report), "results": report,
         "next": "运行 pending 查看待打标镜头"})


def cmd_pending(a):
    root = library_root(a.library)
    idx = index_of(root)
    items = [{"id": s["id"], "sheet": str(root / s["sheet"]), "source": s["source"],
              "seconds": round(s["end"] - s["start"], 2)}
             for s in idx["shots"].values() if s["status"] == "待打标"]
    out({"pending": len(items), "products": products_of(root), "items": items[: a.limit],
         "next": "逐张看 sheet 图片，按 tag-schema 写 JSON，然后运行 tag --file"})


def validate_tag(t, products):
    errs = []
    for k in REQUIRED:
        v = t.get(k)
        if v is None or v == "" or (v == [] and k != "selling_points"):
            errs.append(f"缺少 {k}")
    if t.get("risk_status") not in RISK:
        errs.append(f"risk_status 只能是 {RISK}")
    if t.get("product") not in products + ["未识别", "无产品"]:
        errs.append(f"product 必须是产品识别卡里的名字、「无产品」（画面里本来就没有产品）或「未识别」: {products}")
    if t.get("product") == "未识别" and t.get("risk_status") == "可直接使用":
        errs.append("未识别的镜头不能标 可直接使用")
    hs = t.get("hook_score")
    if not isinstance(hs, int) or not 1 <= hs <= 10:
        errs.append("hook_score 是 1-10 的整数")
    for k in ("selling_points", "script_usage"):
        if not isinstance(t.get(k), list):
            errs.append(f"{k} 必须是列表")
    bad = [u for u in t.get("script_usage") or [] if u not in USAGE]
    if bad:
        errs.append(f"script_usage 只能用 {USAGE}")
    desc = str(t.get("description", ""))
    if any(w in desc.lower() for w in BANNED_WORDS):
        errs.append("description 只写看得见的事实；拿不准的写进 notes 并把 risk_status 设为 需要人工确认")
    return errs


def cmd_tag(a):
    root = library_root(a.library)
    rows = json.loads(Path(a.file).read_text(encoding="utf-8"))
    if isinstance(rows, dict):
        rows = [rows]
    products = products_of(root)
    problems, ok = {}, []
    idx = index_of(root)
    for t in rows:
        sid = t.get("id")
        if sid not in idx["shots"]:
            problems[str(sid)] = ["素材库里没有这个镜头 id"]
            continue
        errs = validate_tag(t, products)
        if errs:
            problems[sid] = errs
        else:
            ok.append(t)
    if problems and not a.partial:
        out({"ok": False, "written": 0, "problems": problems,
             "note": "整批没写入。修好后重跑，或加 --partial 只写通过的"})
        sys.exit(1)
    with Lock(root):
        idx = index_of(root)
        for t in ok:
            s = idx["shots"][t["id"]]
            s["tags"] = {k: v for k, v in t.items() if k != "id"}
            if s["source"].startswith("AI镜头/"):
                s["tags"]["ai_generated"] = True
            s["status"] = "已打标"
            s["tagged_at"] = now()
            s["tagged_by"] = a.by
        save(data_dir(root) / "index.json", idx)
    out({"ok": not problems, "written": len(ok), "problems": problems})


def uses_of(root):
    led = load(data_dir(root) / "ledger.json", {"uses": []})
    c, seen = {}, set()
    for u in led["uses"]:
        key = (u["shot"], u.get("plan") or u.get("video"))
        if key in seen:
            continue  # 同一条视频出多个画幅，只算用一次
        seen.add(key)
        c[u["shot"]] = c.get(u["shot"], 0) + 1
    return c


def tokens(text):
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    return set(words) | {a + b for a, b in zip(cjk, cjk[1:])} | set(cjk)


def cmd_find(a):
    root = library_root(a.library)
    idx = index_of(root)
    cap = config_of(root)["max_uses"]
    used = uses_of(root)
    q = tokens(a.query)
    hits = []
    for s in idx["shots"].values():
        t = s.get("tags")
        if s["status"] != "已打标" or not t:
            continue
        if a.product and t["product"] not in (a.product, "无产品"):
            continue
        if a.usage and a.usage not in t["script_usage"]:
            continue
        if a.no_ai and t.get("ai_generated"):
            continue
        if t["risk_status"] in ("画面不可用",) or (t["risk_status"] != "可直接使用" and not a.include_review):
            continue
        n = used.get(s["id"], 0)
        if n >= cap and not a.include_used:
            continue
        hay = " ".join(str(v) for k, v in t.items() if k != "notes")
        score = len(q & tokens(hay)) + (t["hook_score"] / 10 if a.usage == "hook" else 0)
        if score <= 0 and q:
            continue
        hits.append({"id": s["id"], "score": round(score, 2), "title": t["shot_title"],
                     "description": t["description"], "product": t["product"],
                     "usage": t["script_usage"], "seconds": round(s["end"] - s["start"], 2),
                     "ai_generated": bool(t.get("ai_generated")),
                     "used": n, "risk": t["risk_status"], "sheet": str(root / s["sheet"])})
    hits.sort(key=lambda h: (-h["score"], h["used"]))
    out({"query": a.query, "found": len(hits), "items": hits[: a.limit]})


def cmd_show(a):
    root = library_root(a.library)
    s = index_of(root)["shots"].get(a.id)
    if not s:
        raise Stop("没有这个镜头 id")
    s = dict(s, used=uses_of(root).get(a.id, 0), source_abs=str(root / s["source"]), sheet_abs=str(root / s["sheet"]))
    out(s)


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


def cmd_usage(a):
    root = library_root(a.library)
    cap = config_of(root)["max_uses"]
    used = uses_of(root)
    idx = index_of(root)
    tagged = [s for s in idx["shots"].values() if s["status"] == "已打标"]
    out({"max_uses": cap, "tagged": len(tagged),
         "fresh": sum(1 for s in tagged if used.get(s["id"], 0) == 0),
         "used_up": sum(1 for s in tagged if used.get(s["id"], 0) >= cap),
         "top": sorted(({"id": k, "uses": v} for k, v in used.items()), key=lambda x: -x["uses"])[:10]})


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
    """制片：看一眼现在的情况，用大白话说下一步该做什么。一次只给一步。"""
    keys = {"elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY") or (CONF_DIR / "elevenlabs.key").is_file()),
            "seedance": bool(os.environ.get("ARK_API_KEY") or (CONF_DIR / "seedance.key").is_file())}
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return out(_step("setup", "先装一下视频处理工具 FFmpeg，我来装，大概一两分钟。",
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
    videos = list(walk_videos(root))
    if not videos and not idx["shots"]:
        return out(_step("footage", f"素材库还是空的。把拍好的视频（手机原片就行）放进 {root} 里，告诉我一声。",
                         ask="视频放进去了吗？"))
    new = [rel for p, rel in videos if rel not in idx["sources"]]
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
                         ask="这条视频发哪个平台？想突出哪个卖点？有想参考的爆款视频链接吗？（没有也行）",
                         skill="script-write"))
    voiced = {f.parent.name for f in _files_under(root, "manifest.json")}
    todo_voice = [f for f in scripts if f.stem not in voiced]
    plans = list(_files_under(root, "plan*.json"))
    if todo_voice and not plans:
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
        return out(_step("edit", "镜头配好了，可以出片了。先出一版试片给你看。",
                         ask="发哪个平台？（抖音/TikTok 竖屏 9:16，小红书 3:4，B 站/YouTube 横屏 16:9）",
                         do=f"act.py check \"{todo[0]}\" → act.py render ... --no-ledger 试片",
                         skill="auto-edit", note="分镜里有缺镜头的句子：场景类交给 ai-shot，产品特写只能补拍"))
    return out(_step("done", f"这一轮都做完了：{len(led.get('renders', []))} 条成片。想做下一条，就写新脚本；拍了新素材，丢进素材库再叫我。",
                     ask="接下来想做什么？", fresh=sum(1 for s in tagged if uses_of(root).get(s["id"], 0) == 0)))


def _library_first(argv):
    """Allow --library anywhere on the command line (argparse wants it before the subcommand)."""
    argv = list(argv)
    for i, x in enumerate(argv):
        if x == "--library" and i + 1 < len(argv):
            return [x, argv[i + 1]] + argv[:i] + argv[i + 2:]
        if x.startswith("--library="):
            return [x] + argv[:i] + argv[i + 1:]
    return argv


def main(argv=None):
    p = argparse.ArgumentParser(prog="act.py", description="ReelCrew shot library")
    p.add_argument("--library", help="素材库文件夹（默认用 init 记住的那个，或环境变量 REELCREW_LIBRARY）")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init"); s.add_argument("library_path", nargs="?")
    sub.add_parser("doctor")
    sub.add_parser("next", help="制片：看现在的情况，说下一步")
    sub.add_parser("setup")
    s = sub.add_parser("scan"); s.add_argument("--limit", type=int, default=50)
    s = sub.add_parser("split"); s.add_argument("paths", nargs="*"); s.add_argument("--all-new", action="store_true")
    s.add_argument("--threshold", type=float, default=0.32); s.add_argument("--max-files", type=int, default=20)
    s = sub.add_parser("pending"); s.add_argument("--limit", type=int, default=30)
    s = sub.add_parser("tag"); s.add_argument("--file", required=True); s.add_argument("--by", default="ai")
    s.add_argument("--partial", action="store_true")
    s = sub.add_parser("find"); s.add_argument("query", nargs="?", default="")
    s.add_argument("--product"); s.add_argument("--usage", choices=USAGE); s.add_argument("--limit", type=int, default=10)
    s.add_argument("--include-review", action="store_true"); s.add_argument("--include-used", action="store_true")
    s.add_argument("--no-ai", action="store_true", help="不要 AI 生成的镜头")
    s = sub.add_parser("show"); s.add_argument("id")
    s = sub.add_parser("check"); s.add_argument("plan")
    s = sub.add_parser("render"); s.add_argument("plan"); s.add_argument("--out", required=True)
    s.add_argument("--overwrite", action="store_true"); s.add_argument("--no-ledger", action="store_true")
    s.add_argument("--format", help="画幅：9:16（默认）3:4 4:5 1:1 16:9 4:3，或 1080x1440"); s.add_argument("--fps", type=int)
    sub.add_parser("usage")
    a = p.parse_args(_library_first(sys.argv[1:] if argv is None else argv))
    if a.cmd == "init":
        a.library = a.library_path or a.library
        if not a.library:
            p.error("init 需要素材文件夹路径")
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
