"""编导的可校验部分：数字和单位、事实出处、主张绑定、选稿、镜头证据。

程序只查能可靠比较的东西（ID、数字、单位、原文、文件摘要、镜头是否存在和属于哪个产品）。
动机、构图、说服力这些靠编导自己判断，程序只把拿不准的标成 NEEDS_REVIEW，不替人打分。
brief 的格式见 ../references/brief-format.md。
"""
import difflib, hashlib, json, re
from pathlib import Path

import act  # noqa: E402  (script_tool puts content-library/scripts on sys.path first)

SCHEMA = "reelcrew/brief-1"
CLAIM_TYPES = ("product_fact", "observation", "reference", "data", "hypothesis")
ROLES = ("proof", "illustration", "scene", "decoration")
MAKEABLE = ("ready", "reshoot", "confirm")

# ---------- numbers with units ----------

UNIT_WORDS = {
    "minute": ["minutes", "minute", "mins", "min", "分钟", "分"],
    "hour": ["hours", "hour", "hrs", "hr", "h", "小时", "个小时"],
    "second": ["seconds", "second", "secs", "sec", "s", "秒"],
    "day": ["days", "day", "天"],
    "week": ["weeks", "week", "周", "星期"],
    "month": ["months", "month", "个月", "月"],
    "year": ["years", "year", "年"],
    "mah": ["mah", "毫安时", "毫安"],
    "wh": ["wh"],
    "watt": ["watts", "watt", "w", "瓦"],
    "volt": ["volts", "volt", "v", "伏"],
    "gram": ["grams", "gram", "g", "克"],
    "kg": ["kg", "公斤", "千克"],
    "lb": ["lbs", "lb", "pounds", "pound", "磅"],
    "oz": ["ounces", "ounce", "oz", "盎司"],
    "mm": ["mm", "毫米"],
    "cm": ["cm", "厘米"],
    "inch": ["inches", "inch", "in", "英寸", "寸"],
    "foot": ["feet", "foot", "ft", "英尺"],
    "meter": ["meters", "meter", "m", "米"],
    "percent": ["percent", "%", "％"],
    "dollar": ["dollars", "dollar", "bucks", "usd", "美元", "美金", "刀"],
    "yuan": ["元", "块"],
    "device": ["devices", "device", "台设备", "个设备"],
    "port": ["ports", "port", "个口", "口"],
    "times": ["times", "x", "倍"],
    "color": ["colors", "colours", "color", "colour", "种颜色", "色"],
    "mode": ["modes", "mode", "种模式", "档"],
    "piece": ["pieces", "piece", "pcs", "pack", "件", "个", "只"],
}
_UNIT_INDEX = sorted(((w, k) for k, ws in UNIT_WORDS.items() for w in ws), key=lambda x: -len(x[0]))
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100}
CN_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _unit_at(text, i):
    """Unit word starting at text[i] (after optional '-' or spaces) -> (canonical, end) or (None, i)."""
    j = i
    while j < len(text) and text[j] in " -\u00a0":
        j += 1
    low = text[j:].lower()
    for w, k in _UNIT_INDEX:
        if low.startswith(w):
            end = j + len(w)
            # an ASCII unit must end at a word boundary ("5 m" yes, "5 minutes" handled by the longer word first,
            # "5 more" no); CJK units don't need one
            if w.isascii() and w[-1].isalpha() and end < len(text) and text[end].isalpha():
                continue
            return k, end
    return None, i


def quantities(text):
    """[(number, unit or None, matched text)] — '$25', '25-minute', '25 minutes', '25分钟', 'five minutes'."""
    out = []
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", str(text or ""))
    for m in re.finditer(r"(\$|￥|¥)?\s?(\d+(?:\.\d+)?)", t):
        n = float(m.group(2))
        if m.group(1):
            out.append((n, "dollar" if m.group(1) == "$" else "yuan", m.group(0)))
            continue
        unit, end = _unit_at(t, m.end())
        out.append((n, unit, t[m.start():end]))
    for m in re.finditer(r"\b(" + "|".join(NUM_WORDS) + r")\b", t, re.I):
        unit, end = _unit_at(t, m.end())
        if unit and unit not in ("piece", "times", "inch", "meter", "second"):  # "one in", "two s" are not claims
            out.append((float(NUM_WORDS[m.group(1).lower()]), unit, t[m.start():end]))
    for m in re.finditer(r"([一两二三四五六七八九十])(?=[^\d])", t):
        unit, end = _unit_at(t, m.end())
        if unit in ("minute", "hour", "day", "week", "month", "year", "color", "mode", "device", "port", "times"):
            out.append((float(CN_NUM[m.group(1)]), unit, t[m.start():end]))
    return out


def fmt(n):
    return str(int(n)) if float(n).is_integer() else str(n)


def unit_problems(line, facts_text):
    """Numbers whose unit disagrees with every place that number appears in the facts (25 hours vs 25 minutes)."""
    have = quantities(facts_text)
    probs = []
    for n, u, raw in quantities(line):
        if not u:
            continue
        same_n = [hu for hn, hu, _ in have if hn == n]
        if same_n and u not in same_n and any(same_n):
            probs.append(f"「{raw.strip()}」的单位和产品卡对不上（产品卡里 {fmt(n)} 是 "
                         f"{'/'.join(sorted({x for x in same_n if x}))}）")
    return probs


# ---------- claims that need a person to look at them ----------

RISKY = [
    (r"\b(eye ?strain|your eyes|sleep better|healthier|anxiety|stress[- ]free|cure|heal|doctor|clinically|medical)\b",
     "健康或身体效果"),
    (r"(护眼|助眠|缓解|治疗|医生推荐|临床)", "健康或身体效果"),
    (r"\b(productiv\w*|focus better|get more done|boost\w*|doubles?|twice as)\b", "效果或效率承诺"),
    (r"(效率翻倍|提高效率|提升效率|翻倍)", "效果或效率承诺"),
    (r"\b(never|always|every time|instantly|automatic\w*|one tap|tap once|one touch|single tap)\b", "绝对化或操作方式承诺"),
    (r"(从不|永远|每次都|瞬间|自动|一键|一触)", "绝对化或操作方式承诺"),
    (r"\b(limited time|today only|only today|sale|% off|discount|deal|free shipping|sold out|selling out|last chance|coupon)\b",
     "价格、优惠或稀缺"),
    (r"(限时|今天下单|折扣|优惠|包邮|秒杀|库存不多|售罄|最后一天)", "价格、优惠或稀缺"),
    (r"\b(customers? (say|love)|reviews?|rated|everyone (is|loves)|i('ve| have) been using|my (mom|wife|husband|kids?))\b",
     "用户见证或亲身经历"),
    (r"(用户都说|好评|大家都在用|我用了.{0,4}(天|周|月))", "用户见证或亲身经历"),
    (r"\b(better than|unlike other|than any|the only)\b", "对比优势"),
    (r"(比.{0,6}(好|强)|唯一)", "对比优势"),
]


def risky(text):
    hits = []
    for pat, kind in RISKY:
        m = re.search(pat, str(text or ""), re.I)
        if m and kind not in [h[0] for h in hits]:
            hits.append((kind, m.group(0)))
    return hits


# ---------- products.md ----------

def product_sections(root):
    p = act.data_dir(root) / "products.md"
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    secs, cur = {}, None
    for ln in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", ln)
        if m:
            cur = m.group(1)
            secs[cur] = []
        elif cur:
            secs[cur].append(ln)
    return {k: "\n".join(v) for k, v in secs.items()}


def _squash(t):
    return re.sub(r"\s+", "", str(t or ""))


def _in_card(quote, card):
    """Same words as the card; a full stop the writer added at the end doesn't count as a different quote."""
    q = _squash(quote).rstrip("。．.，,；;！!")
    return bool(q) and q in _squash(card)


def _closest(quote, card):
    lines = [x for x in (re.sub(r"^[\s\-*#•]+", "", ln).strip() for ln in card.splitlines()) if x]
    hit = difflib.get_close_matches(str(quote or ""), lines, n=1, cutoff=0.4)
    return f"最接近的一句是「{hit[0]}」。" if hit else ""


# ---------- brief check ----------

def sha256_text(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _issue(code, say, **kw):
    d = {"code": code, "say": say}
    d.update(kw)
    return d


def check_brief(root, path):
    """-> (brief, errors, warnings). Errors block selection and formal delivery; warnings need a look."""
    path = Path(path)
    errs, warns = [], []
    try:
        b = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, [_issue("BRIEF_UNREADABLE", f"读不了 brief：{e}")], []
    if b.get("schema") != SCHEMA:
        warns.append(_issue("SCHEMA", f"schema 应该是 {SCHEMA}"))
    lib = b.get("library")
    if lib and Path(lib).is_absolute() and Path(lib).resolve() != Path(root).resolve():
        errs.append(_issue("PROJECT_MISMATCH", f"brief 写的是素材库 {lib}，现在处理的是 {root}"))
    secs = product_sections(root)
    prod = b.get("product")
    if prod not in secs:
        errs.append(_issue("PRODUCT_UNKNOWN", f"产品「{prod}」不在 products.md 里（现有：{'、'.join(secs) or '无'}）"))
    card = secs.get(prod, "")
    for k, v in (b.get("brief") or {}).items():
        if isinstance(v, dict) and v.get("value") not in (None, "") and not v.get("source"):
            warns.append(_issue("BRIEF_SOURCE_MISSING", f"brief.{k} 没写来源（user / project / default / assistant）"))
    claims = {}
    for c in b.get("claims") or []:
        cid = c.get("id")
        if not cid or cid in claims:
            errs.append(_issue("CLAIM_ID", f"主张 id 缺失或重复：{cid}"))
            continue
        claims[cid] = c
        if c.get("type") not in CLAIM_TYPES:
            errs.append(_issue("CLAIM_TYPE", f"主张 {cid} 的 type 要是 {'/'.join(CLAIM_TYPES)}", claim=cid))
            continue
        if c["type"] == "product_fact":
            q = c.get("quote")
            if not _in_card(q, card):
                errs.append(_issue("FACT_SOURCE_MISSING",
                                   f"主张 {cid}「{c.get('text', '')}」在产品卡「{prod}」里找不到原文 quote"
                                   + (f"「{q}」" if q else ""), claim=cid,
                                   do=_closest(q, card) + "把 quote 改成产品卡里的原话；产品卡没写的事实，先请用户确认并写进 products.md"))
            else:
                have = {(n, u) for n, u, _ in quantities(q)}
                for n, u, raw in quantities(c.get("text", "")):
                    if (n, u) not in have and not (u is None and any(hn == n for hn, _ in have)):
                        errs.append(_issue("FACT_VALUE_MISMATCH",
                                           f"主张 {cid} 写的「{raw.strip()}」和产品卡原文「{q}」对不上", claim=cid))
    lines = b.get("lines") or []
    line_ids = set()
    for k, ln in enumerate(lines, 1):
        lid = ln.get("id") or f"#{k}"
        line_ids.add(lid)
        text = ln.get("text", "")
        bound = [claims[x] for x in ln.get("claims") or [] if x in claims]
        for x in ln.get("claims") or []:
            if x not in claims:
                errs.append(_issue("CLAIM_UNKNOWN", f"第 {k} 句引用了不存在的主张 {x}", line=k))
        facts = [c for c in bound if c.get("type") == "product_fact"]
        fact_q = [(n, u) for c in facts for n, u, _ in quantities(c.get("quote", ""))]
        for n, u, raw in quantities(text):
            if not fact_q:
                errs.append(_issue("FACT_SOURCE_MISSING", f"第 {k} 句「{raw.strip()}」是数字说法，但没绑定产品卡事实",
                                   line=k, do="给这句绑定写着这个数字的 product_fact，或删掉数字"))
            elif (n, u) not in fact_q and not (u is None and any(fn == n for fn, _ in fact_q)):
                errs.append(_issue("NUMBER_UNIT_MISMATCH",
                                   f"第 {k} 句「{raw.strip()}」和它绑定的事实对不上（事实里是 "
                                   + "、".join(f"{fmt(fn)}{' ' + fu if fu else ''}" for fn, fu in fact_q) + "）",
                                   line=k, do="改成产品卡里的数字和单位"))
        for kind, hit in risky(text) + risky(ln.get("caption", "")):
            warns.append(_issue("NEEDS_REVIEW", f"第 {k} 句「{hit}」属于{kind}，要有产品卡依据或改掉", line=k))
        if bound and all(c.get("type") == "hypothesis" for c in bound):
            warns.append(_issue("NEEDS_REVIEW", f"第 {k} 句只靠假设撑着：口吻要是场景或提问，不能说成事实", line=k))
    # selected script vs the lines in the brief
    angles = {a.get("id"): a for a in b.get("angles") or [] if a.get("id")}
    sel = b.get("selected") or {}
    if sel:
        a = angles.get(sel.get("angle"))
        if not a:
            errs.append(_issue("STALE_SELECTION", f"选中的角度 {sel.get('angle')} 不在这份 brief 的候选里"))
        else:
            sp = (Path(root) / a.get("script", "")) if a.get("script") else None
            if not sp or not sp.is_file():
                errs.append(_issue("STALE_SELECTION", f"选中角度 {a['id']} 的脚本文件不在了：{a.get('script')}"))
            else:
                if sel.get("script_sha256") and sha256_text(sp) != sel["script_sha256"]:
                    errs.append(_issue("STALE_SELECTION", f"脚本 {sp.name} 在选稿之后改过，需要重新核对再选",
                                       do="script_tool.py brief-check 通过后重新 select"))
                tl = act.script_lines(sp)
                bl = [act._clean(x.get("text")) for x in lines]
                if lines and tl != bl:
                    errs.append(_issue("SCRIPT_TEXT_MISMATCH",
                                       f"brief 的 lines 和脚本 {sp.name} 不一致（脚本 {len(tl)} 句，brief {len(bl)} 句）",
                                       do="以脚本为准更新 brief 的 lines，再检查一遍主张绑定"))
    # angles differ for real (D05)
    dims = ("moment", "want", "first_frame", "viewpoint", "proof", "ending")
    al = list(angles.values())

    def dim(a, k):
        v = a.get(k) if k != "first_frame" else (a.get("hook") or {}).get("first_frame", a.get("first_frame"))
        return _squash(v).lower()
    for i in range(len(al)):
        for j in range(i + 1, len(al)):
            diff = [k for k in dims if dim(al[i], k) != dim(al[j], k)]
            if len(diff) < 2 or not set(diff) & {"want", "proof", "moment"}:
                warns.append(_issue("ANGLES_TOO_SIMILAR",
                                    f"角度 {al[i]['id']} 和 {al[j]['id']} 只在 {'、'.join(diff) or '没有维度'} 上不同",
                                    do="至少两处不同，其中一处是动机、场景或证明方式"))
    # shots the angles and beats depend on
    idx = act.index_of(root)
    cap = act.config_of(root)["max_uses"]
    used = act.uses_of(root)

    def shot_state(sid):
        s = idx["shots"].get(sid)
        if not s:
            return "不存在"
        t = s.get("tags") or {}
        if s.get("status") != "已打标":
            return "还没打标"
        if t.get("risk_status") == "画面不可用":
            return "画面不可用"
        if used.get(sid, 0) >= cap:
            return f"已用满 {cap} 次"
        if prod and t.get("product") not in (prod, "无产品"):
            return f"是另一个产品（{t.get('product')}）的镜头"
        return None
    for a in al:
        bad = [(sid, shot_state(sid)) for sid in a.get("shots") or [] if shot_state(sid)]
        if bad and a.get("makeable") == "ready":
            errs.append(_issue("MAKEABLE_STALE", f"角度 {a['id']} 标着可直接做，但它要用的镜头 "
                               + "；".join(f"{s} {w}" for s, w in bad), angle=a["id"],
                               do="改标 reshoot / confirm，或换镜头"))
        if a.get("makeable") not in MAKEABLE:
            warns.append(_issue("MAKEABLE", f"角度 {a['id']} 的 makeable 要写 {'/'.join(MAKEABLE)}"))
    for bt in b.get("beats") or []:
        sid = bt.get("shot")
        w = shot_state(sid) if sid else None
        if w:
            (errs if "另一个产品" in w or w == "不存在" else warns).append(
                _issue("SHOT_UNUSABLE" if "另一个产品" not in w else "SHOT_WRONG_PRODUCT", f"段落 {bt.get('id')} 的镜头 {sid} {w}",
                       beat=bt.get("id")))
        for x in bt.get("lines") or []:
            if x not in line_ids:
                errs.append(_issue("LINE_UNKNOWN", f"段落 {bt.get('id')} 引用了不存在的句子 {x}"))
        if bt.get("role") not in ROLES:
            warns.append(_issue("ROLE", f"段落 {bt.get('id')} 的 role 要写 {'/'.join(ROLES)}"))
        elif bt["role"] == "proof" and sid and idx["shots"].get(sid):
            tags = idx["shots"][sid].get("tags") or {}
            if "proof" not in (tags.get("script_usage") or []) and "demo" not in (tags.get("script_usage") or []):
                warns.append(_issue("NEEDS_REVIEW", f"段落 {bt.get('id')} 把镜头 {sid} 当证明，但它的标签不是演示或证明，"
                                    "确认画面里真的有那个动作", beat=bt.get("id")))
            if not bt.get("proves"):
                warns.append(_issue("NEEDS_REVIEW", f"段落 {bt.get('id')} 是证明镜头，但没写 proves（证明哪条主张、证明到哪一步）"))
    # D03.3: a claim that fails names the lines that lean on it, so only those get rewritten
    uses = {}
    for k, ln in enumerate(b.get("lines") or [], 1):
        for cid in ln.get("claims") or []:
            uses.setdefault(cid, []).append(k)
    for e in errs:
        hit = uses.get(e.get("claim"))
        if hit and "lines" not in e:
            e["lines"] = hit
            e["say"] += f"；受影响：第 {'、'.join(map(str, hit))} 句"
            e["do"] = (e.get("do", "") + "。这几句三选一：改成产品卡能证实的说法 / 删掉 / 请用户确认事实后写进 products.md；其他句子不用动").lstrip("。")
    return b, errs, warns


def find_briefs(root):
    d = act.data_dir(root) / "director"
    return sorted(d.glob("*/brief.json")) if d.is_dir() else []


def selected_script(root):
    """(script path, brief path, problem) for the newest brief with a selection. None if nothing is selected."""
    best = None
    for bp in find_briefs(root):
        try:
            b = json.loads(bp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sel = b.get("selected") or {}
        if not sel.get("angle"):
            continue
        a = next((x for x in b.get("angles") or [] if x.get("id") == sel["angle"]), None)
        if not a or not a.get("script"):
            continue
        at = sel.get("at", "")
        if best is None or at > best[0]:
            sp = Path(root) / a["script"]
            why = None
            if not sp.is_file():
                why = f"选中的脚本 {a['script']} 不在了"
            elif sel.get("script_sha256") and sha256_text(sp) != sel["script_sha256"]:
                why = f"选中的脚本 {sp.name} 在选稿之后改过"
            best = (at, sp, bp, why)
    return best[1:] if best else None
