#!/usr/bin/env python3
"""中文写作复核候选扫描器。python scan_ai_tone.py [输入文件|-] [-o 报告文件]"""

import argparse
import re
import sys
from itertools import groupby
from pathlib import Path


PATTERNS = {
    '开头模板腔': '的背景下 的大背景下 的新起点 新征程 新形势下 随着 近年来 当今 当下 时代浪潮 百年未有'.split(),
    '承转套话': '首先 其次 最后 一方面 另一方面 不仅 既要 又要 再从 再到 从……到'.split(),
    '万能过渡': '综上所述 总而言之 总的来说 由此可见 不难看出 这意味着 值得一提的是 值得注意的是 不可否认 诚然 不言而喻 毋庸置疑'.split(),
    '高频AI词': '赋能 打造 助力 深耕 聚焦 旨在 构筑 夯实 筑牢 谱写 绘就 彰显 诠释 践行 锚定 擘画 蓄势 迸发 焕发 激活 撬动 催生 新引擎 新图景 新样板 新范式 压舱石 助推器 强引擎 同心圆 催化剂 连心桥 风景线 进行曲 底色 亮色 成色 最大公约数 抓手 闭环 打法 组合拳 生态 矩阵'.split(),
    '形容词滥调': '显著 稳步 持续 全面 深入 扎实 有力 高效 优质 蓬勃 崭新 全新 空前 切实'.split(),
    '过度对仗排比': '有力度 有温度 有深度 有高度 有厚度 更高质量 更有效率 更加公平 可感知 可参与 可共享 出实招 办实事 求实效'.split(),
    '空话垫词': '在一定程度上 从某种意义上 从某种程度上 具体而言 详细来说 换句话说 简单来说 我们需要认识到 我们有理由相信 我们应该看到 本文旨在 本报告将 本文将围绕 应该说'.split(),
    '确定性伪装': '显然 显而易见 一目了然 毫无疑问 不容置疑 众所周知 必须指出 毋庸讳言 注定 必然 势不可挡'.split(),
    '虚假升华': '携手 共创 贡献力量 新篇章 画卷 砥砺前行 行稳致远 赓续 扬帆起航 征程 展现新作为 书写'.split(),
    '虚假量化': '稳中有进 扎实推进 阶段性成效 坚实步伐 显著提升 显著增强 显著改善 迈出了 取得成效 持续向好'.split(),
    '英文空话残留': ['game changer', 'seamless', 'win-win', 'best practice', 'low-hanging', 'benchmark', 'pain point', 'value', 'empower'],
    '伪对比': '并不是说 有人可能会问 也许你会觉得 不能只看 更要看到 与其说 不是简单'.split(),
    '结论后置': '让我们先 在回答之前 先来看看 在深入探讨之前 话不多说 言归正传 在此之前先 先交代一下'.split(),
    '破折号滥用': ['——'],
    '被动无主语': '正在推进中 已得到 被发现 得到了 予以 加以 必须指出的是 据了解 据报道 相关工作'.split(),
    '借来的权威': '专家指出 业内人士 据权威 研究表明 研究显示 有分析认为 密切相关 千丝万缕 密不可分 被誉为 必打卡 不可错过 坐落于'.split(),
    '后缀式拔高': '充分体现了 充分体现 有力彰显 生动诠释 有力证明 真实写照 集中体现 生动实践 堪称 不愧为'.split(),
    '装饰性排版': ['---', '\u2705', '\U0001f680', '\U0001f4a1', '\U0001f4cc', '\u2b50', '\U0001f525', '\u26a0\ufe0f', '\U0001f449', '\U0001f4c8'],
    '助手式自述': ['作为一个 AI', '作为一个AI', '作为一个语言模型', '作为语言模型', '我的训练数据', '我的知识截止', '希望对你有帮助', '希望以上内容'],
}


def _lexical_pattern(category, terms):
    alternatives = '|'.join(map(re.escape, sorted(terms, key=len, reverse=True)))
    if category == '英文空话残留':
        alternatives = rf'(?<![a-z0-9_])(?:{alternatives})(?![a-z0-9_])'
    if category == '伪对比':
        alternatives = r'(?:不是|并非)[^。！？；!?;]{1,32}?(?<!反)而是|' + alternatives
    return re.compile(alternatives, re.I | re.ASCII)


LEXICAL = {cat: _lexical_pattern(cat, terms) for cat, terms in PATTERNS.items()}
HEADING = re.compile(r'^#{1,6}\s+|^[一二三四五六七八九十\d]+[、.．]')
EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF\u2190-\u21FF\u2B00-\u2BFF\uFE0F\u200D>]')
FENCE = re.compile(r'^ {0,3}(`{3,}(?!`)(?=[^`]*$)|~{3,})')
SENTENCES = re.compile(r'[^。！？!?；;]+')
LIST_ITEM = re.compile(r'^\s*(?:[-*+]\s+|\d+[.、)]\s*|[（(][一二三四五六七八九十\d]+[）)])')
TRANSLATION = [
    ('当…时', r'^当[^，。]{2,30}时[，,]'),
    ('话题壳', r'^(?:对于|对|就|关于)[^，。]{1,12}(?:来说|而言|方面)[，,]'),
    ('句首连接词', r'^(?:然而|因此|此外|与此同时|换言之|总而言之|综上所述)[，,]'),
    ('这意味着式复述', r'^(?:这意味着|这表明|这说明|也就是说)'),
    ('过长前置定语', r'^[^，。,]{16,}的[^，。,]{2,}'),
]


def _prose_blocks(text):
    """围栏中断上下文。先编号再分块，保留正文的原始行号。"""
    block = []
    fence = ''
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            if re.fullmatch(r' {0,3}' + fence[0] + '{' + str(len(fence)) + r',}[ \t]*', line):
                fence = ''
            continue
        match = FENCE.match(line)
        if match:
            if block:
                yield block
            block = []
            fence = match[1]
        else:
            block.append((number, line.strip()))
    if block:
        yield block


def _paragraph(rows):
    sentences = [(n, m[0].strip()) for n, line in rows for m in SENTENCES.finditer(line) if m[0].strip()]
    if not sentences:
        return
    n, first = sentences[0]
    text = '\n'.join(line for _, line in rows)
    if len(text) > 120 and re.match(r'随着|在.{0,8}背景下|近年来|当今|当下|新形势下|站在.{0,8}新起点', first):
        yield n, 'S9 背景铺垫过长', first[:36]
    if len(first) <= 30 and not re.search('[，,]', first) and re.match(r'听起来|看上去|看起来|可以说|不得不说|总体来看|总的来说|相比之下|[这那](?:是|属于|算是).{0,8}[的了]|(?:值得注意|需要指出|应当看到|必须承认)$', first):
        yield n, 'S11 段首评价', first

    def subject(item):
        prefix = re.sub(r'^[\s#\d.、*•\-]+', '', item[1]).lstrip('在从对为由于给和把被关于根据通过随着对于鉴于')
        return prefix[:3] if len(prefix) >= 3 else None

    for prefix, run in groupby(sentences, subject):
        group = list(run)
        if prefix and len(group) >= 3:
            yield group[0][0], 'S4 连续同主语句', group[0][1][:36]
    passive = re.search(r'被|得到|予以|加以|正在推进中', text)
    if passive and not re.search(r'我|你|他|她|公司|部门|小组|科室|局|委|处|室|组|团队|甲方|乙方|用户|客户|系统|平台|项目|工程师|同事', text):
        yield rows[text.count('\n', 0, passive.start())][0], 'S7 被动句执行者待核', passive[0]
    bold = list(re.finditer(r'\*\*[^\n]+?\*\*[ \t]*[:：]', text))
    if len(bold) >= 3:
        yield rows[text.count('\n', 0, bold[0].start())][0], 'S8 加粗小标题列表', bold[0][0]
    trio = re.search('首先.*?其次.*?最后', text, re.S)
    if trio:
        yield rows[text.count('\n', 0, trio.start())][0], 'S10 机械三连', '首先…其次…最后'
    for n, sent in sentences:
        if sent.count('——') >= 2:
            yield n, 'S5 一句多个破折号', sent[:36]
        for prefix in '有更可':
            hits = re.findall(prefix + r'[^、，。：:]{1,4}(?=[、，]|$)', sent)
            if len(hits) >= 3:
                yield n, 'S6 同构成串', '、'.join(hits[:3])
        for rule, pattern in [
            ('S12 名词化空转', r'(?:完成了|实现了|进行了|开展了|推进了|加强了|做好了)[^，。；]{1,10}的(?:优化|提升|调整|改造|建设|管理|落实|推进|升级|完善|布局)'),
            ('S14 提示语冒号', r'^(?:一句话总结|一句话概括|核心是|关键在于|原因如下|结论是|本质上|换句话说|简单说|简单来讲|说白了|具体来说)[：:]'),
            ('S15 模板起手式', r'^(?:说白了|说穿了|先说结论|直说吧|不夸张地说)[，,：:]'),
            ('S16 拟人化喻体', r'(?:像|相当于|如同|好比)(?:一个|一位|一名|个|位)?[^，。；]{0,8}(?:导师|秘书|助手|顾问|管家|审查员|实习生|教练|军师)'),
        ]:
            match = re.search(pattern, sent)
            if match:
                yield n, rule, match[0]
        for name, pattern in TRANSLATION:
            if re.match(pattern, sent):
                yield n, 'S17 翻译腔·' + name, sent[:30]
                break


def _structure(block):
    paragraph = []
    heading = previous = None
    first_heading = False
    seen_heading = False
    previous_line = ''
    previous_number = 0
    for n, line in block:
        if line and LIST_ITEM.match(line) and previous_line.endswith(('：', ':')) and len(previous_line) <= 24 and not re.search(r'''[\d「」"']''', previous_line):
            yield previous_number, 'S13 冒号引列表', previous_line
        if line:
            previous_line, previous_number = line, n
        is_heading = HEADING.match(line) or (line.startswith('《') and line.endswith('》'))
        if not line or is_heading:
            yield from _paragraph(paragraph)
            paragraph = []
        if is_heading:
            heading = HEADING.sub('', line).strip('# ')
            if EMOJI.search(line):
                yield n, 'S1 标题带符号', line[:40]
            if heading and heading == previous:
                yield n, 'S2 重复标题', heading
            previous = heading
            first_heading = not seen_heading
            seen_heading = True
        elif line:
            if heading:
                first = re.split(r'[。！？!?；;]', line, maxsplit=1)[0]
                if first_heading and first == heading:
                    yield n, 'S2 开头重复标题', first
                if len(heading) >= 3 and heading in first:
                    yield n, 'S3 段首复述标题', first[:40]
            previous = heading = None
            paragraph.append((n, line))
    yield from _paragraph(paragraph)


def scan(text):
    """返回按原文行号排列的复核候选。"""
    findings = []
    for block in _prose_blocks(text):
        for n, line in block:
            for category, pattern in LEXICAL.items():
                for match in pattern.finditer(line):
                    findings.append(dict(line=n, category=category, rule=category, detail=match[0]))
        for n, rule, detail in _structure(block):
            findings.append(dict(line=n, category=rule, rule=rule, detail=detail))
    return sorted(findings, key=lambda f: f['line'])


def main():
    parser = argparse.ArgumentParser(description='列出中文写作复核候选')
    parser.add_argument('input', nargs='?', default='-', help='输入文件，默认从 stdin 读')
    parser.add_argument('-o', '--output', help='报告文件，默认输出到 stdout')
    args = parser.parse_args()
    try:
        text = sys.stdin.read() if args.input == '-' else Path(args.input).read_text(encoding='utf-8-sig')
        findings = scan(text)
        lines = [f'复核候选 {len(findings)} 处' if text.strip() else '输入为空，复核候选 0 处']
        lines.extend(f"L{f['line']} [{f['rule']}] {f['detail']}" for f in findings)
        result = '\n'.join(lines) + '\n'
        if args.output:
            Path(args.output).write_text(result, encoding='utf-8')
        else:
            sys.stdout.write(result)
    except (OSError, UnicodeError) as exc:
        parser.exit(1, f'读写失败：{exc}\n')


if __name__ == '__main__':
    main()
