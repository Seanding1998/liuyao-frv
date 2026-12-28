"""六十四卦特殊格局检测单元测试

验证 detect_patterns() 对 GUA64 表全部 64 卦的 you_hun/gui_hun/liuchong_gua/liuhe_gua
检测是否正确，防止中文 token 依赖（"游魂"/"归魂"/"六合"/"六冲" in attr 字符串）
因 GUA64 表改动而静默失败。

另覆盖：
- GUA64 表 6 卦静态数据正确性（纳甲/六亲/世应）—— 修 v1.5.x 数据 bug 的回归保护
- lines 数组驱动格局：三合局/三会局/六合/六冲/伏吟/反吟/独发/独静
- 三合局 3 档（成局/半合/虚合）；三会局四态（严格成局/成局/三会/三会之势）
- 日月补字/日月入组/空亡压制逻辑

用法：
    python scripts/test_gua_patterns.py

退出码：
    0 = 全部通过
    1 = 有失败项
"""

import sys
import os
import json
import random
import subprocess
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paipan import (
    GUA64,
    detect_patterns,
    _infer_you_gui_hun,
    DIZHI_LIUHE_PAIRS,
    DIZHI_LIUCHONG_PAIRS,
    DIZHI_SANHUI_GROUPS,
    DIZHI_SANHE_GROUPS,
    LiuYaoPaipan,
    CoinEdgeError,
    DEFAULT_EDGE_PROB,
    make_time_rng,
    ZISHI_BLOCK_EXIT_CODE,
    is_zishi,
    zishi_subperiod,
    next_available_after_zishi,
    ZishiBlockedError,
)


def build_attr_from_gua_entry(entry):
    """复刻 build_paipan_data 第 972-974 行的 attr 拼接逻辑"""
    attr = entry[8] if entry[8] else ""
    if entry[9]:
        attr = (attr + " " if attr else "") + entry[9]
    return attr


def make_line(pos, di_zhi, dong=False, kong_wang=False, bian_di_zhi=None):
    """构造 detect_patterns 所需的 line dict"""
    line = {
        "pos": pos,
        "di_zhi": di_zhi,
        "dong": dong,
        "kong_wang": kong_wang,
    }
    if dong and bian_di_zhi is not None:
        line["bian_yao"] = {"di_zhi": bian_di_zhi}
    return line


# ═══════════════════════════════════════════════════════════════
#  测试 1：GUA64 表全量 you_hun/gui_hun/liuhe/liuchong
# ═══════════════════════════════════════════════════════════════
def test_gua64_table(failures):
    stats = {"you_hun": 0, "gui_hun": 0, "liuhe_gua": 0, "liuchong_gua": 0}
    total = 0

    for gua_key, entry in GUA64.items():
        total += 1
        gua_name = f"{entry[10]}-{entry[11]}"
        attr = build_attr_from_gua_entry(entry)

        # 方案 C：游魂/归魂用规则推断（不再从 attr 子串匹配）
        rule_you, rule_gui = _infer_you_gui_hun(
            entry[11], entry[10], entry[6], entry[7], gua_key)
        expected_liuhe = "六合" in (entry[8] or "")
        expected_liuchong = "六冲" in (entry[8] or "")

        result = detect_patterns([], attr, "",
                                ben_you_hun=rule_you, ben_gui_hun=rule_gui)
        actual_you_hun = result["ben_you_hun"]
        actual_gui_hun = result["ben_gui_hun"]
        actual_liuhe = result["ben_liuhe_gua"]
        actual_liuchong = result["ben_liuchong_gua"]

        if actual_you_hun:
            stats["you_hun"] += 1
        if actual_gui_hun:
            stats["gui_hun"] += 1
        if actual_liuhe:
            stats["liuhe_gua"] += 1
        if actual_liuchong:
            stats["liuchong_gua"] += 1

        checks = [
            ("ben_you_hun", rule_you, actual_you_hun),
            ("ben_gui_hun", rule_gui, actual_gui_hun),
            ("ben_liuhe_gua", expected_liuhe, actual_liuhe),
            ("ben_liuchong_gua", expected_liuchong, actual_liuchong),
        ]
        for field, exp, act in checks:
            if exp != act:
                failures.append(
                    f"  ✗ [GUA64表] {gua_name}（attr={attr!r}）{field}: expected={exp} actual={act}"
                )

    print(f"=== 测试 1：GUA64 表全量检测（{total} 卦）===")
    print(f"  游魂卦: {stats['you_hun']}（期望 8）")
    print(f"  归魂卦: {stats['gui_hun']}（期望 8）")
    print(f"  六合卦: {stats['liuhe_gua']}")
    print(f"  六冲卦: {stats['liuchong_gua']}")

    if stats["you_hun"] != 8:
        failures.append(f"  ✗ 游魂卦数量异常：期望 8，实际 {stats['you_hun']}")
    if stats["gui_hun"] != 8:
        failures.append(f"  ✗ 归魂卦数量异常：期望 8，实际 {stats['gui_hun']}")


# ═══════════════════════════════════════════════════════════════
#  测试 1B：GUA64 表 6 卦静态数据正确性（纳甲/世应）
# ═══════════════════════════════════════════════════════════════
def test_gua64_correctness(failures):
    """核对 v1.5.x 修复过的 6 卦：天火同人/地雷复/水风井/地风升/火山旅/坤为地

    每卦核对：1-6 爻的六亲+地支+五行 + 世应位置 + 卦宫
    防止笔误再次回归。
    """
    print(f"\n=== 测试 1B：GUA64 表 6 卦静态数据正确性 ===")

    # 期望数据：每个卦的 1-6 爻 [六亲+地支+五行]，世位，应位，宫位
    expected_data = {
        "121111": {  # c8 天火同人
            "name": "天火同人",
            "lines": ["父母卯木", "子孙丑土", "官鬼亥水", "兄弟午火", "妻财申金", "子孙戌土"],
            "shi": 3, "ying": 6, "gong": "离宫",
        },
        "221121": {  # c2 火山旅
            "name": "火山旅",
            "lines": ["子孙辰土", "兄弟午火", "妻财申金", "妻财酉金", "子孙未土", "兄弟巳火"],
            "shi": 1, "ying": 4, "gong": "离宫",
        },
        "211222": {  # d5 地风升
            "name": "地风升",
            "lines": ["妻财丑土", "父母亥水", "官鬼酉金", "妻财丑土", "父母亥水", "官鬼酉金"],
            "shi": 4, "ying": 1, "gong": "震宫",
        },
        "211212": {  # d6 水风井
            "name": "水风井",
            "lines": ["妻财丑土", "父母亥水", "官鬼酉金", "官鬼申金", "妻财戌土", "父母子水"],
            "shi": 5, "ying": 2, "gong": "震宫",
        },
        "222222": {  # h1 坤为地
            "name": "坤为地",
            "lines": ["兄弟未土", "父母巳火", "官鬼卯木", "兄弟丑土", "妻财亥水", "子孙酉金"],
            "shi": 6, "ying": 3, "gong": "坤宫",
        },
        "122222": {  # h2 地雷复
            "name": "地雷复",
            "lines": ["妻财子水", "官鬼寅木", "兄弟辰土", "兄弟丑土", "妻财亥水", "子孙酉金"],
            "shi": 1, "ying": 4, "gong": "坤宫",
        },
    }

    for gua_key, exp in expected_data.items():
        if gua_key not in GUA64:
            failures.append(f"  ✗ {exp['name']}（key={gua_key}）不在 GUA64 表中")
            continue
        entry = GUA64[gua_key]
        # entry 结构：[爻1, 爻2, 爻3, 爻4, 爻5, 爻6, 世位, 应位, 六合六冲, 游魂归魂, 宫, 卦名]
        for i in range(6):
            if entry[i] != exp["lines"][i]:
                failures.append(
                    f"  ✗ {exp['name']} 第 {i+1} 爻错误：期望 {exp['lines'][i]!r}，"
                    f"实际 {entry[i]!r}"
                )
        if entry[6] != exp["shi"]:
            failures.append(
                f"  ✗ {exp['name']} 世位错误：期望 {exp['shi']}，实际 {entry[6]}"
            )
        if entry[7] != exp["ying"]:
            failures.append(
                f"  ✗ {exp['name']} 应位错误：期望 {exp['ying']}，实际 {entry[7]}"
            )
        if entry[10] != exp["gong"]:
            failures.append(
                f"  ✗ {exp['name']} 宫位错误：期望 {exp['gong']}，实际 {entry[10]}"
            )
        if entry[11] != exp["name"]:
            failures.append(
                f"  ✗ {exp['name']} 卦名字段错误：期望 {exp['name']}，实际 {entry[11]}"
            )

    print(f"  6 卦 × (6 爻 + 世应 + 宫 + 名) 字段核对，共 {len(expected_data)} 卦")


# ═══════════════════════════════════════════════════════════════
#  测试 2：三会局（sanhui_ju）— 三态 + 最高档 + 激活源口径
# ═══════════════════════════════════════════════════════════════
def test_sanhui_ju(failures):
    print(f"\n=== 测试 2：三会局（sanhui_ju）— 三态状态机 + 最高档 ===")

    all_dz = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]

    # ⛔ 口径（用户 2026-09-19 明定，与三合同源但多一个最高档）：
    #   激活源 = ① 任一爻发动  ② 日月入组（日辰或月建占局中一字）
    #   严格成局：**三爻全动**（三会独有最高档；三合无此档）
    #   成局：有激活源（≥1动 或 日月入组）——⛔ 旬空不作独立降级档
    #   三会之势：全静且日月不入组
    #   ⛔ 空亡仅记 kong_positions，局力打折；若全静且日月不入组而有空亡，
    #      则该字值日/值月即等于日月入卦 → 由 void_trigger 标注激活时机
    case_count = 0
    for group in DIZHI_SANHUI_GROUPS:
        leftovers = [dz for dz in all_dz if dz not in group][:3]
        # (动爻位列表, 期望状态, 描述, 空亡爻位, 日辰)
        cases = [
            ([1, 2, 3], "严格成局", "三支全动（最高档）", [], ""),
            ([1, 2],    "成局",     "2 动 1 静", [], ""),
            ([1],       "成局",     "1 动 2 静", [], ""),
            ([],        "三会之势", "三支全静、日月不入组", [], ""),
            ([1],       "成局",     "1 动 + 静爻空（空不作降级）", [2], ""),
            ([],        "成局",     "全静 + 日月入组（日辰入组即激活）", [1], None),
        ]
        for dong_positions, expected_status, desc, kong_positions, ri in cases:
            lines = [
                make_line(1, group[0], dong=(1 in dong_positions),
                          kong_wang=(1 in kong_positions)),
                make_line(2, group[1], dong=(2 in dong_positions),
                          kong_wang=(2 in kong_positions)),
                make_line(3, group[2], dong=(3 in dong_positions),
                          kong_wang=(3 in kong_positions)),
                make_line(4, leftovers[0]),
                make_line(5, leftovers[1]),
                make_line(6, leftovers[2]),
            ]
            if ri is None:
                result = detect_patterns(lines, "", "", ri_chen=group[0])
            else:
                result = detect_patterns(lines, "", "")
            matched = [s for s in result["sanhui_ju"] if s["group"] == "".join(group)]
            if not matched:
                failures.append(f"  ✗ 三会局 {group}（{desc}）未被检测到")
            elif matched[0]["status"] != expected_status:
                failures.append(
                    f"  ✗ 三会局 {group}（{desc}）状态错误：期望 {expected_status}，"
                    f"实际 {matched[0]['status']}"
                )
            case_count += 1

    # 空亡激活时机：全静 + 日月不入组 + 一字空亡 → 三会之势，但须标出「值日/值月即成局」
    lines_kong = [
        make_line(1, "巳", kong_wang=True),
        make_line(2, "午"),
        make_line(3, "未"),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "申"),
    ]
    result = detect_patterns(lines_kong, "", "", month_branch="", ri_chen="")
    matched = [s for s in result["sanhui_ju"] if s["group"] == "巳午未"]
    if not matched:
        failures.append("  ✗ 三会局 巳午未（全静+空亡）未检测到")
    else:
        st = matched[0]["status"]
        if st != "三会之势":
            failures.append(f"  ✗ 三会局 巳午未（全静+空亡）期望 三会之势，实际 {st}")
        if not matched[0].get("void_trigger"):
            failures.append("  ✗ 三会局 巳午未（全静+空亡）未标注空亡激活时机")
    case_count += 1

    # 三爻全动 → 严格成局（最高档）须区别于 2 动
    lines_top = [
        make_line(1, "寅", dong=True),
        make_line(2, "卯", dong=True),
        make_line(3, "辰", dong=True),
        make_line(4, "午"),
        make_line(5, "申"),
        make_line(6, "戌"),
    ]
    result = detect_patterns(lines_top, "", "")
    matched = [s for s in result["sanhui_ju"] if s["group"] == "寅卯辰"]
    if not matched or matched[0]["status"] != "严格成局":
        failures.append(
            f"  ✗ 三会局最高档（三爻全动）判定错误："
            f"{matched[0]['status'] if matched else '未检测到'}"
        )
    case_count += 1

    # 反例：缺一支不应记录（缺一字不作会，不论半会）
    lines_partial = [
        make_line(1, "亥"),
        make_line(2, "子"),
        make_line(3, "寅"),  # 缺丑
        make_line(4, "卯"),
        make_line(5, "巳"),
        make_line(6, "午"),
    ]
    result = detect_patterns(lines_partial, "", "")
    if result["sanhui_ju"]:
        failures.append(
            f"  ✗ 三会局反例失败：缺一支不应记录，实际 {result['sanhui_ju']}"
        )
    case_count += 1

    print(f"  4 组 × 6 种动爻/空亡/日月组合 + 最高档 + 空亡激活时机 + 缺支反例，"
          f"共 {case_count} 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 2B：三合局（sanhe_ju）— 3 档 + 半合子型 + 激活源口径
# ═══════════════════════════════════════════════════════════════
def test_sanhe_ju(failures):
    print(f"\n=== 测试 2B：三合局（sanhe_ju）— 3 档 + 半合子型 + 无最高档 ===")

    all_dz = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
    case_count = 0

    # ⛔ 口径（用户 2026-09-19 明定，与三会同源但**无最高档**）：
    #   激活源 = ① 任一爻发动  ② 日月入组
    #   全静 + 日月不入组 → 虚合（不论几字现）；日月来一个 → 成局
    #   日月不入组 + ≥1动 → 成局
    #   三爻全动 → **仍是成局**（⛔ 三合无「严格成局」档，此三会独有）
    #   空亡仅记 kong_positions；全静+日月不入组+有空亡 → 该字值日/值月即激活

    # 正例 A：3 字全现 + 1 字动 → 成局（每组）
    for g0, g1, g2, wx in DIZHI_SANHE_GROUPS:
        leftovers = [dz for dz in all_dz if dz not in (g0, g1, g2)][:3]
        lines = [
            make_line(1, g0, dong=True),
            make_line(2, g1),
            make_line(3, g2),
            make_line(4, leftovers[0]),
            make_line(5, leftovers[1]),
            make_line(6, leftovers[2]),
        ]
        result = detect_patterns(lines, "", "")
        matched = [s for s in result["sanhe_ju"] if s["group"] == g0 + g1 + g2]
        if not matched:
            failures.append(f"  ✗ 三合局 {g0}{g1}{g2}（1字动）未检测到")
        elif matched[0]["status"] != "成局":
            failures.append(
                f"  ✗ 三合局 {g0}{g1}{g2}（1字动）状态错误：期望 成局，"
                f"实际 {matched[0]['status']}"
            )
        case_count += 1

    # 正例 A2：3 字全现 + **3 字全动** → 仍是「成局」，⛔ 不得为「严格成局」
    lines_all_dong = [
        make_line(1, "申", dong=True),
        make_line(2, "子", dong=True),
        make_line(3, "辰", dong=True),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_all_dong, "", "")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if not matched:
        failures.append("  ✗ 三合局 申子辰（三字全动）未检测到")
    elif matched[0]["status"] != "成局":
        failures.append(
            f"  ✗ 三合局无最高档规则违背：三字全动应为「成局」，"
            f"实际 {matched[0]['status']}（「严格成局」为三会独有）"
        )
    case_count += 1

    # 正例 B：3 字全现 + 0 字动 + 日月不入组 → 虚合
    lines_xuhe = [
        make_line(1, "申"),
        make_line(2, "子"),
        make_line(3, "辰"),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_xuhe, "", "")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if not matched:
        failures.append("  ✗ 三合局 申子辰（全静）未检测到")
    elif matched[0]["status"] != "虚合":
        failures.append(
            f"  ✗ 三合局 申子辰（全静）状态错误：期望 虚合，实际 {matched[0]['status']}"
        )
    case_count += 1

    # 正例 C：3 字全现 + 0 字动 + 日月占其中一字 → 成局（规则 a：全静须日月来一个）
    lines_sm = [
        make_line(1, "申"),
        make_line(2, "子"),
        make_line(3, "辰"),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_sm, "", "", month_branch="申", ri_chen="")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if not matched:
        failures.append("  ✗ 三合局 申子辰（全静+月建申）未检测到")
    elif matched[0]["status"] != "成局":
        failures.append(
            f"  ✗ 三合局 申子辰（全静+月建申）状态错误：期望 成局（日月入组），"
            f"实际 {matched[0]['status']}"
        )
    case_count += 1

    # 规则 b：日月都不入组 + 有一爻发动 → 成局（已由正例 A 覆盖，此处增补静多动少）
    lines_one_dong = [
        make_line(1, "申"),
        make_line(2, "子", dong=True),
        make_line(3, "辰"),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_one_dong, "", "", month_branch="酉", ri_chen="丑")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if not matched or matched[0]["status"] != "成局":
        failures.append(
            f"  ✗ 三合局规则b（日月不入组+1动）判定错误："
            f"{matched[0]['status'] if matched else '未检测到'}"
        )
    case_count += 1

    # 规则 c：全静 + 日月不入组 + 一字空亡 → 虚合，但须标出「该字值日/值月即激活」
    lines_kong = [
        make_line(1, "申"),
        make_line(2, "子", kong_wang=True),
        make_line(3, "辰"),
        make_line(4, "寅"),
        make_line(5, "卯"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_kong, "", "", month_branch="酉", ri_chen="丑")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if not matched:
        failures.append("  ✗ 三合局 申子辰（全静+空亡）未检测到")
    else:
        if matched[0]["status"] != "虚合":
            failures.append(
                f"  ✗ 三合局规则c：全静+日月不入组+空亡应为 虚合，"
                f"实际 {matched[0]['status']}"
            )
        if not matched[0].get("void_trigger"):
            failures.append(
                "  ✗ 三合局规则c：未标出空亡字的激活时机（值日/值月即成局）"
            )
    case_count += 1

    # 正例 D：2 字现 + 1 字动 + 日月补缺字 → 成局
    # 巳酉（缺丑），1爻巳动，日辰=丑
    lines_bh_sm = [
        make_line(1, "巳", dong=True),
        make_line(2, "酉"),
        make_line(3, "寅"),
        make_line(4, "卯"),
        make_line(5, "辰"),
        make_line(6, "午"),
    ]
    result = detect_patterns(lines_bh_sm, "", "", month_branch="", ri_chen="丑")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "巳酉丑"]
    if not matched:
        failures.append("  ✗ 三合局 巳酉丑（半合+日月补字）未检测到")
    elif matched[0]["status"] != "成局":
        failures.append(
            f"  ✗ 三合局 巳酉丑（半合+日月补字）状态错误：期望 成局，"
            f"实际 {matched[0]['status']}"
        )
    case_count += 1

    # 正例 E：2 字现 + 1 字动 + 无日月补 → 半合（subtype 三型各测）
    banhe_cases = [
        (["申", "子"], "辰", "长生帝旺"),
        (["子", "辰"], "申", "帝旺墓库"),
        (["申", "辰"], "子", "长生墓库"),
    ]
    for present_pair, missing, expected_subtype in banhe_cases:
        lines = [
            make_line(1, present_pair[0], dong=True),
            make_line(2, present_pair[1]),
            make_line(3, "寅"),
            make_line(4, "卯"),
            make_line(5, "巳"),
            make_line(6, "午"),
        ]
        result = detect_patterns(lines, "", "")
        matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
        if not matched:
            failures.append(
                f"  ✗ 半合 申子辰（{present_pair}）未检测到"
            )
        elif matched[0]["status"] != "半合":
            failures.append(
                f"  ✗ 半合 申子辰（{present_pair}）状态错误：期望 半合，"
                f"实际 {matched[0]['status']}"
            )
        elif matched[0]["subtype"] != expected_subtype:
            failures.append(
                f"  ✗ 半合 申子辰（{present_pair}）subtype 错误："
                f"期望 {expected_subtype}，实际 {matched[0]['subtype']}"
            )
        elif matched[0]["missing"] != missing:
            failures.append(
                f"  ✗ 半合 申子辰（{present_pair}）missing 错误："
                f"期望 {missing}，实际 {matched[0]['missing']}"
            )
        case_count += 1

    # 反例 A：2 字现 + 全静 → 不记录
    lines_bh_static = [
        make_line(1, "申"),
        make_line(2, "子"),
        make_line(3, "寅"),
        make_line(4, "卯"),
        make_line(5, "巳"),
        make_line(6, "午"),
    ]
    result = detect_patterns(lines_bh_static, "", "")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if matched:
        failures.append(
            f"  ✗ 半合反例失败：2 字全静不应记录，实际 {matched}"
        )
    case_count += 1

    # 反例 B：只 1 字现 → 不记录
    lines_1zi = [
        make_line(1, "申", dong=True),
        make_line(2, "寅"),
        make_line(3, "卯"),
        make_line(4, "巳"),
        make_line(5, "午"),
        make_line(6, "未"),
    ]
    result = detect_patterns(lines_1zi, "", "")
    matched = [s for s in result["sanhe_ju"] if s["group"] == "申子辰"]
    if matched:
        failures.append(
            f"  ✗ 1 字反例失败：只 1 字不应记录，实际 {matched}"
        )
    case_count += 1

    # 变爻补字候选提示（Issue #4）：保留原 status/missing，仅半合且未日月补字时提示动爻变支
    def _mk_bian_lines(changes):
        out = []
        for i, z in enumerate("巳卯丑未巳卯", 1):
            is_dong = i in changes
            l = make_line(i, z, dong=is_dong, bian_di_zhi=changes.get(i) if is_dong else None)
            out.append(l)
        return out

    # 用例 1：外卦四、六动，四爻未化亥、六爻卯化未（丑月）→ 半合缺亥，候选命中 4 爻外卦
    r_cand_outer = detect_patterns(_mk_bian_lines({4: "亥", 6: "未"}), "", "", "丑", "戌")
    m_cand_outer = [s for s in r_cand_outer["sanhe_ju"] if s["group"] == "亥卯未"]
    exp_outer = [{"pos": 4, "from_di_zhi": "未", "bian_di_zhi": "亥", "trigram": "外卦"}]
    if (not m_cand_outer or m_cand_outer[0]["status"] != "半合"
            or m_cand_outer[0]["missing"] != "亥"
            or m_cand_outer[0]["sun_moon_fills"] is not False
            or m_cand_outer[0].get("bian_yao_fill_candidates") != exp_outer):
        failures.append(f"  ✗ 变爻补字候选（外卦）失败：{m_cand_outer}")
    case_count += 1

    # 用例 2：仅六爻卯化子 → 无变爻补亥
    r_cand_none = detect_patterns(_mk_bian_lines({6: "子"}), "", "", "丑", "戌")
    m_cand_none = [s for s in r_cand_none["sanhe_ju"] if s["group"] == "亥卯未"]
    if (not m_cand_none or m_cand_none[0]["status"] != "半合"
            or m_cand_none[0].get("bian_yao_fill_candidates") != []):
        failures.append(f"  ✗ 变爻补字候选（无匹配）失败：{m_cand_none}")
    case_count += 1

    # 用例 3：第一组改为亥月 → 日月已补成局，变爻候选为空不重复计局
    r_cand_sm = detect_patterns(_mk_bian_lines({4: "亥", 6: "未"}), "", "", "亥", "戌")
    m_cand_sm = [s for s in r_cand_sm["sanhe_ju"] if s["group"] == "亥卯未"]
    if (not m_cand_sm or m_cand_sm[0]["status"] != "成局"
            or m_cand_sm[0]["sun_moon_fills"] is not True
            or m_cand_sm[0].get("bian_yao_fill_candidates") != []):
        failures.append(f"  ✗ 变爻补字候选（日月已补不重复计局）失败：{m_cand_sm}")
    case_count += 1

    # 用例 4：内卦初、三动，初爻未化亥、三爻卯化未（丑月）→ 候选命中 1 爻内卦
    lines_inner = [
        make_line(1, "未", dong=True, bian_di_zhi="亥"),
        make_line(2, "巳"),
        make_line(3, "卯", dong=True, bian_di_zhi="未"),
        make_line(4, "丑"),
        make_line(5, "巳"),
        make_line(6, "子"),
    ]
    r_cand_inner = detect_patterns(lines_inner, "", "", "丑", "戌")
    m_cand_inner = [s for s in r_cand_inner["sanhe_ju"] if s["group"] == "亥卯未"]
    exp_inner = [{"pos": 1, "from_di_zhi": "未", "bian_di_zhi": "亥", "trigram": "内卦"}]
    if (not m_cand_inner or m_cand_inner[0]["status"] != "半合"
            or m_cand_inner[0].get("bian_yao_fill_candidates") != exp_inner):
        failures.append(f"  ✗ 变爻补字候选（内卦）失败：{m_cand_inner}")
    case_count += 1

    # 用例 5：静爻误带同位变支 → 严格排除，不进入候选
    lines_static_bian = _mk_bian_lines({6: "未"})
    lines_static_bian[3]["bian_yao"] = {"di_zhi": "亥"}  # 4 爻为静爻
    r_cand_static = detect_patterns(lines_static_bian, "", "", "丑", "戌")
    m_cand_static = [s for s in r_cand_static["sanhe_ju"] if s["group"] == "亥卯未"]
    if (not m_cand_static or m_cand_static[0]["status"] != "半合"
            or m_cand_static[0].get("bian_yao_fill_candidates") != []):
        failures.append(f"  ✗ 变爻补字候选（静爻排除）失败：{m_cand_static}")
    case_count += 1

    print(f"  成局 + 虚合 + 日月代动 + 半合日月补 + 3 种半合子型 + "
          f"2 反例 + 5 变爻补字候选，共 {case_count} 用例")



# ═══════════════════════════════════════════════════════════════
#  测试 3：地支六合（dizhi_liuhe）
# ═══════════════════════════════════════════════════════════════
def test_dizhi_liuhe(failures):
    print(f"\n=== 测试 3：地支六合（dizhi_liuhe）===")

    for a, b in DIZHI_LIUHE_PAIRS:
        all_dz = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
        used = {a, b}
        fillers = []
        for dz in all_dz:
            if dz in used:
                continue
            conflict = False
            for fa, fb in DIZHI_LIUHE_PAIRS:
                if (dz == fa and fb in used) or (dz == fb and fa in used):
                    conflict = True
                    break
            if not conflict:
                fillers.append(dz)
                used.add(dz)
                if len(fillers) == 4:
                    break

        if len(fillers) < 4:
            fillers = [dz for dz in all_dz if dz not in {a, b}][:4]

        lines = [
            make_line(1, a),
            make_line(2, b),
            make_line(3, fillers[0]),
            make_line(4, fillers[1]),
            make_line(5, fillers[2]),
            make_line(6, fillers[3]),
        ]
        result = detect_patterns(lines, "", "")
        pair_str = f"{a}{b}"
        if pair_str not in [p["pair"] for p in result["dizhi_liuhe"]]:
            failures.append(
                f"  ✗ 六合 {pair_str} 未被检测到（actual={result['dizhi_liuhe']}）"
            )

    # 反例：两支不相合
    lines_no_he = [
        make_line(1, "子"),
        make_line(2, "午"),  # 子午冲
        make_line(3, "寅"),
        make_line(4, "申"),
        make_line(5, "卯"),
        make_line(6, "酉"),
    ]
    result = detect_patterns(lines_no_he, "", "")
    if result["dizhi_liuhe"]:
        failures.append(
            f"  ✗ 六合反例失败：全冲不应有合，实际 {result['dizhi_liuhe']}"
        )

    print(f"  六对六合正例 + 全冲反例，共 {6 + 1} 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 4：地支六冲（dizhi_liuchong）
# ═══════════════════════════════════════════════════════════════
def test_dizhi_liuchong(failures):
    print(f"\n=== 测试 4：地支六冲（dizhi_liuchong）===")

    for a, b in DIZHI_LIUCHONG_PAIRS:
        all_dz = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
        used = {a, b}
        fillers = []
        for dz in all_dz:
            if dz in used:
                continue
            conflict = False
            for fa, fb in DIZHI_LIUCHONG_PAIRS:
                if (dz == fa and fb in used) or (dz == fb and fa in used):
                    conflict = True
                    break
            if not conflict:
                fillers.append(dz)
                used.add(dz)
                if len(fillers) == 4:
                    break

        if len(fillers) < 4:
            fillers = [dz for dz in all_dz if dz not in {a, b}][:4]

        lines = [
            make_line(1, a),
            make_line(2, b),
            make_line(3, fillers[0]),
            make_line(4, fillers[1]),
            make_line(5, fillers[2]),
            make_line(6, fillers[3]),
        ]
        result = detect_patterns(lines, "", "")
        pair_str = f"{a}{b}"
        if pair_str not in [p["pair"] for p in result["dizhi_liuchong"]]:
            failures.append(
                f"  ✗ 六冲 {pair_str} 未被检测到（actual={result['dizhi_liuchong']}）"
            )

    # 反例：全合无冲
    lines_no_chong = [
        make_line(1, "子"),
        make_line(2, "丑"),
        make_line(3, "寅"),
        make_line(4, "亥"),
        make_line(5, "卯"),
        make_line(6, "戌"),
    ]
    result = detect_patterns(lines_no_chong, "", "")
    if result["dizhi_liuchong"]:
        failures.append(
            f"  ✗ 六冲反例失败：全合不应有冲，实际 {result['dizhi_liuchong']}"
        )

    print(f"  六对六冲正例 + 全合反例，共 {6 + 1} 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 5：伏吟（fuyin_positions）
# ═══════════════════════════════════════════════════════════════
def test_fuyin(failures):
    print(f"\n=== 测试 5：伏吟（fuyin_positions）===")

    lines_fuyin = [
        make_line(1, "子", dong=True, bian_di_zhi="子"),
        make_line(2, "丑"),
        make_line(3, "寅"),
        make_line(4, "卯"),
        make_line(5, "辰"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_fuyin, "", "")
    if result["fuyin_positions"] != [1]:
        failures.append(
            f"  ✗ 伏吟检测错误：期望 [1]，实际 {result['fuyin_positions']}"
        )

    lines_no_fuyin = [
        make_line(1, "子", dong=True, bian_di_zhi="丑"),
        make_line(2, "寅"),
        make_line(3, "卯"),
        make_line(4, "辰"),
        make_line(5, "巳"),
        make_line(6, "午"),
    ]
    result = detect_patterns(lines_no_fuyin, "", "")
    if result["fuyin_positions"]:
        failures.append(
            f"  ✗ 伏吟反例失败：动变不同支不应有伏吟，实际 {result['fuyin_positions']}"
        )

    print(f"  动变同支正例 + 动变异支反例，共 2 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 6：反吟（fanyin_positions）
# ═══════════════════════════════════════════════════════════════
def test_fanyin(failures):
    print(f"\n=== 测试 6：反吟（fanyin_positions）===")

    lines_fanyin = [
        make_line(1, "子", dong=True, bian_di_zhi="午"),
        make_line(2, "丑"),
        make_line(3, "寅"),
        make_line(4, "卯"),
        make_line(5, "辰"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_fanyin, "", "")
    if result["fanyin_positions"] != [1]:
        failures.append(
            f"  ✗ 反吟检测错误：期望 [1]，实际 {result['fanyin_positions']}"
        )

    lines_no_fanyin = [
        make_line(1, "子", dong=True, bian_di_zhi="寅"),
        make_line(2, "丑"),
        make_line(3, "卯"),
        make_line(4, "辰"),
        make_line(5, "巳"),
        make_line(6, "午"),
    ]
    result = detect_patterns(lines_no_fanyin, "", "")
    if result["fanyin_positions"]:
        failures.append(
            f"  ✗ 反吟反例失败：动变相生不应有反吟，实际 {result['fanyin_positions']}"
        )

    print(f"  动变相冲正例 + 动变相生反例，共 2 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 7：独发（dufa）/ 独静（dujing）
# ═══════════════════════════════════════════════════════════════
def test_dufa_dujing(failures):
    print(f"\n=== 测试 7：独发（dufa）/ 独静（dujing）===")

    lines_dufa = [
        make_line(1, "子", dong=True),
        make_line(2, "丑"),
        make_line(3, "寅"),
        make_line(4, "卯"),
        make_line(5, "辰"),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_dufa, "", "")
    if not result["dufa"]:
        failures.append("  ✗ 独发检测错误：1 动期望 dufa=True")
    if result["dujing"]:
        failures.append("  ✗ 独发误判 dujing：1 动不应触发 dujing")

    lines_dujing = [
        make_line(1, "子", dong=True),
        make_line(2, "丑", dong=True),
        make_line(3, "寅", dong=True),
        make_line(4, "卯", dong=True),
        make_line(5, "辰", dong=True),
        make_line(6, "巳"),
    ]
    result = detect_patterns(lines_dujing, "", "")
    if not result["dujing"]:
        failures.append("  ✗ 独静检测错误：5 动期望 dujing=True")
    if result["dufa"]:
        failures.append("  ✗ 独静误判 dufa：5 动不应触发 dufa")

    for dong_count, label in [(0, "全静"), (2, "二动"), (3, "三动"), (6, "全动")]:
        lines = [make_line(i + 1, ["子", "丑", "寅", "卯", "辰", "巳"][i],
                           dong=(i < dong_count)) for i in range(6)]
        result = detect_patterns(lines, "", "")
        if dong_count == 1 and not result["dufa"]:
            failures.append(f"  ✗ {label}：期望 dufa=True")
        elif dong_count != 1 and result["dufa"]:
            failures.append(f"  ✗ {label}：dufa 应为 False")
        if dong_count == 5 and not result["dujing"]:
            failures.append(f"  ✗ {label}：期望 dujing=True")
        elif dong_count != 5 and result["dujing"]:
            failures.append(f"  ✗ {label}：dujing 应为 False")

    print(f"  独发正例 + 独静正例 + 4 个边界反例，共 6 用例")


# ═══════════════════════════════════════════════════════════════
#  测试 8：build_paipan_data 集成 — attr 拼接逻辑 + JSON patterns 字段
# ═══════════════════════════════════════════════════════════════
def test_build_paipan_attr_integration(failures):
    print(f"\n=== 测试 8：build_paipan_data attr 拼接集成 ===")

    from paipan import LiuYaoPaipan

    target_guas = {}
    for gua_key, entry in GUA64.items():
        attr = build_attr_from_gua_entry(entry)
        name = f"{entry[10]}-{entry[11]}"
        if "游魂" in (entry[9] or "") and "游魂" not in [t.get("tag") for t in target_guas.values()]:
            target_guas["游魂"] = {"key": gua_key, "name": name, "attr": attr, "tag": "游魂"}
        elif "归魂" in (entry[9] or "") and "归魂" not in [t.get("tag") for t in target_guas.values()]:
            target_guas["归魂"] = {"key": gua_key, "name": name, "attr": attr, "tag": "归魂"}
        elif "六合" in (entry[8] or "") and "六合" not in [t.get("tag") for t in target_guas.values()]:
            target_guas["六合"] = {"key": gua_key, "name": name, "attr": attr, "tag": "六合"}
        elif "六冲" in (entry[8] or "") and "六冲" not in [t.get("tag") for t in target_guas.values()]:
            target_guas["六冲"] = {"key": gua_key, "name": name, "attr": attr, "tag": "六冲"}
        if len(target_guas) >= 4:
            break

    if len(target_guas) < 4:
        failures.append(
            f"  ✗ 测试 8 准备失败：未找到 4 种代表卦（仅 {list(target_guas.keys())}）"
        )
        return

    for tag, info in target_guas.items():
        gua_key = info["key"]
        ygua = list(gua_key)
        try:
            data = LiuYaoPaipan.build_paipan_data(
                ygua=ygua,
                year=2026,
                month=7,
                day=17,
                hour=14,
                minute=30,
                subject="测试",
                intent="通用",
                seed=42,
            )
        except Exception as e:
            failures.append(f"  ✗ {tag} 卦 build_paipan_data 异常：{e}")
            continue

        patterns = data.get("patterns", {})
        for field in ("ben_you_hun", "ben_gui_hun",
                      "bian_you_hun", "bian_gui_hun"):
            if field not in patterns:
                failures.append(
                    f"  ✗ {tag} 卦 JSON patterns 缺字段：{field}"
                )

        expected = {
            "游魂": "ben_you_hun",
            "归魂": "ben_gui_hun",
            "六合": "ben_liuhe_gua",
            "六冲": "ben_liuchong_gua",
        }
        field = expected[tag]
        if not patterns.get(field):
            failures.append(
                f"  ✗ {tag} 卦（{info['name']}）期望 {field}=True，实际 False（attr={info['attr']!r}）"
            )

    print(f"  4 种代表卦（游魂/归魂/六合/六冲）build_paipan_data 集成，共 4 用例")


# ── 测试 9：游魂归魂规则校验（防 GUA64 第 10 列错标）──
# 规则定义（不依赖 GUA64 表标签）：
#   游魂卦 = 八宫第 7 卦，世爻 4 应爻 1
#   归魂卦 = 八宫第 8 卦，世爻 3 应爻 6
# 期望清单：从公开纳甲筮法表硬编码（(宫, 卦名) 二元组）

EXPECTED_YOU_HUN = [
    ("乾宫", "火地晋"), ("兑宫", "雷山小过"),
    ("离宫", "天水讼"), ("震宫", "泽风大过"),
    ("巽宫", "山雷颐"), ("坎宫", "地火明夷"),
    ("艮宫", "风泽中孚"), ("坤宫", "水天需"),
]
EXPECTED_GUI_HUN = [
    ("乾宫", "火天大有"), ("兑宫", "雷泽归妹"),
    ("离宫", "天火同人"), ("震宫", "泽雷随"),
    ("巽宫", "山风蛊"), ("坎宫", "地水师"),
    ("艮宫", "风山渐"), ("坤宫", "水地比"),
]


def test_you_gui_hun_rule_consistency(failures):
    """用'世应位置 + 宫名硬编码'反推校验 GUA64 表第 10 列标签无误标。

    防止 detect_patterns 第 285-288 行 `"游魂" in ben_attr` 子串匹配
    因 GUA64 表某行漏标/错标而静默失败。
    """
    case_count = 0
    you_hun_in_table = []   # [(gong, name, shi, ying, guastr), ...]
    gui_hun_in_table = []
    other_tag_in_table = []  # 第 10 列非空但既不是游魂也不是归魂

    for guastr, arr in GUA64.items():
        tag = arr[9] or ""
        gong = arr[10]
        name = arr[11]
        shi = arr[6]
        ying = arr[7]
        if "游魂" in tag:
            you_hun_in_table.append((gong, name, shi, ying, guastr))
        elif "归魂" in tag:
            gui_hun_in_table.append((gong, name, shi, ying, guastr))
        elif tag:
            other_tag_in_table.append((gong, name, tag, guastr))
        case_count += 1

    # 校验 1：数量必须是 8/8（八宫各 1 个）
    if len(you_hun_in_table) != 8:
        failures.append(
            f"  ✗ 游魂卦数量异常：期望 8 个，实际 {len(you_hun_in_table)} 个"
        )
    if len(gui_hun_in_table) != 8:
        failures.append(
            f"  ✗ 归魂卦数量异常：期望 8 个，实际 {len(gui_hun_in_table)} 个"
        )

    # 校验 2：(宫, 名) 与期望完全一致
    you_hun_actual_pairs = [(g, n) for g, n, s, y, k in you_hun_in_table]
    gui_hun_actual_pairs = [(g, n) for g, n, s, y, k in gui_hun_in_table]
    for g, n in EXPECTED_YOU_HUN:
        if (g, n) not in you_hun_actual_pairs:
            failures.append(
                f"  ✗ 游魂卦缺失：期望 {g}-{n}，GUA64 表未标'游魂卦'"
            )
    for g, n in EXPECTED_GUI_HUN:
        if (g, n) not in gui_hun_actual_pairs:
            failures.append(
                f"  ✗ 归魂卦缺失：期望 {g}-{n}，GUA64 表未标'归魂卦'"
            )
    for g, n in you_hun_actual_pairs:
        if (g, n) not in EXPECTED_YOU_HUN:
            failures.append(
                f"  ✗ 游魂卦误标：{g}-{n} 不在期望的 8 个游魂卦清单内"
            )
    for g, n in gui_hun_actual_pairs:
        if (g, n) not in EXPECTED_GUI_HUN:
            failures.append(
                f"  ✗ 归魂卦误标：{g}-{n} 不在期望的 8 个归魂卦清单内"
            )

    # 校验 3：游魂世爻 4 应爻 1；归魂世爻 3 应爻 6
    for g, n, s, y, k in you_hun_in_table:
        if s != 4 or y != 1:
            failures.append(
                f"  ✗ 游魂 {g}-{n} 世应位置错：世{s}应{y}（期望 世4应1）"
            )
    for g, n, s, y, k in gui_hun_in_table:
        if s != 3 or y != 6:
            failures.append(
                f"  ✗ 归魂 {g}-{n} 世应位置错：世{s}应{y}（期望 世3应6）"
            )

    # 校验 4：八宫各有 1 游魂 + 1 归魂（防同宫出现两个或缺失）
    you_hun_gongs = {g for g, n, s, y, k in you_hun_in_table}
    gui_hun_gongs = {g for g, n, s, y, k in gui_hun_in_table}
    all_gongs = {"乾宫", "兑宫", "离宫", "震宫",
                 "巽宫", "坎宫", "艮宫", "坤宫"}
    if you_hun_gongs != all_gongs:
        missing = all_gongs - you_hun_gongs
        failures.append(f"  ✗ 游魂卦宫位缺失：{missing}")
    if gui_hun_gongs != all_gongs:
        missing = all_gongs - gui_hun_gongs
        failures.append(f"  ✗ 归魂卦宫位缺失：{missing}")

    # 校验 5：第 10 列若有其他标签（既不是游魂也不是归魂）→ 报告
    for g, n, t, k in other_tag_in_table:
        failures.append(
            f"  ✗ GUA64[{k}] {g}-{n} 第 10 列有未知标签：{t!r}"
        )

    print(f"=== 测试 9：游魂归魂规则一致性（防 GUA64 表错标）===")
    print(f"  8 游魂 + 8 归魂 × (宫名 + 世应 + 数量) 校验，共 {case_count} 卦扫描")


def test_coin_edge_void(failures):
    """立币作废机制：同源同抽三态判定、退出信号、概率常量、可复现性。"""
    print("=== 测试 10：立币作废（CoinEdgeError 同源同抽三态）===")

    # 1. edge_prob=0 → 关闭立币，恒成卦且返回 6 位合法编码
    try:
        ygua = LiuYaoPaipan.generate_ygua(edge_prob=0.0, toss_rng=random.Random(1))
    except CoinEdgeError:
        failures.append("  ✗ edge_prob=0 时不应触发立币作废")
        ygua = None
    if ygua is not None:
        if len(ygua) != 6 or not all(c in "1234" for c in ygua):
            failures.append(f"  ✗ 正常成卦应返回 6 位 1-4 编码，实际：{ygua!r}")

    # 2. edge_prob=1.0 → 必抛 CoinEdgeError，且应在第 1 爻第 1 枚即中断
    try:
        LiuYaoPaipan.generate_ygua(edge_prob=1.0, toss_rng=random.Random(0))
        failures.append("  ✗ edge_prob=1.0 时应抛 CoinEdgeError，但未抛")
    except CoinEdgeError as e:
        if not (1 <= e.yao_pos <= 6):
            failures.append(f"  ✗ 立币爻位越界：{e.yao_pos}")
        if not (1 <= e.coin_index <= 3):
            failures.append(f"  ✗ 立币硬币序号越界：{e.coin_index}")
        if e.yao_pos != 1 or e.coin_index != 1:
            failures.append(
                f"  ✗ edge_prob=1.0 应在第1爻第1枚即中断，实际："
                f"爻{e.yao_pos} 枚{e.coin_index}"
            )

    # 3. 默认概率常量正确
    if abs(DEFAULT_EDGE_PROB - 1.0 / 6000.0) > 1e-12:
        failures.append(f"  ✗ DEFAULT_EDGE_PROB 应为 1/6000，实际：{DEFAULT_EDGE_PROB}")

    # 4. 同一随机源种子 → 立币结果可复现（立币与正反同源同抽）
    def void_of(seed):
        try:
            LiuYaoPaipan.generate_ygua(edge_prob=0.1, toss_rng=random.Random(seed))
            return None
        except CoinEdgeError as e:
            return (e.yao_pos, e.coin_index)

    if void_of(12345) != void_of(12345):
        failures.append("  ✗ 同一随机源种子下立币结果不一致")

    # 5. 同源同抽：立币关闭与开启共用同一份抽签，非立币爻象应保持一致
    #    （slots 只从最小若干格切走，其余格 v%2 与旧版逐位相同）
    a = LiuYaoPaipan.generate_ygua(edge_prob=0.0, toss_rng=random.Random(42))
    try:
        b = LiuYaoPaipan.generate_ygua(
            edge_prob=DEFAULT_EDGE_PROB, toss_rng=random.Random(42)
        )
        if a != b:
            failures.append(f"  ✗ 开启立币改变了非立币爻象：{a} vs {b}")
    except CoinEdgeError:
        pass  # 该种子恰好命中立币格，属正常作废

    # 6. 立币概率口径：0..9999 网格就近取整，默认约 2/10000
    slots = max(1, round(DEFAULT_EDGE_PROB * 10000))
    if slots != 2:
        failures.append(f"  ✗ 默认立币格数应为 2，实际：{slots}")

    print("  6 项断言（关闭/满概率/常量/可复现/同源同抽/概率口径）已执行")


def test_time_rng(failures):
    """时间随机源：独立性与分布健全性。"""
    print("=== 测试 11：时间随机源（make_time_rng 独立性/分布）===")

    samples = [make_time_rng().randint(0, 9999) for _ in range(500)]
    unique_ratio = len(set(samples)) / len(samples)
    if unique_ratio < 0.9:
        failures.append(f"  ✗ 时间随机源独立性可疑：500 次首抽唯一率仅 {unique_ratio:.2f}")
    else:
        print(f"  独立性：500 次首抽唯一率 {unique_ratio:.2f}")

    rng = make_time_rng()
    ones = sum(rng.randint(0, 9999) % 2 for _ in range(20000))
    ratio = ones / 20000
    if not (0.47 <= ratio <= 0.53):
        failures.append(f"  ✗ 时间随机源两态分布偏离：阳比例 {ratio:.3f}")
    else:
        print(f"  分布：20000 次阳比例 {ratio:.4f}")

    ygua = LiuYaoPaipan.generate_ygua(edge_prob=0, toss_rng=make_time_rng())
    if len(ygua) != 6 or not all(c in "1234" for c in ygua):
        failures.append(f"  ✗ 时间随机摇卦返回非法编码：{ygua!r}")


def test_zishi_block(failures):
    """子时不占机制：完整子时 23:00-00:59 判定、再占时刻、CLI 硬阻断与放行路径。"""
    print("=== 测试 12：子时不占（23:00-00:59 硬阻断 + 复盘/测试放行）===")

    # 1. 24 小时边界全检：仅 23 点（子初）与 0 点（子正）为子时
    for h in range(24):
        expected = h in (23, 0)
        actual = is_zishi(h)
        if actual != expected:
            failures.append(f"  ✗ is_zishi({h}) 期望 {expected}，实际 {actual}")

    # 2. 分段名称校验
    if zishi_subperiod(23) != "子初":
        failures.append(f"  ✗ zishi_subperiod(23) 期望 '子初'，实际 {zishi_subperiod(23)!r}")
    if zishi_subperiod(0) != "子正":
        failures.append(f"  ✗ zishi_subperiod(0) 期望 '子正'，实际 {zishi_subperiod(0)!r}")
    if zishi_subperiod(1) != "":
        failures.append(f"  ✗ zishi_subperiod(1) 期望 ''，实际 {zishi_subperiod(1)!r}")

    # 3. 丑时（01:00）再占时刻计算（含跨日、跨年、同日）
    next_cases = [
        ((2026, 12, 13, 23), "2026-12-14 01:00", "子初跨日"),
        ((2026, 12, 31, 23), "2027-01-01 01:00", "子初跨年"),
        ((2026, 12, 14, 0),  "2026-12-14 01:00", "子正同日"),
    ]
    for args_tuple, exp_next, label in next_cases:
        act_next = next_available_after_zishi(*args_tuple)
        if act_next != exp_next:
            failures.append(
                f"  ✗ next_available_after_zishi（{label}）期望 {exp_next!r}，实际 {act_next!r}"
            )

    err_obj = ZishiBlockedError(2026, 12, 13, 23, 45)
    if err_obj.subperiod != "子初" or err_obj.next_available_time != "2026-12-14 01:00":
        failures.append(
            f"  ✗ ZishiBlockedError 字段异常：subperiod={err_obj.subperiod!r}, "
            f"next_available_time={err_obj.next_available_time!r}"
        )

    # 4. CLI 集成测试：阻断 / 正常边界 / 手动放行 / --from-json / --allow-zishi / 孕产门禁优先
    paipan_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paipan.py")

    def run_cli(extra_args):
        cmd = [sys.executable, paipan_script] + extra_args
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        # 4a. 子初 23:15 自动起卦 → 退出码 4，不写 paipan_result.json，写 paipan_void.json
        dir_23 = os.path.join(tmpdir, "case_23")
        os.makedirs(dir_23)
        out_23 = os.path.join(dir_23, "paipan_result.json")
        r = run_cli([
            "--subject", "子初测试", "--intent", "通用",
            "--year", "2026", "--month", "12", "--day", "13",
            "--hour", "23", "--minute", "15",
            "--seed", "42", "--edge-prob", "0", "-o", out_23,
        ])
        if r.returncode != ZISHI_BLOCK_EXIT_CODE:
            failures.append(
                f"  ✗ 子初 23:15 自动起卦期望退出码 {ZISHI_BLOCK_EXIT_CODE}，实际 {r.returncode}"
            )
        if os.path.exists(out_23):
            failures.append("  ✗ 子初阻断时不应生成 paipan_result.json")
        void_23 = os.path.join(dir_23, "paipan_void.json")
        if not os.path.exists(void_23):
            failures.append("  ✗ 子初阻断时未生成 paipan_void.json")
        else:
            with open(void_23, "r", encoding="utf-8") as f:
                vp = json.load(f)
            if vp.get("void") is not True or vp.get("reason") != "zishi_blocked":
                failures.append(f"  ✗ 子初 paipan_void.json 标识错误：{vp}")
            if vp.get("subperiod") != "子初" or vp.get("next_available_time") != "2026-12-14 01:00":
                failures.append(f"  ✗ 子初 paipan_void.json 时间字段错误：{vp}")

        # 4b. 子正 00:45 自动起卦 → 退出码 4，subperiod=子正
        dir_00 = os.path.join(tmpdir, "case_00")
        os.makedirs(dir_00)
        out_00 = os.path.join(dir_00, "paipan_result.json")
        r = run_cli([
            "--subject", "子正测试", "--intent", "通用",
            "--year", "2026", "--month", "12", "--day", "14",
            "--hour", "0", "--minute", "45",
            "--seed", "42", "--edge-prob", "0", "-o", out_00,
        ])
        if r.returncode != ZISHI_BLOCK_EXIT_CODE:
            failures.append(
                f"  ✗ 子正 00:45 自动起卦期望退出码 {ZISHI_BLOCK_EXIT_CODE}，实际 {r.returncode}"
            )
        void_00 = os.path.join(dir_00, "paipan_void.json")
        if not os.path.exists(void_00):
            failures.append("  ✗ 子正阻断时未生成 paipan_void.json")
        else:
            with open(void_00, "r", encoding="utf-8") as f:
                vp0 = json.load(f)
            if vp0.get("subperiod") != "子正" or vp0.get("next_available_time") != "2026-12-14 01:00":
                failures.append(f"  ✗ 子正 paipan_void.json 时间字段错误：{vp0}")

        # 4c. 非子时边界（22:59 亥时、01:00 丑时）→ 正常放行（退出码 0）
        for h, m, tag in [(22, 59, "亥时22:59"), (1, 0, "丑时01:00")]:
            out_ok = os.path.join(tmpdir, f"ok_{h}_{m}.json")
            r = run_cli([
                "--subject", f"{tag}测试", "--intent", "通用",
                "--year", "2026", "--month", "12", "--day", "14",
                "--hour", str(h), "--minute", str(m),
                "--seed", "42", "--edge-prob", "0", "-o", out_ok,
            ])
            if r.returncode != 0 or not os.path.exists(out_ok):
                failures.append(f"  ✗ {tag} 应正常起卦（退出码 0），实际退出码 {r.returncode}")

        # 4d. 手动排盘 --yao / --gua-name 在子时放行
        out_yao = os.path.join(tmpdir, "manual_yao.json")
        r = run_cli([
            "--subject", "手动yao子时复盘", "--intent", "通用",
            "--yao", "111111", "--year", "2026", "--month", "12", "--day", "13",
            "--hour", "23", "--minute", "30", "-o", out_yao,
        ])
        if r.returncode != 0 or not os.path.exists(out_yao):
            failures.append(f"  ✗ 子时 --yao 手动排盘应放行，实际退出码 {r.returncode}")

        out_gua = os.path.join(tmpdir, "manual_gua.json")
        r = run_cli([
            "--subject", "手动gua-name子时复盘", "--intent", "通用",
            "--gua-name", "火地晋", "--dong-yao", "3",
            "--year", "2026", "--month", "12", "--day", "14",
            "--hour", "0", "--minute", "10", "-o", out_gua,
        ])
        if r.returncode != 0 or not os.path.exists(out_gua):
            failures.append(f"  ✗ 子时 --gua-name 手动排盘应放行，实际退出码 {r.returncode}")

        # 4e. --from-json 在子时放行
        out_imp = os.path.join(tmpdir, "import_zishi.json")
        r = run_cli([
            "--subject", "导入子时复盘", "--intent", "通用",
            "--from-json", out_yao,
            "--year", "2026", "--month", "12", "--day", "13",
            "--hour", "23", "--minute", "50", "-o", out_imp,
        ])
        if r.returncode != 0 or not os.path.exists(out_imp):
            failures.append(f"  ✗ 子时 --from-json 导入模式应放行，实际退出码 {r.returncode}")

        # 4f. 显式 --allow-zishi 在子初和子正均放行
        for h, tag in [(23, "子初"), (0, "子正")]:
            out_allow = os.path.join(tmpdir, f"allow_{h}.json")
            r = run_cli([
                "--subject", f"显式放行{tag}", "--intent", "通用",
                "--year", "2026", "--month", "12", "--day", "14",
                "--hour", str(h), "--minute", "20",
                "--seed", "42", "--edge-prob", "0", "--allow-zishi", "-o", out_allow,
            ])
            if r.returncode != 0 or not os.path.exists(out_allow):
                failures.append(f"  ✗ {tag} --allow-zishi 显式放行失败，退出码 {r.returncode}")

        # 4g. frv 孕产门禁在子时仍优先返回退出码 2
        r = run_cli([
            "--subject", "怀孕能不能顺利", "--intent", "通用",
            "--year", "2026", "--month", "12", "--day", "13",
            "--hour", "23", "--minute", "15",
        ])
        if r.returncode != 2:
            failures.append(f"  ✗ frv 孕产拦截在子时应优先返回退出码 2，实际 {r.returncode}")

    print("  24 小时边界 + 分段/跨日跨年丑时时刻 + CLI 退出码 4 阻断、4 类放行路径与孕产门禁优先已执行")


def test_an_dong_activation(failures):
    """暗动可激活三合/三会局（并排除月破+日冲=日破，仅限日空冲空）。"""
    print("\n=== 测试 13：暗动激活三合/三会 ===")

    lines_sanhe = [
        make_line(1, "亥"),
        make_line(2, "卯"),
        make_line(3, "未"),
        make_line(4, "子"),
        make_line(5, "丑"),
        make_line(6, "巳"),
    ]
    r1 = detect_patterns(lines_sanhe, "", "", month_branch="寅", ri_chen="酉")
    if not r1["sanhe_ju"] or r1["sanhe_ju"][0]["status"] != "成局" or "暗动激活2" not in r1["sanhe_ju"][0]["activation"]:
        failures.append(f"  ✗ 暗动激活三合局失败：{r1['sanhe_ju']}")
    if r1["sanhe_ju"] and r1["sanhe_ju"][0].get("an_dong_positions") != [2]:
        failures.append(f"  ✗ an_dong_positions 应为 [2]：{r1['sanhe_ju']}")

    lines_sanhui = [
        make_line(1, "寅"),
        make_line(2, "卯"),
        make_line(3, "辰"),
        make_line(4, "午"),
        make_line(5, "未"),
        make_line(6, "巳"),
    ]
    r2 = detect_patterns(lines_sanhui, "", "", month_branch="丑", ri_chen="酉")
    if not r2["sanhui_ju"] or r2["sanhui_ju"][0]["status"] != "三会之势":
        failures.append(f"  ✗ 休囚日破不应暗动激活三会：{r2['sanhui_ju']}")

    lines_sanhui_kong = [
        make_line(1, "寅"),
        make_line(2, "卯", kong_wang="日空"),
        make_line(3, "辰"),
        make_line(4, "午"),
        make_line(5, "未"),
        make_line(6, "巳"),
    ]
    r3 = detect_patterns(lines_sanhui_kong, "", "", month_branch="丑", ri_chen="酉")
    if not r3["sanhui_ju"] or r3["sanhui_ju"][0]["status"] != "成局" or "暗动激活2" not in r3["sanhui_ju"][0]["activation"]:
        failures.append(f"  ✗ 旬空逢日冲暗动激活三会失败：{r3['sanhui_ju']}")

    r4 = detect_patterns(lines_sanhe, "", "", month_branch="酉", ri_chen="酉")
    if r4["sanhe_ju"] and r4["sanhe_ju"][0].get("an_dong_positions"):
        failures.append(f"  ✗ 月破再逢日冲应为日破，不应计入暗动：{r4['sanhe_ju']}")

    print("  三合暗动激活 + 三会旬空暗动激活 + 休囚/月破日破反例，共 4 用例")


def main():
    failures = []

    test_gua64_table(failures)
    test_gua64_correctness(failures)
    test_sanhui_ju(failures)
    test_sanhe_ju(failures)
    test_dizhi_liuhe(failures)
    test_dizhi_liuchong(failures)
    test_fuyin(failures)
    test_fanyin(failures)
    test_dufa_dujing(failures)
    test_build_paipan_attr_integration(failures)
    test_you_gui_hun_rule_consistency(failures)
    test_coin_edge_void(failures)
    test_time_rng(failures)
    test_zishi_block(failures)
    test_an_dong_activation(failures)

    if failures:
        print(f"\n❌ 失败 {len(failures)} 项:")
        for f in failures:
            print(f)
        sys.exit(1)
    else:
        print(f"\n✅ 全部 15 类测试通过。")
        sys.exit(0)


if __name__ == "__main__":
    main()
