#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
去 AI 味 - 中文文本 AI 写作特征扫描器（分层确定性 + 三级门禁）

用法:
  python scan_ai_tone.py 待改.txt
  python scan_ai_tone.py 待改.txt -o 报告.txt
  cat 待改.txt | python scan_ai_tone.py -
  python scan_ai_tone.py            # 无参数则从 stdin 读

设计:
  本扫描器分两层，全部**确定性**（纯正则/字符串，不调 LLM、不调 API、零依赖）：

  ① 词汇层（Lexical）：子串命中，对中文稳健（不依赖分词）。20 类。
  ② 结构层（Structural）：17 条句法/结构规则（S1–S17），专门补词汇层
     扫不准的洞——这些多是句法级指纹，肉眼最容易漏：
     S1  标题带 emoji/箭头            S10 机械三连（首先…其次…最后）
     S2  重复标题/开头重复标题        S11 段首零回指评价句（R=4.4）
     S3  段首复述标题                 S12 名词化空转（轻动词套壳）
     S4  连续同主语句 ≥3              S13 空转冒号引列表（R=9.4）
     S5  一句 ≥2 破折号              S14 提示语冒号（R=3.8）
     S6  同构成串 ≥3                 S15 禁用起手式（R=3.2）
     S7  整段无执行者的被动           S16 拟人化喻体（R=7.3）
     S8  加粗小标题列表 ≥3            S17 翻译腔五种句式（R=2.6–5.3）
     S9  背景铺垫过长/结论后置

  三级门禁（放行判据；评分只是二级参考）:
    🚫 Floor（绝不放行）：命中即明显 AI 制造 / 硬伤——必须改完再发。
    ⚠️ Reflex（默认拦截）：常见但可接受，默认拦，记录理由可放行。
    📝 Finish（仅提示）：只是味道，建议顺手改，不拦。

  注意:
    - 这是「扫描辅助」，不是终审。最终判断交给改写流程与批判轮。
    - 命中需结合语境，尤其要对照 SKILL.md 的「反向清单」防误杀。
    - 实证依据与模型指纹（破折号频率 DeepSeek 5.16/千字 vs GPT 0.11，
      极差 40 倍）见 references/empirical-calibration.md。
"""

import sys
import argparse
import re

# ───────────────────────── 三层门禁定义 ─────────────────────────
TIER_FLOOR = "floor"    # 绝不放行
TIER_REFLEX = "reflex"  # 默认拦，记理由可放行
TIER_FINISH = "finish"  # 仅提示

TIER_LABEL = {
    TIER_FLOOR: "🚫 Floor 绝不放行（硬伤/AI 制造痕迹）",
    TIER_REFLEX: "⚠️ Reflex 默认拦截（记理由可放行）",
    TIER_FINISH: "📝 Finish 仅提示（味道，建议顺手改）",
}

# ───────────────────────── ① 词汇层：特征子串 ─────────────────────────
PATTERNS = {
    "开头模板腔": [
        "的背景下", "的大背景下", "的新起点", "新征程", "新形势下",
        "随着", "近年来", "当今", "当下", "时代浪潮", "百年未有",
    ],
    "承转套话": [
        "首先", "其次", "最后", "一方面", "另一方面",
        "不仅", "更", "既要", "又要", "再从", "再到", "从……到",
    ],
    "万能过渡": [
        "综上所述", "总而言之", "总的来说", "由此可见", "不难看出",
        "这意味着", "值得一提的是", "值得注意的是", "不可否认", "诚然",
        "不言而喻", "毋庸置疑",
    ],
    "高频AI词": [
        "赋能", "打造", "助力", "深耕", "聚焦", "旨在", "构筑", "夯实",
        "筑牢", "谱写", "绘就", "彰显", "诠释", "践行", "锚定", "擘画",
        "蓄势", "迸发", "焕发", "激活", "撬动", "催生", "新引擎", "新图景",
        "新样板", "新范式", "压舱石", "助推器", "强引擎", "同心圆", "催化剂",
        "连心桥", "风景线", "进行曲", "底色", "亮色", "成色", "最大公约数",
        "抓手", "闭环", "打法", "组合拳", "生态", "矩阵",
    ],
    "形容词滥调": [
        "显著", "稳步", "持续", "全面", "深入", "扎实", "有力", "高效",
        "优质", "蓬勃", "崭新", "全新", "空前", "切实", "扎实",
    ],
    "过度对仗排比": [
        "有力度", "有温度", "有深度", "有高度", "有厚度",
        "更高质量", "更有效率", "更加公平", "可感知", "可参与", "可共享",
        "出实招", "办实事", "求实效",
    ],
    "空话垫词": [
        "在一定程度上", "从某种意义上", "从某种程度上", "具体而言",
        "详细来说", "换句话说", "简单来说", "我们需要认识到", "我们有理由相信",
        "我们应该看到", "本文旨在", "本报告将", "本文将围绕", "应该说",
    ],
    "确定性伪装": [
        "显然", "显而易见", "一目了然", "毫无疑问", "不容置疑",
        "众所周知", "必须指出", "毋庸讳言", "注定", "必然", "势不可挡",
    ],
    "虚假升华": [
        "携手", "共创", "贡献力量", "新篇章", "画卷", "砥砺前行",
        "行稳致远", "赓续", "扬帆起航", "征程", "展现新作为", "书写",
    ],
    "虚假量化": [
        "稳中有进", "扎实推进", "阶段性成效", "坚实步伐", "显著提升",
        "显著增强", "显著改善", "迈出了", "取得成效", "持续向好",
    ],
    "英文空话残留": [
        "game changer", "seamless", "win-win", "best practice",
        "low-hanging", "benchmark", "pain point", "value", "empower",
    ],
    # ── 13–20 类：比照 blader/humanizer 的 26 条模式补齐 ──
    "伪对比": [
        "而是", "并不是说", "并非", "有人可能会问", "也许你会觉得",
        "不能只看", "更要看到", "与其说", "不是简单",
    ],
    "结论后置": [
        "让我们先", "在回答之前", "先来看看", "在深入探讨之前",
        "话不多说", "言归正传", "在此之前先", "先交代一下",
    ],
    "破折号滥用": [
        "——",
    ],
    "被动无主语": [
        "正在推进中", "已得到", "被发现", "得到了", "予以", "加以",
        "必须指出的是", "据了解", "据报道", "相关工作",
    ],
    "借来的权威": [
        "专家指出", "业内人士", "据权威", "研究表明", "研究显示",
        "有分析认为", "密切相关", "千丝万缕", "密不可分",
        "被誉为", "必打卡", "不可错过", "坐落于",
    ],
    "后缀式拔高": [
        "充分体现了", "充分体现", "有力彰显", "生动诠释", "有力证明",
        "真实写照", "集中体现", "生动实践", "堪称", "不愧为",
    ],
    "装饰性排版": [
        "---", "✅", "🚀", "💡", "📌", "⭐", "🔥", "⚠️", "👉", "📈",
    ],
    "AI自曝": [
        "作为一个 AI", "作为一个AI", "语言模型", "我的知识截止",
        "训练数据", "希望对你有帮助", "希望以上内容", "问得好",
        "如果你还需要", "如有疑问欢迎",
    ],
}

# 各类权重（用于风险评分，越高越「AI」）；易误报的压低权重
WEIGHTS = {
    "开头模板腔": 1, "承转套话": 1, "万能过渡": 1, "高频AI词": 2,
    "形容词滥调": 1, "过度对仗排比": 2, "空话垫词": 2, "确定性伪装": 2,
    "虚假升华": 2, "虚假量化": 2, "英文空话残留": 1,
    "伪对比": 1, "结论后置": 2, "破折号滥用": 1, "被动无主语": 2,
    "借来的权威": 2, "后缀式拔高": 2, "装饰性排版": 1, "AI自曝": 1,
}

# 词汇层各类归属的门禁（结构层规则自带 tier，不在此表）
LEXICAL_TIER = {
    "开头模板腔": TIER_FINISH, "承转套话": TIER_FINISH, "万能过渡": TIER_FINISH,
    "高频AI词": TIER_REFLEX, "形容词滥调": TIER_FINISH, "过度对仗排比": TIER_REFLEX,
    "空话垫词": TIER_FINISH, "确定性伪装": TIER_REFLEX, "虚假升华": TIER_REFLEX,
    "虚假量化": TIER_FINISH, "英文空话残留": TIER_FINISH,
    "伪对比": TIER_FLOOR, "结论后置": TIER_FINISH, "破折号滥用": TIER_FINISH,
    "被动无主语": TIER_REFLEX, "借来的权威": TIER_REFLEX,
    "后缀式拔高": TIER_FLOOR, "装饰性排版": TIER_FINISH, "AI自曝": TIER_FLOOR,
}

# 结构层规则清单（报告末尾列出，对应 ai-tone-patterns.md 的结构类）
STRUCTURAL_RULES = [
    "S1 标题带 emoji / 箭头（Floor）",
    "S2 文档开头重复标题（Floor）",
    "S3 段首复述标题（Reflex）",
    "S4 连续同主语句 ≥3（Reflex）",
    "S5 一句 ≥2 个破折号（Reflex）",
    "S6 同构成串 有X有Y有Z / 更X更Y / 可X可Y ≥3（Reflex）",
    "S7 整段无执行者的被动句（Reflex）",
    "S8 加粗小标题列表 ≥3（Reflex）",
    "S9 背景铺垫过长、结论可能后置（Finish）",
    "S10 机械三连 首先…其次…最后 同段（Reflex）",
    "S11 段首零回指评价句（Finish，需人工确认）",
    "S12 名词化空转 完成了对…的优化（Reflex）",
    "S13 空转冒号引列表（Reflex）",
    "S14 提示语冒号 一句话总结／核心是（Reflex）",
    "S15 禁用起手式 说白了／说穿了（Reflex）",
    "S16 拟人化喻体 像一位智慧的导师（Finish）",
    "S17 翻译腔五种：当…时／话题壳／句首连接词／这意味着／过长前置定语（Finish）",
]

# ───────────────────────── 工具函数 ─────────────────────────
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2190-\u21FF\u2B00-\u2BFF\uFE0F\u200D]"
)
HEADING_RE = re.compile(r"^\s*#{1,6}\s+")
NUM_HEADING_RE = re.compile(r"^[一二三四五六七八九十\d]+[、.．]")
SENT_SPLIT_RE = re.compile(r"[。！？!?；;\n]")
BREAK_CHARS = set("的了是在对把被将为了与和给、，。：:；;（）()【】[]\"'—\n\u3000")


def _dedupe(items):
    """同一行同一类别内，区间重叠的命中只留最长的一个。"""
    kept = []
    for idx, sub in sorted(items, key=lambda x: (-len(x[1]), x[0])):
        s, e = idx, idx + len(sub)
        if any(s < k_idx + len(k_sub) and e > k_idx for k_idx, k_sub in kept):
            continue
        kept.append((idx, sub))
    return kept


def _disp_width(s):
    return sum(2 if ord(c) > 127 else 1 for c in s)


def _is_heading(line):
    s = line.strip()
    if HEADING_RE.match(line):
        return True
    if s.startswith("《") and s.endswith("》"):
        return True
    if NUM_HEADING_RE.match(s):
        return True
    return False


def _heading_text(line):
    s = line.strip()
    s = HEADING_RE.sub("", s)
    s = s.strip("# ").strip()
    s = re.sub(r"^[一二三四五六七八九十\d]+[、.．]\s*", "", s)
    return s.strip()


def _split_paragraphs(lines):
    """把文本切成段落（连续非空行归一段；标题单独成块且不作为段落正文）。

    返回 list of (start_line_no, text)，标题行 text=None 标记。
    """
    paras = []
    buf = []
    buf_start = None
    for i, line in enumerate(lines, 1):
        if not line.strip():
            if buf:
                paras.append((buf_start, "\n".join(buf)))
                buf = []
                buf_start = None
            continue
        if _is_heading(line):
            if buf:
                paras.append((buf_start, "\n".join(buf)))
                buf = []
                buf_start = None
            paras.append((i, None))  # 标题块
        else:
            if not buf:
                buf_start = i
            buf.append(line)
    if buf:
        paras.append((buf_start, "\n".join(buf)))
    return paras


def _split_sentences(text):
    """返回句子列表（去空），保留原始顺序。"""
    parts = SENT_SPLIT_RE.split(text)
    return [p.strip() for p in parts if p and p.strip()]


def _lead_subject(sent):
    """取句子开头的 3 字主语前缀（先剥引导子弹头/介词）。

    用固定 3 字前缀而非「到第一个动词为止」，是因为中文无 NLP 时动词边界
    难判定；3 字前缀对「该项目/嘉兴移动/我们需」这类重复主语足够稳，且误报低。
    """
    s = sent.strip()
    s = re.sub(r"^[\s#\d\.\、\-\*\u2022\u3000]+", "", s)
    s = re.sub(r"^[在从对为由于给和把被关于根据通过随着对于鉴于]+", "", s)
    if len(s) >= 3:
        return s[:3]
    return None


# ───────────────────────── ② 结构层规则 ─────────────────────────
def _rule_s1_s2(lines):
    """S1 标题带 emoji/箭头（Floor）；S2 重复标题 / 开头重复标题（Floor）。"""
    out = []
    first_heading_text = None
    seen_heading = False
    prev_heading = None
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        if _is_heading(line):
            ht = _heading_text(line)
            if EMOJI_RE.search(line) or re.search(r"[\u2192\u2190\u2191\u2193>]", line):
                out.append((i, TIER_FLOOR, "S1 标题带 emoji/箭头", line.strip()[:40]))
            # S2a：连续两个标题文本相同 -> 重复标题
            if prev_heading and ht and ht == prev_heading:
                out.append((i, TIER_FLOOR, "S2 重复标题", f"与上一个标题重复「{ht}」"))
            prev_heading = ht
            if first_heading_text is None and ht:
                first_heading_text = ht
                seen_heading = True
            continue
        # S2b：首个标题之后，第一行正文若复述标题 -> Floor
        if seen_heading and first_heading_text:
            first_sent = _split_sentences(line)[0] if _split_sentences(line) else ""
            if first_heading_text and (first_heading_text in line
                                      or line.strip() == first_heading_text):
                out.append((i, TIER_FLOOR, "S2 开头重复标题", line.strip()[:40]))
            seen_heading = False  # 只查紧跟标题的第一行
    return out


def _structural_scan(text):
    """运行全部结构层规则，返回 findings: list of (line, tier, rule, detail)。"""
    findings = []
    lines = text.split("\n")
    paras = _split_paragraphs(lines)

    # S1 / S2（标题级）
    findings.extend(_rule_s1_s2(lines))

    # S3 段首复述标题：用标题文本匹配其后首段
    last_heading_text = None
    for start, ptext in paras:
        if ptext is None:
            # 从原始行取标题文本
            last_heading_text = _heading_text(lines[start - 1])
            continue
        if last_heading_text:
            first_sent = _split_sentences(ptext)[0] if _split_sentences(ptext) else ""
            ht = last_heading_text.strip()
            if ht and len(ht) >= 3 and ht in first_sent:
                findings.append((start, TIER_REFLEX, "S3 段首复述标题",
                                 f"标题「{ht}」被首句复述"))
            last_heading_text = None  # 只查标题后第一段

    # S11 段首零回指评价句（Finish）：段首直接下评价，却没标评价对象
    # 依据：629 篇 / 282.6 万字对照语料 R=4.4，是全部候选特征里区分力最强的一项
    # 只提示不拦截——"是否真的缺对象"要人看，机器判不准
    for start, ptext in paras:
        if ptext is None:
            continue
        ss = _split_sentences(ptext)
        first_sent = ss[0].strip() if ss else ""
        if not first_sent or len(first_sent) > 30:
            continue
        bare = first_sent.rstrip("。！？!? ")
        # 只认"纯评价、没带对象"的短句：含逗号的说明后面跟了具体内容，不算零回指
        if "，" in bare or "," in bare:
            continue
        hit = (
            re.match(r"^(听起来|看上去|看起来|可以说|不得不说|总体来看|总的来说|相比之下)", first_sent)
            or re.match(r"^(这|那)(是|属于|算是)[^，。]{0,8}[的了。]", first_sent)
            or re.match(r"^(值得注意|需要指出|应当看到|必须承认)$", bare)
        )
        if hit:
            findings.append((start, TIER_FINISH, "S11 段首零回指评价",
                             bare[:32] + ("…" if len(bare) > 32 else "") + "（确认有无评价对象）"))

    # S4 连续同主语句 ≥3（Reflex）
    for start, ptext in paras:
        if ptext is None:
            continue
        subs = [_lead_subject(s) for s in _split_sentences(ptext)]
        run_sub = None
        run_len = 0
        for s in subs:
            if s and s == run_sub:
                run_len += 1
            else:
                if run_len >= 3:
                    findings.append((start, TIER_REFLEX, "S4 连续同主语句≥3",
                                     f"连续 {run_len} 句同一主语「{run_sub}」开头"))
                run_sub = s
                run_len = 1 if s else 0
        if run_len >= 3:
            findings.append((start, TIER_REFLEX, "S4 连续同主语句≥3",
                             f"连续 {run_len} 句同一主语「{run_sub}」开头"))

    # S5 一句 ≥2 破折号（Reflex）；S6 同构成串（Reflex）；S9 背景铺垫过长（Finish）
    for start, ptext in paras:
        if ptext is None:
            continue
        for sent in _split_sentences(ptext):
            if sent.count("——") >= 2:
                findings.append((start, TIER_REFLEX, "S5 一句≥2破折号",
                                 sent[:36] + ("…" if len(sent) > 36 else "")))
            for pre in ("有", "更", "可"):
                hits = re.findall(pre + r"[^、，。：:]{1,4}[、，]", sent)
                if len(hits) >= 3:
                    findings.append((start, TIER_REFLEX, "S6 同构成串",
                                     f"「{pre}」引导的同构 ≥3：{' '.join(hits[:3])}…"))
        # S9：首句背景腔且段落过长
        first_sent = _split_sentences(ptext)[0] if _split_sentences(ptext) else ""
        if len(ptext) > 120 and re.search(
                r"^(随着|在.{0,8}背景下|近年来|当今|当下|新形势下|站在.{0,8}新起点)",
                first_sent):
            findings.append((start, TIER_FINISH, "S9 背景铺垫过长",
                             "首段背景腔且 >120 字，结论可能后置"))

    # S7 整段无执行者的被动（Reflex）；S8 加粗小标题列表 ≥3（Reflex）
    # S10 机械三连 首先…其次…最后 同段（Reflex）
    for start, ptext in paras:
        if ptext is None:
            continue
        passive = len(re.findall(r"被|得到|予以|加以|已得到|正在推进中|被发现", ptext))
        subject = len(re.findall(
            r"我们|我|你|他|她|他们|她们|公司|部门|小组|科室|局|委|处|室|组|团队|"
            r"甲方|乙方|用户|客户|系统|平台|项目|工程师|同事", ptext))
        if passive >= 1 and subject == 0:
            findings.append((start, TIER_REFLEX, "S7 整段无主语被动",
                             f"含 {passive} 处被动/无主结构，全文无执行者"))
        if len(re.findall(r"\*\*.+?\*\*\s*[:：]", ptext)) >= 3:
            findings.append((start, TIER_REFLEX, "S8 加粗小标题列表≥3",
                             "疑似加粗小标题列表堆砌"))
        if all(k in ptext for k in ("首先", "其次", "最后")):
            findings.append((start, TIER_REFLEX, "S10 机械三连",
                             "同段出现 首先…其次…最后 机械三连"))

    # ── S12–S17：对应清单第 24–26、22、23、25 类 ──
    # 依据 lieflat-less-ai-tone 的实测：空转冒号 9.4×、拟人化喻体 7.3×、提示语冒号 3.8×、起手式 3.2×
    # 全部按「触发标记可定位」立规则，不做语感判断；命中即提示，最终仍由人确认
    nominal_re = re.compile(
        r"(完成了|实现了|进行了|开展了|推进了|加强了|做好了)"
        r"[^，。；]{1,10}的(优化|提升|调整|改造|建设|管理|落实|推进|升级|完善|布局)")
    colon_lead_re = re.compile(
        r"^(一句话总结|一句话概括|核心是|关键在于|原因如下|结论是|本质上|换句话说|"
        r"简单说|简单来讲|说白了|具体来说)[：:]")
    banned_open_re = re.compile(r"^(说白了|说穿了|先说结论|直说吧|不夸张地说)[，,：:]")
    persona_re = re.compile(
        r"(像|相当于|如同|好比)(一个|一位|一名|个|位)?[^，。；]{0,8}"
        r"(导师|秘书|助手|顾问|管家|审查员|实习生|教练|军师)")
    list_item_re = re.compile(r"^\s*([-*+]\s+|\d+[.、)]\s*|[（(][一二三四五六七八九十\d]+[）)])")

    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        lineno = idx + 1

        # S12 名词化空转（Reflex）：把动作写成「完成了对…的优化」
        m = nominal_re.search(s)
        if m:
            findings.append((lineno, TIER_REFLEX, "S12 名词化空转", m.group(0)[:30]))

        # S13 空转冒号引列表（Reflex）：整行只为宣布「下面有列表」
        if s.endswith("：") or s.endswith(":"):
            j = idx + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if (j < len(lines) and list_item_re.match(lines[j])
                    and len(s) <= 24 and not re.search(r"\d|「|」|\"|'", s)):
                findings.append((lineno, TIER_REFLEX, "S13 空转冒号引列表", s[:26]))

        # 句级规则：逐句判断，避免只看行首
        for sent in _split_sentences(s):
            sent = sent.strip()
            if not sent:
                continue
            if colon_lead_re.match(sent):
                findings.append((lineno, TIER_REFLEX, "S14 提示语冒号", sent[:30]))
            if banned_open_re.match(sent):
                findings.append((lineno, TIER_REFLEX, "S15 禁用起手式",
                                 banned_open_re.match(sent).group(1)))
            mp = persona_re.search(sent)
            if mp:
                findings.append((lineno, TIER_FINISH, "S16 拟人化喻体", mp.group(0)[:30]))
            do, hit = _translationese(sent)
            if hit:
                findings.append((lineno, TIER_FINISH, "S17 翻译腔·" + do, hit[:30]))

    return findings


def _translationese(sent):
    """S17 翻译腔五种句式：只认这五种，其余一律不报。

    返回 (子类型, 命中片段) 或 (None, None)。
    """
    when_re = re.compile(r"^当[^，。]{2,30}时[，,]")
    topic_shell_re = re.compile(r"^(对于|对|就|关于)[^，。]{1,12}(来说|而言|方面)[，,]")
    conn_open_re = re.compile(r"^(然而|因此|此外|与此同时|换言之|总而言之|综上所述)[，,]")
    means_re = re.compile(r"^(这意味着|这表明|这说明|也就是说)[，,]?")
    long_attr_re = re.compile(r"^[^，。]{16,}的[^，。]{2,}")  # 过长前置定语

    if when_re.match(sent):
        return "当…时", sent[:30]
    if topic_shell_re.match(sent):
        return "话题壳", sent[:30]
    if conn_open_re.match(sent):
        return "句首连接词", sent[:30]
    if means_re.match(sent):
        return "这意味着式复述", sent[:30]
    if long_attr_re.match(sent):
        return "过长前置定语", sent[:30]
    return None, None


# ───────────────────────── 主扫描 ─────────────────────────
def scan(text):
    """返回 (findings, counts, score)。

    findings: list of dict{tier, category, rule, line, detail/phrase}
    counts:   每类别命中数（词汇层；结构层规则不入 counts，单独计）
    score:    加权总分
    """
    findings = []
    counts = {cat: 0 for cat in PATTERNS}
    score = 0

    lines = text.split("\n")
    for i, line in enumerate(lines, 1):
        low = line.lower()
        raw = {cat: [] for cat in PATTERNS}
        for cat, subs in PATTERNS.items():
            for sub in subs:
                start = 0
                while True:
                    idx = line.find(sub, start)
                    if idx == -1:
                        if sub.lower() == sub and sub not in ("seamless",):
                            idx = low.find(sub.lower(), start)
                            if idx != -1:
                                idx = line.find(sub, idx)
                        if idx == -1:
                            break
                    raw[cat].append((idx, sub))
                    start = idx + len(sub)
        for cat, items in raw.items():
            for idx, sub in _dedupe(items):
                findings.append({
                    "tier": LEXICAL_TIER[cat], "category": cat,
                    "rule": cat, "line": i, "detail": f"「{sub}」",
                })
                counts[cat] += 1
                score += WEIGHTS[cat]

    # 结构层
    for ln, tier, rule, detail in _structural_scan(text):
        findings.append({
            "tier": tier, "category": rule, "rule": rule,
            "line": ln, "detail": detail,
        })
        score += 2  # 结构命中统一加权 2（确定性高）

    return findings, counts, score


def risk_level(score):
    if score >= 22:
        return "高（AI 味明显，建议整体重写）"
    if score >= 10:
        return "中（有多处可改，优先处理 Floor/Reflex 项）"
    if score >= 1:
        return "低（少量痕迹，挑明显的改即可）"
    return "极低（基本像人写的）"


def _gate_verdict(findings):
    n_floor = sum(1 for f in findings if f["tier"] == TIER_FLOOR)
    n_reflex = sum(1 for f in findings if f["tier"] == TIER_REFLEX)
    n_finish = sum(1 for f in findings if f["tier"] == TIER_FINISH)
    if n_floor > 0:
        verdict = (f"🚫 绝不放行（Floor {n_floor} 处）：明显 AI 制造痕迹 / 结构硬伤，"
                   "必须改完再发。")
    elif n_reflex > 0:
        verdict = (f"⚠️ 默认拦截（Reflex {n_reflex} 处）：常见但可接受，记录理由可放行。")
    elif n_finish > 0:
        verdict = f"📝 仅提示（Finish {n_finish} 处）：只是味道，建议顺手改。"
    else:
        verdict = "✅ 基本像人写的。"
    return verdict, n_floor, n_reflex, n_finish


def main():
    ap = argparse.ArgumentParser(description="中文 AI 味特征扫描器（分层确定性 + 三级门禁）")
    ap.add_argument("input", nargs="?", default="-",
                    help="待扫文件，缺省或 '-' 表示从 stdin 读")
    ap.add_argument("-o", "--output", help="结果写到的文件，缺省打印到 stdout")
    args = ap.parse_args()

    if not args.input or args.input == "-":
        text = sys.stdin.read()
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                text = f.read()
        except FileNotFoundError:
            sys.stderr.write(f"[错误] 找不到文件: {args.input}\n")
            sys.exit(1)

    findings, counts, score = scan(text)
    verdict, n_floor, n_reflex, n_finish = _gate_verdict(findings)

    out = []
    out.append("=" * 60)
    out.append("中文 AI 味特征扫描报告（分层确定性 + 三级门禁）")
    out.append("=" * 60)

    # 三级门禁摘要
    out.append("\n【三级门禁放行判据】")
    out.append(f"  {verdict}")
    out.append(f"  Floor={n_floor}  Reflex={n_reflex}  Finish={n_finish}"
               f"   |  AI 味评分={score} 分（{risk_level(score)}）")

    # 逐条命中（按门禁分组，Floor 最前）
    if findings:
        out.append("\n【逐条命中（按门禁分组）】")
        order = {TIER_FLOOR: 0, TIER_REFLEX: 1, TIER_FINISH: 2}
        for tier in sorted({f["tier"] for f in findings}, key=lambda t: order[t]):
            out.append(f"\n  — {TIER_LABEL[tier]} —")
            for f in [x for x in findings if x["tier"] == tier]:
                out.append(f"    L{f['line']:<4} [{f['category']}]  {f['detail']}")
    else:
        out.append("\n未发现已知 AI 味特征。")

    # 词汇层分类汇总
    out.append("\n【词汇层分类汇总】")
    pad = max(_disp_width(c) for c in PATTERNS) + 2
    for cat in PATTERNS:
        c = counts[cat]
        if c:
            out.append("  %s%s %3d 处"
                       % (cat, " " * (pad - _disp_width(cat)), c))
    out.append(f"\n【AI 味风险评分】 {score} 分")
    out.append(f"【风险评级】 {risk_level(score)}")

    # 结构层扫描项说明
    out.append("\n【结构层已自动扫描（以前只能人工看，现已确定性扫描）】")
    for r in STRUCTURAL_RULES:
        out.append(f"  - {r}")

    out.append("\n提示：本结果仅为启发式扫描，需结合语境判断；"
               "完整改写方法见 SKILL.md 与 references/ai-tone-patterns.md。")

    result = "\n".join(out) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"已写出报告: {args.output}")
    else:
        print(result)


if __name__ == "__main__":
    main()
