#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
去 AI 味 - 中文文本 AI 写作特征扫描器（启发式）

用法:
  python scan_ai_tone.py 待改.txt
  python scan_ai_tone.py 待改.txt -o 报告.txt
  cat 待改.txt | python scan_ai_tone.py -
  python scan_ai_tone.py            # 无参数则从 stdin 读

说明:
  - 纯标准库，无需安装任何依赖。
  - 匹配「子串命中」，对中文稳健（不依赖分词）。命中多不一定差，要结合语境；
    但某几类集中命中时，优先处理那几类（和 references/ai-tone-patterns.md 对应）。
  - 覆盖 20 类：1–12 类为中文场景原生总结，13–20 类（伪对比 / 结论后置 /
    破折号滥用 / 被动无主语 / 借来的权威 / 后缀式拔高 / 装饰性排版 / AI 自曝）
    比照 blader/humanizer 的 26 条模式补齐。
  - 结构性问题（结论埋在最后、标题带 emoji、同主语连环句）脚本扫不准，
    报告末尾会单独列出，交给「批判轮」人工看。
  - 这是「扫描辅助」，不是终审。最终判断交给人工 / 改写流程。
"""

import sys
import argparse

# 类别 -> 特征子串（用稳健子串，避开「……」这类可变省略号）
PATTERNS = {
    "开头模板腔": [
        "的背景下", "的大背景下", "的新起点", "新征程", "新形势下",
        "随着", "近年来", "当今", "当下", "时代浪潮", "百年未有",
    ],
    "承转套话": [
        "首先", "其次", "最后", "一方面", "另一方面",
        "不仅", "更", "既要", "又要", "从", "到", "再到",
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
    # ── 13–20 类：2026-10-25 比照 blader/humanizer 的 26 条模式补齐 ──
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

# 各类权重（用于风险评分，越高越「AI」）
# 容易误报的（如“而是”“语言模型”）压低权重，只当提示
WEIGHTS = {
    "开头模板腔": 1, "承转套话": 1, "万能过渡": 1, "高频AI词": 2,
    "形容词滥调": 1, "过度对仗排比": 2, "空话垫词": 2, "确定性伪装": 2,
    "虚假升华": 2, "虚假量化": 2, "英文空话残留": 1,
    "伪对比": 1, "结论后置": 2, "破折号滥用": 1, "被动无主语": 2,
    "借来的权威": 2, "后缀式拔高": 2, "装饰性排版": 1, "AI自曝": 1,
}

# 结构性问题脚本扫不出来，必须靠「批判轮」人工看
MANUAL_ONLY = ["结论后置（结论埋在最后/标题下首句复述标题）",
               "装饰性排版（标题带 emoji、多余分隔线、无理由加粗）",
               "同主语连环句（连续三四句同一主语开头）"]


def _dedupe(items):
    """同一行同一类别内，区间重叠的命中只留最长的一个。

    例：「充分体现了」会同时命中「充分体现」和「充分体现了」，只算一处，
    否则评分会因为这些包含关系虚高。
    """
    kept = []
    for idx, sub in sorted(items, key=lambda x: (-len(x[1]), x[0])):
        s, e = idx, idx + len(sub)
        if any(s < k_idx + len(k_sub) and e > k_idx for k_idx, k_sub in kept):
            continue
        kept.append((idx, sub))
    return kept


def scan(text):
    """返回 (hits, counts)。hits: list of (lineno, col, category, phrase)。"""
    hits = []
    counts = {cat: 0 for cat in PATTERNS}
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
                        # 英文词用 lower 容错
                        if sub.lower() == sub and sub not in ("seamless",):
                            idx = low.find(sub.lower(), start)
                            if idx != -1:
                                idx = line.find(sub, idx)  # 找回原大小写位置
                        if idx == -1:
                            break
                    raw[cat].append((idx, sub))
                    start = idx + len(sub)
        # 同类别内重叠命中只保留最长的一个（如「充分体现」/「充分体现了」不算两处）
        for cat, items in raw.items():
            for idx, sub in _dedupe(items):
                hits.append((i, idx + 1, cat, sub))
                counts[cat] += 1
    return hits, counts


def _disp_width(s):
    """中文按 2 列宽算，用于对齐输出。"""
    return sum(2 if ord(c) > 127 else 1 for c in s)


def risk_level(score):
    if score >= 22:
        return "高（AI 味明显，建议整体重写）"
    if score >= 10:
        return "中（有多处可改，优先处理高频 AI 词/确定性伪装/虚假升华/后缀式拔高）"
    if score >= 1:
        return "低（少量痕迹，挑明显的改即可）"
    return "极低（基本像人写的）"


def main():
    ap = argparse.ArgumentParser(description="中文 AI 味特征扫描器")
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

    hits, counts = scan(text)

    lines_out = []
    lines_out.append("=" * 56)
    lines_out.append("中文 AI 味特征扫描报告")
    lines_out.append("=" * 56)
    if hits:
        lines_out.append("\n【逐条命中】")
        for ln, col, cat, sub in hits:
            lines_out.append(f"  L{ln:<4} 第{col}列  [{cat}]  「{sub}」")
    else:
        lines_out.append("\n未发现已知 AI 味特征子串。")

    lines_out.append("\n【分类汇总】")
    pad = max(_disp_width(c) for c in PATTERNS) + 2
    total = 0
    for cat in PATTERNS:
        c = counts[cat]
        total += c * WEIGHTS[cat]
        if c:
            lines_out.append("  %s%s %3d 处"
                             % (cat, " " * (pad - _disp_width(cat)), c))
    lines_out.append(f"\n【AI 味风险评分】 {total} 分")
    lines_out.append(f"【风险评级】 {risk_level(total)}")
    lines_out.append("\n【脚本扫不出的结构性问题 · 批判轮必须人工看】")
    for m in MANUAL_ONLY:
        lines_out.append(f"  - {m}")
    lines_out.append("\n提示：本结果仅为启发式扫描，需结合语境判断；"
                     "完整改写方法见 SKILL.md 与 references/ai-tone-patterns.md。")

    out = "\n".join(lines_out) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"已写出报告: {args.output}")
    else:
        print(out)


if __name__ == "__main__":
    main()
