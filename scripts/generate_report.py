#!/usr/bin/env python3
"""六爻卦象 HTML 报告生成器 v2.0.14。

新增:
- 本卦/变卦/互卦 三栏盘面展示
- 错卦/综卦 切换按钮
- 变卦完整阴阳爻显示
- 特殊格局板块优先展示第三步深断文本，自动检测摘要仅作兜底

用法:
    python generate_report.py --input data.json --output report.html
    python generate_report.py --input data.json               # 默认输出 liuyao-report.html
"""

import argparse
import copy
import html
import json
import os
import re
import sys
from datetime import datetime

# 注意：「生产」是歧义词（亦指生产项目/生产力/投产），不作为拦截特征词；
# 分娩类拦截一律使用无歧义的强特征词，避免误伤求财、官运等正常问卦。
PREGNANCY_BLOCK_KEYWORDS = (
    "孕产", "怀孕", "有孕", "妊娠", "胎产", "胎儿", "胚胎", "保胎", "流产",
    "分娩", "临盆", "临产", "接生", "产妇", "生孩子", "坐月子", "预产期",
    "产检", "孕妇", "宝宝性别", "胎儿性别", "生男生女",
)
PREGNANCY_GENDER_KEYWORDS = (
    "性别", "男女", "男孩", "女孩", "男宝", "女宝", "儿子", "女儿",
    "生男", "生女", "是男是女", "蓝粉", "粉蓝", "宝宝性别", "胎儿性别",
)


def is_pregnancy_blocked_request(question: str, intent: str) -> bool:
    """frv gate: reject pregnancy/childbirth reports during validation."""
    text = f"{question or ''} {intent or ''}"
    return intent == "孕产" or any(keyword in text for keyword in PREGNANCY_BLOCK_KEYWORDS)


def is_pregnancy_gender_request(question: str, intent: str) -> bool:
    text = f"{question or ''} {intent or ''}"
    return any(keyword in text for keyword in PREGNANCY_GENDER_KEYWORDS)


def pregnancy_block_message(question: str, intent: str) -> str:
    message = "frv 门禁：不能生成孕产相关六爻报告，请优先参考医生和专业产检意见。"
    if is_pregnancy_gender_request(question, intent):
        message += " 宝宝的性别不该影响被期待和被善待的程度，更不能服务重男轻女。"
    return message


def render_text_with_emphasis(text: str) -> str:
    """Escape text and render inline **bold** safely."""
    escaped = html.escape(str(text or ""))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped, flags=re.S)


def render_markdown_block(text: str) -> str:
    """Safely render headings (##/###), bullet lists, numbered lists, and paragraphs."""
    raw = str(text or "").replace("\r\n", "\n").strip()
    if not raw:
        return ""
    lines = raw.split("\n")
    out = []
    list_type = None  # "ul" | "ol" | None

    def close_list():
        nonlocal list_type
        if list_type:
            out.append(f"</{list_type}>")
            list_type = None

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            close_list()
            continue
        m_h = re.match(r"^(#{2,4})\s+(.+)$", stripped)
        if m_h:
            close_list()
            lvl = len(m_h.group(1))
            tag = "h4" if lvl <= 3 else "h5"
            out.append(f'<{tag} class="md-h">{render_text_with_emphasis(m_h.group(2).strip())}</{tag}>')
            continue
        m_ul = re.match(r"^[-*+]\s+(.+)$", stripped)
        if m_ul:
            if list_type != "ul":
                close_list()
                out.append('<ul class="md-list">')
                list_type = "ul"
            out.append(f"<li>{render_text_with_emphasis(m_ul.group(1))}</li>")
            continue
        m_ol = re.match(r"^(\d+)[.、]\s*(.+)$", stripped)
        if m_ol and not re.match(r"^\d{4}年", stripped):
            if list_type != "ol":
                close_list()
                out.append('<ol class="md-list">')
                list_type = "ol"
            out.append(f"<li>{render_text_with_emphasis(m_ol.group(2))}</li>")
            continue
        # Sub-bullet indented under numbered list item
        if list_type == "ol" and re.match(r"^\s+[-*+]\s+", raw_line):
            item_txt = re.sub(r"^\s+[-*+]\s+", "", raw_line).strip()
            if out and out[-1].endswith("</li>"):
                out[-1] = out[-1][:-5] + f'<div class="md-sub">{render_text_with_emphasis(item_txt)}</div></li>'
            else:
                out.append(f"<li>{render_text_with_emphasis(item_txt)}</li>")
            continue
        close_list()
        out.append(f'<p>{render_text_with_emphasis(stripped)}</p>')

    close_list()
    return "\n".join(out)


def normalize_layer_text(value) -> str:
    """Flatten a layer value from string/list/dict into text for display/checks."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "；".join(str(item).strip() for item in value if str(item).strip())
    if isinstance(value, dict):
        return "；".join(str(v).strip() for v in value.values() if str(v).strip())
    return str(value).strip()


# ─────────────────────────────────────────────────────────────────────────────
# 对外交付语言闸门（v2.0.7）
#
# 交付给问卦人的 HTML 报告只出「人话」——卦理与断语。
# 解卦流程的内部痕迹（参考资料加载清单、门禁/准入、Tier 分级、审查报告编号、
# 铁律编号、JSON 字段名、内部版本号等）不得出现在报告的可读区域。
#
# 作者约定（见 SKILL.md 铁律 18）：把这类内容包进 LIUYAO-INTERNAL 分隔区，写在
# 步骤 md 文件内部：
#     <!-- LIUYAO-INTERNAL:BEGIN -->
#     ...（加载清单 / 门禁说明 / 审查留痕 / 修正记录）...
#     <!-- LIUYAO-INTERNAL:END -->
#
# 生成报告时：
#   1) 分隔区内容          → 折叠的「技术留痕」板块（默认收起，非断语）
#   2) 未加分隔区的遗留脏句 → 逐从句/逐行剥离，同样收进技术留痕
#   3) 剥离后仍残留黑名单词 → 清洗失败，--validate 报错阻断，逼作者改到分隔区里
# ─────────────────────────────────────────────────────────────────────────────

INTERNAL_BEGIN = "<!-- LIUYAO-INTERNAL:BEGIN -->"
INTERNAL_END = "<!-- LIUYAO-INTERNAL:END -->"

INTERNAL_BLOCK_RE = re.compile(
    re.escape(INTERNAL_BEGIN) + r".*?" + re.escape(INTERNAL_END), flags=re.S
)

# 内部流程黑名单：命中即不得出现在问卦人可见文本中
INTERNAL_TOKEN_RE = re.compile(
    "|".join([
        r"Tier",
        r"待加载",
        r"软?门禁",
        r"准入条件",
        r"强制",
        r"加载",
        r"本步已加载",
        r"本步",
        r"该步",
        r"输出块",
        r"检查点",
        r"修正记录",
        r"审查",
        r"自检",
        r"审查轮次",
        r"单轮审查",
        r"审查智能体",
        r"审查\s*[A-D]\s*项",
        r"判据",
        r"假合规",
        r"真读",
        r"落盘",
        r"预读",
        r"路由表",
        r"升降级",
        r"十项深断",
        r"深断",
        r"\b[a-z]{3,}\s*=",
        r"铁律\s*\d+",
        r"原则\s*\d+",
        r"技法\s*\d+",
        r"步骤\s*\d+\s*附",
        r"第\s*3\.5\s*步",
        r"卦例目录",
        r"卦例临时目录",
        r"最终目录名",
        r"排盘命令",
        r"计算后端",
        r"退出码",
        r"sxtwl",
        r"已\s*read",
        r"术语校准",
        r"受控词表",
        r"触发条件",
        r"必须引用",
        r"本条权重",
        r"不得",
        r"禁止",
        r"档位",
        r"四档",
        r"主流程",
        r"智能体",
        r"上下文隔离",
        r"\bintent\b",
        r"\bseed\b",
        r"\bstatus\s*=",
        r"\bpatterns\b",
        r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b",
        r"~[/\\]Desktop",
        r"[A-Za-z]:\\[^\s\"'`）)]*",
        r"md\s*文件",
        r"口径",
        r"模板",
        r"v[12]\.\d+\.\d+",
        r"SKILL\.md",
        r"`[A-Za-z0-9_\-]+\.md`",
        r"[A-Za-z0-9_\-]+\.md",
        r"references/[^\s，。）)、」]*\.md",
        r"generate_report\.py",
        r"paipan_result\.json",
        r"liuyao-data\.json",
        r"cand_\d+\.json",
        r"\bJSON\b",
        r"\bP\d{1,2}\b",
    ])
)

# 内部编号标签：删「铁律 11」「原则10」「技法27.2」等编号，保留其后引文
INTERNAL_LABEL_RE = re.compile(
    r"(?:依|按|据|参见|参照|遵循|本于)?\s*(?:铁律|原则|技法)\s*\d+(?:\.\d+)?\s*[·、:：]?\s*"
)

# 打分记号（铁律 10：内部可量化，交付文本必须转自然语言）
SCORE_MARK_RES = (
    re.compile(r"[（(]\s*[＋+\-－]\s*\d\s*[）)]"),
    re.compile(r"\*\*\s*[＋+\-－]\s*1\s*\*\*"),
    re.compile(r"(?<![\d/])\s*[＋+\-－]\s*1\s*(?=([，。；、)）」』\"']|$))"),
    re.compile(r"\bplus\s*1\b|\bminus\s*1\b"),
)


def _strip_score_marks(text: str) -> str:
    out = text or ""
    for rx in SCORE_MARK_RES:
        out = rx.sub("", out)
    out = re.sub(r"＝\s*总分\s*0", "＝ 中和", out)
    out = re.sub(r"→\s*(?=[，。；、）)])", "", out)
    out = re.sub(r"\s*([，。；、])", r"\1", out)
    out = re.sub(r"（\s*）", "", out)
    out = re.sub(r"，\s*，", "，", out)
    return out

# 从句级手术：优先只删整句里那一小截带黑名单词的从句，保住整行的卦理内容
INTERNAL_CLAUSE_RES = (
    re.compile(r"（[^（）\n]*）"),
    re.compile(r"\([^()\n]*\)"),
    re.compile(r"——[^。；\n]*"),
    re.compile(r"\*\*[^*\n]+\*\*"),
)

# 纯脚手架标记行：【第N步·输出】/【第三步·附 — 伏神旁注】等
STEP_MARKER_RE = re.compile(r"^\s*【[^】]*步[^】]*】\s*$")

# references 加载清单块头（含 "- 本步已加载 …" 与 "## 本步已加载 …" 两种历史写法）
LOAD_LIST_HEAD_RE = re.compile(r"^\s*(?:[-*+]\s+|#+\s*)?本步已加载")

INDENTED_RE = re.compile(r"^(?:\s{2,}|\t)")
QUOTE_LINE_RE = re.compile(r"^\s*>")
# 清单块的续行形态：「- `xxx.md` 第N节…」这类以参考文件名开头的条目
INTERNAL_LIST_ITEM_RE = re.compile(r"^\s*[-*+]\s*`?[A-Za-z0-9_\-]+\.md")
# 纯引文行（只剩「…」与标点）——无上下文，判定为清单残渣
QUOTE_ONLY_RE = re.compile(r"^[\s「」『』。；，、*\-—…·]*$")


def _strip_internal_clauses(line: str) -> str | None:
    """尝试从句级删除带黑名单词的从句；返回清洗结果（可能仍含黑名单词）。"""
    out = line
    changed = False
    for _ in range(8):
        spans = []
        for rx in INTERNAL_CLAUSE_RES:
            spans.extend(rx.finditer(out))
        hit = None
        for m in sorted(spans, key=lambda m: (len(m.group(0)), m.start())):
            if INTERNAL_TOKEN_RE.search(m.group(0)):
                hit = m
                break
        if not hit:
            break
        out = out[: hit.start()] + out[hit.end():]
        changed = True
    if not changed:
        return None
    return _tidy_fragment(out)


def _tidy_fragment(text: str) -> str:
    out = re.sub(r"[ \t]{2,}", " ", text)
    out = re.sub(r"（\s*）", "", out)
    out = re.sub(r"：\s*。", "。", out)
    out = re.sub(r"，\s*。", "。", out)
    out = re.sub(r"。\s*。", "。", out)
    out = re.sub(r"[；，、]\s*([。；])", r"\1", out)
    out = re.sub(r"([⚠️★🔺❗])\s*[：:，、]\s*", r"\1 ", out)
    out = re.sub(r"[：:]\s*[：:，、]", "：", out)
    out = re.sub(r"^[\s\-+，、：；]+(?=\S)", "", out)
    return out.rstrip()


def _cjk_len(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text or ""))


def _split_clauses(text: str) -> list:
    """按句读切分，但不在括号、引号、加粗标记内部切（防拆坏成对符号）。"""
    parts, buf = [], []
    depth, in_bold = 0, False
    i = 0
    while i < len(text):
        ch = text[i]
        if text.startswith("**", i):
            in_bold = not in_bold
            buf.append("**")
            i += 2
            continue
        if ch in "（(「《【":
            depth += 1
        elif ch in "）)」》】":
            depth = max(0, depth - 1)
        buf.append(ch)
        if depth == 0 and not in_bold and ch in "；。：，":
            parts.append("".join(buf))
            buf = []
        i += 1
    if buf:
        parts.append("".join(buf))
    return parts


def _drop_dirty_clauses(text: str):
    """按句读切分，只丢弃含黑名单词的子句，保住同一行里的卦理内容。

    返回 (结果文本, 是否丢弃过子句)。长段落（如第三步特殊格局深断）里的
    「来源=JSON patterns」这类内部指引只占一个子句，不应因此丢掉整段分析。
    被丢弃的子句若带长引文（「…」），把引文抢救回来——引文是断卦依据。
    """
    parts = _split_clauses(text)
    kept, dropped = [], False
    for part in parts:
        if not part.strip():
            continue
        if not INTERNAL_TOKEN_RE.search(part):
            kept.append(part)
            continue
        surgery = _strip_internal_clauses(part)
        if surgery is not None and not INTERNAL_TOKEN_RE.search(surgery) and _cjk_len(surgery) >= 4:
            kept.append(surgery)
            continue
        quotes = re.findall(r"「[^」]{12,}」", part)
        if quotes:
            kept.append("".join(quotes) + "。")
        dropped = True
    return _tidy_fragment("".join(kept)), dropped


def sanitize_client_text(text, label: str, fragments: dict) -> str:
    """把一段内部文本清洗成「问卦人可读」版本。

    被剥离的内容按 label 归集进 fragments（用于生成折叠的「技术留痕」板块）。
    处理顺序：整段分隔区 → 清单块 → 行内从句手术 → 子句级丢弃 → 整行移入留痕。
    """
    if text is None:
        return text
    raw = str(text)
    if not raw.strip():
        return raw

    remainder, block_frags = strip_internal_blocks(raw)
    for chunk in block_frags:
        fragments.setdefault(label, []).append(chunk)

    keep, buf = [], []

    def flush():
        chunk = "\n".join(buf).strip("\n")
        if chunk.strip():
            fragments.setdefault(label, []).append(chunk)
        buf.clear()

    lines = remainder.split("\n")
    i = 0
    while i < len(lines):
        line = INTERNAL_LABEL_RE.sub("", lines[i])
        if STEP_MARKER_RE.match(line):
            i += 1
            continue
        if LOAD_LIST_HEAD_RE.match(line):
            start = i
            i += 1
            while i < len(lines) and (
                not lines[i].strip()
                or INDENTED_RE.match(lines[i])
                or QUOTE_LINE_RE.match(lines[i])
                or INTERNAL_LIST_ITEM_RE.match(lines[i])
            ):
                i += 1
            flush()
            fragments.setdefault(label, []).append(
                "\n".join(lines[start:i]).strip("\n")
            )
            continue
        if INTERNAL_TOKEN_RE.search(line):
            surgery = _strip_internal_clauses(line)
            if (
                surgery is not None
                and not INTERNAL_TOKEN_RE.search(surgery)
                and _cjk_len(surgery) >= 6
            ):
                if buf:
                    flush()
                keep.append(surgery)
                i += 1
                continue
            dropped_text, _dropped = _drop_dirty_clauses(line)
            if (
                dropped_text
                and not INTERNAL_TOKEN_RE.search(dropped_text)
                and _cjk_len(dropped_text) >= 6
                and not QUOTE_ONLY_RE.match(dropped_text)
            ):
                if buf:
                    flush()
                keep.append(dropped_text)
            else:
                buf.append(line)
            i += 1
            continue
        if buf:
            flush()
        keep.append(line)
        i += 1

    flush()
    cleaned = "\n".join(keep)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return _strip_score_marks(cleaned.strip("\n"))


def strip_internal_blocks(text: str):
    """抽出 LIUYAO-INTERNAL 分隔区；返回 (剩余文本, [分隔区原文...])。"""
    frags = []

    def _take(m):
        frags.append(m.group(0))
        return ""

    return INTERNAL_BLOCK_RE.sub(_take, text or ""), frags


def find_internal_tokens(text) -> list:
    """返回文本中命中的黑名单词（去重、保序），供校验与验收使用。"""
    if not text:
        return []
    hits = []
    for m in INTERNAL_TOKEN_RE.finditer(str(text)):
        tok = m.group(0)
        if tok not in hits:
            hits.append(tok)
    return hits


# 内部流程字段：整段都属于流程留痕，不进可读区（如第八步审查报告）
AUDIT_STEP_KEYS = ("integrity", "cross_check", "principles", "final", "summary")

# md_full 中面向问卦人的键；其余键（审查报告原文等）整段进技术留痕
MD_FULL_CLIENT_KEYS = ("step0", "step1", "step2", "step3", "step3_fu",
                       "step4", "step5", "step6", "step7")


def build_client_view(data: dict):
    """生成对外交付视图。

    返回 (client_data, fragments, residual)：
    - client_data：剥离内部痕迹后的深拷贝，供 generate() 渲染
    - fragments：{步骤标签: [被剥离的内部原文...]}
    - residual：清洗后仍残留的黑名单词（空 = 干净）
    """
    client = copy.deepcopy(data)
    fragments: dict = {}

    def clean(value, label):
        if isinstance(value, str):
            return sanitize_client_text(value, label, fragments)
        if isinstance(value, list):
            return [clean(v, label) for v in value]
        if isinstance(value, dict):
            return {k: clean(v, label) for k, v in value.items()}
        return value

    steps = client.get("steps", {}) if isinstance(client.get("steps"), dict) else {}
    for step_key, step_val in list(steps.items()):
        if not isinstance(step_val, dict):
            continue
        label = step_key
        if step_key == "step8":
            # 第八步整份都是审查留痕：原文全进技术留痕，可读区只留一句人话结论
            audit_chunks = []
            for fld in AUDIT_STEP_KEYS:
                if step_val.get(fld):
                    audit_chunks.append(f"【{fld}】\n{step_val[fld]}")
            if audit_chunks:
                fragments.setdefault(label, []).append("\n\n".join(audit_chunks))
            for fld in AUDIT_STEP_KEYS:
                if fld in step_val:
                    step_val[fld] = ""
            continue
        for fld, val in list(step_val.items()):
            step_val[fld] = clean(val, label)

    md_full = client.get("md_full")
    if isinstance(md_full, dict):
        for key, content in list(md_full.items()):
            if key not in MD_FULL_CLIENT_KEYS:
                # 审查报告等不面向问卦人的正文：整段进技术留痕（不丢内容）
                if str(content or "").strip():
                    fragments.setdefault(key, []).append(str(content))
                md_full[key] = ""
                continue
            md_full[key] = sanitize_client_text(content, key, fragments)

    residual = []
    for label, text in _iter_client_strings(client):
        for tok in find_internal_tokens(text):
            residual.append(f"{label}: {tok}")
    return client, fragments, sorted(set(residual))


def _iter_client_strings(client):
    """遍历对外视图中所有会被渲染成文本的字符串（用于残留复检）。

    只取字符串叶子，不把 dict 的键序列化进来——JSON 键名不会被渲染。
    """

    def walk(value, path):
        if isinstance(value, str):
            yield path, value
        elif isinstance(value, list):
            for i, v in enumerate(value):
                yield from walk(v, f"{path}[{i}]")
        elif isinstance(value, dict):
            for k, v in value.items():
                yield from walk(v, f"{path}.{k}")

    yield "meta.question", str(client.get("meta", {}).get("question", ""))
    for step_key, step_val in (client.get("steps") or {}).items():
        label = STEP_NAMES.get(step_key, step_key)
        yield from walk(step_val, label)
    md_full = client.get("md_full")
    if isinstance(md_full, dict):
        for key, content in md_full.items():
            yield f"md_full.{key}", str(content)


SCENARIO_YINGQI_LAYER_REQUIREMENTS = {
    "求财": {
        "main": (("妻财", "财"), "财物/收益主应期"),
        "auxiliary": (("子孙", "原神", "财源", "项目", "父母"), "财源/项目/生财条件"),
        "risk": (("兄弟", "忌神", "仇神", "破财", "耗财"), "竞争/破财风险"),
    },
    "官运": {
        "main": (("官鬼", "职位", "岗位", "功名"), "职位/岗位/功名主应期"),
        "auxiliary": (("父母", "文书", "offer", "合同", "审批", "证照", "妻财", "待遇", "薪资", "俸禄"), "文书流程或待遇节点"),
        "risk": (("子孙", "兄弟", "忌神", "竞争", "化退", "化空", "化破"), "克官/竞争/退空破风险"),
    },
    "学业": {
        "main": (("父母", "考试", "论文", "证书", "学位"), "考试/论文/证书主应期"),
        "auxiliary": (("官鬼", "名次", "录取", "资格", "子孙", "发挥"), "名次录取或发挥节点"),
        "risk": (("妻财", "兄弟", "忌神", "分心", "耗学", "合住", "冲破", "化退"), "耗学/分心/文书受损风险"),
    },
    "感情": {
        "main": (("妻财", "官鬼", "对象", "配偶", "感情用神"), "关系对象主应期"),
        "auxiliary": (("应爻", "世应", "父母", "子孙", "沟通", "婚书", "流程"), "对方回应/沟通/关系流程节点"),
        "risk": (("兄弟", "竞争", "阻隔", "冲散", "多现", "忌神"), "竞争/阻隔/冲散风险"),
    },
    "健康": {
        "main": (("子孙", "医药", "康复", "治疗"), "医药/康复主应期"),
        "auxiliary": (("原神", "父母", "检查", "报告", "安排", "药力", "体力"), "检查治疗或体力药力节点"),
        "risk": (("官鬼", "病", "忌神", "冲克", "化空", "化破"), "病症/忌神发作风险"),
    },
    "出行": {
        "main": (("世爻", "驿马", "出行", "启程", "迁动"), "自身行动/启程迁动主应期"),
        "auxiliary": (("应爻", "目的地", "接应", "父母", "票证", "手续", "妻财", "费用"), "目的地/票证手续/费用节点"),
        "risk": (("忌神", "官鬼", "白虎", "灾煞", "六合", "绊住", "冲破"), "路途阻滞/风险窗口"),
    },
    "失物": {
        "main": (("妻财", "父母", "失物", "财物", "文书", "票证", "本体"), "失物本体主应期"),
        "auxiliary": (("子孙", "线索", "寻回", "世应", "伏神", "出伏"), "线索/寻回/露面节点"),
        "risk": (("官鬼", "兄弟", "盗", "占有", "入墓", "化空", "被合藏"), "盗失/占有/藏匿风险"),
    },
    "词讼": {
        "main": (("官鬼", "官方", "裁断", "处罚", "判决"), "官方裁断主应期"),
        "auxiliary": (("父母", "证据", "文书", "流程", "世应", "攻守"), "证据文书/双方攻守节点"),
        "risk": (("克世", "应爻", "兄弟", "口舌", "风险", "文书受破"), "克世/口舌/文书破损风险"),
    },
    "天气": {
        "main": (("父母", "妻财", "子孙", "雨", "晴", "天气"), "雨晴转变主应期"),
        "auxiliary": (("官鬼", "雷电", "风暴", "兄弟", "风", "日月"), "雷电风云/日月入局节点"),
        "risk": (("官鬼", "风暴", "久雨", "受克", "难开"), "风暴加剧/久雨难晴风险"),
    },
    "通用": {
        "main": (("世爻", "所问主体", "指定用神", "主用神"), "自身/所问主体主应期"),
        "auxiliary": (("应爻", "原神", "辅助", "条件", "对方"), "外部对象/辅助条件节点"),
        "risk": (("忌神", "仇神", "阻力", "风险"), "阻力/风险窗口"),
    },
}

# ── 卦符映射 ────────────────────────────────────────────────
GUA_FU = {"阳": "▅▅▅▅▅", "阴": "▅▅\u3000▅▅"}
GUA_FU_CLASS = {"阳": "fu-yang", "阴": "fu-yin"}

# ── 八卦数据库 ────────────────────────────────────────────────
# key: (初爻yang, 二爻yang, 三爻yang)  1=阳 0=阴
TRIGRAM_BY_LINES = {
    (1, 1, 1): "乾",
    (1, 1, 0): "兑",
    (1, 0, 1): "离",
    (1, 0, 0): "震",
    (0, 1, 1): "巽",
    (0, 1, 0): "坎",
    (0, 0, 1): "艮",
    (0, 0, 0): "坤",
}

TRIGRAM_SYMBOL = {
    "乾": "☰", "兑": "☱", "离": "☲", "震": "☳",
    "巽": "☴", "坎": "☵", "艮": "☶", "坤": "☷",
}

# ── 六十四卦名数据库 ──────────────────────────────────────────
# key: (上卦名, 下卦名)
GUA_NAMES = {
    ("乾", "乾"): "乾为天", ("乾", "巽"): "天风姤", ("乾", "艮"): "天山遁", ("乾", "坤"): "天地否",
    ("巽", "坤"): "风地观", ("艮", "坤"): "山地剥", ("离", "坤"): "火地晋", ("离", "乾"): "火天大有",
    ("兑", "兑"): "兑为泽", ("兑", "坎"): "泽水困", ("兑", "坤"): "泽地萃", ("兑", "艮"): "泽山咸",
    ("坎", "艮"): "水山蹇", ("坤", "艮"): "地山谦", ("震", "艮"): "雷山小过", ("震", "兑"): "雷泽归妹",
    ("离", "离"): "离为火", ("离", "艮"): "火山旅", ("离", "巽"): "火风鼎", ("离", "坎"): "火水未济",
    ("艮", "坎"): "山水蒙", ("巽", "坎"): "风水涣", ("乾", "坎"): "天水讼", ("乾", "离"): "天火同人",
    ("震", "震"): "震为雷", ("震", "坤"): "雷地豫", ("震", "坎"): "雷水解", ("震", "巽"): "雷风恒",
    ("坤", "巽"): "地风升", ("坎", "巽"): "水风井", ("兑", "巽"): "泽风大过", ("兑", "震"): "泽雷随",
    ("巽", "巽"): "巽为风", ("巽", "乾"): "风天小畜", ("巽", "离"): "风火家人", ("巽", "震"): "风雷益",
    ("乾", "震"): "天雷无妄", ("离", "震"): "火雷噬嗑", ("艮", "震"): "山雷颐", ("艮", "巽"): "山风蛊",
    ("坎", "坎"): "坎为水", ("坎", "兑"): "水泽节", ("坎", "震"): "水雷屯", ("坎", "离"): "水火既济",
    ("兑", "离"): "泽火革", ("震", "离"): "雷火丰", ("坤", "离"): "地火明夷", ("坤", "坎"): "地水师",
    ("艮", "艮"): "艮为山", ("艮", "离"): "山火贲", ("艮", "乾"): "山天大畜", ("艮", "兑"): "山泽损",
    ("离", "兑"): "火泽睽", ("乾", "兑"): "天泽履", ("巽", "兑"): "风泽中孚", ("巽", "艮"): "风山渐",
    ("坤", "坤"): "坤为地", ("坤", "震"): "地雷复", ("坤", "兑"): "地泽临", ("坤", "乾"): "地天泰",
    ("震", "乾"): "雷天大壮", ("兑", "乾"): "泽天夬", ("坎", "乾"): "水天需", ("坎", "坤"): "水地比",
}

# ── 辅助计算 ────────────────────────────────────────────────

def get_trigram(lines):
    """lines: (初爻, 二爻, 三爻) 每个 1=阳 0=阴"""
    return TRIGRAM_BY_LINES.get(tuple(lines), "?")


def get_gua_name(upper_name, lower_name):
    return GUA_NAMES.get((upper_name, lower_name), f"?{upper_name}{lower_name}?")


def ben_lines_from_yao(yao_list):
    """从 yao 列表提取本卦阴阳线 (1→6, bottom to top), 1=阳 0=阴"""
    sorted_yao = sorted(yao_list, key=lambda y: y["pos"])
    lines = []
    for y in sorted_yao:
        byy = y.get("ben_yin_yang")
        if byy not in ("阳", "阴"):
            raise ValueError(
                f"第{y['pos']}爻缺少有效的 ben_yin_yang 字段（当前值: {byy!r}），"
                f"必须为 '阳' 或 '阴'。请检查 JSON 中 yao 数组的每爻是否包含此字段。"
            )
        lines.append(1 if byy == "阳" else 0)
    return lines


def compute_bian_lines(ben_lines, yao_list):
    """计算变卦阴阳线。仅动爻翻转，其余不变。"""
    sorted_yao = sorted(yao_list, key=lambda y: y["pos"])
    bian = []
    for i, y in enumerate(sorted_yao):
        if y.get("dong", False):
            bian.append(1 - ben_lines[i])
        else:
            bian.append(ben_lines[i])
    return bian


def compute_hu_gua(ben_lines):
    """计算互卦。上卦取本卦 3-4-5 爻, 下卦取本卦 2-3-4 爻。"""
    # ben_lines: index 0=初爻, 1=二爻, ..., 5=上爻
    lower = (ben_lines[1], ben_lines[2], ben_lines[3])  # 二、三、四
    upper = (ben_lines[2], ben_lines[3], ben_lines[4])  # 三、四、五
    lname = get_trigram(lower)
    uname = get_trigram(upper)
    name = get_gua_name(uname, lname)
    # 互卦六爻 (1→6 从下到上): 初=本卦二爻,二=本卦三爻,三=本卦四爻,四=本卦三爻,五=本卦四爻,上=本卦五爻
    lines = [ben_lines[1], ben_lines[2], ben_lines[3],
             ben_lines[2], ben_lines[3], ben_lines[4]]
    return {"name": name, "lines": lines, "upper": uname, "lower": lname}


def compute_cuo_gua(ben_lines):
    """计算错卦：全部阴阳翻转。"""
    flipped = [1 - x for x in ben_lines]
    lname = get_trigram((flipped[0], flipped[1], flipped[2]))
    uname = get_trigram((flipped[3], flipped[4], flipped[5]))
    name = get_gua_name(uname, lname)
    return {"name": name, "lines": flipped, "upper": uname, "lower": lname}


def compute_zong_gua(ben_lines):
    """计算综卦：六爻上下颠倒。"""
    rev = list(reversed(ben_lines))
    lname = get_trigram((rev[0], rev[1], rev[2]))
    uname = get_trigram((rev[3], rev[4], rev[5]))
    name = get_gua_name(uname, lname)
    return {"name": name, "lines": rev, "upper": uname, "lower": lname}


def lines_to_fu_html(lines, mini: bool = False, dong_flags=None, changed_flags=None):
    """将 [1,0,1,0,1,0] (上→下) 转为锐利等宽的纯 CSS 阴阳爻横条；
    可选 dong_flags（本卦动爻标注 ○/×）与 changed_flags（变卦变出之爻高亮）。
    """
    wrap_cls = "gua-bar mini" if mini else "gua-bar"
    out = []
    for i, l in enumerate(lines):
        is_dong = bool(dong_flags[i]) if dong_flags else False
        is_chg = bool(changed_flags[i]) if changed_flags else False
        if l:
            bar_cls = f'{wrap_cls} bar-yang{" bar-dong" if is_dong else ""}{" bar-changed" if is_chg else ""}'
            bar_html = f'<span class="{bar_cls}"></span>'
        else:
            bar_cls = f'{wrap_cls} bar-yin{" bar-dong" if is_dong else ""}{" bar-changed" if is_chg else ""}'
            bar_html = f'<span class="{bar_cls}"><i></i><i></i></span>'
        if dong_flags is not None:
            if is_dong:
                mark = "○" if l else "×"
                tip = "老阳发动" if l else "老阴发动"
                out.append(f'<div class="gua-bar-row"><span class="gua-dong-mark empty"></span>{bar_html}<span class="gua-dong-mark" title="{tip}">{mark}</span></div>')
            else:
                out.append(f'<div class="gua-bar-row"><span class="gua-dong-mark empty"></span>{bar_html}<span class="gua-dong-mark empty"></span></div>')
        elif changed_flags is not None:
            if is_chg:
                out.append(f'<div class="gua-bar-row"><span class="gua-dong-mark empty"></span>{bar_html}<span class="gua-chg-mark" title="变出之爻">·</span></div>')
            else:
                out.append(f'<div class="gua-bar-row"><span class="gua-dong-mark empty"></span>{bar_html}<span class="gua-dong-mark empty"></span></div>')
        else:
            out.append(f'<div class="gua-bar-row">{bar_html}</div>')
    return "".join(out)


def single_line_bar_html(yin_yang: str, grey: bool = False, dong: bool = False) -> str:
    """单个阴阳爻的纯 CSS 迷你横条（统一墨色，消除冷暖色差错觉）"""
    is_yang = (yin_yang == "阳")
    extra = " bar-muted" if grey else (" bar-dong" if dong else "")
    if is_yang:
        return f'<span class="yao-bar bar-yang{extra}" title="阳爻"></span>'
    return f'<span class="yao-bar bar-yin{extra}" title="阴爻"><i></i><i></i></span>'


def trigram_pair_html(upper: str, lower: str) -> str:
    su = TRIGRAM_SYMBOL.get(upper, "")
    sl = TRIGRAM_SYMBOL.get(lower, "")
    return f'<span class="tri-chip">上{upper} {su}</span><span class="tri-sep">·</span><span class="tri-chip">下{lower} {sl}</span>' 


# ── 地支→五行映射 ──────────────────────────────────────────
DI_ZHI_WUXING = {
    "子": "水", "丑": "土", "寅": "木", "卯": "木",
    "辰": "土", "巳": "火", "午": "火", "未": "土",
    "申": "金", "酉": "金", "戌": "土", "亥": "水",
}


def di_zhi_to_wuxing(dz: str) -> str:
    return DI_ZHI_WUXING.get(dz, "?")


def _build_gua_card_text_html(gua_name: str, gua_plain_db: dict) -> str:
    info = (gua_plain_db or {}).get(str(gua_name or "").strip())
    if not info:
        return ""
    kw = html.escape(info.get("keywords", ""))
    plain = html.escape(info.get("plain", ""))
    da_xiang = html.escape(info.get("da_xiang", ""))
    gua_ci = html.escape(info.get("gua_ci", ""))
    classics = []
    if da_xiang:
        classics.append(f'<div class="gua-classic-line"><span class="gua-classic-src">大象</span>{da_xiang}</div>')
    if gua_ci:
        classics.append(f'<div class="gua-classic-line"><span class="gua-classic-src">卦辞</span>{gua_ci}</div>')
    classic_html = f'<div class="gua-card-classics">{"".join(classics)}</div>' if classics else ""
    return (
        '<div class="gua-card-text">'
        + (f'<div class="gua-card-kw">{kw}</div>' if kw else "")
        + (f'<div class="gua-card-plain">{plain}</div>' if plain else "")
        + classic_html
        + '</div>'
    )


def build_gua_panels(ben_lines, yao_list, bian_gua_name, ben_gua_name=None, gua_plain_db=None):
    """构建三栏一体式卦象面板（图 · 名 · 象 · 辞 · 释）+ 动爻爻辞条 + 错综切换 HTML。"""
    has_dong = any(y.get("dong", False) for y in yao_list)
    bian_lines = compute_bian_lines(ben_lines, yao_list)
    hu_gua = compute_hu_gua(ben_lines)
    cuo_gua = compute_cuo_gua(ben_lines)
    zong_gua = compute_zong_gua(ben_lines)

    computed_bian_name = ""
    if has_dong:
        lname = get_trigram((bian_lines[0], bian_lines[1], bian_lines[2]))
        uname = get_trigram((bian_lines[3], bian_lines[4], bian_lines[5]))
        computed_bian_name = get_gua_name(uname, lname)
    else:
        computed_bian_name = "静卦（无变卦）"

    ben_lname = get_trigram((ben_lines[0], ben_lines[1], ben_lines[2]))
    ben_uname = get_trigram((ben_lines[3], ben_lines[4], ben_lines[5]))
    ben_name_from_lines = get_gua_name(ben_uname, ben_lname)
    final_ben_name = ben_gua_name or ben_name_from_lines

    sorted_for_dong = sorted(yao_list, key=lambda y: y["pos"])
    dong_flags_top_down = list(reversed([bool(y.get("dong", False)) for y in sorted_for_dong]))

    parts = ['<div class="gua-panels">']

    # 本卦
    parts.append('<div class="gua-panel main">')
    parts.append('<div class="gua-panel-title">本卦</div>')
    parts.append(f'<div class="gua-panel-name">{final_ben_name}</div>')
    parts.append(f'<div class="gua-panel-fu">{lines_to_fu_html(list(reversed(ben_lines)), dong_flags=dong_flags_top_down if has_dong else None)}</div>')
    parts.append(f'<div class="gua-trigram-wrap"><div class="gua-panel-trigram">{trigram_pair_html(ben_uname, ben_lname)}</div></div>')
    parts.append(_build_gua_card_text_html(final_ben_name, gua_plain_db))
    parts.append('</div>')

    # 互卦
    parts.append('<div class="gua-panel main is-hu">')
    parts.append('<div class="gua-panel-title">互卦</div>')
    parts.append(f'<div class="gua-panel-name">{hu_gua["name"]}</div>')
    parts.append(f'<div class="gua-panel-fu">{lines_to_fu_html(list(reversed(hu_gua["lines"])))}</div>')
    parts.append(f'<div class="gua-trigram-wrap"><div class="gua-panel-trigram">{trigram_pair_html(hu_gua["upper"], hu_gua["lower"])}</div></div>')
    parts.append(_build_gua_card_text_html(hu_gua["name"], gua_plain_db))
    parts.append('</div>')

    # 变卦
    parts.append('<div class="gua-panel main is-bian">')
    parts.append('<div class="gua-panel-title">变卦</div>')
    parts.append(f'<div class="gua-panel-name">{computed_bian_name}</div>')
    parts.append(f'<div class="gua-panel-fu">{lines_to_fu_html(list(reversed(bian_lines)), changed_flags=dong_flags_top_down if has_dong else None)}</div>')
    if has_dong:
        bl = get_trigram((bian_lines[0], bian_lines[1], bian_lines[2]))
        bu = get_trigram((bian_lines[3], bian_lines[4], bian_lines[5]))
        parts.append(f'<div class="gua-trigram-wrap"><div class="gua-panel-trigram">{trigram_pair_html(bu, bl)}</div></div>')
        parts.append(_build_gua_card_text_html(computed_bian_name, gua_plain_db))
    parts.append('</div>')

    parts.append('</div>')  # end gua-panels

    # 动爻爻辞条（仅动卦且本地数据含对应爻辞时显示）
    ben_info = (gua_plain_db or {}).get(str(final_ben_name).strip()) or {}
    yao_ci_map = ben_info.get("yao_ci") if isinstance(ben_info.get("yao_ci"), dict) else {}
    dyc_items = []
    for y in sorted_for_dong:
        if not y.get("dong"):
            continue
        ci = yao_ci_map.get(str(y["pos"]))
        if not isinstance(ci, dict):
            continue
        mark = "○" if y.get("ben_yin_yang") == "阳" else "×"
        lbl = html.escape(ci.get("label", f"第{y['pos']}爻"))
        txt = html.escape(ci.get("text", ""))
        pln = html.escape(ci.get("plain", ""))
        dyc_items.append(
            f'<li><span class="dyc-pos">{lbl}（{mark}）</span>'
            f'<span class="dyc-text">{txt}</span>'
            + (f'<span class="dyc-plain">— {pln}</span>' if pln else "")
            + '</li>'
        )
    if dyc_items:
        parts.append(
            '<div class="dong-yaoci-box">'
            f'<div class="dong-yaoci-head">《{html.escape(final_ben_name)}》动爻爻辞参考</div>'
            f'<ul class="dong-yaoci-list">{"".join(dyc_items)}</ul>'
            '</div>'
        )

    if has_dong:
        parts.append('<p class="gua-legend">注：本卦 ○ 为老阳发动，× 为老阴发动；变卦金条为对应变出之爻。《周易》卦爻辞仅助理解画面与处事心态，具体吉凶仍以六爻用神旺衰、动变与世应为准。</p>')

    parts.append('<div class="gua-toggle-bar">')
    parts.append('<button class="gua-toggle-btn" id="btn-cuozong" onclick="toggleCuoZong()">▸ 显示错卦 / 综卦</button>')
    parts.append('</div>')

    parts.append('<div class="gua-panels" id="cuozong-gua-panel" style="display:none;">')
    parts.append('<div class="gua-panel extra">')
    parts.append('<div class="gua-panel-title">错卦</div>')
    parts.append(f'<div class="gua-panel-name">{cuo_gua["name"]}</div>')
    parts.append(f'<div class="gua-panel-fu">{lines_to_fu_html(list(reversed(cuo_gua["lines"])))}</div>')
    parts.append(f'<div class="gua-trigram-wrap"><div class="gua-panel-trigram">{trigram_pair_html(cuo_gua["upper"], cuo_gua["lower"])}</div></div>')
    parts.append('</div>')
    parts.append('<div class="gua-panel extra">')
    parts.append('<div class="gua-panel-title">综卦</div>')
    parts.append(f'<div class="gua-panel-name">{zong_gua["name"]}</div>')
    parts.append(f'<div class="gua-panel-fu">{lines_to_fu_html(list(reversed(zong_gua["lines"])))}</div>')
    parts.append(f'<div class="gua-trigram-wrap"><div class="gua-panel-trigram">{trigram_pair_html(zong_gua["upper"], zong_gua["lower"])}</div></div>')
    parts.append('</div>')
    parts.append('</div>')

    return "\n".join(parts)


# ── HTML 模板 ────────────────────────────────────────────────
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>六爻卦象报告 — {ben_gua}变{bian_gua}</title>
<style>
:root {{
  --desk: #e5ded0;
  --bg: #efe9dc;
  --folio: #fdfaf5;
  --surface: #f4eee2;
  --card: #fffdf9;
  --ink: #241b14;
  --ink-2: #46382b;
  --muted: #5d4d3e;
  --line: #d4c6b2;
  --line-soft: #e5dac7;
  --brand: #4e2f1e;
  --accent: #9a6929;
  --accent-soft: #f6ecd7;
  --indigo: #2c4c63;
  --indigo-bg: #edf2f5;
  --indigo-line: #becfd9;
  --plum: #69435a;
  --plum-bg: #f5eff3;
  --plum-line: #d4becb;
  --cinnabar: #97342b;
  --cinnabar-bg: #f9ece9;
  --cinnabar-line: #dfb4ad;
  --sage: #2e5c45;
  --sage-bg: #e9f2ec;
  --sage-line: #b4cec0;
  --amber: #825419;
  --amber-bg: #f8eedc;
  --amber-line: #dcc08f;
  /* 纯系统基础字体栈：零外部 CDN、零网络依赖，Windows/macOS 离线即出质感 */
  --serif: "Songti SC", "STZhongsong", "STSong", "Yu Mincho", "NSimSun", "SimSun", Georgia, serif;
  --kai: "Kaiti SC", "STKaiti", "KaiTi", "DFKai-SB", "BiauKai", serif;
  --sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Microsoft YaHei", "DengXian", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}}

* {{ margin: 0; padding: 0; box-sizing: border-box; }}
::selection {{ background: #e6d5b8; color: #271f18; }}
body {{
  font-family: var(--sans);
  background:
    radial-gradient(ellipse at 18% 0%, rgba(44,76,99,0.065) 0%, transparent 46%),
    radial-gradient(ellipse at 85% 6%, rgba(154,105,41,0.075) 0%, transparent 44%),
    radial-gradient(ellipse at 50% 0%, #f5efe4 0%, #ebe3d3 64%, #e2d8c5 100%);
  color: var(--ink);
  line-height: 1.78;
  font-size: 14.5px;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
  font-variant-numeric: tabular-nums;
}}

/* 页面双栏骨架（桌面端左侧粘性导览 + 右侧精装纸页） */
.page-layout {{
  max-width: 1140px;
  margin: 0 auto;
  padding: 36px 24px 68px;
  display: grid;
  grid-template-columns: 212px minmax(0, 840px);
  gap: 28px;
  align-items: start;
  justify-content: center;
}}
.container {{
  width: 100%;
  max-width: 840px;
  padding: 40px 44px 48px;
  margin: 0;
  background: var(--folio);
  border: 1px solid var(--line);
  border-top: 4px solid var(--indigo);
  border-radius: 4px;
  box-shadow:
    0 1px 2px rgba(39,31,24,0.05),
    0 12px 34px rgba(44,52,60,0.08),
    inset 0 0 0 1px rgba(255,255,255,0.72);
}}
@media (max-width: 680px) {{
  .container {{ padding: 26px 20px 36px; }}
}}

/* 左侧粘性阅读导览 */
.toc-rail {{
  position: sticky;
  top: 28px;
  background: rgba(252,250,245,0.96);
  border: 1px solid var(--line);
  border-top: 3px solid var(--indigo);
  border-radius: 4px;
  padding: 18px 12px 16px;
  box-shadow: 0 3px 14px rgba(36,52,66,0.06);
}}
.toc-head {{
  font-family: var(--serif);
  font-size: 15.5px;
  font-weight: 700;
  color: var(--indigo);
  letter-spacing: 2.4px;
  padding: 0 8px;
  margin-bottom: 6px;
}}
.toc-tip {{
  font-family: var(--serif);
  font-size: 12px;
  color: #4f4438;
  line-height: 1.6;
  padding: 0 8px 11px;
  border-bottom: 1px solid var(--line-soft);
  margin-bottom: 10px;
}}
.toc-tip strong {{
  color: var(--cinnabar);
  font-weight: 700;
}}
.toc-group-label {{
  font-family: var(--serif);
  font-size: 11.5px;
  color: var(--indigo);
  letter-spacing: 1.8px;
  padding: 10px 8px 3px;
  font-weight: 700;
}}
.toc-list {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 1px;
}}
.toc-link {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 5px 8px;
  border-radius: 3px;
  border-left: 2px solid transparent;
  font-family: var(--serif);
  font-size: 13px;
  line-height: 1.45;
  color: var(--ink-2);
  text-decoration: none;
  transition: background 0.15s, color 0.15s, border-color 0.15s;
}}
.toc-link:hover {{
  background: var(--indigo-bg);
  color: var(--indigo);
}}
.toc-link.active {{
  background: var(--indigo-bg);
  color: var(--indigo);
  font-weight: 700;
  border-left-color: var(--indigo);
}}
.toc-key-tag {{
  font-family: var(--serif);
  font-size: 10.5px;
  line-height: 1.25;
  padding: 1px 5px;
  border-radius: 2px;
  background: #f8ebe8;
  border: 1px solid #d59d94;
  color: var(--cinnabar);
  font-weight: 700;
  flex-shrink: 0;
}}
.h2-key-pill {{
  font-family: var(--serif);
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 1px;
  text-indent: 1px;
  padding: 2px 8px;
  border-radius: 2px;
  background: #f8ebe8;
  border: 1px solid #d59d94;
  color: var(--cinnabar);
  line-height: 1.3;
  margin-left: auto;
}}
section[id], details[id] {{
  scroll-margin-top: 20px;
}}
h2[id] {{
  scroll-margin-top: 20px;
}}

/* 窄屏回退为顶部可折叠导览条 */
.toc-mobile {{
  display: none;
  margin-bottom: 18px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
}}
.toc-mobile > summary {{
  cursor: pointer;
  padding: 10px 14px;
  font-size: 13px;
  font-weight: 600;
  color: var(--brand);
  list-style: none;
  display: flex;
  justify-content: space-between;
  align-items: center;
}}
.toc-mobile > summary::-webkit-details-marker {{ display: none; }}
.toc-mobile > summary::after {{ content: "展开 ▾"; font-weight: 400; color: var(--muted); font-size: 12px; }}
.toc-mobile[open] > summary {{ border-bottom: 1px solid var(--line-soft); }}
.toc-mobile[open] > summary::after {{ content: "收起 ▴"; }}
.toc-mobile-body {{
  padding: 10px 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.toc-mobile-body a {{
  font-size: 12px;
  color: var(--ink-2);
  text-decoration: none;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
}}
.toc-mobile-body a.is-key {{
  background: var(--amber-bg);
  border-color: var(--amber-line);
  color: var(--amber);
  font-weight: 600;
}}

@media (max-width: 1060px) {{
  .page-layout {{
    display: block;
    max-width: 860px;
    padding: 20px 18px 56px;
  }}
  .toc-rail {{ display: none; }}
  .toc-mobile {{ display: block; }}
}}

html {{ scroll-behavior: smooth; }}

/* 1. 标题区（保留顶部作者联系方式，精致书笺双线排头） */
.report-header {{
  text-align: center;
  padding: 10px 16px 26px;
  border-bottom: 3px double var(--line);
  margin-bottom: 24px;
}}
/* 笺头作者铭牌（保留顶部推广位，印章式精致排版） */
.author-masthead {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px 18px;
  padding: 9px 18px;
  margin: -10px -16px 24px;
  background: linear-gradient(180deg, #f3f6f8 0%, #eaeff3 100%);
  border-bottom: 1px solid var(--indigo-line);
  border-radius: 3px 3px 0 0;
  font-size: 12.5px;
  line-height: 1.4;
}}
.author-item {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}}
.author-k {{
  font-family: var(--serif);
  font-size: 12px;
  color: var(--indigo);
  letter-spacing: 1px;
  font-weight: 700;
}}
.author-v {{
  color: var(--ink);
  font-weight: 600;
  letter-spacing: 0.35px;
}}
.author-v.is-name {{
  font-family: var(--serif);
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.6px;
}}
.author-v a {{
  color: var(--brand);
  text-decoration: none;
  border-bottom: 1px dotted transparent;
  transition: color 0.15s, border-color 0.15s;
}}
.author-v a:hover {{
  color: var(--cinnabar);
  border-bottom-color: var(--cinnabar-line);
}}
.author-sep {{
  width: 1px;
  height: 12px;
  background: var(--line);
}}
@media (max-width: 600px) {{
  .author-sep {{ display: none; }}
  .author-masthead {{ gap: 6px 14px; padding: 10px 12px; }}
}}
.report-header h1 {{
  font-family: var(--serif);
  font-size: 34px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 10px;
  text-indent: 10px;
  margin-bottom: 12px;
}}
.edition-badge {{
  display: inline-block;
  padding: 2px 14px;
  border-radius: 2px;
  font-family: var(--serif);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 1.5px;
  margin-bottom: 16px;
}}
.edition-badge.pro {{ background: var(--accent-soft); color: var(--amber); border: 1px solid var(--amber-line); }}
.edition-badge.free {{ background: #efece6; color: var(--ink-2); border: 1px solid var(--line); }}
.report-header .subtitle {{
  font-family: var(--kai);
  font-size: 21px;
  color: var(--ink);
  letter-spacing: 2px;
  margin-bottom: 12px;
}}
/* 卦牌内置《周易》卦辞 / 大象 / 通俗白话（默认展示，三栏等高） */
.gua-panels {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}}
#cuozong-gua-panel {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 290px));
  justify-content: center;
  gap: 14px;
  margin-top: 12px;
}}
@media (max-width: 720px) {{
  .gua-panels {{ grid-template-columns: 1fr; }}
  #cuozong-gua-panel {{ grid-template-columns: 1fr; }}
  .gua-card-classics {{ min-height: 0; }}
}}
.gua-panel {{
  min-width: 0;
  max-width: none;
  display: flex;
  flex-direction: column;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 18px 16px 16px;
  text-align: center;
  box-shadow: 0 1px 3px rgba(39,31,24,0.04), inset 0 1px 0 rgba(255,255,255,0.85);
}}
.gua-card-text {{
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--line-soft);
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}}
.gua-card-kw {{
  font-family: var(--serif);
  font-size: 13.5px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 1px;
  text-align: center;
}}
.gua-panel.is-hu .gua-card-kw {{ color: var(--indigo); }}
.gua-panel.is-bian .gua-card-kw {{ color: var(--amber); }}
.gua-card-plain {{
  font-family: var(--serif);
  font-size: 13px;
  color: #362c22;
  line-height: 1.68;
  text-align: left;
  flex: 1;
  padding-bottom: 4px;
}}
.gua-card-classics {{
  padding-top: 10px;
  min-height: 104px;
  border-top: 1px solid var(--line-soft);
  display: flex;
  flex-direction: column;
  gap: 5px;
  flex: 0 0 auto;
}}
.gua-classic-line {{
  font-family: var(--kai);
  font-size: 13px;
  line-height: 1.6;
  color: var(--ink);
}}
.gua-classic-src {{
  font-family: var(--serif);
  font-size: 11px;
  font-weight: 700;
  color: var(--indigo);
  margin-right: 5px;
  padding: 0 5px;
  border: 1px solid var(--indigo-line);
  border-radius: 2px;
  background: var(--indigo-bg);
  vertical-align: 1px;
}}
/* 动爻爻辞条 */
.dong-yaoci-box {{
  margin-top: 12px;
  background: var(--card);
  border: 1px solid var(--line);
  border-left: 3px solid var(--accent);
  border-radius: 0 4px 4px 0;
  padding: 12px 16px;
}}
.dong-yaoci-head {{
  font-family: var(--serif);
  font-size: 13.5px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 0.8px;
  margin-bottom: 6px;
}}
.dong-yaoci-list {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 5px;
}}
.dong-yaoci-list li {{
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 10px;
  font-size: 13px;
  line-height: 1.65;
}}
.dyc-pos {{
  font-family: var(--serif);
  font-size: 12px;
  font-weight: 700;
  color: var(--cinnabar);
  background: var(--cinnabar-bg);
  border: 1px solid var(--cinnabar-line);
  border-radius: 2px;
  padding: 0 7px;
  flex-shrink: 0;
}}
.dyc-text {{
  font-family: var(--kai);
  font-size: 14.5px;
  color: var(--ink);
  font-weight: 700;
}}
.dyc-plain {{
  font-family: var(--serif);
  font-size: 13px;
  color: #3f3328;
}}
.gua-trigram-wrap {{
  display: flex;
  justify-content: center;
}}
.gua-plain-wrap {{
  max-width: 640px;
  margin: 0 auto 14px;
}}
.gua-plain-pair {{
  display: flex;
  align-items: stretch;
  justify-content: center;
  gap: 10px;
}}
.gua-plain-pair.single {{ max-width: 340px; margin: 0 auto; }}
.gua-plain-card {{
  flex: 1;
  min-width: 0;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 9px 14px 10px;
  text-align: center;
}}
.gua-plain-card.is-bian {{
  background: #f8f4ec;
  border-color: var(--amber-line);
}}
.gua-plain-tag {{
  font-size: 11px;
  color: var(--brand);
  font-weight: 600;
  letter-spacing: 0.8px;
  margin-bottom: 3px;
}}
.gua-plain-card.is-bian .gua-plain-tag {{ color: var(--amber); }}
.gua-plain-kw {{
  font-family: var(--serif);
  font-size: 13px;
  font-weight: 700;
  color: var(--ink);
  letter-spacing: 0.6px;
  margin-bottom: 2px;
}}
.gua-plain-desc {{
  font-size: 12px;
  color: var(--ink-2);
  line-height: 1.55;
}}
.gua-plain-arrow {{
  display: flex;
  align-items: center;
  color: var(--accent);
  font-size: 16px;
  font-weight: 700;
  flex-shrink: 0;
}}
.gua-plain-details {{
  margin-top: 7px;
  text-align: center;
}}
.gua-plain-details > summary {{
  display: inline-block;
  cursor: pointer;
  font-size: 11.5px;
  color: var(--muted);
  letter-spacing: 0.5px;
  list-style: none;
  padding: 2px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  transition: color 0.15s, background 0.15s, border-color 0.15s;
}}
.gua-plain-details > summary::-webkit-details-marker {{ display: none; }}
.gua-plain-details > summary:hover {{
  color: var(--brand);
  background: var(--surface);
  border-color: var(--line-soft);
}}
.gua-plain-details[open] > summary {{
  color: var(--brand);
  margin-bottom: 8px;
}}
.gua-plain-classics {{
  text-align: left;
  background: var(--card);
  border: 1px solid var(--line-soft);
  border-radius: 4px;
  padding: 11px 16px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}}
.gua-plain-classics.single {{ grid-template-columns: 1fr; }}
.classic-item {{
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--ink-2);
}}
.classic-item .classic-name {{
  font-family: var(--serif);
  font-weight: 700;
  color: var(--brand);
  font-size: 12.5px;
  margin-bottom: 3px;
}}
.classic-item .classic-line {{
  font-family: var(--kai);
  font-size: 13.5px;
  color: var(--ink);
}}
.classic-item .classic-src {{
  font-size: 11px;
  color: var(--muted);
  margin-right: 4px;
}}
.classic-boundary {{
  grid-column: 1 / -1;
  font-size: 11px;
  color: var(--muted);
  border-top: 1px dashed var(--line-soft);
  padding-top: 6px;
  text-align: center;
}}
@media (max-width: 640px) {{
  .gua-plain-pair {{ flex-direction: column; gap: 6px; }}
  .gua-plain-arrow {{ justify-content: center; transform: rotate(90deg); height: 14px; }}
  .gua-plain-classics {{ grid-template-columns: 1fr; gap: 10px; }}
}}
.report-header .question {{
  display: inline-block;
  max-width: 100%;
  font-family: var(--serif);
  font-size: 15px;
  font-weight: 600;
  color: var(--indigo);
  background: var(--indigo-bg);
  border: 1px solid var(--indigo-line);
  border-radius: 3px;
  padding: 8px 22px;
  margin-top: 4px;
  letter-spacing: 0.45px;
}}
.report-header .date {{
  font-family: var(--serif);
  font-size: 13px;
  font-weight: 600;
  color: #5c4b3a;
  margin-top: 14px;
  letter-spacing: 0.9px;
}}

/* 2. 排盘历表栏（一体化古籍横栏，替代分散卡片与粉框） */
.info-bar {{
  display: flex;
  flex-wrap: nowrap;
  align-items: stretch;
  margin-bottom: 28px;
  background: linear-gradient(180deg, #faf6ee 0%, #f3ede0 100%);
  border-top: 1px solid var(--indigo-line);
  border-bottom: 1px solid var(--indigo-line);
  padding: 12px 6px;
}}
@media (max-width: 700px) {{
  .info-bar {{ flex-wrap: wrap; padding: 10px 8px; gap: 8px 0; }}
  .info-bar .info-item.ganzhi-item {{
    flex: 1 1 100%;
    min-width: 0;
    border-right: none;
    border-bottom: 1px solid var(--line-soft);
    padding-bottom: 10px;
    margin-bottom: 2px;
  }}
  .info-bar .info-item {{ flex: 1 1 25%; }}
}}
.info-item {{
  flex: 1;
  min-width: 74px;
  padding: 2px 10px;
  text-align: center;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  border-right: 1px solid #e0d4c2;
}}
.info-item:last-child {{
  border-right: none;
}}
.info-item.ganzhi-item {{
  flex: 3.7;
  padding: 2px 22px;
  min-width: 336px;
}}
.info-item .label {{
  width: 100%;
  text-align: center;
  font-family: var(--serif);
  font-size: 12px;
  color: #5b4938;
  font-weight: 700;
  letter-spacing: 2.2px;
  text-indent: 2.2px;
  display: block;
  margin-bottom: 6px;
}}
.info-item .value {{
  font-family: var(--serif);
  font-size: 19px;
  color: var(--brand);
  font-weight: 700;
  letter-spacing: 1px;
  line-height: 1.25;
  white-space: nowrap;
}}
.info-item.kong-item .value {{
  color: var(--cinnabar);
  letter-spacing: 2px;
  text-indent: 2px;
}}
.info-item.kong-item .label {{
  color: #5b4938;
}}
/* 干支五行五色微印（与「旺相休囚死」同源：木青/火红/土黄/金白/水黑） */
.wx-chip {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 4px;
  font-family: var(--serif);
  font-size: 14px;
  font-weight: 700;
  line-height: 1;
  color: #ffffff;
  box-shadow: inset 0 0 0 1px rgba(255,255,255,0.2);
}}
.wx-chip.lg {{
  width: 28px;
  height: 28px;
  font-size: 16px;
}}
.wx-chip.bg-mu   {{ background: #3d6b4f; }}
.wx-chip.bg-huo  {{ background: #9c4339; }}
.wx-chip.bg-tu   {{ background: #a47c32; }}
.wx-chip.bg-jin  {{ background: #8c867c; color: #ffffff; }}
.wx-chip.bg-shui {{ background: #23282d; }}

/* 空亡：虚线镂空徽章（实块为实、虚框为空，小白一眼懂） */
.kong-chip-row {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
}}
.wx-chip.is-kong {{
  width: 27px;
  height: 27px;
  font-size: 15px;
  background: rgba(255,253,249,0.55);
  border: 1.5px dashed #a89985;
  box-shadow: none;
}}
.wx-chip.is-kong.bg-mu   {{ color: #3d6b4f; border-color: #6b9178; }}
.wx-chip.is-kong.bg-huo  {{ color: #9c4339; border-color: #c27d74; }}
.wx-chip.is-kong.bg-tu   {{ color: #8c6a23; border-color: #bfa065; }}
.wx-chip.is-kong.bg-jin  {{ color: #6a645b; border-color: #a39d94; }}
.wx-chip.is-kong.bg-shui {{ color: #23282d; border-color: #6c737a; }}

.gz-strip {{
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 11px;
  white-space: nowrap;
}}
.gz-pillar {{
  display: inline-flex;
  align-items: center;
  gap: 3px;
}}
.gz-unit {{
  font-family: var(--serif);
  font-size: 12px;
  font-weight: 700;
  color: #5b4938;
  margin-left: 1px;
  line-height: 1;
}}

/* 通用章节标题 */
h2 {{
  font-family: var(--serif);
  font-size: 19.5px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 2px;
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 38px 0 15px;
  padding-bottom: 9px;
  border-bottom: 1px solid var(--line);
}}
h2::before {{
  content: "";
  display: inline-block;
  width: 3px;
  height: 16px;
  background: var(--cinnabar);
  border-radius: 1px;
  flex-shrink: 0;
}}
#sec-panels::before, #sec-yao::before, #sec-wxs h2::before {{ background: var(--brand); }}
#sec-yongshen::before, #sec-chain h2::before, #sec-shiying::before {{ background: var(--indigo); }}
#sec-dongbian::before, #sec-patterns h2::before {{ background: var(--accent); }}
#sec-shensha h2::before {{ background: var(--plum); }}
h3 {{
  font-family: var(--serif);
  font-size: 15.5px;
  font-weight: 700;
  color: var(--brand);
  margin: 14px 0 8px;
}}
.section-intro {{
  font-family: var(--serif);
  color: #463a2f;
  font-size: 13px;
  line-height: 1.75;
  letter-spacing: 0.25px;
  margin: -4px 0 14px;
  padding: 7px 14px;
  background: var(--surface);
  border-left: 3px solid var(--accent);
  border-radius: 0 4px 4px 0;
}}

/* 3. 卦象面板（纯 CSS 等宽阴阳爻） */
.gua-panels {{
  display: flex;
  gap: 12px;
  justify-content: center;
  flex-wrap: wrap;
}}
.gua-panel {{
  flex: 1;
  min-width: 156px;
  max-width: 220px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 18px 14px 16px;
  text-align: center;
  box-shadow: 0 1px 3px rgba(39,31,24,0.04), inset 0 1px 0 rgba(255,255,255,0.85);
}}
.gua-panel.main {{ border-top: 3px solid var(--brand); }}
.gua-panel.main.is-hu {{ border-top: 3px solid var(--indigo); background: linear-gradient(180deg, #f8fafc 0%, #fffdf9 42%); }}
.gua-panel.main.is-hu .gua-panel-title {{ color: var(--indigo); }}
.gua-panel.main.is-bian {{ border-top: 3px solid var(--accent); background: linear-gradient(180deg, #fcf8ee 0%, #fffdf9 42%); }}
.gua-panel.main.is-bian .gua-panel-title {{ color: var(--amber); }}
.gua-panel.extra {{ border-top: 3px solid var(--plum); background: linear-gradient(180deg, #f9f5f8 0%, var(--surface) 48%); }}
.gua-panel.extra .gua-panel-title {{ color: var(--plum); }}
.gua-panel-title {{
  font-family: var(--serif);
  font-size: 12.5px;
  font-weight: 700;
  color: #6b5642;
  letter-spacing: 3px;
  text-indent: 3px;
  margin-bottom: 5px;
}}
.gua-panel-name {{
  font-family: var(--kai);
  font-size: 20px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 2px;
  margin-bottom: 13px;
}}
.gua-panel-fu {{
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  margin-bottom: 12px;
}}
.gua-bar {{
  display: flex;
  width: 84px;
  height: 7px;
  align-items: center;
}}
/* 统一墨色爻条（消除冷暖色差带来的视觉错位错觉） */
.gua-bar.bar-yang {{
  background: #46372b;
  border-radius: 1.5px;
}}
.gua-bar.bar-yin {{
  justify-content: space-between;
  background: transparent;
}}
.gua-bar.bar-yin i {{
  display: block;
  width: 35px;
  height: 7px;
  background: #46372b;
  border-radius: 1.5px;
}}
.gua-bar-row {{
  display: flex;
  height: 15px;
  width: 100%;
  align-items: center;
  justify-content: center;
  gap: 6px;
}}
.gua-bar.bar-dong.bar-yang {{
  background: #a96d24;
}}
.gua-bar.bar-dong.bar-yin i {{
  background: #a96d24;
}}
.gua-bar.bar-changed.bar-yang {{
  background: #a96d24;
}}
.gua-bar.bar-changed.bar-yin i {{
  background: #a96d24;
}}
.gua-dong-mark {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  font-size: 12px;
  line-height: 1;
  font-weight: 700;
  color: var(--cinnabar);
  flex-shrink: 0;
}}
.gua-dong-mark.empty {{ visibility: hidden; }}
.gua-chg-mark {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  font-size: 16px;
  line-height: 1;
  font-weight: 700;
  color: var(--accent);
  flex-shrink: 0;
}}
.gua-legend {{
  font-family: var(--serif);
  font-size: 12.5px;
  color: #4d4034;
  text-align: center;
  margin-top: 10px;
  letter-spacing: 0.3px;
}}
.gua-panel-trigram {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  font-family: var(--serif);
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink-2);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 2px 11px;
}}
.tri-sep {{ color: var(--muted); }}

.gua-toggle-bar {{
  display: flex;
  justify-content: center;
  margin: 14px 0 8px;
}}
.gua-toggle-btn {{
  padding: 6px 18px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
  color: var(--ink-2);
  cursor: pointer;
  font-size: 12.5px;
  font-family: inherit;
  transition: background 0.18s, border-color 0.18s, color 0.18s;
}}
.gua-toggle-btn:hover {{
  background: var(--accent-soft);
  border-color: var(--amber-line);
  color: var(--brand);
}}
.gua-toggle-btn.active {{
  background: var(--brand);
  color: #fcfaf6;
  border-color: var(--brand);
}}
#cuozong-gua-panel {{ margin-top: 12px; }}

/* 3b. 爻象详表 */
.yao-table-wrap {{
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow-x: auto;
  overflow-y: hidden;
  box-shadow: 0 1px 3px rgba(39,31,24,0.04);
}}
.yao-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 13.5px;
}}
.yao-table th {{
  background: linear-gradient(180deg, #eff3f6 0%, #e7edf1 100%);
  color: var(--indigo);
  font-family: var(--serif);
  font-weight: 700;
  font-size: 12.5px;
  letter-spacing: 1.5px;
  padding: 10px 10px;
  border-bottom: 1px solid var(--indigo-line);
  text-align: center;
  white-space: nowrap;
}}
.yao-table thead th.group-head {{
  border-bottom: 1px solid var(--line);
  padding: 9px 10px;
}}
.yao-table thead th.grp-ben {{
  border-left: 1px solid var(--line-soft);
  border-right: 1px solid var(--line-soft);
}}
.yao-table td {{
  padding: 10px 8px;
  text-align: center;
  border-bottom: 1px solid var(--line-soft);
  vertical-align: middle;
}}
.yao-table tbody tr:last-child td {{ border-bottom: none; }}
.yao-table tr.dong {{ background: #faf1df; }}
.yao-table tr.dong td.yao-pos-cell {{
  color: var(--brand);
  font-weight: 700;
}}
.yao-pos-cell {{
  width: 56px;
  font-family: var(--serif);
  color: #4b3d30;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}}
.yao-shou-cell {{
  width: 58px;
  color: var(--ink-2);
  font-weight: 500;
  white-space: nowrap;
}}
.yao-lqdz-cell {{
  width: 72px;
  text-align: right !important;
  padding-right: 10px !important;
  padding-left: 12px !important;
  font-weight: 500;
  color: var(--ink);
  white-space: nowrap;
  border-left: 1px solid var(--line-soft);
}}
.yao-lqdz-cell.bian {{
  width: 76px;
  padding-left: 12px !important;
  border-left: 1px solid var(--line-soft);
}}
.yao-lqdz-cell.muted {{ color: var(--muted); font-weight: 400; }}
.yao-lqdz-cell.changed {{ color: var(--brand); font-weight: 700; }}
.yao-bar-cell {{
  width: 66px;
  text-align: center !important;
  padding-left: 4px !important;
  padding-right: 4px !important;
}}
.yao-bar-cell.bian {{
  width: 72px;
  padding-right: 14px !important;
  text-align: left !important;
  padding-left: 6px !important;
}}
.yao-mark-cell {{
  width: 58px;
  text-align: center !important;
  padding-left: 4px !important;
  padding-right: 4px !important;
  white-space: nowrap;
}}
.yao-fushen-cell {{
  width: 156px;
  text-align: left !important;
  padding-left: 6px !important;
  padding-right: 10px !important;
  white-space: nowrap;
}}
.yao-mark-stack {{
  display: inline-flex;
  align-items: center;
  gap: 4px;
}}
.yao-bar {{
  display: inline-flex;
  width: 56px;
  height: 6px;
  align-items: center;
  vertical-align: middle;
  flex-shrink: 0;
}}
.yao-bar.bar-yang {{ background: #46372b; border-radius: 1.5px; }}
.yao-bar.bar-yin {{ justify-content: space-between; }}
.yao-bar.bar-yin i {{ display: block; width: 23px; height: 6px; background: #46372b; border-radius: 1.5px; }}
.yao-bar.bar-dong.bar-yang {{ background: #a96d24; }}
.yao-bar.bar-dong.bar-yin i {{ background: #a96d24; }}
.yao-bar.bar-muted.bar-yang {{ background: #c5bcb0; }}
.yao-bar.bar-muted.bar-yin i {{ background: #c5bcb0; }}
.sy-pill, .dong-dot, .tag {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 38px;
  height: 20px;
  font-size: 11px;
  line-height: 1;
  padding: 0 6px;
  border-radius: 3px;
  font-weight: 600;
}}
.sy-pill {{
  background: var(--brand);
  color: #fcfaf6;
}}
.sy-pill.ying {{
  background: #6c6156;
}}
.dong-dot {{
  background: #eedab2;
  color: #6c4110;
  border: 1px solid #dcc08a;
}}
.tag-kong, .tag-po {{ background: var(--cinnabar-bg); color: var(--cinnabar); border: 1px solid var(--cinnabar-line); font-weight: 500; }}
.tag-an {{ background: var(--sage-bg); color: var(--sage); border: 1px solid var(--sage-line); font-weight: 500; }}
.tag-mu {{ background: var(--amber-bg); color: var(--amber); border: 1px solid var(--amber-line); font-weight: 500; }}
/* 伏神：同行独立微列，所有六爻行高严格一致 */
.yao-table td {{
  height: 44px;
}}
.fushen-pill {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 7px 2px 3px;
  background: #f5efe3;
  border: 1px dashed #cfc1ab;
  border-radius: 3px;
  font-size: 11.5px;
  line-height: 1.3;
  color: var(--ink-2);
}}
.fushen-empty {{
  color: transparent;
  user-select: none;
}}
.fushen-badge {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 17px;
  height: 17px;
  border-radius: 2px;
  background: var(--plum);
  color: #fcfaf6;
  font-family: var(--serif);
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1;
}}
.fushen-name {{
  font-weight: 600;
  color: var(--ink);
  letter-spacing: 0.3px;
}}
.fushen-rel {{
  font-size: 10.5px;
  padding: 0 5px;
  border-radius: 2px;
  line-height: 1.5;
  font-weight: 500;
}}
.fushen-rel.rel-good {{ background: var(--sage-bg); color: var(--sage); border: 1px solid var(--sage-line); }}
.fushen-rel.rel-bad {{ background: var(--cinnabar-bg); color: var(--cinnabar); border: 1px solid var(--cinnabar-line); }}
.fushen-rel.rel-mid {{ background: var(--surface); color: var(--muted); border: 1px solid var(--line-soft); }}
.yao-legend {{
  font-family: var(--serif);
  font-size: 12.5px;
  color: #4d4034;
  margin-top: 9px;
  text-align: right;
  letter-spacing: 0.25px;
}}

/* 3b2. 旺相休囚死（消除发虚描边，层级清晰） */
.wxs-sub {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  font-family: var(--serif);
  font-size: 13.5px;
  font-weight: 500;
  color: #344450;
  letter-spacing: 0.4px;
  background: linear-gradient(90deg, var(--indigo-bg) 0%, #f7f4ee 100%);
  border: 1px solid var(--indigo-line);
  border-left: 3px solid var(--indigo);
  border-radius: 0 4px 4px 0;
  padding: 8px 14px;
  margin: -4px 0 14px;
  line-height: 1.55;
}}
.wxs-lead {{
  display: inline-block;
  padding: 1px 9px;
  border-radius: 2px;
  background: var(--indigo);
  color: #fdfaf5;
  font-family: var(--serif);
  font-size: 12.5px;
  font-weight: 700;
  letter-spacing: 1px;
  flex-shrink: 0;
}}
.wxs-row {{
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 10px;
}}
@media (max-width: 560px) {{ .wxs-row {{ grid-template-columns: repeat(3, 1fr); }} }}
.wxs-card {{
  background: var(--card);
  border: 1px solid var(--line);
  border-top-width: 2.5px;
  border-radius: 4px;
  padding: 11px 14px;
  min-height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 1px 2px rgba(39,31,24,0.03), inset 0 1px 0 rgba(255,255,255,0.85);
}}
.wxs-card.wxs-top {{ background: linear-gradient(180deg, #fcfaf5 0%, #f7f1e4 100%); }}
.wxs-mu   {{ border-top-color: #3d6b4f; }}
.wxs-huo  {{ border-top-color: #9c4339; }}
.wxs-tu   {{ border-top-color: #a47c32; }}
.wxs-jin  {{ border-top-color: #8c867c; }}
.wxs-shui {{ border-top-color: #23282d; }}
.wxs-card .wxs-name {{
  font-family: var(--serif);
  font-size: 16.5px;
  font-weight: 700;
  width: 34px;
  height: 34px;
  line-height: 34px;
  text-align: center;
  border-radius: 50%;
  flex-shrink: 0;
  color: #ffffff;
  box-shadow: inset 0 0 0 1px rgba(255,255,255,0.22);
}}
.wxs-card .wxs-state {{ font-size: 14px; font-weight: 600; color: var(--ink-2); letter-spacing: 1px; }}
.wxs-mu .wxs-name   {{ background: #3d6b4f; }}
.wxs-huo .wxs-name  {{ background: #9c4339; }}
.wxs-tu .wxs-name   {{ background: #a47c32; }}
.wxs-jin .wxs-name  {{ background: #8c867c; color: #ffffff; }}
.wxs-shui .wxs-name {{ background: #23282d; }}

/* 3c. 特殊格局 */
.pattern-card {{
  background: var(--card);
  border: 1px solid var(--line);
  border-left: 3px solid var(--accent);
  border-radius: 0 8px 8px 0;
  padding: 16px 20px;
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--ink);
}}
.pattern-card p {{ margin-bottom: 6px; }}
.pattern-card p:last-child {{ margin-bottom: 0; }}
.pattern-card .pattern-head {{
  font-family: var(--serif);
  font-size: 15px;
  font-weight: 700;
  color: var(--brand);
  margin: 12px 0 6px;
}}
.pattern-card .pattern-head:first-child {{ margin-top: 0; }}
.pattern-card strong {{ color: var(--brand); font-weight: 600; }}
.pattern-conclusion {{
  margin-top: 6px;
  padding: 6px 10px;
  background: var(--accent-soft);
  border-radius: 5px;
  color: var(--ink);
}}

/* 3d. 神煞表 */
.shensha-grid {{
  background: var(--card);
  border: 1px solid var(--plum-line);
  border-top: 3px solid var(--plum);
  border-radius: 4px;
  overflow: hidden;
}}
.shensha-row {{
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: 12px;
  padding: 9px 16px;
  border-bottom: 1px solid var(--line-soft);
  align-items: center;
  font-size: 13px;
}}
.shensha-row:last-child {{ border-bottom: none; }}
.shensha-label {{
  font-family: var(--serif);
  color: var(--plum);
  font-weight: 700;
  white-space: nowrap;
  letter-spacing: 0.5px;
}}
.shensha-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.ss-chip {{
  display: inline-block;
  font-family: var(--serif);
  font-size: 12.5px;
  color: var(--ink-2);
  background: var(--plum-bg);
  border: 1px solid var(--plum-line);
  border-radius: 3px;
  padding: 1px 9px;
}}
.ss-chip.key {{ background: var(--accent-soft); border-color: var(--amber-line); color: var(--amber); font-weight: 700; }}
.ss-none {{ font-family: var(--serif); color: var(--muted); font-size: 12.5px; }}

/* 4. 定性总览（克制三色语义） */
.verdict-box {{
  padding: 22px 26px;
  border-radius: 4px;
  border: 1px solid var(--line);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.65);
}}
.verdict-box.ji {{ background: linear-gradient(180deg, #eff6f1 0%, #e4f0e8 100%); border-color: var(--sage-line); border-top: 3px solid var(--sage); }}
.verdict-box.ji .verdict {{ color: var(--sage); }}
.verdict-box.ping {{ background: linear-gradient(180deg, #fcf4e5 0%, #f6e9ce 100%); border-color: var(--amber-line); border-top: 3px solid var(--accent); }}
.verdict-box.ping .verdict {{ color: var(--amber); }}
.verdict-box.xiong {{ background: linear-gradient(180deg, #fcf0ed 0%, #f7e4e0 100%); border-color: var(--cinnabar-line); border-top: 3px solid var(--cinnabar); }}
.verdict-box.xiong .verdict {{ color: var(--cinnabar); }}
.verdict {{
  font-family: var(--kai);
  font-size: 21px;
  font-weight: 700;
  letter-spacing: 0.8px;
  line-height: 1.55;
  margin-bottom: 10px;
  text-align: center;
}}
.verdict-detail {{
  font-size: 13.5px;
  color: var(--ink-2);
  line-height: 1.8;
  text-align: left;
}}

/* 通用卡片容器 */
.detail-card {{
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 2.5px solid var(--indigo);
  border-radius: 4px;
  padding: 16px 20px;
  font-size: 14px;
  line-height: 1.85;
  box-shadow: 0 1px 3px rgba(44,76,99,0.04), inset 0 1px 0 rgba(255,255,255,0.85);
}}
.kv-row {{
  display: grid;
  grid-template-columns: 96px 1fr;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--line-soft);
  align-items: baseline;
}}
.kv-row:last-child {{ border-bottom: none; padding-bottom: 0; }}
.kv-row:first-child {{ padding-top: 0; }}
.kv-k {{
  font-family: var(--serif);
  color: var(--indigo);
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.6px;
}}
.kv-v {{ color: var(--ink); }}
.ys-note {{
  margin-top: 12px;
  background: linear-gradient(90deg, var(--indigo-bg) 0%, #f9f6f0 100%);
  border: 1px solid var(--indigo-line);
  border-left: 3px solid var(--indigo);
  border-radius: 0 4px 4px 0;
  padding: 12px 16px;
  font-family: var(--serif);
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--ink);
  letter-spacing: 0.25px;
}}
.ys-note-tag {{
  display: inline-block;
  font-family: var(--serif);
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 1px;
  color: #fdfaf5;
  background: var(--indigo);
  border-radius: 2px;
  padding: 1px 8px;
  margin-right: 9px;
  vertical-align: 1px;
}}
.note {{
  font-family: var(--serif);
  font-size: 13px;
  color: #4a3c2f;
  margin-top: 10px;
  line-height: 1.8;
  letter-spacing: 0.25px;
  padding: 7px 13px;
  background: var(--surface);
  border-left: 2.5px solid var(--line);
  border-radius: 0 3px 3px 0;
}}

/* 6. 动爻卡片 */
.dong-yao-card {{
  background: var(--card);
  border: 1px solid var(--line);
  border-left: 3px solid var(--accent);
  border-radius: 0 8px 8px 0;
  padding: 14px 18px;
  margin-bottom: 12px;
  font-size: 13.5px;
  line-height: 1.8;
}}
.dong-yao-card h3 {{
  margin: 0 0 8px;
  font-size: 15.5px;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}}
.dong-change-pill {{
  font-family: var(--sans);
  font-size: 11.5px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--amber);
  border: 1px solid var(--amber-line);
}}
.dong-change-pill.bad {{ background: var(--cinnabar-bg); color: var(--cinnabar); border-color: var(--cinnabar-line); }}
.dong-change-pill.good {{ background: var(--sage-bg); color: var(--sage); border-color: var(--sage-line); }}
.dong-yao-card p {{ margin: 3px 0; color: var(--ink-2); }}
.dong-yao-card p strong {{ color: var(--ink); font-weight: 600; }}

/* 6b. 生克链条（清晰节点流） */
.chain-flow {{
  background: var(--card);
  border: 1px solid var(--indigo-line);
  border-top: 2.5px solid var(--indigo);
  border-radius: 4px;
  padding: 16px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.chain-node {{
  background: var(--indigo-bg);
  border: 1px solid var(--indigo-line);
  border-radius: 4px;
  padding: 6px 11px;
  font-family: var(--serif);
  font-size: 13px;
  line-height: 1.55;
  color: var(--ink);
}}
.chain-node strong.ke {{ color: var(--cinnabar); font-weight: 600; }}
.chain-node strong.sheng {{ color: var(--sage); font-weight: 600; }}
.chain-arrow {{
  color: var(--accent);
  font-weight: 700;
  font-size: 15px;
}}

/* 8. 六神与象意画面 */
.shou-list {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 14px;
}}
.shou-list li {{
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 11px 16px;
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--ink-2);
}}
.shou-list li strong {{ color: var(--brand); font-weight: 600; }}
.xiangyi-scene {{
  background: var(--card);
  border: 1px solid var(--indigo-line);
  border-top: 3px solid var(--indigo);
  border-radius: 4px;
  padding: 18px 22px;
  box-shadow: 0 1px 4px rgba(44,76,99,0.05);
}}
.xiangyi-title {{
  font-family: var(--serif);
  font-size: 15px;
  font-weight: 700;
  color: var(--indigo);
  margin-bottom: 8px;
  letter-spacing: 0.6px;
}}
.xiangyi-yanbian {{
  font-family: var(--serif);
  font-size: 13.5px;
  color: var(--ink);
  background: var(--indigo-bg);
  border: 1px solid var(--indigo-line);
  border-radius: 4px;
  padding: 10px 14px;
  margin-bottom: 12px;
  line-height: 1.85;
}}
.xiangyi-list {{
  list-style: none;
  counter-reset: xy;
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.xiangyi-list li {{
  counter-increment: xy;
  position: relative;
  padding: 8px 12px 8px 34px;
  background: var(--surface);
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--ink-2);
}}
.xiangyi-list li::before {{
  content: counter(xy);
  position: absolute;
  left: 10px;
  top: 9px;
  width: 18px;
  height: 18px;
  line-height: 18px;
  text-align: center;
  border-radius: 50%;
  background: var(--accent-soft);
  border: 1px solid var(--amber-line);
  color: var(--amber);
  font-size: 11px;
  font-weight: 700;
}}

/* 应期条列化 */
.yq-items {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 4px;
}}
.yq-items li {{
  position: relative;
  padding-left: 14px;
}}
.yq-items li::before {{
  content: "·";
  position: absolute;
  left: 3px;
  font-weight: 700;
  color: inherit;
}}
.pattern-kv-list {{
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  overflow: hidden;
  margin: 4px 0 10px;
}}
.pattern-kv {{
  display: grid;
  grid-template-columns: 78px 1fr;
  gap: 10px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--line-soft);
  font-size: 13px;
  line-height: 1.7;
  background: var(--surface);
}}
.pattern-kv:last-child {{ border-bottom: none; }}
.pattern-kv-k {{ font-family: var(--serif); color: var(--brand); font-weight: 700; }}
.pattern-kv-v {{ color: var(--ink-2); }}
.pattern-kv.conclusion {{
  background: var(--accent-soft);
}}
.pattern-kv.conclusion .pattern-kv-k {{ color: var(--amber); }}
.pattern-kv.conclusion .pattern-kv-v {{ color: var(--ink); }}

/* 9. 应期三层（松绿 / 黛青 / 朱砂三色语义） */
.yingqi-layers {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
}}
.yq-layer {{
  border-radius: 0 8px 8px 0;
  padding: 12px 16px;
  border: 1px solid var(--line);
  border-left-width: 3px;
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--ink-2);
}}
.yq-layer .yq-head {{
  font-family: var(--serif);
  font-weight: 700;
  font-size: 14px;
  margin-bottom: 4px;
}}
.yq-main {{ background: var(--sage-bg); border-color: var(--sage-line); border-left-color: var(--sage); }}
.yq-main .yq-head {{ color: var(--sage); }}
.yq-aux {{ background: var(--indigo-bg); border-color: var(--indigo-line); border-left-color: var(--indigo); }}
.yq-aux .yq-head {{ color: var(--indigo); }}
.yq-risk {{ background: var(--cinnabar-bg); border-color: var(--cinnabar-line); border-left-color: var(--cinnabar); }}
.yq-risk .yq-head {{ color: var(--cinnabar); }}

/* 10. 综合断语 */
.final-verdict {{
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--brand);
  border-radius: 4px;
  padding: 22px 26px;
  font-size: 14.5px;
  line-height: 1.98;
  color: var(--ink);
  margin-bottom: 14px;
  box-shadow: 0 1px 3px rgba(39,31,24,0.04);
}}
.final-verdict p {{ margin-bottom: 10px; }}
.final-verdict p:last-child {{ margin-bottom: 0; }}
.split-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}}
@media (max-width: 640px) {{ .split-grid {{ grid-template-columns: 1fr; }} }}
.trend-card, .advice-card {{
  border-radius: 8px;
  padding: 16px 20px;
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--ink-2);
  border: 1px solid var(--line);
}}
.trend-card {{ background: linear-gradient(180deg, #eff6f1 0%, var(--card) 55%); border-color: var(--sage-line); border-top: 3px solid var(--sage); }}
.advice-card {{ background: linear-gradient(180deg, #fbf4e6 0%, var(--card) 55%); border-color: var(--amber-line); border-top: 3px solid var(--accent); }}
.trend-card h3 {{ color: var(--sage); margin: 0 0 8px; font-size: 15px; }}
.advice-card h3 {{ color: var(--amber); margin: 0 0 8px; font-size: 15px; }}
.trend-card p, .advice-card p {{ margin-bottom: 6px; }}
.trend-card p:last-child, .advice-card p:last-child {{ margin-bottom: 0; }}
.md-list {{ padding-left: 1.3em; margin: 4px 0 8px; }}
.md-list li {{ margin-bottom: 4px; }}
.md-sub {{ font-size: 13px; color: var(--ink-2); margin-top: 2px; padding-left: 8px; border-left: 2px solid var(--line-soft); }}
.md-h {{ font-family: var(--serif); font-size: 14.5px; font-weight: 700; color: var(--brand); margin: 12px 0 6px; }}

/* 11. 解卦过程全文（默认折叠收起，需要复核再展开） */
.collapsible-box {{
  margin-top: 32px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  overflow: hidden;
}}
.collapsible-box > summary {{
  cursor: pointer;
  padding: 13px 18px;
  font-family: var(--serif);
  font-size: 14.5px;
  font-weight: 700;
  color: var(--brand);
  letter-spacing: 0.6px;
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
}}
.collapsible-box > summary::-webkit-details-marker {{ display: none; }}
.collapsible-box > summary::after {{ content: "展开 ▾"; font-family: var(--sans); font-size: 12px; font-weight: 400; color: var(--muted); }}
.collapsible-box[open] > summary {{ border-bottom: 1px solid var(--line); background: var(--card); }}
.collapsible-box[open] > summary::after {{ content: "收起 ▴"; }}
.collapsible-body {{ padding: 16px 20px 8px; }}
.md-full-intro {{
  font-family: var(--serif);
  color: #4a3c2f;
  font-size: 13px;
  margin-bottom: 14px;
  line-height: 1.75;
}}
.md-full-section {{
  margin-bottom: 16px;
  background: var(--card);
  border: 1px solid var(--line-soft);
  border-radius: 8px;
  padding: 14px 18px;
}}
.md-full-section h3 {{ margin: 0 0 8px; font-size: 14.5px; color: var(--brand); border-bottom: 1px dashed var(--line-soft); padding-bottom: 6px; }}
.step-full {{ font-size: 13.5px; line-height: 1.85; color: var(--ink-2); }}
.step-full p {{ margin-bottom: 6px; }}
.step-full p:last-child {{ margin-bottom: 0; }}
.step-full strong {{ color: var(--ink); font-weight: 600; }}

/* 12. 技术留痕（默认收起） */
.tech-trail {{
  margin-top: 14px;
  border: 1px dashed var(--line);
  border-radius: 4px;
  background: #f2ece1;
}}
.tech-trail > summary {{
  cursor: pointer;
  padding: 11px 18px;
  font-size: 12.5px;
  color: var(--muted);
  font-weight: 600;
  letter-spacing: 0.6px;
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
}}
.tech-trail > summary::-webkit-details-marker {{ display: none; }}
.tech-trail > summary::after {{ content: "展开 ▾"; font-weight: 400; }}
.tech-trail[open] > summary {{ border-bottom: 1px dashed var(--line); }}
.tech-trail[open] > summary::after {{ content: "收起 ▴"; }}
.tech-trail-note {{ padding: 12px 18px 0; font-size: 12px; color: var(--muted); line-height: 1.7; }}
.tech-trail .md-full-section {{ margin: 12px 18px; background: var(--card); }}
.tech-trail .step-full {{ font-size: 12px; color: var(--ink-2); white-space: pre-wrap; word-break: break-word; }}

/* 旺衰标记 */
.ws-wang {{ color: var(--sage); font-weight: 700; }}
.ws-zhong {{ color: var(--amber); font-weight: 700; }}
.ws-xiu {{ color: var(--cinnabar); font-weight: 700; }}
.ws-kong {{ color: var(--muted); font-weight: 700; text-decoration: line-through; }}

/* 13. 页脚 */
.report-footer {{
  margin-top: 44px;
  padding-top: 22px;
  border-top: 3px double var(--line);
  text-align: center;
  font-family: var(--serif);
  font-size: 12.5px;
  color: #4f4134;
  letter-spacing: 0.3px;
}}
.verify-stamp {{ font-size: 13px; color: var(--sage); font-weight: 600; margin-bottom: 6px; }}
.disclaimer {{ margin-top: 10px; }}

@media print {{
  body {{ background: #fff; }}
  .page-layout {{ display: block; max-width: 100%; padding: 0; }}
  .container {{ max-width: 100%; padding: 16px; }}
  .toc-rail, .toc-mobile {{ display: none !important; }}
  #cuozong-gua-panel {{ display: grid !important; }}
  .gua-toggle-btn {{ display: none; }}
  .collapsible-box {{ break-inside: avoid; }}
}}
</style>
<script>
function toggleCuoZong() {{
  var panel = document.getElementById('cuozong-gua-panel');
  var btn = document.getElementById('btn-cuozong');
  if (panel.style.display === 'none' || panel.style.display === '') {{
    panel.style.display = 'grid';
    btn.classList.add('active');
    btn.textContent = btn.textContent.replace('▸', '▾');
  }} else {{
    panel.style.display = 'none';
    btn.classList.remove('active');
    btn.textContent = btn.textContent.replace('▾', '▸');
  }}
}}

document.addEventListener('DOMContentLoaded', function() {{
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.toc-link'));
  if (!tocLinks.length) return;

  // Hide links whose target section does not exist or is empty (e.g. 静卦无生克链条)
  tocLinks.forEach(function(link) {{
    var id = link.getAttribute('href').slice(1);
    var el = document.getElementById(id);
    if (!el || (el.tagName === 'SECTION' && !el.innerHTML.trim())) {{
      link.parentElement.style.display = 'none';
    }}
  }});
  Array.prototype.slice.call(document.querySelectorAll('.toc-mobile-body a')).forEach(function(link) {{
    var id = link.getAttribute('href').slice(1);
    var el = document.getElementById(id);
    if (!el || (el.tagName === 'SECTION' && !el.innerHTML.trim())) {{
      link.style.display = 'none';
    }}
  }});

  // Auto-open collapsed details when clicking appendix / tech trail links
  document.querySelectorAll('a[href="#sec-mdfull"], a[href="#sec-tech"]').forEach(function(a) {{
    a.addEventListener('click', function() {{
      var target = document.getElementById(a.getAttribute('href').slice(1));
      if (!target) return;
      var det = target.tagName === 'DETAILS' ? target : target.querySelector('details');
      if (det) det.open = true;
    }});
  }});

  // Scroll-spy active highlight
  var targets = tocLinks
    .map(function(l) {{ return document.getElementById(l.getAttribute('href').slice(1)); }})
    .filter(Boolean);

  function setActive(id) {{
    tocLinks.forEach(function(l) {{
      l.classList.toggle('active', l.getAttribute('href') === '#' + id);
    }});
  }}

  if (targets.length) setActive(targets[0].id);

  if ('IntersectionObserver' in window) {{
    var observer = new IntersectionObserver(function(entries) {{
      var visible = entries.filter(function(e) {{ return e.isIntersecting; }});
      if (!visible.length) return;
      visible.sort(function(a, b) {{ return a.boundingClientRect.top - b.boundingClientRect.top; }});
      setActive(visible[0].target.id);
    }}, {{ rootMargin: '-12% 0px -70% 0px', threshold: 0 }});
    targets.forEach(function(el) {{ observer.observe(el); }});
  }}

  function syncGuaClassicsHeight() {{
    var boxes = Array.prototype.slice.call(document.querySelectorAll('.gua-panels .gua-card-classics'));
    if (!boxes.length) return;
    boxes.forEach(function(el) {{ el.style.minHeight = ''; }});
    if (window.innerWidth <= 720) return;
    var maxH = 0;
    boxes.forEach(function(el) {{ maxH = Math.max(maxH, el.getBoundingClientRect().height); }});
    if (maxH > 0) {{
      var px = Math.ceil(maxH) + 'px';
      boxes.forEach(function(el) {{ el.style.minHeight = px; }});
    }}
  }}
  syncGuaClassicsHeight();
  window.addEventListener('resize', syncGuaClassicsHeight);
}});
</script>
</head>
<body>
<div class="page-layout">

<!-- 左侧阅读导览 -->
<aside class="toc-rail" aria-label="阅读导览">
  <div class="toc-head">阅读导览</div>
  <div class="toc-tip">初次看卦建议先看标 <strong>重点</strong> 的 4 个板块，其余作依据细查。</div>

  <div class="toc-group-label">先看结论</div>
  <ul class="toc-list">
    <li><a class="toc-link" href="#sec-verdict"><span>定性总览</span><span class="toc-key-tag">重点</span></a></li>
    <li><a class="toc-link" href="#sec-final"><span>综合断语</span><span class="toc-key-tag">重点</span></a></li>
    <li><a class="toc-link" href="#sec-yingqi"><span>应期推断</span><span class="toc-key-tag">重点</span></a></li>
  </ul>

  <div class="toc-group-label">象意画面</div>
  <ul class="toc-list">
    <li><a class="toc-link" href="#sec-liushou"><span>六神兽提点</span><span class="toc-key-tag">重点</span></a></li>
  </ul>

  <div class="toc-group-label">排盘基础</div>
  <ul class="toc-list">
    <li><a class="toc-link" href="#sec-panels"><span>卦象盘面</span></a></li>
    <li><a class="toc-link" href="#sec-yao"><span>爻象详表</span></a></li>
    <li><a class="toc-link" href="#sec-wxs"><span>旺相休囚死</span></a></li>
  </ul>

  <div class="toc-group-label">推导细节</div>
  <ul class="toc-list">
    <li><a class="toc-link" href="#sec-yongshen"><span>用神分析</span></a></li>
    <li><a class="toc-link" href="#sec-dongbian"><span>动变解析</span></a></li>
    <li><a class="toc-link" href="#sec-chain"><span>生克链条</span></a></li>
    <li><a class="toc-link" href="#sec-patterns"><span>特殊格局</span></a></li>
    <li><a class="toc-link" href="#sec-shiying"><span>世应关系</span></a></li>
    <li><a class="toc-link" href="#sec-shensha"><span>神煞</span></a></li>
  </ul>

  <div class="toc-group-label">附录</div>
  <ul class="toc-list">
    <li><a class="toc-link" href="#sec-mdfull"><span>解卦过程全文</span></a></li>
    <li><a class="toc-link" href="#sec-tech"><span>技术留痕</span></a></li>
  </ul>
</aside>

<div class="container">

<!-- 窄屏导览 -->
<details class="toc-mobile">
  <summary>阅读导览 · 小白先看标亮项</summary>
  <div class="toc-mobile-body">
    <a class="is-key" href="#sec-verdict">定性总览</a>
    <a class="is-key" href="#sec-final">综合断语</a>
    <a class="is-key" href="#sec-yingqi">应期推断</a>
    <a class="is-key" href="#sec-liushou">六神兽提点</a>
    <a href="#sec-panels">卦象盘面</a>
    <a href="#sec-yao">爻象详表</a>
    <a href="#sec-wxs">旺相休囚死</a>
    <a href="#sec-yongshen">用神分析</a>
    <a href="#sec-dongbian">动变解析</a>
    <a href="#sec-chain">生克链条</a>
    <a href="#sec-patterns">特殊格局</a>
    <a href="#sec-shiying">世应关系</a>
    <a href="#sec-shensha">神煞</a>
    <a href="#sec-mdfull">全文附录</a>
  </div>
</details>

<!-- 1. 标题区 -->
<header class="report-header">
  <div class="author-masthead">
    <span class="author-item"><span class="author-k">作者</span><span class="author-v is-name">Cyrux</span></span>
    <span class="author-sep" aria-hidden="true"></span>
    <span class="author-item"><span class="author-k">微信</span><span class="author-v">drdingno1</span></span>
    <span class="author-sep" aria-hidden="true"></span>
    <span class="author-item"><span class="author-k">邮箱</span><span class="author-v"><a href="mailto:Cyrux.ding@outlook.sg">Cyrux.ding@outlook.sg</a></span></span>
  </div>
  <h1>六爻卦象报告</h1>
  <p class="edition-badge {edition_class}">{edition_badge}</p>
  <p class="subtitle">本卦《{ben_gua}》　变卦《{bian_gua}》</p>
  <p class="question">所问：{question}</p>
  <p class="date">占卦时间：{date}　农历{lunar}</p>
</header>

<!-- 2. 排盘信息条 -->
<div class="info-bar">
  <div class="info-item ganzhi-item"><span class="label">四柱干支</span><span class="value">{ganzhi_display}</span></div>
  <div class="info-item"><span class="label">月建</span><span class="value">{yue_jian_display}</span></div>
  <div class="info-item"><span class="label">日辰</span><span class="value">{ri_chen_display}</span></div>
  <div class="info-item kong-item"><span class="label">日空</span><span class="value">{day_kong_display}</span></div>
  <div class="info-item kong-item"><span class="label">月空</span><span class="value">{yue_kong_display}</span></div>
</div>

<!-- 3. 定性总览（先结论，再排盘与详析） -->
<h2 id="sec-verdict">定性总览<span class="h2-key-pill">重点先看</span></h2>
<div class="verdict-box {verdict_class}">
  <p class="verdict">{qualitative}</p>
  <p class="verdict-detail">{basis}</p>
</div>

<!-- 4. 卦象盘面 -->
<h2 id="sec-panels">卦象盘面</h2>
{gua_panels_html}

<!-- 4b. 爻象详表 -->
<h2 id="sec-yao">爻象详表</h2>
<div class="yao-table-wrap">
<table class="yao-table">
  <thead><tr><th>爻位</th><th>六神兽</th><th colspan="4" class="group-head grp-ben">本卦</th><th colspan="2" class="group-head">变卦</th></tr></thead>
  <tbody>
{yao_rows}
  </tbody>
</table>
</div>
<p class="yao-legend">注：实条为阳爻，断条为阴爻；琥珀色条为动爻与变出之爻，浅灰条为未变之静爻。</p>

<!-- 4c. 旺相休囚死 -->
<section id="sec-wxs">{wang_shuai_block}</section>

<!-- 5. 用神分析 -->
<h2 id="sec-yongshen">用神分析</h2>
{yong_shen_block}

<!-- 6. 动变解析 -->
<h2 id="sec-dongbian">动变解析</h2>
{dong_bian_block}

<!-- 6b. 生克链条 -->
<section id="sec-chain">{chain_block}</section>

<!-- 6c. 特殊格局 -->
<section id="sec-patterns">{patterns_block}</section>

<!-- 7. 世应关系 -->
<h2 id="sec-shiying">世应关系</h2>
{shi_ying_block}

<!-- 7b. 神煞 -->
<section id="sec-shensha">{shensha_block}</section>

<!-- 8. 六神兽与象意画面 -->
<h2 id="sec-liushou">六神兽提点<span class="h2-key-pill">重点先看</span></h2>
{liu_shou_block}

<!-- 9. 应期推断 -->
<h2 id="sec-yingqi">应期推断<span class="h2-key-pill">重点先看</span></h2>
{ying_qi_block}

<!-- 10. 综合断语 -->
<h2 id="sec-final">综合断语<span class="h2-key-pill">重点先看</span></h2>
{final_block}

<!-- 11. 解卦过程全文（默认折叠收起） -->
{md_full_block}

<!-- 12. 技术留痕（默认收起） -->
{tech_trail_block}

<!-- 13. 校验印记 -->
<footer class="report-footer">
  <p class="verify-stamp">{verify_result}</p>
  <p class="generate-time">报告生成时间：{generate_time}</p>
  <p class="disclaimer">此报告由 AI 六爻解卦 Skill 自动生成，供参考之用。六爻为传统决策辅助工具，不替代理性判断。</p>
</footer>

</div>
</div>
</body>
</html>"""


# ── 表格构建（保留原有逻辑）─────────────────────────────────

def wang_shuai_class(verdict: str) -> str:
    if "旺相" in verdict: return "ws-wang"
    if "中和" in verdict: return "ws-zhong"
    if "休囚" in verdict: return "ws-xiu"
    if "空破" in verdict: return "ws-kong"
    return "ws-zhong"


def verdict_css_class(qualitative: str) -> str:
    q = str(qualitative or "")
    if any(w in q for w in ("大凶", "凶", "不利", "败", "难以推进")):
        return "xiong"
    if any(w in q for w in ("有保留", "偏吉有", "先难", "先吉", "反复", "待定", "拉锯", "观望", "慎", "考验")):
        return "ping"
    if any(w in q for w in ("吉", "有利", "佳", "顺")):
        return "ji"
    return "ping"


def split_kong_wang(meta: dict):
    """从 meta 解析日空/月空显示串（v1.8.2：日空月空分开展示）。

    支持三种格式：
    1. 新组装格式：kong_wang="寅卯"（日空）、yue_kong="巳午"（月空）——分开字段
    2. paipan 自动适配格式：kong_wang="日空寅卯, 月空巳午"（合并字符串）
    3. 旧合并格式：kong_wang="寅卯 巳午（月空）"
    返回 (day_kong, yue_kong) 两个显示串。
    """
    day_kw = str(meta.get("kong_wang", "")).strip()
    yue_kw = str(meta.get("yue_kong", "") or meta.get("yue_xunkong", "")).strip()

    if not yue_kw and "月空" in day_kw:
        # 旧合并格式 → 拆出日空与月空
        import re
        m_day = re.search(r"日空([\u4e00-\u9fff]+)", day_kw)
        m_yue = re.search(r"月空[（(]?([\u4e00-\u9fff]+)", day_kw)
        day_kw = m_day.group(1) if m_day else day_kw
        yue_kw = m_yue.group(1) if m_yue else ""
        if "（月空）" in day_kw and not yue_kw:
            parts = day_kw.split("（月空）")[0].split()
            if len(parts) >= 2:
                day_kw, yue_kw = parts[0], parts[1]
            else:
                day_kw = parts[0]
    day_kw = day_kw.strip("日空, ，（）()")
    yue_kw = yue_kw.strip("月空, ，（）()")
    return day_kw or "—", yue_kw or "—"


def tag_html(tag_name: str, label: str) -> str:
    cls_map = {"旬空": "kong", "月破": "po", "暗动": "an", "入墓": "mu"}
    cls = cls_map.get(tag_name, "kong")
    return f'<span class="tag tag-{cls}">{label}</span>'


def build_gua_fu_cell(ben: str, bian: str) -> str:
    b = GUA_FU.get(ben, "") if ben else ""
    if bian and bian != ben:
        c = GUA_FU.get(bian, "")
        return f'<td class="gua-fu">{b} → <span class="gua-fu-grey">{c}</span></td>'
    elif bian:
        c = GUA_FU.get(bian, "")
        return f'<td class="gua-fu">{b}<br><span class="gua-fu-grey">{c}</span></td>'
    else:
        return f'<td class="gua-fu">{b}</td>'


def build_yao_rows(yao_list: list) -> str:
    """构建严格分列对齐的六爻表行：爻位 | 六神兽 | 本卦(六亲地支|卦条|标记) | 变卦(六亲地支|卦条)"""
    wei_map = {6: "六爻", 5: "五爻", 4: "四爻", 3: "三爻", 2: "二爻", 1: "初爻"}
    rows = []
    sorted_yao = sorted(yao_list, key=lambda y: y["pos"], reverse=True)

    for y in sorted_yao:
        pos = y["pos"]
        dong = y.get("dong", False)
        row_class = ' class="dong"' if dong else ""
        b_sy = y.get("shi_ying") or ""
        sy_html = ""
        if b_sy == "世":
            sy_html = '<span class="sy-pill">世</span>'
        elif b_sy == "应":
            sy_html = '<span class="sy-pill ying">应</span>'

        tags = y.get("special_tags", []) or []
        tag_s = "".join(tag_html(t, t) for t in tags)
        dong_s = '<span class="dong-dot">动</span>' if dong else ""

        ben_yy = y.get("ben_yin_yang", "")
        ben_bar = single_line_bar_html(ben_yy, grey=False, dong=dong)

        bq = y.get("bian_liu_qin") or y["liu_qin"]
        bd = y.get("bian_di_zhi") or y["di_zhi"]
        b_bg = y.get("bian_yin_yang") or ben_yy
        diff = (bq != y["liu_qin"] or bd != y["di_zhi"] or dong)
        bian_bar = single_line_bar_html(b_bg, grey=not diff, dong=diff)
        bian_lqdz_cls = "yao-lqdz-cell bian changed" if diff else "yao-lqdz-cell bian muted"

        fu_shen = y.get("fu_shen")
        if fu_shen:
            fwx = str(y.get("wu_xing") or DI_ZHI_WUXING.get(y.get("di_zhi", ""), ""))
            vwx = str(fu_shen.get("wu_xing") or DI_ZHI_WUXING.get(fu_shen.get("di_zhi", ""), ""))
            sheng_map = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
            ke_map = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
            if fwx and vwx:
                if fwx == vwx:
                    rel_txt, rel_cls = "比和", "rel-mid"
                elif sheng_map.get(fwx) == vwx:
                    rel_txt, rel_cls = "飞生伏", "rel-good"
                elif sheng_map.get(vwx) == fwx:
                    rel_txt, rel_cls = "伏生飞", "rel-mid"
                elif ke_map.get(fwx) == vwx:
                    rel_txt, rel_cls = "飞克伏", "rel-bad"
                elif ke_map.get(vwx) == fwx:
                    rel_txt, rel_cls = "伏克飞", "rel-mid"
                else:
                    rel_txt, rel_cls = "", "rel-mid"
            else:
                rel_txt, rel_cls = "", "rel-mid"
            rel_html = f'<span class="fushen-rel {rel_cls}">{rel_txt}</span>' if rel_txt else ""
            fu_cell_html = (
                f'<span class="fushen-pill">'
                f'<span class="fushen-badge">伏</span>'
                f'<span class="fushen-name">{fu_shen["liu_qin"]}{fu_shen["di_zhi"]}{vwx}</span>'
                f'{rel_html}'
                f'</span>'
            )
        else:
            fu_cell_html = '<span class="fushen-empty">—</span>'

        row_class = ' class="dong"' if dong else ""
        row_html = (
            f'<tr{row_class}>'
            f'<td class="yao-pos-cell">{wei_map.get(pos, str(pos))}</td>'
            f'<td class="yao-shou-cell">{y["liu_shou"]}</td>'
            f'<td class="yao-lqdz-cell">{y["liu_qin"]}{y["di_zhi"]}</td>'
            f'<td class="yao-bar-cell">{ben_bar}</td>'
            f'<td class="yao-mark-cell"><div class="yao-mark-stack">{sy_html}{dong_s}{tag_s}</div></td>'
            f'<td class="yao-fushen-cell">{fu_cell_html}</td>'
            f'<td class="{bian_lqdz_cls}">{bq}{bd}</td>'
            f'<td class="yao-bar-cell bian">{bian_bar}</td>'
            f'</tr>'
        )
        rows.append(row_html)

    return "\n".join(rows)


def build_yong_shen_block(step1: dict, step2: dict) -> str:
    ws_cls = wang_shuai_class(step2.get("verdict", ""))
    rows = [
        ("主用神", f'{step1["zhu_yong_shen"]} · {step2["yong_shen_location"]}'),
        ("辅助用神", step1["fu_zhu_yong_shen"]),
        ("月建", step2["yue_jian"]),
        ("日辰", step2["ri_chen"]),
        ("特殊状态", step2["special"]),
        ("综合判定", f'<span class="{ws_cls}">{step2["verdict"]}</span>'),
    ]
    inner = "".join(
        f'<div class="kv-row"><span class="kv-k">{k}</span><span class="kv-v">{v}</span></div>'
        for k, v in rows
    )
    note = (
        f'<div class="ys-note"><span class="ys-note-tag">取用说明</span>'
        f'{render_text_with_emphasis(step1["note"])}</div>'
        if step1.get("note") else ""
    )
    return f'<div class="detail-card">{inner}</div>{note}'


def build_dong_bian_block(step3: dict) -> str:
    if not step3.get("dong_count"):
        return '<div class="detail-card">本卦为静卦，无动变路径。</div>'
    wei_map = {1: "初", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六"}
    parts = []
    for d in step3.get("dong_yao", []):
        cn = wei_map.get(d["pos"], str(d["pos"]))
        ct = str(d.get("change_type", ""))
        p_cls = "dong-change-pill bad" if "克" in ct or "绝" in ct or "破" in ct else (
            "dong-change-pill good" if "生" in ct or "进" in ct else "dong-change-pill"
        )
        parts.append('<div class="dong-yao-card">')
        parts.append(
            f'<h3>{cn}爻 {d["liu_qin"]}{d["di_zhi"]} 发动 → 化{d["bian_liu_qin"]}{d["bian_di_zhi"]}'
            f'<span class="{p_cls}">{ct}</span></h3>'
        )
        parts.append(f'<p><strong>角色：</strong>{render_text_with_emphasis(d["role"])}</p>')
        parts.append(f'<p><strong>影响：</strong>{render_text_with_emphasis(d["effect"])}</p>')
        parts.append('</div>')
    if step3.get("pattern"):
        parts.append('<p class="note">注：本卦特殊格局与合局详析见上方「特殊格局」板块，此处不再重复罗列。</p>')
    return "\n".join(parts)


def build_chain_block(step3: dict) -> str:
    if not step3.get("dong_count"):
        return ""
    chain = str(step3.get("chain", "") or "").strip()
    if not chain:
        return ""
    nodes = [n.strip() for n in re.split(r"\s*→\s*", chain) if n.strip()]
    rendered_nodes = []
    for idx, node in enumerate(nodes):
        safe = html.escape(node)
        # Only highlight exact compound terms, NEVER isolated 生/克 inside words like 长生/生扶
        safe = safe.replace("回头克", '<strong class="ke">回头克</strong>')
        safe = safe.replace("回头生", '<strong class="sheng">回头生</strong>')
        rendered_nodes.append(f'<span class="chain-node">{safe}</span>')
        if idx < len(nodes) - 1:
            rendered_nodes.append('<span class="chain-arrow">→</span>')
    return f'<h2>生克链条</h2>\n<div class="chain-flow">{"".join(rendered_nodes)}</div>'


def build_shi_ying_block(step4: dict) -> str:
    rows = [
        ("世爻", step4["shi"]),
        ("应爻", step4["ying"]),
        ("世应关系", step4["relation"]),
        ("用神与世应", step4["yong_shi_ying"]),
        ("刑害检测", step4["xing_hai"]),
    ]
    inner = "".join(
        f'<div class="kv-row"><span class="kv-k">{k}</span><span class="kv-v">{render_text_with_emphasis(v)}</span></div>'
        for k, v in rows
    )
    return f'<div class="detail-card">{inner}</div>'


def _format_shou_label(kind: str, raw_label: str) -> str:
    lbl = str(raw_label or "").strip()
    if not lbl:
        return f"{kind}："
    if "爻" in lbl or "临" in lbl:
        return f"{kind}六神（{lbl}）："
    return f"{kind}临{lbl}："


def build_liu_shou_block(step5: dict) -> str:
    return "\n".join([
        '<ul class="shou-list">',
        f'<li><strong>{_format_shou_label("用神", step5["yong_shen_shou"])}</strong>{render_text_with_emphasis(step5["yong_shen_shou_xiang"])}</li>',
        f'<li><strong>{_format_shou_label("动爻", step5["dong_yao_shou"])}</strong>{render_text_with_emphasis(step5["dong_yao_shou_xiang"])}</li>',
        "</ul>",
        '<p class="note">六神兽不单独断吉凶，仅供修饰参考。</p>',
    ])


def _render_yq_items(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    if any(m in raw for m in ("①", "②", "③")):
        parts = [p.strip().rstrip("；;") for p in re.split(r"(?=[①②③④⑤⑥⑦⑧⑨⑩])", raw) if p.strip()]
        if len(parts) > 1:
            lis = "".join(f"<li>{render_text_with_emphasis(p)}</li>" for p in parts)
            return f'<ul class="yq-items">{lis}</ul>'
    return f"<p>{render_text_with_emphasis(raw)}</p>"


def build_ying_qi_block(step6: dict) -> str:
    rows = [
        ("匹配法则", step6["matched_rule"]),
        ("综合窗口", step6["window"]),
        ("推算依据", step6["detail"]),
    ]
    inner = "".join(
        f'<div class="kv-row"><span class="kv-k">{k}</span><span class="kv-v">{render_text_with_emphasis(v)}</span></div>'
        for k, v in rows
    )
    parts = [f'<div class="detail-card">{inner}</div>']
    layers = step6.get("layers")
    if isinstance(layers, dict):
        main = normalize_layer_text(layers.get("main"))
        auxiliary = normalize_layer_text(layers.get("auxiliary"))
        risk = normalize_layer_text(layers.get("risk"))
        if main or auxiliary or risk:
            parts.append('<div class="yingqi-layers">')
            if main:
                parts.append(f'<div class="yq-layer yq-main"><div class="yq-head">主应期</div>{_render_yq_items(main)}</div>')
            if auxiliary:
                parts.append(f'<div class="yq-layer yq-aux"><div class="yq-head">辅助节点</div>{_render_yq_items(auxiliary)}</div>')
            if risk:
                parts.append(f'<div class="yq-layer yq-risk"><div class="yq-head">风险窗口</div>{_render_yq_items(risk)}</div>')
            parts.append('</div>')
    return "\n".join(parts)


def load_gua_plain_db() -> dict:
    """加载本地 64 卦《周易》原文与通俗短释 JSON（离线零依赖）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "64-gua-plain.json"),
        os.path.join(here, "..", "references", "64-gua-plain.json"),
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
    return {}



def build_final_block(step7: dict) -> str:
    verdict_html = f'<div class="final-verdict">{render_markdown_block(step7["final_verdict"])}</div>'
    trend = step7.get("trend", "")
    advice = step7.get("action_advice", "")
    if trend and advice:
        return (
            verdict_html
            + '<div class="split-grid">'
            f'<div class="trend-card"><h3>趋势推演</h3>{render_markdown_block(trend)}</div>'
            f'<div class="advice-card"><h3>行动建议</h3>{render_markdown_block(advice)}</div>'
            '</div>'
        )
    return verdict_html


STEP_NAMES = {
    "step0": "第零步 · 自动排盘",
    "step1": "第一步 · 审题取用神",
    "step2": "第二步 · 判定旺衰",
    "step3": "第三步 · 追踪动变",
    "step3_fu": "第三步·附 · 伏神旁注",
    "step3_5": "第3.5步 · 伏神分析",
    "step4": "第四步 · 世应关系",
    "step5": "第五步 · 六神兽取象",
    "step6": "第六步 · 应期推断",
    "step7": "第七步 · 综合断语",
    "step8": "第八步 · 智能体审查",
}


def build_md_full_block(md_full: dict) -> str:
    """渲染默认折叠的「解卦过程全文」附录板块，并把 Markdown 渲染为干净 HTML。"""
    if not md_full:
        return ""
    sections = []
    for key in ("step0", "step1", "step2", "step3", "step3_fu",
                "step4", "step5", "step6", "step7"):
        content = md_full.get(key)
        if not content or not str(content).strip():
            continue
        name = STEP_NAMES.get(key, key)
        sections.append(
            '<div class="md-full-section">'
            f'<h3>{name}</h3>'
            f'<div class="step-full">{render_markdown_block(content)}</div>'
            '</div>'
        )
    if not sections:
        return ""
    return (
        '<div id="sec-mdfull"><details class="collapsible-box">'
        '<summary>解卦过程全文附录（默认收起 · 点击展开复核）</summary>'
        '<div class="collapsible-body">'
        '<p class="md-full-intro">以下为本次解卦各步骤的完整分析原文，供复核推理细节。'
        '流程性记录已移入文末「技术留痕」。</p>'
        + "\n".join(sections)
        + '</div></details></div>'
    )


def build_tech_trail_block(fragments: dict, verify_raw: str = "") -> str:
    """渲染折叠的「技术留痕」板块（默认收起）：内部流程记录不进可读区。"""
    sections = []
    if isinstance(fragments, dict):
        for key in ("step0", "step1", "step2", "step3", "step3_fu", "step3_5", "step4",
                    "step5", "step6", "step7", "step8"):
            chunks = fragments.get(key)
            if not chunks:
                continue
            name = STEP_NAMES.get(key, key)
            body = "\n\n".join(str(c).strip() for c in chunks if str(c).strip())
            if not body:
                continue
            sections.append(
                '<div class="md-full-section">'
                f'<h3>{name}</h3>'
                f'<div class="step-full">{render_text_with_emphasis(body)}</div>'
                '</div>'
            )
    verify_block = ""
    if verify_raw and str(verify_raw).strip():
        verify_block = (
            '<div class="md-full-section"><h3>独立审查最终结论（原文）</h3>'
            f'<div class="step-full">{render_text_with_emphasis(verify_raw)}</div></div>'
        )
    if not sections and not verify_block:
        return ""
    return (
        '<div id="sec-tech"><details class="tech-trail">'
        '<summary>技术留痕（默认收起 · 非断语，问卦人可跳过）</summary>'
        '<p class="tech-trail-note">以下为解卦流程的内部执行记录——各步参考资料加载清单、'
        '流程门禁与自检痕迹、独立审查报告原文、修正记录等。它们用于复核流程是否按规执行，'
        '与卦理断语无关；展开查看仅作留痕，不影响上方任何结论。</p>'
        + "".join(sections)
        + verify_block
        + '</details></div>'
    )


def generate(data: dict, output_path: str) -> str:
    # 对外交付语言闸门：先剥离内部流程痕迹，再渲染（原文进「技术留痕」折叠区）
    verify_raw = ""
    if isinstance(data.get("steps", {}).get("step8"), dict):
        s8_raw = data["steps"]["step8"]
        verify_raw = str(s8_raw.get("final") or s8_raw.get("summary") or "")
    data, internal_fragments, residual = build_client_view(data)
    if residual:
        print(
            "⚠️ 对外文本仍残留内部流程词（未加 LIUYAO-INTERNAL 分隔区，"
            "已无法自动清洗）：" + "；".join(residual[:12]),
            file=sys.stderr,
        )
    print(
        f"   技术留痕：已折叠 {sum(len(v) for v in internal_fragments.values())} 段内部流程记录"
        f"（默认收起，不进可读区）"
    )

    meta = data["meta"]
    yao = data["yao"]
    steps = data["steps"]

    s1 = steps["step1"]
    s2 = steps["step2"]
    s3 = steps["step3"]
    s4 = steps["step4"]
    s5 = steps["step5"]
    s6 = steps["step6"]
    s7 = steps["step7"]
    s8 = steps["step8"]

    # 日空/月空分开展示（v1.8.2：支持独立字段与旧合并字符串两种格式）
    day_kong, yue_kong = split_kong_wang(meta)
    gz = meta.get("ganzhi")
    if not gz and output_path:
        sibling = os.path.join(os.path.dirname(os.path.abspath(output_path)), "paipan_result.json")
        if os.path.exists(sibling):
            try:
                with open(sibling, "r", encoding="utf-8") as pf:
                    gz = json.load(pf).get("ganzhi")
            except Exception:
                gz = None
    if isinstance(gz, dict) and all(gz.get(k) for k in ("year", "month", "day", "hour")):
        ganzhi_display = (
            '<span class="gz-strip">'
            + f'<span class="gz-pillar">{render_gz_chips(gz["year"])}<span class="gz-unit">年</span></span>'
            + f'<span class="gz-pillar">{render_gz_chips(gz["month"])}<span class="gz-unit">月</span></span>'
            + f'<span class="gz-pillar">{render_gz_chips(gz["day"])}<span class="gz-unit">日</span></span>'
            + f'<span class="gz-pillar">{render_gz_chips(gz["hour"])}<span class="gz-unit">时</span></span>'
            + '</span>'
        )
    elif isinstance(gz, str) and gz.strip():
        ganzhi_display = html.escape(gz.strip())
    else:
        ganzhi_display = f'{meta["yue_jian"]}月 · {meta["ri_chen"]}日'
    yue_jian_display = render_gz_chips(meta["yue_jian"], lg=True)
    ri_chen_display = render_gz_chips(meta["ri_chen"], lg=True)
    day_kong_display = f'<span class="kong-chip-row">{render_gz_chips(day_kong, kong=True)}</span>'
    yue_kong_display = f'<span class="kong-chip-row">{render_gz_chips(yue_kong, kong=True)}</span>' 

    # 套餐徽章（frv：由 meta.edition 传入，SKILL.md 组装时固定填写「免费基础版」）
    edition = str(meta.get("edition", "")).strip()
    if edition:
        edition_badge = f"六爻解卦 · {edition}"
        edition_class = "pro" if "高级" in edition else "free" if "免费" in edition else ""
    else:
        edition_badge, edition_class = "", ""

    # 补全变卦阴阳爻：非动爻 = 本卦阴阳爻, 动爻 = 翻转
    ben_lines = ben_lines_from_yao(yao)
    bian_lines = compute_bian_lines(ben_lines, yao)
    sorted_yao = sorted(yao, key=lambda y: y["pos"])
    for i, y in enumerate(sorted_yao):
        # 写入内存中的 bian_yin_yang（不改原 JSON）
        y["_bian_yin_yang_computed"] = "阳" if bian_lines[i] else "阴"
        if y.get("dong", False) and not y.get("bian_yin_yang"):
            y["bian_yin_yang"] = y["_bian_yin_yang_computed"]

    # 确保非动爻也有 bian_yin_yang
    for i, y in enumerate(sorted_yao):
        if not y.get("bian_yin_yang"):
            y["bian_yin_yang"] = y.get("ben_yin_yang", "阳" if ben_lines[i] else "阴")

    # 补全变卦五行
    for y in sorted_yao:
        if y.get("dong") and y.get("bian_di_zhi") and not y.get("bian_wu_xing"):
            y["bian_wu_xing"] = di_zhi_to_wuxing(y["bian_di_zhi"])

    yao_rows_html = build_yao_rows(yao)

    qualitative = s7["qualitative"]
    vcls = verdict_css_class(qualitative)

    # 合并进「卦象盘面」卡片的《周易》卦辞、大象、通俗白话与动爻爻辞
    gua_plain_db = load_gua_plain_db()
    gua_panels_html = build_gua_panels(
        ben_lines, yao, meta.get("bian_gua") or "静卦", meta.get("ben_gua", ""), gua_plain_db
    )

    # 自动检测特殊格局；展示层优先使用 step3.pattern 的人工深断文本，
    # 自动摘要只作为缺失深断时的兜底提示。
    patterns = detect_patterns(ben_lines, yao, meta)
    patterns_html = build_patterns_section(patterns, s3.get("pattern", ""))

    # 神煞渲染
    shensha_html = build_shensha_section(meta, yao)

    # 解卦过程全文附录（md_full，缺失时自动隐藏板块；已剥离内部痕迹）
    md_full_block = build_md_full_block(data.get("md_full", {}))

    # 技术留痕折叠区（内部流程记录 + 审查原文，默认收起）
    tech_trail_block = build_tech_trail_block(internal_fragments, verify_raw)

    # 页脚校验印记：只出一句人话，内部审查原文收进技术留痕
    if verify_raw.strip() and not find_internal_tokens(verify_raw):
        verify_display = f"✓ {verify_raw.strip()}"
    else:
        verify_display = (
            "✓ 已通过独立校验（流程细节见文末「技术留痕」）"
        )

    html = HTML_TEMPLATE.format(
        ben_gua=meta["ben_gua"],
        bian_gua=meta.get("bian_gua") or "静卦",
        question=meta["question"],
        date=meta["date"],
        lunar=meta.get("lunar", ""),
        ganzhi_display=ganzhi_display,
        yue_jian=meta["yue_jian"],
        ri_chen=meta["ri_chen"],
        day_kong=day_kong,
        yue_kong=yue_kong,
        yue_jian_display=yue_jian_display,
        ri_chen_display=ri_chen_display,
        day_kong_display=day_kong_display,
        yue_kong_display=yue_kong_display,
        edition_badge=edition_badge,
        edition_class=edition_class,
        gua_panels_html=gua_panels_html,
        yao_rows=yao_rows_html,
        wang_shuai_block=build_wang_shuai_block(meta),
        verdict_class=vcls,
        qualitative=qualitative,
        basis=s7["basis"],
        yong_shen_block=build_yong_shen_block(s1, s2),
        dong_bian_block=build_dong_bian_block(s3),
        chain_block=build_chain_block(s3),
        shi_ying_block=build_shi_ying_block(s4),
        liu_shou_block=build_liu_shou_block(s5),
        ying_qi_block=build_ying_qi_block(s6),
        patterns_block=patterns_html,
        shensha_block=shensha_html,
        final_block=build_final_block(s7),
        md_full_block=md_full_block,
        tech_trail_block=tech_trail_block,
        verify_result=verify_display,
        generate_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


def validate_json(data):
    """校验 liuyao-data.json 的 schema 完整性（替代 SKILL.md 里的 inline Python heredoc）

    统一校验入口，schema 演进只需改这一处。
    返回 (ok: bool, errors: list[str])。
    """
    errors = []

    # 顶层三大域
    for k in ("meta", "yao", "steps"):
        if k not in data:
            errors.append(f"缺少顶层字段: {k}")

    meta = data.get("meta", {}) if isinstance(data.get("meta"), dict) else {}
    intent = str(meta.get("intent", "") or "")
    question = str(meta.get("question", "") or "")
    if is_pregnancy_blocked_request(question, intent):
        errors.append(pregnancy_block_message(question, intent))

    # 八步齐全
    if "steps" in data:
        s = data["steps"]
        for step in ("step1", "step2", "step3", "step4",
                      "step5", "step6", "step7", "step8"):
            if step not in s:
                errors.append(f"缺少 step: {step}")
        # step5 子字段（历史易漏点）
        if "step5" in s:
            for fld in ("yong_shen_shou", "yong_shen_shou_xiang",
                        "dong_yao_shou", "dong_yao_shou_xiang"):
                if fld not in s["step5"]:
                    errors.append(f"step5 缺少字段: {fld}")

    # yao 数组每爻必须有阴阳属性（v1.5.4 修复的易错点）
    if "yao" in data:
        for i, y in enumerate(data["yao"]):
            if "ben_yin_yang" not in y:
                errors.append(f"yao[{i}] 缺少 ben_yin_yang（卦象面板会全错）")

    # ── 占位内容检测（防"空报告"——paipan 扁平格式自动适配时填入的占位文本）──
    PLACEHOLDER_SIGNATURES = {
        "step1.note": "未做解卦分析",
        "step2.verdict": "未分析（仅盘面）",
        "step7.final_verdict": "未做解卦分析",
        "step7.qualitative": "盘面报告",
        "step8.final": "仅盘面，未校验",
    }
    if "steps" in data:
        s = data["steps"]
        for key, sig in PLACEHOLDER_SIGNATURES.items():
            step_name, field = key.split(".")
            val = s.get(step_name, {}).get(field, "") if step_name in s else ""
            if sig in str(val):
                errors.append(
                    f"{key} 仍是占位文本（含 '{sig}'），"
                    f"未注入真实解卦内容。请回到第九步：必须先按 html-report-guide.md "
                    f"schema 从步骤 md 文件组装完整 JSON，再跑 --validate。"
                )

        # ── 特殊格局深断校验（v1.9.x：防「合则牵缠/冲则变动」式浅摘要混入交付）──
        step3_pattern = str(s.get("step3", {}).get("pattern", "") or "")
        shallow_signatures = ("合则绊住", "合则牵缠", "冲则变动", "游魂不定", "归魂拘泥", "事有牵缠", "事多散乱")
        deep_markers = ("角色", "用神", "世应", "应期", "合化", "冲起", "冲破", "冲开", "冲散", "所强", "参与")
        if any(sig in step3_pattern for sig in shallow_signatures) and not any(marker in step3_pattern for marker in deep_markers):
            errors.append(
                "step3.pattern 疑似仅含特殊格局套话（如「合则牵缠/冲则变动」），"
                "未完成铁律11深断。请补齐来源、类型、参与者、角色归属、合冲/成局产物、"
                "力量状态、对用神、对世应、应期、结果断语。"
            )

        # ── 应期排序校验（v1.9.4：结构化三层，防主应期被辅助节点淹没）──
        step6 = s.get("step6", {}) if isinstance(s.get("step6", {}), dict) else {}
        step6_text = "\n".join(str(step6.get(k, "") or "") for k in ("matched_rule", "window", "detail", "unit"))
        layers = step6.get("layers")
        layer_texts = {}
        if isinstance(layers, dict):
            layer_texts = {
                "main": normalize_layer_text(layers.get("main")),
                "auxiliary": normalize_layer_text(layers.get("auxiliary")),
                "risk": normalize_layer_text(layers.get("risk")),
            }
        if step6_text and not isinstance(layers, dict):
            errors.append(
                "step6 缺少结构化 layers 字段（main/auxiliary/risk）。"
                "请将主应期、辅助节点、风险窗口分层写入 step6.layers，不要只塞在 window/detail 文本里。"
            )
        elif step6_text:
            missing_layer_keys = [
                name for name, text in layer_texts.items()
                if not text
            ]
            if missing_layer_keys:
                errors.append(
                    "step6.layers 缺少内容："
                    + "、".join(missing_layer_keys)
                    + "。main/auxiliary/risk 三层均须填写，无法判断时也要写明理由。"
                )
        scenario_intent = intent
        if "跳槽" in question or "工作" in question or "升职" in question or "面试" in question:
            scenario_intent = "官运"
        requirements = SCENARIO_YINGQI_LAYER_REQUIREMENTS.get(scenario_intent, {})
        if requirements and step6_text and isinstance(layers, dict):
            missing_layer_roles = []
            for layer_name, (markers, description) in requirements.items():
                text = layer_texts.get(layer_name, "")
                if text and not any(marker in text for marker in markers):
                    missing_layer_roles.append(f"{layer_name}（{description}）")
            if missing_layer_roles:
                errors.append(
                    f"step6 {scenario_intent} 应期 layers 未按场景角色分层交代："
                    + "、".join(missing_layer_roles)
                    + "。请按 yingqi-faze.md「场景应期角色分层表」区分主应期、辅助节点、风险窗口。"
                )

    # ── md_full 全文保真校验（v1.8.1：防第九步组装时压缩/省略步骤 md 原文）──
    # md_full 必须存在且逐字承载步骤 md 全文；长度低于下限 = 组装时被摘要化，阻断。
    MD_FULL_MIN_LEN = {"step1": 50, "step2": 50, "step3": 50, "step4": 50,
                       "step5": 50, "step6": 50, "step7": 200}
    md_full = data.get("md_full")
    if not isinstance(md_full, dict):
        errors.append(
            "缺少顶层字段 md_full（解卦过程全文附录）。第九步组装 JSON 时必须将步骤0~7 "
            "md 文件内容逐字写入 md_full（如 {\"step1\": \"步骤1 md 全文\", ...}），"
            "HTML 报告的「📜 解卦过程全文」板块依赖该字段。"
        )
    else:
        for step_key, min_len in MD_FULL_MIN_LEN.items():
            content = md_full.get(step_key, "")
            if not content or not str(content).strip():
                errors.append(f"md_full.{step_key} 为空——步骤 md 全文未注入，报告将丢失该步分析。")
            elif len(str(content)) < min_len:
                errors.append(
                    f"md_full.{step_key} 仅 {len(str(content))} 字符（下限 {min_len}）——"
                    f"疑似组装时被压缩/摘要化。必须逐字写入步骤 md 全文，禁止改写精简。"
                )
        for step_key, sig in (("step1", "未做解卦分析"), ("step7", "未做解卦分析")):
            content = md_full.get(step_key, "")
            if sig in str(content):
                errors.append(f"md_full.{step_key} 含占位文本 '{sig}'，未注入真实解卦内容。")

    # ── 套餐徽章校验（frv：meta.edition 若存在必须是 免费基础版；缺失时徽章不显示）──
    edition = str(data.get("meta", {}).get("edition", "")).strip() if "meta" in data else ""
    if edition and edition != "免费基础版":
        errors.append(f"meta.edition 非法值 '{edition}'——本分支必须为「免费基础版」（由 SKILL.md 组装时填写）。")

    # ── 动变方向↔五行生克一致性校验（🚨 防方向性错误：申=金→卯=木 是金克木=本爻克变爻，不是回头克）──
    DIZHI_WUXING = {
        "申": "金", "酉": "金",
        "寅": "木", "卯": "木",
        "亥": "水", "子": "水",
        "巳": "火", "午": "火",
        "辰": "土", "戌": "土", "丑": "土", "未": "土",
    }
    WUXING_KE = {"金": "木", "木": "土", "土": "水", "水": "火", "火": "金"}
    WUXING_SHENG = {"金": "水", "水": "木", "木": "火", "火": "土", "土": "金"}
    TAG_TO_REQUIRED = {
        "回头克": "bian_ke_ben",
        "回头生": "bian_sheng_ben",
        "化出我克者": "ben_ke_bian",
        "化出我生者": "ben_sheng_bian",
    }
    DIR_NAMES = {
        "bian_ke_ben": "回头克",
        "bian_sheng_ben": "回头生",
        "ben_ke_bian": "化出我克者",
        "ben_sheng_bian": "化出我生者",
    }
    if "yao" in data and "steps" in data and "step3" in data["steps"]:
        step3_dong = {d["pos"]: d for d in data["steps"]["step3"].get("dong_yao", [])}
        for y in data["yao"]:
            if not y.get("dong"):
                continue
            pos = y["pos"]
            bw = y.get("wu_xing", "")
            bian_dz = y.get("bian_di_zhi")
            if not bian_dz or not bw:
                continue
            bian_wx = DIZHI_WUXING.get(bian_dz)
            if not bian_wx:
                continue

            if bw == bian_wx:
                actual_dir = "same"
            elif WUXING_KE.get(bw) == bian_wx:
                actual_dir = "ben_ke_bian"
            elif WUXING_KE.get(bian_wx) == bw:
                actual_dir = "bian_ke_ben"
            elif WUXING_SHENG.get(bw) == bian_wx:
                actual_dir = "ben_sheng_bian"
            elif WUXING_SHENG.get(bian_wx) == bw:
                actual_dir = "bian_sheng_ben"
            else:
                actual_dir = "unknown"

            sd = step3_dong.get(pos)
            if not sd:
                continue
            ct = sd.get("change_type", "")
            for tag, required_dir in TAG_TO_REQUIRED.items():
                if tag in ct:
                    if actual_dir != required_dir:
                        correct_tag = DIR_NAMES.get(actual_dir, actual_dir)
                        errors.append(
                            f"yao pos={pos} 动变方向矛盾：本爻{bw}({y['di_zhi']}) → 变爻{bian_wx}({bian_dz})，"
                            f"实际方向={actual_dir}(应标'{correct_tag}')，"
                            f"但 step3 change_type 含 '{tag}'（要求方向={required_dir}）。"
                            f"请回退第三步修正生克方向判定（参考 jie-gua-xiang-jie.md §3.2 前置步骤）。"
                        )
                    break

    # ── 对外交付语言校验（v2.0.7：交付报告只出人话，内部痕迹必须折叠）──
    try:
        _client, fragments, residual = build_client_view(data)
        if residual:
            errors.append(
                "对外文本残留内部流程词（报告将出现「不说人话」的流程黑话）："
                + "、".join(residual[:10])
                + "。请把这些内容移进 <!-- LIUYAO-INTERNAL:BEGIN --> … "
                "<!-- LIUYAO-INTERNAL:END --> 分隔区（见 SKILL.md 铁律 18）。"
            )
        elif not fragments:
            errors.append(
                "未识别到任何内部流程留痕（LIUYAO-INTERNAL 分隔区 / 加载清单块）。"
                "请确认各步骤 md 已按铁律 15 写入参考资料加载清单——清单缺失即为步骤无效。"
            )
    except Exception as exc:  # 清洗器异常不得静默放过
        errors.append(f"对外语言清洗失败：{exc}")

    return (len(errors) == 0, errors)

def main():
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="六爻卦象 HTML 报告生成器 v2.0.14")
    parser.add_argument("--input", "-i", required=True, help="输入 JSON 文件路径")
    parser.add_argument("--output", "-o", default="liuyao-report.html", help="输出 HTML 文件路径")
    parser.add_argument("--validate", action="store_true",
                        help="仅校验 JSON schema，不生成 HTML（用于第九步前置校验）")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"错误: 输入文件不存在: {args.input}", file=sys.stderr)
        sys.exit(1)

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    # ── 校验模式：仅检查 schema，不生成 HTML ──
    if args.validate:
        ok, errors = validate_json(data)
        if ok:
            _client, fragments, _residual = build_client_view(data)
            moved = sum(len(v) for v in fragments.values())
            print(f"✅ Schema OK（已识别 {moved} 段内部流程留痕，将折叠进「技术留痕」区）")
            sys.exit(0)
        else:
            print(f"❌ Schema 校验失败（{len(errors)} 项）：", file=sys.stderr)
            for e in errors:
                print(f"  - {e}", file=sys.stderr)
            sys.exit(1)

    # 自动适配扁平格式（paipan.py 直出）-> 包装为 meta/yao/steps
    if "meta" not in data:
        if "ganzhi" in data:
            print("检测到 paipan.py 扁平格式，自动适配...", file=sys.stderr)
            raw_lines = data.get("lines", [])
            yao = []
            for rl in raw_lines:
                y = {
                    "pos": rl["pos"],
                    "liu_qin": rl["liu_qin"],
                    "di_zhi": rl["di_zhi"],
                    "wu_xing": rl["wu_xing"],
                    "shi_ying": rl.get("shi_ying") if rl.get("shi_ying") != "" else None,
                    "liu_shou": rl.get("liu_shou", ""),
                    "dong": rl.get("dong", False),
                    "bian_di_zhi": rl["bian_yao"]["di_zhi"] if rl.get("bian_yao") else None,
                    "bian_liu_qin": rl["bian_yao"]["liu_qin"] if rl.get("bian_yao") else None,
                    "special_tags": (
                        (["日空"] if "日空" in str(rl.get("kong_wang") or "") else [])
                        + (["月空"] if "月空" in str(rl.get("kong_wang") or "") else [])
                        + (["旬空"] if rl.get("kong_wang") and "日空" not in str(rl.get("kong_wang") or "") and "月空" not in str(rl.get("kong_wang") or "") else [])
                        + (["月破"] if rl.get("yue_po") else [])
                    ),
                }
                if rl.get("fu_shen"):
                    y["fu_shen"] = rl["fu_shen"]
                if rl.get("shensha"):
                    y["shensha"] = rl["shensha"]
                # ben_yin_yang：优先使用 paipan.py 直出字段（v1.5.1+），
                # 缺失时回退到 ygua 推算以兼容旧 JSON
                if rl.get("ben_yin_yang"):
                    y["ben_yin_yang"] = rl["ben_yin_yang"]
                else:
                    ygua = data.get("ygua", "")
                    if len(ygua) == 6:
                        idx = rl["pos"] - 1
                        y["ben_yin_yang"] = "阳" if ygua[idx] in ("1", "3") else "阴"
                yao.append(y)
            data = {
                "meta": {
                    "date": f'{data["date"]["year"]}-{data["date"]["month"]:02d}-{data["date"]["day"]:02d} {data["date"]["hour"]:02d}:{data["date"]["minute"]:02d}',
                    "lunar": data.get("lunar", ""),
                    "question": data["question"],
                    "intent": data["intent"],
                    "ben_gua": data["ben_gua"],
                    "bian_gua": data["bian_gua"],
                    "yue_jian": data["month_branch"],
                    "ri_chen": data["ri_chen"],
                    "kong_wang": (
                        (("日空" + "".join(data["kong_wang"])) if isinstance(data.get("kong_wang"), list) else data.get("kong_wang", ""))
                        + ((", 月空" + "".join(data["yue_xunkong"]))
                           if isinstance(data.get("yue_xunkong"), list) and data["yue_xunkong"] else "")
                    ),
                    "shensha": data.get("shensha", {}),
                },
                "yao": yao,
                "steps": {
                    "step1": {"intent": data["intent"], "zhu_yong_shen": "", "fu_zhu_yong_shen": "", "appearance": "", "note": "由 paipan.py 自动排盘，未做解卦分析"},
                    "step2": {"yong_shen_location": "", "yue_jian": "", "ri_chen": "", "special": "", "verdict": "未分析（仅盘面）"},
                    "step3": {"dong_count": sum(1 for y in yao if y["dong"]), "dong_yao": [], "chain": "", "pattern": ""},
                    "step4": {"shi": "", "ying": "", "relation": "", "yong_shi_ying": "", "xing_hai": ""},
                    "step5": {"yong_shen_shou": "", "yong_shen_shou_xiang": "", "dong_yao_shou": "", "dong_yao_shou_xiang": ""},
                    "step6": {"matched_rule": "", "window": "", "unit": "", "detail": "", "layers": {"main": "", "auxiliary": "", "risk": ""}},
                    "step7": {"qualitative": "盘面报告", "basis": "由 paipan.py 自动排盘生成", "final_verdict": "此报告仅含排盘信息，未做解卦分析。请通过六爻解卦 Skill 九步法进行完整分析。", "trend": "", "action_advice": ""},
                    "step8": {"integrity": "", "cross_check": "", "principles": "", "final": "仅盘面，未校验"},
                },
                "md_full": {},
            }
        else:
            for key in ("meta", "yao", "steps"):
                if key not in data:
                    print(f"错误: JSON 缺少必需字段: {key}", file=sys.stderr)
                    sys.exit(1)

    output_path = generate(data, args.output)
    size = os.path.getsize(output_path)
    print(f"✅ HTML 报告已生成: {os.path.abspath(output_path)}")
    print(f"   文件大小: {size:,} bytes ({size / 1024:.1f} KB)")
    # 板块检查
    with open(output_path, "r", encoding="utf-8") as f:
        content = f.read()
    sections = ["report-header", "info-bar", "gua-panels", "yao-table", "verdict-box",
                "用神分析", "动变解析", "世应关系", "六神兽提点", "应期推断"]
    # v1.9.0：「旺相休囚死」板块（wxs-row）
    sections.append("wxs-row")
    found = sum(1 for s in sections if s in content)
    print(f"   板块完整性: {found}/{len(sections)}")


def detect_patterns(ben_lines, yao_list, meta):
    """自动检测卦中特殊格局：三会局/六合/六冲/伏吟/反吟"""
    patterns = []
    sorted_yao = sorted(yao_list, key=lambda y: y["pos"])
    
    # 收集所有地支
    all_dz = [y["di_zhi"] for y in sorted_yao]
    yue_jian = meta.get("yue_jian", "")
    ri_chen = meta.get("ri_chen", "")
    
    # 地支五行映射
    dz_wx = {"寅":"木","卯":"木","巳":"火","午":"火","申":"金","酉":"金","亥":"水","子":"水","辰":"土","戌":"土","丑":"土","未":"土"}
    
    # ── 三会局检测 ──
    sanhui = [
        ("东方木局", ["寅","卯","辰"]),
        ("南方火局", ["巳","午","未"]),
        ("西方金局", ["申","酉","戌"]),
        ("北方水局", ["亥","子","丑"]),
    ]
    for name, dz_set in sanhui:
        has_all = all(dz in all_dz for dz in dz_set)
        dong_yao = [y for y in sorted_yao if y.get("dong", False) and y["di_zhi"] in dz_set]
        kong_yao = [y for y in sorted_yao if y["di_zhi"] in dz_set and any(t in (y.get("special_tags") or []) for t in ["旬空"])]
        
        if has_all:
            if len(dong_yao) >= 3:
                patterns.append({"name": name, "level": "检测摘要", "detail": f'卦中{"、".join(dz_set)}三支皆动，严格成局。此处仅提示格局存在，完整断法须回看第三步：定所强六亲、成员角色、对用神/世应影响与应期。', "css": "sanhui-cheng"})
            elif kong_yao:
                kong_dz = [y["di_zhi"] for y in kong_yao]
                dong_info = f'，其中{len(dong_yao)}爻发动' if dong_yao else ''
                patterns.append({"name": name, "level": "检测摘要", "detail": f'{"、".join(dz_set)}三支俱全{dong_info}，但{"、".join(kong_dz)}旬空。此处仅提示格局存在，完整断法须回看第三步：注明空亡打折、出空升级、所强六亲与对用神影响。', "css": "sanhui-shi-kong"})
            elif len(dong_yao) >= 1:
                patterns.append({"name": name, "level": "检测摘要", "detail": f'{"、".join(dz_set)}三支俱全，{len(dong_yao)}爻发动。此处仅提示格局存在，完整断法须回看第三步：判断成局状态、所强之爻、对用神吉凶与结果。', "css": "sanhui-shi"})
            else:
                patterns.append({"name": name, "level": "检测摘要", "detail": f'{"、".join(dz_set)}三支俱全，静卦伏势。此处仅提示格局存在，完整断法须回看第三步：判断是否仅为势、是否有日月引动及对用神影响。', "css": "sanhui-shi"})
    
    # ── 六合检测 ──
    liuhe = {"子":"丑","丑":"子","寅":"亥","亥":"寅","卯":"戌","戌":"卯","辰":"酉","酉":"辰","巳":"申","申":"巳","午":"未","未":"午"}
    he_pairs = []
    for i, y1 in enumerate(sorted_yao):
        for y2 in sorted_yao[i+1:]:
            if liuhe.get(y1["di_zhi"]) == y2["di_zhi"]:
                he_pairs.append((y1, y2))
    if he_pairs:
        detail = "、".join(f'{y1["di_zhi"]}({y1["liu_qin"]})合{y2["di_zhi"]}({y2["liu_qin"]})' for y1, y2 in he_pairs)
        patterns.append({"name": "六合", "level": "检测摘要", "detail": f'卦中存在六合关系：{detail}。此处仅提示格局存在，完整断法须回看第三步：逐项判断角色归属、合化五行、合住谁、释放点及对用神/世应的影响。', "css": "liuhe"})
    
    # ── 六冲检测 ──
    liuchong = {"子":"午","午":"子","丑":"未","未":"丑","寅":"申","申":"寅","卯":"酉","酉":"卯","辰":"戌","戌":"辰","巳":"亥","亥":"巳"}
    chong_pairs = []
    for i, y1 in enumerate(sorted_yao):
        for y2 in sorted_yao[i+1:]:
            if liuchong.get(y1["di_zhi"]) == y2["di_zhi"]:
                chong_pairs.append((y1, y2))
    if chong_pairs:
        detail = "、".join(f'{y1["di_zhi"]}({y1["liu_qin"]})冲{y2["di_zhi"]}({y2["liu_qin"]})' for y1, y2 in chong_pairs)
        patterns.append({"name": "六冲", "level": "检测摘要", "detail": f'卦中存在六冲关系：{detail}。此处仅提示格局存在，完整断法须回看第三步：逐项判断谁冲谁、谁旺谁弱、冲起/冲破/冲开/冲散及对用神/世应的影响。', "css": "liuchong"})
    
    # ── 本卦六冲卦检测 ──
    # 六冲卦判定：初四/二五/三上 三对爻位地支全部相冲
    # 六冲卦仅10个：八纯卦(8)+天雷无妄+雷天大壮
    # 注意：风雷益(上巽下震)不是六冲卦——上下卦互补但纳支不全冲
    liuchong_dz = {"子":"午","午":"子","丑":"未","未":"丑","寅":"申","申":"寅","卯":"酉","酉":"卯","辰":"戌","戌":"辰","巳":"亥","亥":"巳"}
    dz_by_pos = {y["pos"]: y["di_zhi"] for y in sorted_yao}
    chong_count = 0
    for a, b in [(1,4),(2,5),(3,6)]:
        if liuchong_dz.get(dz_by_pos.get(a)) == dz_by_pos.get(b):
            chong_count += 1
    if chong_count == 3:
        sgua = get_trigram((ben_lines[3], ben_lines[4], ben_lines[5]))
        xgua = get_trigram((ben_lines[0], ben_lines[1], ben_lines[2]))
        patterns.append({"name": "六冲卦", "level": "检测摘要", "detail": f'本卦上{TRIGRAM_SYMBOL[sgua]}下{TRIGRAM_SYMBOL[xgua]}为六冲卦。此处仅提示卦体结构倾向，完整断法须回看第三步/第七步，且不得替代具体爻层生克冲合分析。', "css": "liuchong"})
    
    # ── 伏吟检测（动爻化同地支） ──
    fy_yao = [y for y in sorted_yao if y.get("dong") and y.get("bian_di_zhi") == y.get("di_zhi")]
    if fy_yao:
        detail = "、".join(f'{y["liu_qin"]}{y["di_zhi"]}化{y["di_zhi"]}' for y in fy_yao)
        patterns.append({"name": "伏吟", "level": "检测摘要", "detail": f'动爻{detail}，伏吟之象。此处仅提示格局存在，完整断法须回看第三步：判断发生层位、角色归属、对用神/世应的影响及应期。', "css": "fuyin"})
    
    # ── 反吟检测（动变对冲冲位） ──
    fy_chong = [y for y in sorted_yao if y.get("dong") and y.get("bian_di_zhi") and liuchong.get(y.get("di_zhi","")) == y.get("bian_di_zhi")]
    if fy_chong:
        detail = "、".join(f'{y["liu_qin"]}{y["di_zhi"]}化{y["bian_di_zhi"]}' for y in fy_chong)
        patterns.append({"name": "反吟", "level": "检测摘要", "detail": f'动爻{detail}，反吟之象。此处仅提示格局存在，完整断法须回看第三步：判断发生层位、角色归属、反复来自我方/对方/流程/结局哪一层。', "css": "fanyin"})
    
    return patterns


def _render_pattern_deep_html(text: str) -> str:
    raw = str(text or "").replace("\r\n", "\n").strip()
    out = []
    kv_buf = []

    def flush_kv():
        if not kv_buf:
            return
        rows = []
        for k, v, is_concl in kv_buf:
            cls = "pattern-kv conclusion" if is_concl else "pattern-kv"
            rows.append(f'<div class="{cls}"><span class="pattern-kv-k">{html.escape(k)}</span><span class="pattern-kv-v">{render_text_with_emphasis(v)}</span></div>')
        out.append(f'<div class="pattern-kv-list">{"".join(rows)}</div>')
        kv_buf.clear()

    for line in raw.split("\n"):
        s = line.strip()
        if not s:
            continue
        if re.match(r"^[一二三四五六七八九十]+、", s):
            flush_kv()
            out.append(f'<div class="pattern-head">{render_text_with_emphasis(s)}</div>')
            continue
        m_kv = re.match(r"^([①②③④⑤⑥⑦⑧⑨⑩][^：:]{1,8})[：:]\s*(.+)$", s)
        if m_kv:
            k_txt = re.sub(r"^[①②③④⑤⑥⑦⑧⑨⑩]\s*", "", m_kv.group(1)).strip()
            v_txt = m_kv.group(2).rstrip("；;").strip()
            is_concl = m_kv.group(1).startswith("⑩")
            kv_buf.append((k_txt, v_txt, is_concl))
            continue
        flush_kv()
        out.append(f'<p>{render_text_with_emphasis(s)}</p>')
    flush_kv()
    return "\n".join(out)


def build_patterns_section(patterns, step3_pattern=""):
    """构建特殊格局 HTML 板块。"""
    deep_text = str(step3_pattern or "").strip()
    if deep_text and deep_text not in {"无", "无特殊格局", "本卦未检测到明显特殊格局。"}:
        rendered = _render_pattern_deep_html(deep_text)
        return (
            '<h2>特殊格局</h2>\n'
            '<p class="section-intro">成局与否由排盘自动识别，以下逐项拆解其对本事的真实影响。</p>\n'
            f'<div class="pattern-card">{rendered}</div>'
        )
    if not patterns:
        return '<h2>特殊格局</h2>\n<div class="detail-card">本卦未检测到明显特殊格局。</div>'
    parts = ['<h2>特殊格局</h2>', '<div class="pattern-card">']
    for p in patterns:
        level = f'<span class="badge">{p["level"]}</span>' if p["level"] else ""
        parts.append(f'<div class="pattern-head">{p["name"]}{level}</div><p>{p["detail"]}</p>')
    parts.append('</div>')
    return "\n".join(parts)


def build_shensha_section(meta, yao_list):
    """构建简洁整齐的神煞 HTML 板块"""
    top_shensha = meta.get("shensha")
    yao_shensha = any(y.get("shensha") for y in yao_list)
    if not top_shensha and not yao_shensha:
        return ""
    key_ss = {"天乙贵人", "天喜", "桃花", "驿马", "禄神", "文昌"}
    parts = ['<h2>神煞</h2>', '<div class="shensha-grid">']
    if top_shensha:
        chips = "".join(
            f'<span class="ss-chip{" key" if n in key_ss else ""}"><strong>{n}</strong>：{("、".join(dz))}</span>'
            for n, dz in top_shensha.items()
        )
        parts.append(f'<div class="shensha-row"><div class="shensha-label">全局神煞</div><div class="shensha-chips">{chips}</div></div>')
    if yao_shensha:
        wei_map = {6: "六爻", 5: "五爻", 4: "四爻", 3: "三爻", 2: "二爻", 1: "初爻"}
        for y in sorted(yao_list, key=lambda x: x["pos"], reverse=True):
            ss = y.get("shensha", [])
            label = f'{wei_map[y["pos"]]} {y["liu_qin"]}{y["di_zhi"]}'
            if ss:
                chips = "".join(
                    f'<span class="ss-chip{" key" if n in key_ss else ""}">{n}</span>' for n in ss
                )
            else:
                chips = '<span class="ss-none">无</span>'
            parts.append(f'<div class="shensha-row"><div class="shensha-label">{label}</div><div class="shensha-chips">{chips}</div></div>')
    parts.append('</div>')
    return "\n".join(parts)


# ── 旺相休囚死（v1.9.0）────────────────────────────────────

# 月建地支 → 五行
DZ_TO_WX = {"寅": "木", "卯": "木", "巳": "火", "午": "火", "申": "金", "酉": "金",
            "亥": "水", "子": "水", "辰": "土", "戌": "土", "丑": "土", "未": "土"}
WX_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}      # 我生 → 相
WX_SHENG_WO = {"木": "水", "火": "木", "土": "火", "金": "土", "水": "金"}   # 生我 → 休
WX_KE_WO = {"木": "金", "火": "水", "土": "木", "金": "火", "水": "土"}      # 克我 → 囚
WX_KE = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}          # 我克 → 死
WXS_CLS = {"木": "wxs-mu", "火": "wxs-huo", "土": "wxs-tu", "金": "wxs-jin", "水": "wxs-shui"}
STATE_ORDER = ["旺", "相", "休", "囚", "死"]  # 展示顺序：能量从高到低


GANZHI_WX_CLS = {
    "甲": "bg-mu", "乙": "bg-mu", "寅": "bg-mu", "卯": "bg-mu",
    "丙": "bg-huo", "丁": "bg-huo", "巳": "bg-huo", "午": "bg-huo",
    "戊": "bg-tu", "己": "bg-tu", "辰": "bg-tu", "戌": "bg-tu", "丑": "bg-tu", "未": "bg-tu",
    "庚": "bg-jin", "辛": "bg-jin", "申": "bg-jin", "酉": "bg-jin",
    "壬": "bg-shui", "癸": "bg-shui", "亥": "bg-shui", "子": "bg-shui",
}


def render_gz_chips(text: str, kong: bool = False, lg: bool = False) -> str:
    """将干支字符渲染为五行五色徽章（实块=实气，虚线镂空=空亡）。"""
    out = []
    for ch in str(text or ""):
        cls = GANZHI_WX_CLS.get(ch)
        if not cls:
            continue
        extra = (" is-kong" if kong else "") + (" lg" if lg else "")
        out.append(f'<span class="wx-chip {cls}{extra}">{html.escape(ch)}</span>')
    return "".join(out) or html.escape(str(text or "—"))


def build_wang_shuai_block(meta: dict) -> str:
    """旺相休囚死板块：按能量从高到低（旺相休囚死）展示五行之气在月令下的流转。

    v1.9.0 已同步「旺相休囚死」板块。
    """
    month_branch = str(meta.get("yue_jian", "")).strip()
    month_wx = DZ_TO_WX.get(month_branch, "")
    if not month_wx:
        return ""
    states = {month_wx: "旺", WX_SHENG[month_wx]: "相", WX_SHENG_WO[month_wx]: "休",
              WX_KE_WO[month_wx]: "囚", WX_KE[month_wx]: "死"}
    cards = "".join(
        f'<div class="wxs-card {WXS_CLS[wx]}{" wxs-top" if states[wx] in ("旺","相") else ""}"><span class="wxs-name">{wx}</span>'
        f'<span class="wxs-state">{states[wx]}</span></div>'
        for wx in sorted(states, key=lambda w: STATE_ORDER.index(states[w])))
    return (f'<h2>旺相休囚死</h2>'
            f'<div class="wxs-sub"><span class="wxs-lead">{month_branch}月{month_wx}当令</span>'
            f'<span>当令者旺，令生者相，生令者休，克令者囚，令克者死</span></div>'
            f'<div class="wxs-row">{cards}</div>')


if __name__ == "__main__":
    main()


# ── 特殊格局自动检测 ────────────────────────────────────────
