import subprocess
import sys
import unittest

import scan_ai_tone as scanner


class ScannerTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(scanner.PATTERNS), 19)

    def test_empty(self):
        self.assertEqual(scanner.scan(' \n\t'), [])

    def test_case_and_boundaries(self):
        self.assertEqual([f['detail'] for f in scanner.scan('SeAmLeSs SEAMLESS devalue')], ['SeAmLeSs', 'SEAMLESS'])

    def test_paper_and_contact(self):
        self.assertEqual(scanner.scan('本文研究语言模型的训练数据。\n如有疑问欢迎联系作者。'), [])

    def test_contrast(self):
        self.assertEqual(scanner.scan('偶尔是晴天，反而是雨天居多。'), [])
        self.assertTrue(scanner.scan('不是简单相加，而是重新组合。'))

    def test_assistant_phrase(self):
        self.assertTrue(scanner.scan('作为一个 AI，我无法回答。'))

    def test_fences(self):
        text = '````py\n```\n# → 赋能\n````\n~~~\n说白了：赋能\n~~~\n正文\n赋能\n~~~\n赋能'
        self.assertEqual([(f['line'], f['detail']) for f in scanner.scan(text)], [(9, '赋能')])

    def test_fence_breaks_structure(self):
        self.assertFalse(any(f['rule'].startswith('S13 ') for f in scanner.scan('如下：\n```\nx\n```\n- 苹果')))

    def test_sentence_location(self):
        findings = scanner.scan('正文\n甲——乙——丙。')
        self.assertEqual([f['line'] for f in findings if f['rule'].startswith('S5 ')], [2])

    def test_structural_inventory(self):
        examples = [
            '# → 标题', '# 标题\n# 标题', '# 春天来了\n春天来了。',
            '该项目开工。该项目停工。该项目复工。', '甲——乙——丙',
            '有温度、有厚度、有深度', '通知被退回。', '**甲**：一\n**乙**：二\n**丙**：三',
            '近年来，' + '天气晴朗。' * 30, '首先甲，其次乙，最后丙。',
            '听起来不错。', '完成了对系统的优化。', '如下：\n- 苹果',
            '一句话总结：明天交货。', '说白了，今年缺水。', '工具像一位导师。', '然而，下雨了。',
        ]
        for number, text in enumerate(examples, 1):
            with self.subTest(rule=number):
                self.assertIn(f'S{number}', [f['rule'].split()[0] for f in scanner.scan(text)])

    def test_audit_examples(self):
        self.assertTrue(scanner.scan('This is a GAME CHANGER.'))
        self.assertEqual(scanner.scan('如有疑问欢迎联系办公室。'), [])
        self.assertEqual(scanner.scan('```text\n会议不是周三，而是周四。\n```'), [])
        for text in ('会议不是周三，而是周四。', '本文比较两个语言模型在摘要任务中的表现。', '当气温低于零度时，管道需要保温。'):
            result = subprocess.run([sys.executable, '-X', 'utf8', scanner.__file__, '-'], input=text, capture_output=True, encoding='utf-8', check=True)
            self.assertIn('复核候选', result.stdout)
            self.assertNotRegex(result.stdout, 'AI自曝|Floor|风险|绝不放行|必须改')

    def test_cli(self):
        for text in ('', '赋能'):
            result = subprocess.run([sys.executable, '-X', 'utf8', scanner.__file__, '-'], input=text, capture_output=True, encoding='utf-8', check=True)
            self.assertIn('复核候选', result.stdout)
            self.assertNotRegex(result.stdout, 'Floor|Reflex|风险|评分|放行|像人写')


if __name__ == '__main__':
    unittest.main()
