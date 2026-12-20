#!/usr/bin/env python3
"""编导 helper: see what the library can show, then lint a script before voiceover.

  stock            what the library can show right now (per product / per usage)
  lint script.txt  line length, banned words, numbers not found in products.md
"""
import argparse, json, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "content-library" / "scripts"))
import act  # noqa: E402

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
    facts = numbers(pm.read_text(encoding="utf-8")) if pm.is_file() else set()
    path = Path(a.script)
    if not path.is_file():
        out({"ok": False, "stop": f"找不到脚本: {path}"}); sys.exit(2)
    lines, problems = [], []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
        n = len(lines)
        words = len(re.findall(r"[A-Za-z0-9']+", line))
        cjk = len(re.findall(r"[\u4e00-\u9fff]", line))
        if words > rules["max_en_words"] or cjk > rules["max_cjk_chars"]:
            problems.append({"line": n, "issue": "句子太长，拆成两句", "text": line})
        low = line.lower()
        hit = list(dict.fromkeys(w for w in rules["banned"] if w.lower() in low))
        if hit:
            problems.append({"line": n, "issue": f"绝对化/违规用词: {', '.join(hit)}", "text": line})
        extra = sorted(numbers(line) - facts)
        if extra:
            problems.append({"line": n, "issue": f"数字没在 products.md 里: {', '.join(extra)}（不编参数和价格）",
                             "text": line})
    if not lines:
        problems.append({"line": 0, "issue": "脚本是空的"})
    elif len(lines) > a.max_lines:
        problems.append({"line": 0, "issue": f"{len(lines)} 句，超过 {a.max_lines} 句，短视频建议精简"})
    out({"ok": not problems, "lines": len(lines), "problems": problems})
    sys.exit(0 if not problems else 1)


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
    a = p.parse_args(_library_first(sys.argv[1:]))
    try:
        {"stock": cmd_stock, "lint": cmd_lint}[a.cmd](a)
    except act.LibraryChoice as e:
        out(act._choice_report(e)); sys.exit(2)
    except act.Stop as e:
        out(act.cm.stop_report(e)); sys.exit(2)


if __name__ == "__main__":
    main()
