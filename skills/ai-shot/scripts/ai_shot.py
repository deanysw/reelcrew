#!/usr/bin/env python3
"""AI 摄影师: when a shot is missing, generate it with an AI video model.

Three ways to generate, all ending in the same place (the library's AI镜头/ folder):
  api     built-in Seedance (BytePlus ModelArk) adapter, needs ARK_API_KEY
  mcp     your AI assistant calls a video tool it already has (e.g. LibTV MCP),
          then `import` brings the file in
  manual  copy the prompt into any website, download, then `import`
"""
import argparse, base64, datetime, getpass, json, os, shutil, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "content-library" / "scripts"))
import act  # noqa: E402

AI_DIR = "AI镜头"
KEY_FILE = act.CONF_DIR / "seedance.key"
ARK = os.environ.get("ARK_BASE_URL", "https://ark.ap-southeast.bytepluses.com/api/v3")
DEFAULT_MODEL = os.environ.get("SEEDANCE_MODEL", "dreamina-seedance-2-0-260128")
RATIOS = ["9:16", "3:4", "1:1", "4:3", "16:9", "21:9"]


def out(o):
    print(json.dumps(o, ensure_ascii=False, indent=2))


def stop(msg, code=2):
    out({"ok": False, "stop": msg})
    sys.exit(code)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def log_path(root):
    return act.data_dir(root) / "ai-shots.json"


def record(root, entry):
    p = log_path(root)
    data = act.load(p, {"schema": act.SCHEMA, "items": []})
    data["items"].append(entry)
    act.save(p, data)


# ---------- brief ----------

def cmd_brief(a):
    root = act.library_root(a.library)
    idx = act.index_of(root)
    folder = Path(a.out).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    refs = []
    for sid in a.ref or []:
        s = idx["shots"].get(sid)
        if not s:
            stop(f"没有这个参考镜头: {sid}")
        jpg = folder / f"ref-{sid}.jpg"
        mid = (s["start"] + s["end"]) / 2
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{mid:.3f}", "-i", str(root / s["source"]),
                        "-frames:v", "1", "-vf", "scale=-2:720", str(jpg)], check=True, timeout=60)
        refs.append(jpg.name)
    req = {"line": a.line, "need": a.need, "prompt": a.prompt or "", "ratio": a.ratio, "seconds": a.seconds,
           "references": refs, "audio": False, "created": now(),
           "rules": ["只补场景、氛围、人物动作、开头钩子；不生成产品特写和功能证明",
                     "画面里不出现文字、Logo、其他品牌", "风格贴近参考图（光线、色调、机位）"]}
    act.save(folder / "request.json", req)
    out({"ok": True, "request": str(folder / "request.json"), "references": refs,
         "next": "把 prompt 写好（英文更稳），再 generate / 或交给 MCP 工具 / 或手动生成后 import"})


# ---------- api: seedance ----------

GET_KEY = "https://console.byteplus.com/ark"


def save_key(k):
    act.CONF_DIR.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(k, encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)


def ask_key():
    """缺 Key 时主动问：终端里直接问；被 AI 助手调用时返回结构化提示，让助手去问用户。"""
    script = Path(__file__).resolve()
    if sys.stdin.isatty() and sys.stderr.isatty():
        print("这一步要用 Seedance 生成镜头，但还没有 API Key（BytePlus ModelArk）。", file=sys.stderr)
        print(f"  有的话：直接粘贴回车（不会显示，只存本机）。没有可以去这里开通：{GET_KEY}", file=sys.stderr)
        print("  不想用 API：直接回车，改用视频工具的 MCP，或在任意 AI 视频工具里生成后 import。", file=sys.stderr)
        k = getpass.getpass("ModelArk API Key: ").strip()
        if k:
            save_key(k)
            print(f"已保存到 {KEY_FILE}（权限 600），继续。", file=sys.stderr)
            return k
    out({"ok": False, "need_key": "seedance",
         "ask_user": "这一步要用 Seedance 生成镜头，你有 BytePlus ModelArk 的 API Key 吗？",
         "if_yes": f"请在你自己的终端里运行：python3 {script} set-key ，粘贴后回车（不会显示）。别把 Key 发在聊天里。",
         "if_no": [f"去 {GET_KEY} 开通拿一个",
                   "有接了视频工具的 MCP（如 LibTV）就让助手直接用它",
                   "在任意 AI 视频工具里按 request.json 的 prompt 生成，再 ai_shot.py import"]})
    sys.exit(5)


def ark_key():
    k = os.environ.get("ARK_API_KEY")
    if not k and KEY_FILE.is_file():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    return k or ask_key()


def ark(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(ARK + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + ark_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        stop(f"Seedance 返回 {e.code}: {e.read()[:300].decode('utf-8', 'replace')}", 3)
    except (urllib.error.URLError, TimeoutError) as e:
        stop(f"网络问题（{e}）。任务可能已提交：先运行 ai_shot.py status 查看，别直接重跑以免重复扣费", 4)


def data_url(p):
    return "data:image/jpeg;base64," + base64.b64encode(Path(p).read_bytes()).decode()


def cmd_set_key(a):
    k = getpass.getpass("粘贴 BytePlus ModelArk API Key（不会显示）: ").strip()
    if not k:
        stop("没有输入")
    save_key(k)
    out({"ok": True, "saved": str(KEY_FILE)})


def placeholder(dst, seconds, ratio, text):
    w, h = {"9:16": (720, 1280), "3:4": (720, 960), "1:1": (720, 720), "4:3": (960, 720),
            "16:9": (1280, 720), "21:9": (1680, 720)}[ratio]
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"gradients=s={w}x{h}:d={seconds}:speed=0.02", "-r", "24", "-pix_fmt", "yuv420p", str(dst)],
                   check=True, timeout=120)


def cmd_generate(a):
    root = act.library_root(a.library)
    req_path = Path(a.request).expanduser().resolve()
    req = json.loads(req_path.read_text(encoding="utf-8"))
    if not req.get("prompt"):
        stop("request.json 里还没写 prompt")
    if req["ratio"] not in RATIOS:
        stop(f"ratio 只能是 {RATIOS}")
    name = a.name or req_path.parent.name
    dst = root / AI_DIR / f"{name}.mp4"
    if dst.exists():
        stop(f"{dst} 已存在，换个 --name")
    dst.parent.mkdir(parents=True, exist_ok=True)
    seconds = max(4, min(15, int(req.get("seconds", 5))))
    if a.dry_run:
        # Never put a placeholder into the library: it could slip into a real edit.
        prev = req_path.parent / "dry-run-placeholder.mp4"
        placeholder(prev, seconds, req["ratio"], req["prompt"])
        out({"ok": True, "dry_run": True, "placeholder": str(prev),
             "note": "试跑：没有调用 API、没有扣费，占位视频没有放进素材库。真生成去掉 --dry-run。"})
        return
    else:
        content = [{"type": "text", "text": req["prompt"]}]
        for r in req.get("references", []):
            content.append({"type": "image_url", "image_url": {"url": data_url(req_path.parent / r)},
                            "role": "reference_image"})
        body = {"model": a.model, "content": content, "ratio": req["ratio"], "duration": seconds,
                "resolution": a.resolution, "generate_audio": bool(req.get("audio")), "watermark": False}
        task = ark("POST", "/contents/generations/tasks", body)
        (req_path.parent / "task.json").write_text(json.dumps({"id": task["id"], "model": a.model}), encoding="utf-8")
        print(f"已提交任务 {task['id']}，等待生成…", file=sys.stderr)
        deadline = time.time() + a.wait
        while True:
            r = ark("GET", f"/contents/generations/tasks/{task['id']}")
            st = r.get("status")
            if st == "succeeded":
                url = (r.get("content") or {}).get("video_url")
                with urllib.request.urlopen(url, timeout=300) as resp, open(dst, "wb") as f:
                    shutil.copyfileobj(resp, f)
                break
            if st in ("failed", "expired", "cancelled"):
                stop(f"生成失败: {st} {r.get('error')}", 5)
            if time.time() > deadline:
                stop(f"还没生成完（任务 {task['id']}）。稍后运行 ai_shot.py status {req_path} 取回", 6)
            time.sleep(10)
    record(root, {"file": f"{AI_DIR}/{dst.name}", "via": "api:seedance" if not a.dry_run else "dry-run",
                  "model": a.model if not a.dry_run else "placeholder", "task": task.get("id"),
                  "prompt": req["prompt"], "line": req.get("line"), "at": now()})
    out(split_into_library(root, dst, a.library))


def cmd_status(a):
    req_path = Path(a.request).expanduser().resolve()
    t = json.loads((req_path.parent / "task.json").read_text(encoding="utf-8"))
    out(ark("GET", f"/contents/generations/tasks/{t['id']}"))


# ---------- import (mcp / manual) ----------

def split_into_library(root, dst, lib_arg):
    rel = dst.relative_to(root).as_posix()
    cmd = [sys.executable, str(HERE.parents[2] / "content-library" / "scripts" / "act.py")]
    if lib_arg:
        cmd += ["--library", lib_arg]
    r = subprocess.run(cmd + ["split", rel], capture_output=True, text=True)  # 用默认阈值：AI 片镜头变化柔和，0.6 会只切出 1 个
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = {"raw": r.stdout[-500:]}
    return {"ok": r.returncode == 0, "video": str(dst), "split": res,
            "next": "交给场记打标：AI 镜头会自动带 ai_generated 标记；用 pending 看预览图"}


def cmd_import(a):
    root = act.library_root(a.library)
    src = Path(a.video).expanduser().resolve()
    if not src.is_file():
        stop(f"找不到文件: {src}")
    name = a.name or src.stem
    dst = root / AI_DIR / f"{name}{src.suffix.lower()}"
    if dst.exists():
        stop(f"{dst} 已存在，换个 --name")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    prompt = a.prompt
    if a.request:
        prompt = prompt or json.loads(Path(a.request).read_text(encoding="utf-8")).get("prompt")
    record(root, {"file": f"{AI_DIR}/{dst.name}", "via": a.via, "tool": a.tool, "prompt": prompt, "at": now()})
    out(split_into_library(root, dst, a.library))


def _library_first(argv):
    """Allow --library anywhere on the command line (argparse wants it before the subcommand)."""
    argv = list(argv)
    for i, x in enumerate(argv):
        if x == "--library" and i + 1 < len(argv):
            return [x, argv[i + 1]] + argv[:i] + argv[i + 2:]
        if x.startswith("--library="):
            return [x] + argv[:i] + argv[i + 1:]
    return argv


def main():
    p = argparse.ArgumentParser(prog="ai_shot.py")
    p.add_argument("--library")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("brief", help="为缺的镜头建一份生成需求")
    s.add_argument("--line", required=True, help="这个镜头对应的台词")
    s.add_argument("--need", required=True, help="缺的画面，一句话")
    s.add_argument("--prompt", help="生成用的描述词（也可以之后再写进 request.json）")
    s.add_argument("--ref", nargs="*", help="参考镜头 id（取中间帧做风格参考）")
    s.add_argument("--ratio", default="9:16", choices=RATIOS)
    s.add_argument("--seconds", type=int, default=5)
    s.add_argument("--out", required=True, help="需求文件夹")
    sub.add_parser("set-key")
    s = sub.add_parser("generate", help="用内置 Seedance API 生成")
    s.add_argument("request"); s.add_argument("--name"); s.add_argument("--model", default=DEFAULT_MODEL)
    s.add_argument("--resolution", default="720p"); s.add_argument("--wait", type=int, default=900)
    s.add_argument("--dry-run", action="store_true", help="不调用 API，生成占位视频走通流程")
    s = sub.add_parser("status"); s.add_argument("request")
    s = sub.add_parser("import", help="导入 MCP 工具或网站生成的视频")
    s.add_argument("video"); s.add_argument("--name"); s.add_argument("--request"); s.add_argument("--prompt")
    s.add_argument("--via", default="manual", choices=["mcp", "manual"]); s.add_argument("--tool", default="")
    a = p.parse_args(_library_first(sys.argv[1:]))
    try:
        {"brief": cmd_brief, "set-key": cmd_set_key, "generate": cmd_generate, "status": cmd_status,
         "import": cmd_import}[a.cmd](a)
    except act.LibraryChoice as e:
        out(act._choice_report(e)); sys.exit(2)
    except act.Stop as e:
        stop(str(e))


if __name__ == "__main__":
    main()
