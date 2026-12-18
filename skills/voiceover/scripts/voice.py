#!/usr/bin/env python3
"""Voiceover: one script file -> one audio file per line.

Providers:
  elevenlabs  (recommended) natural voices, paid, needs an API key
  system      free, offline: macOS `say` / Linux `espeak-ng`; good for drafts
  import      any other tool or a human recording: bring your own audio files

Each non-empty line of the script becomes line-NN.mp3 plus manifest.json, so
the editor knows exactly how long every sentence is. Lines already made with
the same text, voice and model are never paid for twice.
"""
import argparse, getpass, hashlib, json, os, shutil, subprocess, sys, tempfile, urllib.error, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
API = "https://api.elevenlabs.io/v1"
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reelcrew"
KEY_FILE = CONF_DIR / "elevenlabs.key"
DEFAULT_MODEL = "eleven_multilingual_v2"


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def stop(msg, code=2):
    out({"ok": False, "stop": msg})
    sys.exit(code)


def api_key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k and KEY_FILE.is_file():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    if not k:
        stop("没有 ElevenLabs Key。运行: voice.py set-key （输入时不显示，不要把 Key 发在聊天里）")
    return k


def request(path, body=None, accept="application/json"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method="POST" if data else "GET",
                                 headers={"xi-api-key": api_key(), "Content-Type": "application/json",
                                          "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        stop(f"ElevenLabs 返回 {e.code}: {detail}", 3)
    except (urllib.error.URLError, TimeoutError) as e:
        stop(f"网络超时或断开（{e}）。不会自动重试，以免重复扣费；稍后再运行同一命令即可续做。", 4)


def cmd_set_key(a):
    k = getpass.getpass("粘贴 ElevenLabs API Key（不会显示）: ").strip()
    if not k:
        stop("没有输入")
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(k, encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)
    out({"ok": True, "saved": str(KEY_FILE), "note": "只保存在本机，权限 600"})


def cmd_voices(a):
    data = json.loads(request("/voices"))
    out([{"voice_id": v["voice_id"], "name": v["name"],
          "labels": v.get("labels", {})} for v in data.get("voices", [])])


def cmd_balance(a):
    d = json.loads(request("/user/subscription"))
    out({"used": d.get("character_count"), "limit": d.get("character_limit"),
         "left": (d.get("character_limit") or 0) - (d.get("character_count") or 0)})


def script_lines(path):
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l and not l.startswith("#")]


def fingerprint(text, voice, model):
    return hashlib.sha256(f"{voice}|{model}|{text}".encode()).hexdigest()[:16]


def silent(dst, text):
    secs = max(1.0, len(text.split()) / 2.6 if text.isascii() else len(text) / 4.5)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", f"{secs:.2f}", "-q:a", "4", str(dst)], check=True)


def system_tts(dst, text, voice):
    cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
    if (not voice or voice == "default") and cjk:
        # Default system voices are usually English and mangle Chinese; pick a Mandarin one.
        voice = "Tingting" if shutil.which("say") else "cmn"
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / "raw.aiff"
        if shutil.which("say"):
            cmd = ["say", "-o", str(raw)] + (["-v", voice] if voice and voice != "default" else []) + [text]
        elif shutil.which("espeak-ng") or shutil.which("espeak"):
            raw = raw.with_suffix(".wav")
            cmd = [shutil.which("espeak-ng") or shutil.which("espeak"), "-w", str(raw)] + (
                ["-v", voice] if voice and voice != "default" else []) + [text]
        else:
            stop("这台电脑没有系统语音（macOS say / Linux espeak-ng）。换 --provider elevenlabs，或用 import 导入音频")
        subprocess.run(cmd, check=True, timeout=120)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(raw), "-q:a", "3", str(dst)],
                       check=True, timeout=120)


def cmd_import(a):
    """Use audio made anywhere else: one file per script line, in name order."""
    lines = script_lines(a.script)
    src = Path(a.audio).expanduser().resolve()
    files = sorted(p for p in src.iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"))
    if len(files) != len(lines):
        stop(f"脚本有 {len(lines)} 句，音频有 {len(files)} 个。一句一个文件，按文件名排序对应")
    dst = Path(a.out or Path(a.script).with_suffix("")).expanduser().resolve()
    dst.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, (text, f) in enumerate(zip(lines, files), 1):
        name = f"line-{i:02d}.mp3"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(f), "-q:a", "2", str(dst / name)],
                       check=True, timeout=120)
        rows.append({"n": i, "text": text, "file": name, "fp": "import", "chars": len(text), "from": f.name})
    (dst / "manifest.json").write_text(json.dumps({"provider": "import", "lines": rows}, ensure_ascii=False,
                                                  indent=1), encoding="utf-8")
    out({"ok": True, "folder": str(dst), "lines": len(rows), "pairs": [[r["from"], r["text"]] for r in rows]})


def cmd_make(a):
    lines = script_lines(a.script)
    if not lines:
        stop("脚本是空的。一行一句，# 开头的行会被跳过")
    dst = Path(a.out or Path(a.script).with_suffix("")).expanduser().resolve()
    dst.mkdir(parents=True, exist_ok=True)
    man_path = dst / "manifest.json"
    old = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {"lines": []}
    done = {l["fp"]: l for l in old.get("lines", []) if (dst / l["file"]).is_file()}
    model = a.model if a.provider == "elevenlabs" else a.provider
    if (a.dry_run or a.provider == "system") and not shutil.which("ffmpeg"):
        stop("需要 FFmpeg（运行 content-library 的 act.py setup 自动安装）")
    total = sum(len(l) for l in lines)
    if not a.dry_run and a.provider == "elevenlabs" and total > a.max_chars:
        stop(f"本次 {total} 字符，超过 --max-chars {a.max_chars}。确认后调大再跑。")
    made, reused, rows = 0, 0, []
    for i, text in enumerate(lines, 1):
        fp = fingerprint(text, a.voice, model + ("|dry" if a.dry_run else ""))
        name = f"line-{i:02d}.mp3"
        if fp in done:
            prev = dst / done[fp]["file"]
            if prev.name != name:
                shutil.copyfile(prev, dst / name)
            reused += 1
        elif a.dry_run:
            silent(dst / name, text)
            made += 1
        elif a.provider == "system":
            system_tts(dst / name, text, a.voice)
            made += 1
        else:
            body = {"text": text, "model_id": model,
                    "voice_settings": {"stability": a.stability, "similarity_boost": 0.8, "style": 0.0}}
            audio = request(f"/text-to-speech/{a.voice}?output_format=mp3_44100_128", body, "audio/mpeg")
            (dst / name).write_bytes(audio)
            made += 1
        rows.append({"n": i, "text": text, "file": name, "fp": fp, "chars": len(text)})
        man_path.write_text(json.dumps({"provider": a.provider, "voice": a.voice, "model": model, "dry_run": a.dry_run,
                                        "script": str(Path(a.script).resolve()), "lines": rows},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
    out({"ok": True, "folder": str(dst), "lines": len(rows), "new": made, "reused": reused,
         "chars_billed": 0 if (a.dry_run or a.provider != "elevenlabs") else sum(r["chars"] for r in rows) - sum(
             r["chars"] for r in rows if r["fp"] in done),
         "note": "试跑（静音占位，没有扣费）" if a.dry_run else "完成"})


def main():
    p = argparse.ArgumentParser(prog="voice.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("set-key")
    sub.add_parser("voices")
    sub.add_parser("balance")
    s = sub.add_parser("make")
    s.add_argument("script", help="脚本 .txt，一行一句")
    s.add_argument("--provider", choices=["elevenlabs", "system"], default="elevenlabs",
                   help="elevenlabs（推荐，效果最好）或 system（免费离线，适合打草稿）")
    s.add_argument("--voice", default="default", help="ElevenLabs 的 voice_id（用 voices 查）；system 用系统声音名")
    s.add_argument("--model", default=os.environ.get("ELEVENLABS_MODEL", DEFAULT_MODEL))
    s.add_argument("--out", help="输出文件夹（默认与脚本同名）")
    s.add_argument("--stability", type=float, default=0.45)
    s.add_argument("--max-chars", type=int, default=3000, help="单次扣费上限保护")
    s.add_argument("--dry-run", action="store_true", help="不调用 ElevenLabs，生成静音占位音频，先看剪辑效果")
    s = sub.add_parser("import", help="用别的配音工具或真人录音")
    s.add_argument("script"); s.add_argument("audio", help="音频文件夹，一句一个文件，按文件名排序")
    s.add_argument("--out")
    a = p.parse_args()
    if a.cmd == "make" and a.provider == "elevenlabs" and a.voice == "default" and not a.dry_run:
        stop("ElevenLabs 需要 --voice <voice_id>，先运行 voices 查看")
    {"import": cmd_import, "set-key": cmd_set_key, "voices": cmd_voices, "balance": cmd_balance, "make": cmd_make}[a.cmd](a)


if __name__ == "__main__":
    main()
