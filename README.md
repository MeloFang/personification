# personification · 3.1.0

给已有中文稿做编辑：让读者少读一层套话，不让作者多背一个没说过的结论。

把整个 `personification` 目录放入技能目录。对话里贴上原稿，说「帮我去掉模板腔，保留数字、结构和语气」即可。也可以指定「只指出问题」或「可以调整段落顺序」。本技能不负责公文版式，不检测作者身份。

- [执行入口](SKILL.md)：三种任务、冲突处理、双向核对和交付方式。
- [改稿词典](references/ai-tone-patterns.md)：五组、26 个编辑问题；有些例子的最佳处理是保留。
- [证据说明](references/empirical-calibration.md)：研究来源、可用范围及未验证的部分。

## 可选：本地定位候选

从技能目录运行（Python 3，无第三方运行依赖）：

```bash
python scripts/scan_ai_tone.py 待改.txt
python scripts/scan_ai_tone.py 待改.txt -o 复核.txt
python -B -m unittest discover -s scripts -p test_scan_ai_tone.py -v
```

扫描器按 19 组词汇和 17 条结构规则报告原文行号、规则及片段，不修改输入、不联网、不打分。Markdown 围栏代码块跳过。正则看不出语义，例如真实纠错和假想反驳都可能采用「不是……而是……」；候选需要人看，零命中也不代表稿件没有问题。

许可见 [LICENSE](LICENSE)。
