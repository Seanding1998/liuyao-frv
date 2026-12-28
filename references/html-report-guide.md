# HTML 报告生成指南

> 对应主 Skill 第九步：生成 HTML 可交付报告。第八步校验通过后执行。
> **脚本版本**：v2.0.17 — 卦变回头克分级定界与三合半合变爻补字候选提示（响应 #3 / #4）+ 保留 `v2.0.16` 规则校准（暗动激活三合/三会、静合静虚合、贪生忘克护栏）+ 精装古籍矿物设色排版、离线 64 卦《周易》卦爻辞、`gua_plain` 自动切片与 `--lookup-gua`。

---

## 一、生成方式（脚本优先）

### 1.1 首选：Python 脚本生成（省 tokens）

第八步校验通过后，**不在对话中输出完整 HTML**。改为：

1. AI 将前八步输出整理为结构化 JSON（见第二节 schema）
2. JSON 写入临时文件 `liuyao-data.json`
3. 调用本地脚本：
   ```
   python <skill_dir>/scripts/generate_report.py --input liuyao-data.json --output liuyao-report.html
   ```
4. 脚本内嵌 HTML 模板 + CSS，自动渲染输出

### 1.2 回退：手动 HTML 生成

仅当本地 Python 不可用时，AI 按第三节的 CSS 模板手动拼接完整 HTML。此时会消耗较多 tokens，仅作紧急回退。

### 1.3 生成时机

- **第八步校验通过后**，立即执行第九步
- 若校验未通过，**禁止生成**，必须先修正

### 1.4 对外交付措辞规则（v2.0.7 · 铁律 18 的执行细则）

HTML 报告有**两层读者**，措辞必须分开：

| 层 | 读者 | 放什么 | 样式 |
|----|------|--------|------|
| **可读区** | 问卦人 | 卦理、取象、旺衰、动变、应期、断语、给问卦人的建议；专业术语 + 首次出现处白话注 | 正文 + 「📜 解卦过程全文」附录 |
| **技术留痕区** | 复核者/开发者 | 参考资料加载清单、门禁与自检痕迹、独立审查报告全文（A/B/C/D 项、P 编号、修正记录）、打分推算 | `<details class="tech-trail">`，**默认收起** |

**内部留痕写法**（写在步骤 md 里，脚本自动抽取折叠）：

```markdown
<!-- LIUYAO-INTERNAL:BEGIN -->
【第X步·输出】
- 本步已加载 references 清单（含关键句摘录，证明已真读）：
  - `xxx.md` 第N节：「摘录」
<!-- LIUYAO-INTERNAL:END -->
```

**可读区禁用词**（`--validate` 会扫描并报错阻断）：

- 流程门禁类：门禁／软门禁、准入条件、强制加载／强制输出、检查点、预读、路由表、Tier A~E、升降级、十项深断
- 审计留痕类：本步已加载 references 清单、证明已真读、假合规、落盘、回退、单轮审查（制）、审查 P1~P12、修正记录、A/B/C/D 项、判据、主流程／审查智能体
- 内部标识类：铁律 N／原则 N／技法 N 的编号、版本号 `vX.Y.Z`、`SKILL.md`／`references/*.md` 等文件名、JSON 字段名（`fu_shen`／`patterns`／`ben_liuchong_gua`…）、`步骤N-*.md`／`第 3.5 步`、脚本路径与命令行、本机绝对路径
- 量化记号：`+1`／`-1` 等打分

**可读区必须保留**：用神／世应／旬空／月破／入墓／三合／六冲／伏神／六神兽／应期／旺相休囚死／十二长生等专业词——它们是断语本身；首次出现处补一句白话。

**承载因果链的字段名要翻译，不要直接删**：

| 内部写法 | 人话改写 |
|----------|----------|
| `fu_shen` 非空 → 触发条件成立 | 用神爻下伏有妻财卯木，故另补一条伏神旁注 |
| `patterns.ben_liuchong_gua`=false | 本卦不是六冲卦 |
| 依原则10「三合为大」 | 依古法「三合为大」（引文保留，编号去掉） |
| 命中软门禁 A，已反问 | 你已指定三个候选日，属短期事项，本次按「一年以内」断，不再追问 |

**生成器行为**（`scripts/generate_report.py`）：

1. 抽取所有 `LIUYAO-INTERNAL` 分隔区 → 折叠进「🔧 技术留痕」（内容不丢）
2. 兼容旧稿：references 清单块、`【第X步·输出】` 脚手架标记、行内流程语（含 `.md` 文件名、JSON 字段名、审查编号等）逐从句剥离 → 同样进技术留痕
3. 打分记号转自然语言（`休（-1）` → `休`）
4. 清洗后仍有残留 → stdout/stderr 警告；`--validate` 直接报错阻断
5. `md_full.step8` 等审查类键**只进技术留痕**；`step0~step7` + `step3_fu` 进「📜 解卦过程全文」附录

**交付前复检工具**（对已生成的 HTML 复检，与 `--validate` 互补）：

```bash
python <skill_dir>/scripts/check_report_language.py "{卦例目录}/liuyao-report.html"
```

- 判定口径与 `generate_report.py` 的 `INTERNAL_TOKEN_RE` **同源**（脚本直接 import），不另立黑名单
- 只扫「读者实际看到的文字」（自动剥掉 `<script>`／`<style>`／标签／注释，再解 HTML 实体），不会把 `class=`、`display =` 这类属性误判成黑话
- 退出码 0 = 可读区干净；1 = 有残留并打印命中上下文；报告缺少技术留痕区或该区未默认收起也会提示

---

## 二、JSON 数据 Schema

> ⛔ 传给 Python 脚本的 JSON 必须包含以下三个顶层域。字段名固定，不得随意增删。

### 2.1 顶层结构

```json
{
  "meta": { ... },    // 卦象元数据
  "yao": [ ... ],     // 六爻数组（6→1 爻序无关，脚本自动排序）
  "steps": {          // 前八步分析输出
    "step1": { ... },
    "step2": { ... },
    "step3": { ... },
    "step4": { ... },
    "step5": { ... },
    "step6": { ... },
    "step7": { ... },
    "step8": { ... }
  },
  "md_full": {        // v1.8.1+ 解卦过程全文附录（必填）
    "step0": "步骤0 md 全文",   // step0 可选，其余必填
    "step1": "步骤1 md 全文",
    "...": "...",
    "step7": "步骤7 md 全文"
  }
}
```

### 2.1b `md_full` 字段（v1.8.1 新增 · 必填）

> 🚨 **全文保真铁则**：`md_full` 必须**逐字**承载 `步骤N-*.md` 文件的完整原文——以文件读取内容为准，**禁止总结、压缩、改写、删节**。它是 HTML 报告「📜 解卦过程全文」附录板块的数据源，也是第八步之后唯一保留完整分析过程的展示位（`steps` 各字段为板块摘要展示用，`md_full` 为逐字全文）。

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| step0 | string | 可选 | `步骤0-自动排盘.md` 全文 |
| step1 | string | **必填** | `步骤1-审题取用神.md` 全文（≥50 字符） |
| step2 | string | **必填** | `步骤2-判定旺衰.md` 全文（≥50 字符） |
| step3 | string | **必填** | `步骤3-追踪动变.md` 全文（≥50 字符） |
| step3_fu | string | 可选 | `步骤3附-伏神旁注.md` 全文（有则填，进附录） |
| step4 | string | **必填** | `步骤4-世应关系.md` 全文（≥50 字符） |
| step5 | string | **必填** | `步骤5-六神兽取象.md` 全文（≥50 字符） |
| step6 | string | **必填** | `步骤6-应期推断.md` 全文（≥50 字符） |
| step7 | string | **必填** | `步骤7-综合断语.md` 全文（≥200 字符） |
| step8 | string | 可选 | `步骤8-断后校验.md` 全文；**只进「🔧 技术留痕」**，不进正文与附录 |

> ⛔ 组装方式：读取 `{卦例目录}/步骤N-*.md` 文件内容，原样填入。不得凭记忆重写。`--validate` 会检查长度下限与占位签名——低于下限=被压缩，直接报错阻断。
> 🔒 v2.0.7：正文里的 `<!-- LIUYAO-INTERNAL:BEGIN -->`…`<!-- LIUYAO-INTERNAL:END -->` 分隔区由生成器自动抽出折叠，**原文照填即可，不要为了让报告干净而改写 md**——改写反而会破坏留痕与「逐字保真」校验。

### 2.2 `meta` 字段

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| date | string | ✅ | 公历日期时间，如 "2026-05-21 13:54" |
| lunar | string | ✅ | 农历日期，如 "二〇二六年四月初五" |
| question | string | ✅ | 所问之事原文 |
| intent | string | ✅ | 意图类别 |
| ben_gua | string | ✅ | 本卦名，如 "巽为风" |
| bian_gua | string |   | 变卦名，如 "山风蛊" |
| yue_jian | string | ✅ | 月建地支，如 "巳" |
| ri_chen | string | ✅ | 日辰地支，如 "未" |
| kong_wang | string | ✅ | **日空**（日柱旬空地支），如 "寅卯"；🈳 与月空分开填写，**禁止合并成"日空寅卯, 月空巳午"** |
| yue_kong | string | ✅ | **月空**（月柱旬空地支），如 "辰巳"；🚨 **月柱必有旬空，不得省略**——最多与日空相同（日月同旬），也须单独填写（v1.7.2：HTML 信息条「日空」「月空」分开展示） |
| ganzhi | object | 可选 | 四柱干支 `{"year":"丙午","month":"庚子","day":"戊辰","hour":"癸丑"}`；缺失时生成器自动尝试读取输出目录同级的 `paipan_result.json` |
| edition | string | ✅ | **套餐版本标识**（v1.7.3）：frv 固定「免费基础版」；HTML 标题下套餐徽章据此渲染，禁止填错 |

### 2.3 `yao` 数组

每爻一个对象，字段：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| pos | int | ✅ | 爻位 1-6 |
| liu_qin | string | ✅ | 六亲 |
| di_zhi | string | ✅ | 地支 |
| wu_xing | string | ✅ | 五行：金/木/水/火/土 |
| shi_ying | string\|null | | "世" / "应" / null |
| liu_shou | string | ✅ | 六神兽 |
| dong | bool | ✅ | 是否发动 |
| bian_di_zhi | string\|null | | 变爻地支（无则 null） |
| bian_liu_qin | string\|null | | 变爻六亲（无则 null） |

| ben_yin_yang | string | | "阳" / "阴"，本卦该爻阴阳（显示卦符用，无则跳过） |
| bian_yin_yang | string\|null | | 变卦该爻阴阳（仅动爻，无则 null） |
| special_tags | string[] | | 特殊标记，如 ["旬空", "月破"]，无则 [] |
| fu_shen | object\|null | | 伏神 { liu_qin, di_zhi, wu_xing }，无则 null |

### 2.4 `steps` 各步字段

**step1**（审题取用神）：
| 字段 | 类型 | 说明 |
|------|------|------|
| intent | string | 意图类别 |
| zhu_yong_shen | string | 主用神六亲 |
| fu_zhu_yong_shen | string | 辅助用神 |
| appearance | string | "明现于X爻" / "不现于卦面" / "明现但旬空" |
| note | string\|null | 补充说明 |

**step2**（用神旺衰）：
| 字段 | 类型 | 说明 |
|------|------|------|
| yong_shen_location | string | "X爻 六亲 地支" |
| yue_jian | string | 月建关系 + 分值 |
| ri_chen | string | 日辰关系 + 分值 |
| special | string | 特殊状态 |
| verdict | string | 旺相有力/中和可用/休囚无力/空破无用 |

**step3**（动变路径）：
| 字段 | 类型 | 说明 |
|------|------|------|
| dong_count | int | 动爻数量，0=静卦 |
| dong_yao | array | 动爻列表（可为空） |
| dong_yao[].pos | int | 爻位 |
| dong_yao[].liu_qin | string | 六亲 |
| dong_yao[].di_zhi | string | 地支 |
| dong_yao[].bian_di_zhi | string | 变爻地支 |
| dong_yao[].bian_liu_qin | string | 变爻六亲 |
| dong_yao[].role | string | 原神/忌神/兄弟/泄气/财源 |
| dong_yao[].change_type | string | 回头克/回头生/化进/化退/化空/化破... |
| dong_yao[].effect | string | 对用神的影响描述 |
| chain | string | 关键生克链条 |
| pattern | string | 特殊格局深断文本（铁律11十项深断：来源/类型/参与者/角色归属/合冲成局产物/力量状态/对用神/对世应/应期/结果）。HTML「特殊格局」板块优先展示此字段；自动检测摘要仅为兜底。禁止只写「合则牵缠」「冲则变动」等套话。每个格局最终断语用 `**...**` 标出 1 处重点，HTML 会渲染为加粗 |

**step4**（世应关系）：
| 字段 | 类型 | 说明 |
|------|------|------|
| shi | string | "X爻 六亲 地支" |
| ying | string | "X爻 六亲 地支" |
| relation | string | "世X应" |
| yong_shi_ying | string | 用神与世应关系 |
| xing_hai | string | 刑害检测结果 |

**step5**（六神兽取象）：
| 字段 | 类型 | 说明 |
|------|------|------|
| yong_shen_shou | string | 用神所临六神兽 |
| yong_shen_shou_xiang | string | 吉凶象 + 含义 |
| dong_yao_shou | string | 动爻所临六神兽 |
| dong_yao_shou_xiang | string | 吉凶象 + 含义 |

**step6**（应期推断）：
| 字段 | 类型 | 说明 |
|------|------|------|
| matched_rule | string | 命中法则 |
| window | string | 综合时间窗口，只写总览，不替代 layers |
| unit | string | 日/月/年 |
| detail | string | 依据推算；须按 `yingqi-faze.md` 场景应期角色分层表覆盖当前 intent 的主用神本体、辅助条件、风险爻，不能平铺月份。官运/跳槽须分官鬼职位、父母 offer/合同、妻财待遇；其他 intent 同理 |
| layers | object | **必填**。结构化三层排序：`{"main": "...", "auxiliary": "...", "risk": "..."}`。main 写主应期，auxiliary 写流程/条件节点，risk 写阻力/破局/反复窗口；三项均不可空 |

**step7**（综合断语）：
| 字段 | 类型 | 说明 |
|------|------|------|
| qualitative | string | 一句话定性 |
| basis | string | 核心依据 |
| final_verdict | string | 综合断语**全文**（🚨 必须完整承载步骤7 md 的断语部分全文，禁止摘要化压缩；HTML 以 pre-wrap 完整展示） |
| trend | string | 趋势推演（对应 md 趋势段落全文，2-4句） |
| action_advice | string | 行动建议/避坑指南（对应 md 建议段落全文） |

**step8**（校验报告）：
| 字段 | 类型 | 说明 |
|------|------|------|
| integrity | string | 步骤完整性 |
| cross_check | string | 交叉验证结论 |
| principles | string | 16条原则检查 |
| final | string | 最终校验结论 |

### 2.5 `paipan_result.json` → `liuyao-data.json` 字段转换（必读）

> ⛔ `paipan_result.json`（第零步脚本直出，**扁平格式**）与 `liuyao-data.json`（本步 schema，**meta/yao/steps/md_full 四域**）**结构不同**，**没有**自动桥——SQL 那样的映射必须由 Agent 手工完成。直接把 `paipan_result.json` 传给 `generate_report.py` 会触发脚本的扁平格式自动适配，填入「未做解卦分析」占位文本，产出只有盘面、没有解卦内容的空报告（`--validate` 会拦截）。

逐字段转换规则：

| `paipan_result.json`（源） | `liuyao-data.json`（目标） | 转换动作 |
|------|------|------|
| `date`（对象 `{year,month,day,hour,minute}`） | `meta.date`（string） | 拼为 `"YYYY-MM-DD HH:MM"`（如 `"2026-05-21 13:54"`） |
| `lunar`（string） | `meta.lunar` | 直取 |
| `question` / `intent` | `meta.question` / `meta.intent` | 直取 |
| `ben_gua` / `bian_gua`（**纯卦名**，无宫位前缀） | `meta.ben_gua` / `meta.bian_gua` | 直取；无变卦填 `null` |
| `month_branch` | `meta.yue_jian` | 直取 |
| `ri_chen` | `meta.ri_chen` | 直取 |
| `kong_wang`（**list** `["午","未"]`） | `meta.kong_wang`（string，**日空**） | `"".join(...)` → `"午未"`；**只放日空** |
| `yue_xunkong`（**list**） | `meta.yue_kong`（string，**月空**） | `"".join(...)`；**与日空分开字段，禁止合并成"日空X, 月空Y"** |
| `ganzhi`（**object**） | `meta.ganzhi`（可选） | 直取；若省略，生成器自动回退读取同目录 `paipan_result.json` |
| （固定值） | `meta.edition` | frv 固定填 `"免费基础版"` |
| `lines[*].kong_wang`（`""`/`"日空"`/`"月空"`/`"日空月空"`） | `yao[*].special_tags`（string[]） | 含「日空」→ 加 `"日空"`；含「月空」→ 加 `"月空"`；标记为旬空但无日/月限定 → 加 `"旬空"`；无则 `[]`。月破等其它标记同样并入本数组 |
| `lines[*]` 各字段 | `yao[*]` | `pos`/`liu_qin`/`di_zhi`/`wu_xing`/`shi_ying`/`liu_shou`/`dong` 直取；`bian_yao.{di_zhi,liu_qin}` → `bian_di_zhi`/`bian_liu_qin`；`fu_shen` 直取 |
| `shensha` | （frv 不使用） | frv 免费版第五步无神煞取象，**无需**转换，HTML 神煞板块自动省略 |

> 📌 其余 `steps.step1~step8` 与 `md_full` 全部来自 `步骤N-*.md` 的解卦输出，与排盘 JSON 无关，需按 2.4 / 2.1b 手工组装。

---

## 三、回退方案：手动 HTML 模板

> ⛔ 仅当 Python 不可用时使用。结构必须遵循以下规范。**不得**增删板块，**不得**改变顺序。样式可微调但必须保持整体风格。

### 2.1 整体结构

```
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>六爻卦象报告 — [本卦名]变[变卦名]</title>
  <style>/* 内联 CSS，见第三节 */</style>
</head>
<body>
  <div class="container">
    <!-- 1. 标题区 -->
    <!-- 2. 卦象信息条 -->
    <!-- 3. 卦象盘面 -->
    <!-- 3b. 爻象详表 -->
    <!-- 3b2. 旺相休囚死（v1.8.0：五行之气月令流转） -->
    <!-- 3c. 特殊格局 -->
    <!-- 3d. 神煞 -->
    <!-- 4. 定性总览 -->
    <!-- 5. 用神分析 -->
    <!-- 6. 动变解析 -->
    <!-- 7. 世应关系 -->
    <!-- 8. 六神兽提点 -->
    <!-- 9. 应期推断 -->
    <!-- 10. 综合断语 -->
    <!-- 11. 解卦过程全文（v1.8.1+：md_full 附录，可选项——有 md_full 数据时渲染，样式用 pre-wrap 段落块；无数据可省略） -->
    <!-- 12. 校验印记 -->
  </div>
</body>
</html>
```

### 2.2 各板块内容规范

**板块 1 — 标题区**：
```html
<header class="report-header">
  <h1>六爻卦象报告</h1>
  <p class="subtitle">本卦《[本卦名]》　变卦《[变卦名]》</p>
  <p class="question">所问：[question]</p>
  <p class="date">占卦时间：[公历日期时间]　农历[农历日期]</p>
</header>
```

**板块 2 — 卦象信息条**：
```html
<div class="info-bar">
  <div class="info-item"><span class="label">本卦</span><span class="value">[本卦名]</span></div>
  <div class="info-item"><span class="label">变卦</span><span class="value">[变卦名]</span></div>
  <div class="info-item"><span class="label">月建</span><span class="value">[月建地支]</span></div>
  <div class="info-item"><span class="label">日辰</span><span class="value">[日辰地支]</span></div>
  <div class="info-item"><span class="label">旬空</span><span class="value">[旬空地支]</span></div>
</div>
```

**板块 3 — 卦象盘面**：

用表格展示六爻，从六爻（上）到初爻（下）排列。动爻用 `class="dong"` 标记，变爻显示在旁边。

```html
<h2>卦象盘面</h2>
<table class="yao-table">
  <thead>
    <tr><th>爻位</th><th>六亲</th><th>地支</th><th>五行</th><th>世应</th><th>六神兽</th><th>动变</th></tr>
  </thead>
  <tbody>
    <!-- 六爻 → 初爻，从上到下 -->
    <tr class="[dong? 'dong' : '']">
      <td>[X爻]</td>
      <td>[六亲]</td>
      <td>[地支]</td>
      <td class="wx-[五行]">[五行]</td>
      <td>[世/应/—]</td>
      <td>[六神兽]</td>
      <td>[发动显示：如 '○ → 父母子水' / 静爻显示 '—']</td>
    </tr>
    <!-- ... -->
  </tbody>
</table>
```

**板块 3b2 — 旺相休囚死**（v1.8.0 新增，位于爻象详表之后、特殊格局之前）：

按**旺相休囚死（能量从高到低）**顺序展示五行之气在当前月令下的流转。数据由脚本从 `meta.yue_jian`（月建）自动推导，**AI 无需在 JSON 中新增任何字段**。

- 规则（`wuxing-shengke.md` 第七节）：当令者旺，令生者相，生令者休，克令者囚，令克者死。
- 月令五档：寅卯→木旺、巳午→火旺、申酉→金旺、亥子→水旺、辰戌丑未→土旺。例：申月→金旺 水相 土休 火囚 木死（按此能量序从左到右排列）。
- 五行字色（低饱和，统一浅宣纸背景，卡片内五行名与状态左右并排）：木·青 `wxs-mu`、火·红 `wxs-huo`、土·黄褐 `wxs-tu`、金·白（深色描边保证浅底可见）`wxs-jin`、水·黑 `wxs-shui`。

```html
<h2>旺相休囚死</h2>
<p class="wxs-sub">[申]月[金]当令 · 当令者旺，令生者相，生令者休，克令者囚，令克者死</p>
<div class="wxs-row">
  <div class="wxs-card wxs-jin"><span class="wxs-name">金</span><span class="wxs-state">旺</span></div>
  <div class="wxs-card wxs-shui"><span class="wxs-name">水</span><span class="wxs-state">相</span></div>
  <div class="wxs-card wxs-tu"><span class="wxs-name">土</span><span class="wxs-state">休</span></div>
  <div class="wxs-card wxs-huo"><span class="wxs-name">火</span><span class="wxs-state">囚</span></div>
  <div class="wxs-card wxs-mu"><span class="wxs-name">木</span><span class="wxs-state">死</span></div>
</div>
```

**板块 4 — 定性总览**：
```html
<h2>定性总览</h2>
<div class="verdict-box [吉/凶/平]">
  <p class="verdict">[第七步开头的一句话定性]</p>
  <p class="verdict-detail">[核心依据，1-2句]</p>
</div>
```

**板块 5 — 用神分析**：
```html
<h2>用神分析</h2>
<p><strong>主用神：</strong>[六亲][地支]，在[爻位]爻，五行属[五行]</p>
<p><strong>月建：</strong>[旺/相/死/休/囚]（[分值]）　<strong>日辰：</strong>[生/克/比和/冲]（[分值]）</p>
<p><strong>特殊状态：</strong>[旬空/月破/入墓/无]</p>
<p><strong>综合判定：</strong><span class="wangshuai-[旺相有力/中和可用/休囚无力/空破无用]">[旺衰结论]</span></p>
<p><strong>辅助用神：</strong>[六亲][地支]，[补充说明]</p>
```

**板块 6 — 动变解析**：
```html
<h2>动变解析</h2>
<!-- 静卦时显示"本卦为静卦，无动变" -->
<div class="dong-yao-card">
  <h3>[X爻] [六亲][地支] 发动</h3>
  <p><strong>化为：</strong>[六亲][地支]</p>
  <p><strong>角色：</strong>[原神/忌神/兄弟/泄气/财源]</p>
  <p><strong>变化性质：</strong>[回头生/回头克/化进/化退/化空/化破/化墓/化绝...]</p>
  <p><strong>影响：</strong>[对用神的影响，2-3句]</p>
</div>
<p><strong>关键生克链条：</strong>[链路]</p>
<p><strong>特殊格局：</strong>[六冲/六合/归魂/独发...]</p>
```

**板块 7 — 世应关系**：
```html
<h2>世应关系</h2>
<p><strong>世爻：</strong>[爻位] [六亲][地支]（[六神兽]，旬空：[是/否]）</p>
<p><strong>应爻：</strong>[爻位] [六亲][地支]（[六神兽]，旬空：[是/否]）</p>
<p><strong>关系：</strong>世[X]应 → [含义]</p>
<p><strong>用神与世应：</strong>[持世/临应/生世/克世...]</p>
```

**板块 8 — 六神兽提点**：
```html
<h2>六神兽提点</h2>
<ul>
  <li>用神临[六神兽]：[吉象/凶象]，[含义]</li>
  <li>动爻临[六神兽]：[吉象/凶象]，[含义]</li>
</ul>
<p class="note">六神兽不单独断吉凶，仅供修饰参考。</p>
```

**板块 9 — 应期推断**：
```html
<h2>应期推断</h2>
<p><strong>匹配法则：</strong>[第X条法则]</p>
<p><strong>综合窗口：</strong>[时间窗口]</p>
<p><strong>依据：</strong>[法则 + 地支推算]</p>
<div class="step-full yingqi-layers">
  <p><strong>主应期：</strong>[直接落到所问之事]</p>
  <p><strong>辅助节点：</strong>[流程/条件]</p>
  <p><strong>风险窗口：</strong>[阻力/破局/反复]</p>
</div>
```

**板块 10 — 综合断语**：
```html
<h2>综合断语</h2>
<div class="final-verdict">
  [第七步的综合断语全文，保留分段]
</div>
```

**板块 11 — 校验印记**：
```html
<footer class="report-footer">
  <p class="verify-stamp">✅ 八步校验通过</p>
  <p class="generate-time">报告生成时间：[当前时间]</p>
  <p class="disclaimer">此报告由 AI 六爻解卦 Skill 自动生成，供参考之用。六爻为传统决策辅助工具，不替代理性判断。</p>
</footer>
```

---

## 四、CSS 样式规范（回退方案用）

> ⛔ 以下 CSS 为**最低要求**。可在此基础上微调颜色、间距，但必须保持以下特征：
> - 中国传统风格色调（以赭石、墨色、宣纸色为主）
> - 响应式布局（max-width 780px 居中）
> - 打印友好（@media print）
> - 动爻行高亮

### 3.1 基准样式

```css
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
  font-family: "Noto Serif SC", "Source Han Serif SC", "SimSun", "宋体", serif;
  background: #f5f0e8;
  color: #3a3226;
  line-height: 1.8;
}
.container {
  max-width: 780px;
  margin: 0 auto;
  padding: 40px 24px 60px;
}

/* 标题区 */
.report-header { text-align: center; padding: 32px 0 24px; border-bottom: 2px solid #8b7355; margin-bottom: 32px; }
.report-header h1 { font-size: 28px; color: #5c3d2e; letter-spacing: 4px; margin-bottom: 8px; }
.report-header .subtitle { font-size: 18px; color: #8b7355; }
.report-header .question { font-size: 15px; color: #6b5a4e; margin-top: 12px; }
.report-header .date { font-size: 13px; color: #9e8b7a; margin-top: 4px; }

/* 信息条 */
.info-bar { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; margin-bottom: 32px; }
.info-item { background: #fff; border: 1px solid #d4c5b2; border-radius: 6px; padding: 8px 16px; }
.info-item .label { font-size: 12px; color: #9e8b7a; display: block; }
.info-item .value { font-size: 16px; color: #5c3d2e; font-weight: bold; }

/* 爻表 */
.yao-table { width: 100%; border-collapse: collapse; margin-bottom: 32px; font-size: 15px; }
.yao-table th { background: #5c3d2e; color: #f5f0e8; padding: 10px 8px; }
.yao-table td { padding: 10px 8px; text-align: center; border-bottom: 1px solid #d4c5b2; }
.yao-table tr.dong { background: #fdf2e0; font-weight: bold; }
.yao-table tr.dong td:first-child::before { content: "⚡ "; }

/* 定性框 */
.verdict-box { padding: 20px; border-radius: 8px; margin-bottom: 32px; text-align: center; }
.verdict-box.吉 { background: #e8f5e9; border: 1px solid #81c784; }
.verdict-box.凶 { background: #fbe9e7; border: 1px solid #e57373; }
.verdict-box.平 { background: #fff8e1; border: 1px solid #ffb74d; }
.verdict { font-size: 20px; font-weight: bold; }

/* 通用标题 */
h2 { font-size: 20px; color: #5c3d2e; border-left: 4px solid #8b7355; padding-left: 12px; margin: 32px 0 16px; }
h3 { font-size: 16px; color: #6b5a4e; margin: 16px 0 8px; }

/* 动爻卡片 */
.dong-yao-card { background: #fdf2e0; border-left: 4px solid #c49a3c; padding: 16px; margin-bottom: 12px; border-radius: 0 6px 6px 0; }

/* 综合断语 */
.final-verdict { background: #fff; border: 1px solid #d4c5b2; border-radius: 8px; padding: 24px; font-size: 15px; line-height: 2; }

/* 页脚 */
.report-footer { margin-top: 48px; padding-top: 24px; border-top: 1px solid #d4c5b2; text-align: center; font-size: 12px; color: #9e8b7a; }
.verify-stamp { font-size: 14px; color: #5c8a5c; margin-bottom: 8px; }
.disclaimer { margin-top: 12px; font-style: italic; }

/* 打印样式 */
@media print {
  body { background: #fff; }
  .container { max-width: 100%; padding: 20px; }
  .yao-table th { background: #5c3d2e !important; color: #fff !important; -webkit-print-color-adjust: exact; }
  .dong-yao-card { -webkit-print-color-adjust: exact; }
}
```

---

## 五、生成后验证

HTML 报告生成后，必须执行以下验证：

1. **结构完整性**：检查 12 个板块是否全部存在（含「📜 解卦过程全文」附录）；**另检查「旺相休囚死」板块（板块计数 13/13）**
2. **占位符检查**：确认所有 `[ ]` 已被替换为实际内容
3. **动爻标记**：确认动爻行有 `class="dong"`
4. **文件可读性**：确认 HTML 文件成功写入磁盘
5. **md_full 附录完整性**（v1.8.1+）：HTML 末尾「📜 解卦过程全文」板块是否包含步骤 1~7 全文；抽查 1-2 句 md 独特内容确认逐字出现在 HTML 中
6. **旺相休囚死**（v1.8.0）：五行色块按能量从高到低排列（旺相休囚死），状态与月建当令五行一致（如申月→金旺 水相 土休 火囚 木死）；金块白字深描边、五块统一浅宣纸背景
7. **对外措辞检查（v2.0.7 · 铁律 18）**：脚本 stdout 是否打印「技术留痕：已折叠 N 段内部流程记录」；是否出现「⚠️ 对外文本仍残留内部流程词」告警；**「🔧 技术留痕」区必须默认收起**（`<details>` 无 `open` 属性），且其**之前**的可读区不得出现 1.4 节禁用词。再跑一次 `check_report_language.py` 复检（退出码 0 才算过）——凡有 Tier／门禁／落盘／审查 P 编号／`.md` 文件名／JSON 字段名 → 不合格

### 📤 强制输出

```
【第九步·输出】
- HTML 报告已生成：[文件路径]
- 文件大小：[约X KB]
- 板块数量：12/12（含 📜 解卦过程全文）
- 动爻标记：[X] 处
- 校验状态：✅ 通过 / ⚠️ 警告
```

---

## 本地《周易》卦爻辞数据

生成器自动读取离线静态文件 `references/64-gua-plain.json`（含 64 卦卦辞、大象、384 条爻辞与通俗短释），将其融入三栏卦象盘面与动爻爻辞参考条。全程纯基础 CSS 与本机系统字体，无任何外部网络依赖。为避免将 64 卦全量 JSON 读入模型上下文，`scripts/paipan.py` 在排盘时自动将本次 `ben` / `bian` / `dong_yao_ci` 轻量切片写入 `paipan_result.json` 的 `gua_plain` 字段；旧盘或临时查互/错/综卦可使用 `python scripts/paipan.py --lookup-gua <卦名...> [--dong 3,6]` 精准查询。
