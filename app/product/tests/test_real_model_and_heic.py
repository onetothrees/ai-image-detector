# -*- coding: utf-8 -*-
"""真实模型冒烟 + HEIC 可选组件测试（缺权重/依赖时跳过并说明）。

合成图在内存生成；HEIC 测试图由 pillow-heif 在内存编码（仅测试，
产品本身只解码不编码，避免 x265 GPL 编码器进入产品路径）。
"""
import io
import unittest

from PIL import Image

from product.config import 配置
from product.detection_chain import HEIC可用, 检测链, 图片问题, 校验图片


def 合成图字节(格式="PNG", 尺寸=(320, 240)):
    缓冲 = io.BytesIO()
    图 = Image.new("RGB", 尺寸)
    图.putdata([((x * 255) // 尺寸[0], (y * 255) // 尺寸[1], 128)
                for y in range(尺寸[1]) for x in range(尺寸[0])])
    图.save(缓冲, format=格式)
    return 缓冲.getvalue()


class 真实模型测试(unittest.TestCase):
    def test_主力模型合成图概率合法且确定(self):
        配置实例 = 配置()
        if not 配置实例.权重路径.is_file():
            self.skipTest(f"权重不在默认位置：{配置实例.权重路径}")
        from product.pixel_detector import 选择像素检测器
        配置实例.设备 = "cpu"
        检测器 = 选择像素检测器(配置实例)
        链 = 检测链(检测器)
        图 = 合成图字节()
        结果1 = 链.检测(图)
        结果2 = 链.检测(图)
        self.assertTrue(0.0 <= 结果1["AI概率_像素"] <= 1.0)
        self.assertEqual(结果1["AI概率_像素"], 结果2["AI概率_像素"])
        self.assertTrue(结果1["模型版本"]["权重与钉版一致"])
        if 检测器.名称 == "GPTTrace-v7":  # BY-SA 署名必须随结果输出
            self.assertIn("CC BY-SA 4.0", 结果1["模型版本"]["署名"])
            self.assertIn("像素检测（GPTTrace v7）",
                          [项["名称"] for 项 in 结果1["证据清单"]])


class HEIC测试(unittest.TestCase):
    def test_HEIC解码或明确报错(self):
        if HEIC可用:
            缓冲 = io.BytesIO()
            Image.new("RGB", (64, 48), (200, 100, 50)).save(缓冲, format="HEIF")
            信息 = 校验图片(缓冲.getvalue())
            self.assertEqual(信息["格式"], "HEIF")
            self.assertEqual((信息["宽度"], 信息["高度"]), (64, 48))
        else:
            假HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
            with self.assertRaises(图片问题) as 上下文:
                校验图片(假HEIC)
            self.assertIn("HEIC", str(上下文.exception))


if __name__ == "__main__":
    unittest.main()
