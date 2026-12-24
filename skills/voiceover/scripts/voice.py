#!/usr/bin/env python3
"""Voiceover: one script file -> one audio file per line.

Providers:
  kokoro      (default, free) open-source neural voices, offline, no key; first use downloads ~350 MB
  elevenlabs  most natural, paid, needs an API key
  system      free, offline: macOS `say` / Linux `espeak-ng`; robotic, only a fallback
  import      any other tool or a human recording: bring your own audio files

Each non-empty line of the script becomes line-NN.mp3 plus manifest.json, so
the editor knows exactly how long every sentence is. Lines already made with
the same text, voice and model are never paid for twice.
"""
import argparse, datetime, getpass, hashlib, http.client, json, os, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
API = "https://api.elevenlabs.io/v1"
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reelcrew"
# FFmpeg that ClipMind's `setup` downloaded when there was no package manager
_CM_BIN = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "clipmind" / "bin"
if _CM_BIN.is_dir():
    os.environ["PATH"] = str(_CM_BIN) + os.pathsep + os.environ.get("PATH", "")
KEY_FILE = CONF_DIR / "elevenlabs.key"
STATUS_FILE = CONF_DIR / "voice-status.json"   # last known ElevenLabs balance; ReelCrew's `next` warns when low
# Paid audio is kept per machine, not per script folder: moving a script or switching libraries never pays twice
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "reelcrew" / "voice"
DEFAULT_MODEL = "eleven_multilingual_v2"

# Kokoro (Apache-2.0): runs in its own small Python environment so the user's Python is never touched
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "reelcrew"
KOKORO_DIR = Path(os.environ.get("REELCREW_KOKORO_DIR", DATA_DIR / "kokoro"))
KOKORO_MODEL = "kokoro-v1.0"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = {"kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
                "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}
KOKORO_PIP = ["kokoro-onnx==0.6.1", "soundfile"]
# name the user picks -> (Kokoro voice id, language, what it sounds like)
KOKORO_VOICES = {
    "heart":   ("af_heart", "en-us", "女声，温暖自然，像朋友在推荐（默认）"),
    "bella":   ("af_bella", "en-us", "女声，明亮有活力"),
    "nicole":  ("af_nicole", "en-us", "女声，轻声细语，偏 ASMR，语速慢"),
    "michael": ("am_michael", "en-us", "男声，沉稳"),
    "fenrir":  ("am_fenrir", "en-us", "男声，有力、偏年轻"),
    "xiaoxiao": ("zf_xiaoxiao", "cmn", "中文女声（试用，效果不如英文）"),
    "yunxi":   ("zm_yunxi", "cmn", "中文男声（试用，效果不如英文）"),
}
KOKORO_DEFAULT, KOKORO_DEFAULT_ZH = "heart", "xiaoxiao"
SAMPLE_TEXT = "Okay, I didn't expect this to be so handy. Let me show you how I use it every day."


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def stop(msg, code=2, fix=None, ask=None):
    """Errors in three plain parts: what happened, how to fix it, what to ask the user (if anything)."""
    rep = {"ok": False, "stop": msg, "explain": msg, "fix": fix or "按上面的说明处理后，重新运行同一条命令"}
    if ask:
        rep["ask_user"] = ask
    out(rep)
    sys.exit(code)


GET_KEY = "https://elevenlabs.io/app/settings/api-keys"


def save_key(k):
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(k, encoding="utf-8")
    os.chmod(KEY_FILE, 0o600)


def ask_key():
    """缺 Key 时主动问。在终端里直接问；被 AI 助手调用（没有终端）时，返回结构化提示让助手去问用户。"""
    script = Path(__file__).resolve()
    if sys.stdin.isatty() and sys.stderr.isatty():
        print("这一步要用 ElevenLabs 配音，但还没有 API Key。", file=sys.stderr)
        print(f"  有的话：直接粘贴回车（不会显示，只存本机）。没有可以去这里免费注册拿一个：{GET_KEY}", file=sys.stderr)
        print("  不想用 ElevenLabs：直接回车，然后改用 --provider kokoro（免费 AI 声音）或 import（自己录的）。", file=sys.stderr)
        k = getpass.getpass("ElevenLabs API Key: ").strip()
        if k:
            save_key(k)
            print(f"已保存到 {KEY_FILE}（权限 600），继续。", file=sys.stderr)
            return k
    out({"ok": False, "need_key": "elevenlabs",
         "ask_user": "这一步要用 ElevenLabs 配音，你有 API Key 吗？",
         "if_yes": f"请在你自己的终端里运行：python3 {script} set-key ，粘贴后回车（不会显示）。别把 Key 发在聊天里。",
         "if_no": [f"去 {GET_KEY} 注册拿一个（有免费额度）",
                   "先用免费的 Kokoro AI 声音：make 加 --provider kokoro（不用 Key）",
                   "用别的工具或自己录：voice.py import"]})
    sys.exit(5)


def api_key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k and KEY_FILE.is_file():
        k = KEY_FILE.read_text(encoding="utf-8").strip()
    return k or ask_key()


def request(path, body=None, accept="application/json", quiet=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method="POST" if data else "GET",
                                 headers={"xi-api-key": api_key(), "Content-Type": "application/json",
                                          "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
        if quiet:
            raise RuntimeError(str(e))
        if not isinstance(e, urllib.error.HTTPError):
            stop(f"网络超时或断开（{e}）。", 4,
                 fix="不会自动重试，以免重复扣费；网络好了再运行同一条命令，已做好的句子会直接复用")
        detail = e.read()[:300].decode("utf-8", "replace")
        fix = {401: "Key 不对或过期了：运行 voice.py set-key 重新粘贴一个",
               402: "余额不够了：去 ElevenLabs 充值，或这次先用 --provider kokoro（免费）",
               429: "请求太快或额度用完：等几分钟再跑同一条命令，已做好的句子不会重复扣费"}.get(e.code)
        stop(f"ElevenLabs 返回 {e.code}: {detail}", 3, fix=fix,
             ask="要不要先用免费的 Kokoro 声音？" if e.code in (402, 429) else None)



def cmd_set_key(a):
    k = getpass.getpass("粘贴 ElevenLabs API Key（不会显示）: ").strip()
    if not k:
        stop("没有输入")
    save_key(k)
    out({"ok": True, "saved": str(KEY_FILE), "note": "只保存在本机，权限 600"})


def cmd_voices(a):
    data = json.loads(request("/voices"))
    out([{"voice_id": v["voice_id"], "name": v["name"],
          "labels": v.get("labels", {})} for v in data.get("voices", [])])


def balance(quiet=False):
    d = json.loads(request("/user/subscription", quiet=quiet))
    b = {"used": d.get("character_count"), "limit": d.get("character_limit"),
         "left": (d.get("character_limit") or 0) - (d.get("character_count") or 0)}
    reset = d.get("next_character_count_reset_unix")
    if reset:
        r = datetime.datetime.fromtimestamp(int(reset)).astimezone()
        b["resets_at"] = r.isoformat(timespec="minutes")
    b["say"] = (f"本期还剩 {b['left']} 字符（共 {b['limit']}，已用 {b['used']}）"
                + (f"，{r.month} 月 {r.day} 日重置" if reset else "") + "。")
    b["saved_to"] = str(STATUS_FILE)
    try:
        CONF_DIR.mkdir(parents=True, exist_ok=True)
        STATUS_FILE.write_text(json.dumps(dict(b, at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))),
                               encoding="utf-8")
    except OSError:
        pass
    return b


def cmd_balance(a):
    out(balance())


def script_lines(path):
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l and not l.startswith("#")]


def sha256_of(p):
    """Content of the audio file a line ended up with: the editor refuses a file swapped after voiceover."""
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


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


def _cjk(text):
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def has_key():
    return bool(os.environ.get("ELEVENLABS_API_KEY") or (KEY_FILE.is_file() and KEY_FILE.read_text(encoding="utf-8").strip()))


def kokoro_voice(name, text=""):
    """User-facing name (or a raw Kokoro id like af_sarah) -> (id, lang, name)."""
    if not name or name == "default":
        name = KOKORO_DEFAULT_ZH if _cjk(text) else KOKORO_DEFAULT
    if name in KOKORO_VOICES:
        vid, lang, _ = KOKORO_VOICES[name]
        return vid, lang, name
    if len(name) > 3 and name[2] == "_" and name[0] in "abzejfhip":
        return name, {"a": "en-us", "b": "en-gb", "z": "cmn", "e": "es", "j": "ja", "f": "fr-fr", "h": "hi",
                      "i": "it", "p": "pt-br"}[name[0]], name
    stop(f"没有叫「{name}」的免费声音。可选：{'、'.join(KOKORO_VOICES)}",
         fix="运行 voice.py voices --provider kokoro 看每个声音的介绍，或 voice.py samples 生成试听")


def _py_ok(exe):
    try:
        v = subprocess.run([exe, "-c", "import sys;print('%d.%d'%sys.version_info[:2])"], capture_output=True,
                           text=True, timeout=30).stdout.strip()
        major, minor = map(int, v.split("."))
        return major == 3 and 10 <= minor <= 13
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _venv_python():
    return KOKORO_DIR / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _say(msg):
    print(msg, file=sys.stderr, flush=True)


class KokoroUnavailable(Exception):
    def __init__(self, msg, fix):
        super().__init__(msg)
        self.fix = fix


def kokoro_ready():
    return _venv_python().is_file() and (KOKORO_DIR / "ready.json").is_file() and all(
        (KOKORO_DIR / f).is_file() for f in KOKORO_FILES)


def _download(url, part):
    """Continue `part` where it stopped. Says how far it is every 10%. Raises OSError when cut off."""
    have = part.stat().st_size if part.is_file() else 0
    req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
    try:
        r = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        if e.code != 416:
            raise
        return  # nothing left to fetch; the checksum decides whether the file is good
    with r:
        if r.status != 206:
            have = 0  # this server can't continue, start over
        total = have + int(r.headers.get("Content-Length") or 0)
        step = total // 10 or 1 << 62
        said = have // step
        with open(part, "ab" if have else "wb") as f:
            for chunk in iter(lambda: r.read(1 << 20), b""):
                f.write(chunk)
                have += len(chunk)
                if have // step > said:
                    said = have // step
                    _say(f"  {have >> 20} / {total >> 20} MB")
    if have < total:
        raise OSError(f"只收到 {have >> 20} / {total >> 20} MB")


def kokoro_setup():
    """First use: a private Python environment + the model files (~350 MB). Safe to run again; resumes."""
    if kokoro_ready():
        return
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    py = _venv_python()
    if not py.is_file():
        base = next((c for c in [sys.executable] + [shutil.which(n) for n in
                                                    ("python3.12", "python3.11", "python3.13", "python3.10", "python3")]
                     if c and _py_ok(c)), None)
        _say("第一次用免费 AI 配音（Kokoro），正在准备环境，只需要一次……")
        if base:
            subprocess.run([base, "-m", "venv", str(KOKORO_DIR / "venv")], check=True, timeout=600)
        elif shutil.which("uv"):
            subprocess.run(["uv", "venv", "--python", "3.12", str(KOKORO_DIR / "venv")], check=True, timeout=1200)
            subprocess.run(["uv", "pip", "install", "--python", str(py), "pip"], check=True, timeout=600)
        else:
            raise KokoroUnavailable("免费 AI 配音需要 Python 3.10–3.13，这台电脑上没找到",
                                    "装一个 Python 3.12（https://www.python.org/downloads/ 或 brew install python@3.12）后重跑；"
                                    "这次也可以先用 --provider system 或 import")
    if not (KOKORO_DIR / "deps.ok").is_file():
        _say("正在安装 Kokoro 配音组件……")
        r = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check"] + KOKORO_PIP,
                           capture_output=True, text=True, timeout=1800)
        if r.returncode:
            raise KokoroUnavailable(f"安装 Kokoro 组件失败：{(r.stderr or r.stdout).strip()[-300:]}",
                                    "检查网络后重跑同一条命令（会接着装）；这次也可以先用 --provider system 或 import")
        (KOKORO_DIR / "deps.ok").write_text(" ".join(KOKORO_PIP), encoding="utf-8")
    for name, digest in KOKORO_FILES.items():
        dst = KOKORO_DIR / name
        if dst.is_file():
            continue
        part = dst.with_suffix(dst.suffix + ".part")
        have = part.stat().st_size >> 20 if part.is_file() else 0
        _say(f"正在下载 Kokoro 声音模型 {name}（只下载一次）……" + (f"上次已下好 {have} MB，接着下" if have else ""))
        for left in (2, 1, 0):
            try:
                _download(KOKORO_URL + name, part)
                break
            except (http.client.HTTPException, OSError) as e:  # URLError and TimeoutError are OSError too
                have = part.stat().st_size >> 20 if part.is_file() else 0
                if left:
                    _say(f"  网络断了一下（{e}），已下好 {have} MB，接着下……")
                    time.sleep(2)
                    continue
                raise KokoroUnavailable(f"下载声音模型 {name} 时断开了：{e}。已下好的 {have} MB 留着",
                                        "网络好了重跑同一条命令，会从断开的地方接着下；这次也可以先用 --provider system 或 import")
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != digest:
            part.unlink(missing_ok=True)
            raise KokoroUnavailable(f"下载的 {name} 校验不对（可能没下完整）", "重跑同一条命令会重新下载")
        part.replace(dst)
    (KOKORO_DIR / "ready.json").write_text(json.dumps({"model": KOKORO_MODEL, "pip": KOKORO_PIP}), encoding="utf-8")


def kokoro_tts(jobs, voice, speed=1.0):
    """jobs: [(text, mp3 path)]. One worker process loads the model once for all lines."""
    kokoro_setup()
    by_voice = {}
    for text, dst in jobs:
        by_voice.setdefault(kokoro_voice(voice, text)[:2], []).append((text, dst))
    with tempfile.TemporaryDirectory() as td:
        for (vid, lang), group in by_voice.items():
            req = {"model": str(KOKORO_DIR / "kokoro-v1.0.onnx"), "voices": str(KOKORO_DIR / "voices-v1.0.bin"),
                   "voice": vid, "lang": lang, "speed": speed,
                   "jobs": [{"text": t, "out": str(Path(td) / f"{i}.wav")} for i, (t, _) in enumerate(group)]}
            r = subprocess.run([str(_venv_python()), str(Path(__file__).with_name("kokoro_tts.py"))],
                               input=json.dumps(req), capture_output=True, text=True, timeout=1800)
            if r.returncode:
                raise KokoroUnavailable(f"Kokoro 配音出错：{(r.stderr or r.stdout).strip()[-300:]}",
                                        "重跑同一条命令；还不行就先用 --provider system 或 import")
            for i, (_, dst) in enumerate(group):
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(Path(td) / f"{i}.wav"),
                                "-q:a", "2", str(dst)], check=True, timeout=120)


def resolve_provider(a):
    """auto: ElevenLabs only when the user has a key AND named an ElevenLabs voice; otherwise free Kokoro."""
    if a.provider != "auto":
        return a.provider
    named_kokoro = a.voice in KOKORO_VOICES or (len(a.voice) > 3 and a.voice[2] == "_")
    return "elevenlabs" if has_key() and a.voice != "default" and not named_kokoro else "kokoro"


def cmd_samples(a):
    """One short clip per free voice, so the user can listen and pick."""
    if not shutil.which("ffmpeg"):
        stop("需要 FFmpeg（运行 content-library 的 act.py setup 自动安装）")
    dst = Path(a.out).expanduser().resolve()
    dst.mkdir(parents=True, exist_ok=True)
    names = [n for n in KOKORO_VOICES if KOKORO_VOICES[n][1] == "en-us"] if not a.all else list(KOKORO_VOICES)
    try:
        jobs = []
        for n in names:
            text = a.text or ("这个小东西比我想的好用多了，我每天都在用。" if KOKORO_VOICES[n][1] == "cmn" else SAMPLE_TEXT)
            kokoro_tts([(text, dst / f"{n}.mp3")], n, a.speed)
            jobs.append({"voice": n, "file": str(dst / f"{n}.mp3"), "sounds": KOKORO_VOICES[n][2]})
    except KokoroUnavailable as e:
        stop(str(e), fix=e.fix)
    out({"ok": True, "folder": str(dst), "samples": jobs,
         "ask_user": "听一下这几个声音，喜欢哪个？配音时用 --voice <名字>"})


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
        rows.append({"n": i, "text": text, "file": name, "fp": "import", "chars": len(text), "from": f.name,
                     "sha256": sha256_of(dst / name)})
    (dst / "manifest.json").write_text(json.dumps({"provider": "import", "script": str(Path(a.script).resolve()),
                                                   "lines": rows}, ensure_ascii=False,
                                                  indent=1), encoding="utf-8")
    out({"ok": True, "folder": str(dst), "lines": len(rows), "pairs": [[r["from"], r["text"]] for r in rows]})


def cmd_make(a):
    lines = script_lines(a.script)
    if not lines:
        stop("脚本是空的。一行一句，# 开头的行会被跳过")
    dst = Path(a.out or Path(a.script).with_suffix("")).expanduser().resolve()
    if a.dry_run:
        # a test run never lands on top of real (paid) audio: it gets its own folder
        real = dst / "manifest.json"
        if not a.out or (real.is_file() and not json.loads(real.read_text(encoding="utf-8")).get("dry_run")):
            dst = dst.with_name(dst.name + "-试配")
    elif (dst / "manifest.json").is_file() and json.loads((dst / "manifest.json").read_text(encoding="utf-8")).get("dry_run"):
        pass  # real run over an old test folder: fine, the silent lines simply get replaced
    dst.mkdir(parents=True, exist_ok=True)
    man_path = dst / "manifest.json"
    old = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {"lines": []}
    # reuse a line only if its file is still the one this tool made (a swapped file is made again, not re-blessed)
    done = {l["fp"]: l for l in old.get("lines", []) if (dst / l["file"]).is_file()
            and (not l.get("sha256") or sha256_of(dst / l["file"]) == l["sha256"])}
    a.provider = provider = resolve_provider(a)
    fallback = None
    if provider == "kokoro" and not a.dry_run:
        try:
            kokoro_setup()
        except KokoroUnavailable as e:
            if a.provider_asked == "kokoro":
                stop(str(e), fix=e.fix)
            fallback = f"{e}，这次先用系统声音（听起来比较机械）。{e.fix}"
            _say(fallback)
            a.provider = provider = "system"
    if provider == "kokoro" and not a.dry_run:
        vid, _, vname = kokoro_voice(a.voice, " ".join(lines))
        a.voice = vname if a.voice in ("default", "") else a.voice
    model = a.model if provider == "elevenlabs" else (f"{KOKORO_MODEL}|{a.speed}" if provider == "kokoro" else provider)
    if (a.dry_run or provider in ("system", "kokoro")) and not shutil.which("ffmpeg"):
        stop("需要 FFmpeg（运行 content-library 的 act.py setup 自动安装）")
    total = sum(len(l) for l in lines)
    if not a.dry_run and a.provider == "elevenlabs" and total > a.max_chars:
        stop(f"本次 {total} 字符，超过 --max-chars {a.max_chars}。确认后调大再跑。")
    made, reused, rows = 0, 0, []
    if provider == "kokoro" and not a.dry_run:  # make all missing lines in one go (the model loads once)
        # new audio lands under its fingerprint first, so it never overwrites a file another line still reuses
        todo = {fingerprint(t, a.voice, model): t for t in lines if fingerprint(t, a.voice, model) not in done}
        todo = [(t, dst / f".new-{fp}.mp3") for fp, t in todo.items()]
        try:
            if todo:
                kokoro_tts(todo, a.voice, a.speed)
        except KokoroUnavailable as e:
            stop(str(e), fix=e.fix)
    # lines may have moved: keep a copy of every reusable file before any line-NN.mp3 is rewritten
    stash_dir = tempfile.TemporaryDirectory()
    stash = {}
    for fp_, l in done.items():
        stash[fp_] = Path(stash_dir.name) / f"{fp_}.mp3"
        shutil.copyfile(dst / l["file"], stash[fp_])
    for i, text in enumerate(lines, 1):
        fp = fingerprint(text, a.voice, model + ("|dry" if a.dry_run else ""))
        name = f"line-{i:02d}.mp3"
        if fp in done:
            prev = stash.get(fp) or dst / done[fp]["file"]
            if prev != dst / name:
                shutil.copyfile(prev, dst / name)
            reused += 1
        elif a.dry_run:
            silent(dst / name, text)
            made += 1
        elif provider == "kokoro":
            new = dst / f".new-{fp}.mp3"
            if new.is_file():
                new.replace(dst / name)
                done[fp] = {"file": name}
            made += 1
        elif provider == "system":
            system_tts(dst / name, text, a.voice)
            made += 1
        elif (CACHE_DIR / f"{fp}.mp3").is_file():
            shutil.copyfile(CACHE_DIR / f"{fp}.mp3", dst / name)
            done[fp] = {"file": name}
            reused += 1
        else:
            body = {"text": text, "model_id": model,
                    "voice_settings": {"stability": a.stability, "similarity_boost": 0.8, "style": 0.0}}
            audio = request(f"/text-to-speech/{a.voice}?output_format=mp3_44100_128", body, "audio/mpeg")
            (dst / name).write_bytes(audio)
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                (CACHE_DIR / f"{fp}.mp3").write_bytes(audio)
            except OSError:
                pass
            made += 1
        rows.append({"n": i, "text": text, "file": name, "fp": fp, "chars": len(text), "sha256": sha256_of(dst / name)})
        man_path.write_text(json.dumps({"provider": provider, "voice": a.voice, "model": model, "dry_run": a.dry_run,
                                        "script": str(Path(a.script).resolve()), "lines": rows},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
    out({"ok": True, "folder": str(dst), "lines": len(rows), "new": made, "reused": reused,
         "provider": provider, "voice": a.voice, **({"fallback": fallback} if fallback else {}),
         "chars_billed": 0 if (a.dry_run or a.provider != "elevenlabs") else sum(r["chars"] for r in rows) - sum(
             r["chars"] for r in rows if r["fp"] in done),
         "note": "试跑（静音占位，没有扣费），放在单独的「-试配」文件夹，不会覆盖正式配音" if a.dry_run else "完成",
         **({"balance_left": _safe_balance()} if made and a.provider == "elevenlabs" and not a.dry_run else {})})


def _safe_balance():
    try:
        return balance(quiet=True)["left"]
    except (RuntimeError, ValueError, KeyError):
        return None  # a missing balance never fails a finished voiceover


def main():
    p = argparse.ArgumentParser(prog="voice.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("set-key")
    s = sub.add_parser("voices", help="列出可用声音：默认列 ElevenLabs；--provider kokoro 列免费声音")
    s.add_argument("--provider", choices=["elevenlabs", "kokoro"], default="elevenlabs")
    s = sub.add_parser("samples", help="免费声音每个生成一段试听，让用户挑")
    s.add_argument("--out", default="声音试听")
    s.add_argument("--text", help="试听用的台词（默认一句英文）")
    s.add_argument("--speed", type=float, default=1.0)
    s.add_argument("--all", action="store_true", help="连中文声音一起")
    sub.add_parser("setup", help="提前装好免费 AI 配音（Kokoro，约 350 MB），以后配音不用等")
    sub.add_parser("balance", help="查 ElevenLabs 余额和重置日期；结果同时存到 ~/.config/reelcrew/voice-status.json，制片会据此提醒余额不足")
    s = sub.add_parser("make")
    s.add_argument("script", help="脚本 .txt，一行一句")
    s.add_argument("--provider", choices=["auto", "kokoro", "elevenlabs", "system"], default="auto",
                   help="auto（默认）：有 ElevenLabs Key 并指定了它的 voice_id 就用 ElevenLabs，否则用免费的 Kokoro；"
                        "kokoro（免费、自然）；elevenlabs（付费、最自然）；system（系统声音，比较机械）")
    s.add_argument("--voice", default="default",
                   help=f"Kokoro 声音名：{'/'.join(KOKORO_VOICES)}（默认 {KOKORO_DEFAULT}）；ElevenLabs 的 voice_id；system 用系统声音名")
    s.add_argument("--speed", type=float, default=1.0, help="Kokoro 语速，1.0 正常，0.9 慢一点")
    s.add_argument("--model", default=os.environ.get("ELEVENLABS_MODEL", DEFAULT_MODEL))
    s.add_argument("--out", help="输出文件夹（默认与脚本同名）")
    s.add_argument("--stability", type=float, default=0.45)
    s.add_argument("--max-chars", type=int, default=3000, help="单次扣费上限保护")
    s.add_argument("--dry-run", action="store_true", help="不调用 ElevenLabs，生成静音占位音频，先看剪辑效果")
    s = sub.add_parser("import", help="用别的配音工具或真人录音")
    s.add_argument("script"); s.add_argument("audio", help="音频文件夹，一句一个文件，按文件名排序")
    s.add_argument("--out")
    a = p.parse_args()
    if a.cmd == "make":
        a.provider_asked = a.provider
    if a.cmd == "voices" and a.provider == "kokoro":
        return out([{"voice": n, "sounds": d, "language": lang, "default": n in (KOKORO_DEFAULT, KOKORO_DEFAULT_ZH)}
                    for n, (_, lang, d) in KOKORO_VOICES.items()])
    if a.cmd == "setup":
        try:
            kokoro_setup()
        except KokoroUnavailable as e:
            stop(str(e), fix=e.fix)
        return out({"ok": True, "kokoro": str(KOKORO_DIR), "voices": list(KOKORO_VOICES)})
    if a.cmd == "make" and a.provider == "elevenlabs" and a.voice == "default" and not a.dry_run:
        api_key()  # 先确认有没有 Key（没有就问），再要声音
        stop("ElevenLabs 需要 --voice <voice_id>，先运行 voices 查看")
    {"import": cmd_import, "set-key": cmd_set_key, "voices": cmd_voices, "balance": cmd_balance, "make": cmd_make,
     "samples": cmd_samples}[a.cmd](a)


if __name__ == "__main__":
    main()
