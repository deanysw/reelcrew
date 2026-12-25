#!/usr/bin/env python3
"""编导 helper: see what the library can show, then lint a script before voiceover.

  stock                 what the library can show right now (per product / per usage)
  lint script.txt       banned words, numbers (and units) not in products.md, risky claims; long lines are a warning
  brief-check brief     the director's brief: fact sources, number/unit binding, selection, shot evidence (read-only)
  select brief angle    record which angle the user picked, bound to the script's current content
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2] / "content-library" / "scripts"), str(HERE.parent)]  # also under `python3 -I`
import act  # noqa: E402
import director  # noqa: E402

# Words most short-video platforms flag as absolute or unprovable claims.
DEFAULT_BANNED = ["best", "#1", "number one", "guaranteed", "guarantee", "100%", "cure", "miracle",
                  "forever", "never fails", "最好", "第一", "最强", "绝对", "永不", "根治", "神器"]
MAX_EN_WORDS = 20
MAX_CJK_CHARS = 30


def out(o):
    print(json.dumps(o, ensure_ascii=False, indent=2))


def rules_of(root):
    r = act.load(act.data_dir(root) / "script-rules.json", {})
    return {"banned": r.get("banned", DEFAULT_BANNED), "max_en_words": r.get("max_en_words", MAX_EN_WORDS),
            "max_cjk_chars": r.get("max_cjk_chars", MAX_CJK_CHARS)}


def cmd_stock(a):
    root = act.library_root(a.library)
    cap = act.config_of(root)["max_uses"]
    used = act.uses_of(root)
    prods = {}
    for s in act.index_of(root)["shots"].values():
        t = s.get("tags")
        if s["status"] != "已打标" or not t or t["risk_status"] == "画面不可用":
            continue
        if used.get(s["id"], 0) >= cap:
            continue
        p = prods.setdefault(t["product"], {"shots": 0, "ai": 0, "usage": {u: 0 for u in act.USAGE},
                                            "scenes": {}, "actions": {}})
        p["shots"] += 1
        p["ai"] += 1 if t.get("ai_generated") else 0
        for u in t["script_usage"]:
            p["usage"][u] = p["usage"].get(u, 0) + 1
        for key, field in (("scenes", "scene"), ("actions", "action")):
            v = t.get(field) or ""
            p[key][v] = p[key].get(v, 0) + 1
    for p in prods.values():
        for key in ("scenes", "actions"):
            p[key] = [k for k, _ in sorted(p[key].items(), key=lambda x: -x[1])[:8] if k]
        p["thin"] = [u for u, n in p["usage"].items() if n < 3]
    out({"max_uses": cap, "products": prods, "project": act.project_info(root),
         "note": "thin = 可用镜头少于 3 个的用途；写这类句子前想想能不能拍出来"})


NUM_WORDS = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
             "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "fifteen": "15", "twenty": "20",
             "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
             "ninety": "90", "hundred": "100", "thousand": "1000", "million": "1000000", "dozen": "12",
             "twice": "2", "thrice": "3", "double": "2", "triple": "3", "half": "0.5"}


def numbers(text):
    """数字（去掉千分位逗号）+ 英文数字词，统一成阿拉伯数字比较。"""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    found = set(re.findall(r"\d+(?:\.\d+)?", text))
    # A number word is a claim only when it counts something measurable ("three devices", "ten hours"),
    # not in plain talk like "three things" or "half the time".
    words = re.findall(r"[a-z%]+", text.lower())
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in NUM_WORDS and (nxt in SPEC_UNITS or (w in MULTIPLIERS and nxt not in PLAIN_AFTER_MULT)):
            found.add(NUM_WORDS[w])
    return found


# "twice as fast", "double the battery", "half the weight" are performance claims; "double tap" / "half way" are not
MULTIPLIERS = {"twice", "thrice", "double", "triple", "half"}
PLAIN_AFTER_MULT = {"tap", "click", "check", "way", "time", "an", "a", "of", "up", "down", "back", "it", "sided"}
SPEC_UNITS = set("""hour hours hr hrs minute minutes min mins second seconds sec secs day days week weeks month months
year years mah wh w watt watts v volt volts amp amps a device devices port ports phone phones gadget gadgets
charge charges charger chargers cable cables ft feet foot inch inches lb lbs pound pounds oz ounce ounces g gram grams
kg mm cm meter meters percent % times x pack pcs piece pieces dollar dollars bucks color colors size sizes
full fast""".split())


def cmd_lint(a):
    root = act.library_root(a.library)
    rules = rules_of(root)
    pm = act.data_dir(root) / "products.md"
    card = pm.read_text(encoding="utf-8") if pm.is_file() else ""
    facts = numbers(card)
    path = Path(a.script)
    if not path.is_file():
        out({"ok": False, "stop": f"找不到脚本: {path}"}); sys.exit(2)
    lines, problems, warnings = [], [], []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
        n = len(lines)
        words = len(re.findall(r"[A-Za-z0-9']+", line))
        cjk = len(re.findall(r"[\u4e00-\u9fff]", line))
        if words > rules["max_en_words"] or cjk > rules["max_cjk_chars"]:
            # a suggestion, not a safety rule: a one-shot or no-voice format may want a long line on purpose
            warnings.append({"line": n, "issue": "句子偏长，念起来累，建议拆成两句", "text": line})
        low = line.lower()
        hit = list(dict.fromkeys(w for w in rules["banned"] if w.lower() in low))
        if hit:
            problems.append({"line": n, "issue": f"绝对化/违规用词: {', '.join(hit)}", "text": line})
        extra = sorted(numbers(line) - facts)
        if extra:
            problems.append({"line": n, "issue": f"数字没在 products.md 里: {', '.join(extra)}（不编参数和价格）",
                             "text": line})
        for msg in director.unit_problems(line, card):
            problems.append({"line": n, "issue": msg, "text": line})
        for kind, w in director.risky(line):
            warnings.append({"line": n, "issue": f"「{w}」属于{kind}：产品卡没写就改掉，写了也要有画面证据",
                             "text": line, "code": "NEEDS_REVIEW"})
    if not lines:
        problems.append({"line": 0, "issue": "脚本是空的"})
    elif len(lines) > a.max_lines:
        warnings.append({"line": 0, "issue": f"{len(lines)} 句，超过 {a.max_lines} 句，短视频建议精简"})
    out({"ok": not problems, "lines": len(lines), "problems": problems, "warnings": warnings})
    sys.exit(0 if not problems else 1)


def cmd_brief_check(a):
    root = act.library_root(a.library)
    b, errs, warns = director.check_brief(root, a.brief)
    sel = (b or {}).get("selected")
    out({"ok": not errs, "errors": errs, "warnings": warns, "selected": sel, "project": act.project_info(root),
         "note": "errors 要先改掉才能选稿和出正式版；warnings 里 NEEDS_REVIEW 要编导或用户看一眼再决定"})
    sys.exit(0 if not errs else 1)


def cmd_select(a):
    """用户选定一个角度：记下是谁选的、为什么，以及当时脚本的摘要。之后脚本再改，选稿就要重新核对。"""
    root = act.library_root(a.library)
    path = Path(a.brief)
    b, errs, warns = director.check_brief(root, path)
    if b is None:
        out({"ok": False, "errors": errs}); sys.exit(1)
    ang = next((x for x in b.get("angles") or [] if x.get("id") == a.angle), None)
    if not ang:
        out({"ok": False, "errors": [{"code": "STALE_SELECTION", "say": f"没有角度 {a.angle}，可选："
                                      + "、".join(x.get("id", "?") for x in b.get("angles") or [])}]}); sys.exit(1)
    if a.by == "assistant" and not a.why:
        out({"ok": False, "stop": "替用户代选时要写 --why（用户授权的原话或理由），留作记录"}); sys.exit(2)
    sp = root / ang.get("script", "")
    if not ang.get("script") or not sp.is_file():
        out({"ok": False, "errors": [{"code": "STALE_SELECTION", "say": f"角度 {a.angle} 还没有脚本文件"}]}); sys.exit(1)
    # the selection must not carry blocking errors of the chosen script (other angles' problems don't matter)
    b["selected"] = {"angle": a.angle, "by": a.by, "why": a.why or "", "script": ang["script"],
                     "script_sha256": director.sha256_text(sp), "revision": b.get("revision"), "at": act.now()}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    _, errs2, warns2 = director.check_brief(root, tmp)
    if errs2:
        tmp.unlink()
        out({"ok": False, "errors": errs2, "warnings": warns2,
             "note": "选稿前先把 errors 改掉（事实出处、数字单位、脚本和 brief 一致）"}); sys.exit(1)
    import os
    os.replace(tmp, path)
    hist = path.with_name("selections.jsonl")
    with open(hist, "a", encoding="utf-8") as f:
        f.write(json.dumps(b["selected"], ensure_ascii=False) + "\n")
    # keep this revision of the brief and the exact script text: later edits overwrite both files in place
    hd = path.parent / "history"
    hd.mkdir(exist_ok=True)
    data = path.read_bytes()
    keep = hd / f"brief-r{b.get('revision') or 0}-{hashlib.sha256(data).hexdigest()[:12]}.json"
    if not keep.exists():
        keep.write_bytes(data)
    st = hd / f"script-{b['selected']['script_sha256'][:12]}.txt"
    if not st.exists():
        st.write_bytes(sp.read_bytes())
    out({"ok": True, "selected": b["selected"], "warnings": warns2, "project": act.project_info(root),
         "next": f"给 {ang['script']} 配音：voice.py make \"{sp}\"（先 --dry-run 试配）"})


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
    p = argparse.ArgumentParser(prog="script_tool.py", description="ReelCrew 编导")
    p.add_argument("--library")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stock")
    s = sub.add_parser("lint"); s.add_argument("script"); s.add_argument("--max-lines", type=int, default=12)
    s = sub.add_parser("brief-check", help="检查编导 brief（只读）"); s.add_argument("brief")
    s = sub.add_parser("select", help="记录用户选中的角度"); s.add_argument("brief"); s.add_argument("angle")
    s.add_argument("--by", choices=["user", "assistant"], default="user"); s.add_argument("--why", default="")
    a = p.parse_args(_library_first(sys.argv[1:]))
    try:
        {"stock": cmd_stock, "lint": cmd_lint, "brief-check": cmd_brief_check, "select": cmd_select}[a.cmd](a)
    except act.LibraryChoice as e:
        out(act._choice_report(e)); sys.exit(2)
    except act.Stop as e:
        out(act.cm.stop_report(e)); sys.exit(2)


if __name__ == "__main__":
    main()
