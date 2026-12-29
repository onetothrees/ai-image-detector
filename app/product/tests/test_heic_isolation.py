# -*- coding: utf-8 -*-
"""HEIC 可选组件隔离测试（第六关 A）。

发布包默认不含含 x265(GPLv2) 的 pillow-heif wheel；本文件验证：
品牌嗅探、GPL 编码器判定、系统路径未实现时明确报错、以及在
子进程里以严格/禁用模式模拟发布包缺组件时的明确降级。
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

from product.heic_decode import HEIC不可用, HEIC状态, _含GPL编码器, _系统解码HEIC, 像HEIC

项目根 = Path(__file__).resolve().parents[2]
假HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64


class HEIC隔离测试(unittest.TestCase):
    def test_品牌嗅探只看内容(self):
        self.assertTrue(像HEIC(假HEIC))
        self.assertTrue(像HEIC(b"\x00\x00\x00\x18ftypmif1" + b"\x00" * 64))
        self.assertFalse(像HEIC(b"\xff\xd8\xff" + b"\x00" * 64))
        self.assertFalse(像HEIC(b"ftypheic"))

    def test_GPL编码器判定(self):
        self.assertTrue(_含GPL编码器(
            {"encoders": {"x265": "x265 HEVC encoder (4.3)"}}))
        self.assertFalse(_含GPL编码器(
            {"encoders": {"mask": "mask"},
             "decoders": {"libde265": "libde265 HEVC decoder"}}))
        self.assertFalse(_含GPL编码器(None))

    def test_状态结构如实(self):
        状态 = HEIC状态()
        for 键 in ("可用", "来源", "含GPL编码器", "说明", "模式"):
            self.assertIn(键, 状态)
        if 状态["可用"]:
            self.assertEqual(状态["来源"], "可选组件")

    def test_系统路径未实现明确报错(self):
        # 云端 Linux 无法验证 Windows 路径：必须抛明确降级，不得假装已通
        with self.assertRaises(HEIC不可用) as 上下文:
            _系统解码HEIC(假HEIC)
        self.assertIn("HEIC", str(上下文.exception))
        self.assertIn("JPG", str(上下文.exception))

    def _子进程校验(self, 环境增补):
        环境 = dict(os.environ, **环境增补)
        代码 = (
            "from product.detection_chain import HEIC可用, 校验图片, 图片问题\n"
            "print('HEIC可用=', HEIC可用)\n"
            "try:\n"
            "    校验图片(b'\\x00\\x00\\x00\\x18ftypheic' + b'\\x00' * 64)\n"
            "    print('未报错')\n"
            "except 图片问题 as e:\n"
            "    print('状态码=', e.状态码)\n"
            "    print('文案=', e)\n"
        )
        结果 = subprocess.run(
            [sys.executable, "-c", 代码], cwd=项目根, env=环境,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(结果.returncode, 0, 结果.stderr)
        return 结果.stdout

    def test_禁用模式明确降级(self):
        输出 = self._子进程校验({"AI_DETECTOR_HEIC": "off"})
        self.assertIn("HEIC可用= False", 输出)
        self.assertIn("状态码= 415", 输出)
        self.assertIn("转成 JPG", 输出)

    def test_严格模式拒绝GPL组件(self):
        # 开发 venv 的 wheel 含 x265：严格模式（发布门禁模拟）须拒绝启用；
        # 若将来换成仅解码构建则应可用——两种结果都须与含GPL标记一致。
        输出 = self._子进程校验({"AI_DETECTOR_HEIC_STRICT": "1"})
        if HEIC状态()["含GPL编码器"]:
            self.assertIn("HEIC可用= False", 输出)
            self.assertIn("状态码= 415", 输出)
        else:
            self.assertIn("HEIC可用= True", 输出)


if __name__ == "__main__":
    unittest.main()
