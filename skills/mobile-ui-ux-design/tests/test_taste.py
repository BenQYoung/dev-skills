"""从两个 Skill 的目录分别运行真实命令，只在隔离的 CODEX_HOME 测试。"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

MOBILE = Path(__file__).resolve().parents[1]
YOUNG = MOBILE.parent / 'design-young-skill'
TASTE = MOBILE / 'scripts/taste.py'
PERSONAL = ['--personal']
IOS = ['--platform', 'ios']
BRAND = ['--brand', 'demo']
TOPIC = ['--topic', '首页.风格']


class SharedTaste(unittest.TestCase):
    """验证跨入口复用、同级冲突和撤销后的旧版本保护。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.home = root / 'home'
        self.env = dict(os.environ, CODEX_HOME=str(self.home))
        self.app = ['--root', str(root / 'app A')]
        self.other = ['--root', str(root / 'app B')]
        for app in [self.app, self.other]:
            Path(app[1]).mkdir()

    def invoke(self, *args, cwd=MOBILE, fail=False):
        """每次启动新进程，避免内存缓存掩盖持久化问题。"""
        proc = subprocess.run([sys.executable, TASTE, *args], env=self.env, cwd=cwd,
                              capture_output=True, text=True)
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def save(self, scope, rule, rev=0, **kwargs):
        return self.invoke('save', *scope, *TOPIC, '--rule', rule,
                           '--expected', str(rev), '--confirmed', **kwargs)

    def test_read_only_and_consent(self):
        self.assertEqual(self.invoke('resolve', *self.app)['effective'], [])
        self.invoke('save', *PERSONAL, *TOPIC, '--rule', 'A', fail=True)
        self.invoke('resolve', '--root', '', fail=True)
        self.invoke('save', *PERSONAL, *BRAND, *TOPIC, '--rule', 'A', '--confirmed', fail=True)
        self.assertFalse(self.home.exists())

    def test_precedence_and_isolation(self):
        self.save(PERSONAL, 'Y01')
        self.save(PERSONAL + IOS, 'Y02')
        self.save(self.app, 'Y03', cwd=YOUNG)
        self.save(self.app + BRAND, 'Y04')
        self.save(self.app + IOS, 'Y05')
        for scope, expected in [(self.other, 'Y01'), (self.other+IOS, 'Y02'),
                                (self.app, 'Y03'), (self.app+BRAND, 'Y04'), (self.app+IOS, 'Y05')]:
            actual = self.invoke('resolve', *scope, cwd=YOUNG)
            self.assertEqual([r['rule'] for r in actual['effective']], [expected])
        combined = self.app + BRAND + IOS
        result = self.invoke('resolve', *combined)
        self.assertEqual(result['effective'], [])
        self.assertEqual(len(result['conflicts'][0]['choices']), 2)
        self.save(combined, 'Y06')
        self.assertEqual(self.invoke('resolve', *combined)['effective'][0]['rule'], 'Y06')

    def test_equal_rules_and_topic_filter(self):
        self.save(self.app+BRAND, 'A')
        self.save(self.app+IOS, 'A')
        scope = self.app+BRAND+IOS
        self.assertEqual(len(self.invoke('resolve', *scope)['effective']), 1)
        self.assertEqual(self.invoke('resolve', *scope, '--topic', '其他')['effective'], [])
        self.assertEqual(self.invoke('inspect', *scope, *TOPIC), [])

    def test_revisions_and_fallback(self):
        self.save(PERSONAL, 'A')
        self.save(self.app, 'B')
        self.assertEqual(self.save(self.app, 'B', 1)['action'], 'unchanged')
        self.assertEqual(self.save(self.app, 'C', 1)['revision'], 2)
        self.save(self.app, 'B', 1, fail=True)
        self.invoke('forget', *self.app, *TOPIC, '--expected', '2', '--confirmed', cwd=YOUNG)
        self.assertEqual(self.invoke('show', *self.app), [])
        self.assertEqual(self.invoke('resolve', *self.app)['effective'][0]['source'], 'personal')
        old = self.invoke('inspect', *self.app, *TOPIC)[0]
        self.assertIsNone(old['rule'])
        self.assertIsNone(old['reason'])
        self.save(self.app, 'D', 0, fail=True)
        self.assertEqual(self.save(self.app, 'D', old['revision'])['revision'], 4)

    def test_preference_tie_break(self):
        # 只传已经确认的整组编号，避免把任意规则文本当作筛选条件。
        self.save(self.app, 'Y17')
        rule = self.invoke('resolve', *self.app, cwd=YOUNG)['effective'][0]['rule']

        def match(*flags):
            return subprocess.check_output(
                [sys.executable, 'scripts/match.py', '换机', '--intent', '选择', '--prefer', rule, *flags],
                cwd=YOUNG, env=self.env, text=True)

        self.assertTrue(match().startswith('Y17 '))
        self.assertNotIn('Y17 ', match('--exclude', 'Y17'))
        self.assertNotIn('Y17 ', match('--tone', '暗'))
        self.assertNotIn('Y44 ', match())


if __name__ == '__main__':
    unittest.main()
