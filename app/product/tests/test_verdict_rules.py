# -*- coding: utf-8 -*-
"""结论规则纯函数测试：四档、可靠性封顶、合并表述、编辑诚实边界。"""
import unittest

from product.verdict_rules import 形成结论


def 元数据(等级="无", 方向="无证据", 类别="无", **额外):
    基础 = {"证据等级": 等级, "证据方向": 方向, "C2PA_AI来源类别": 类别,
            "C2PA": {"validation_state": None, "签名者": None},
            "EXIF_Make": None, "EXIF_Model": None, "EXIF_Software": None,
            "EXIF曝光字段": [], "生成工具关键词命中": [], "有parameters文本块": False}
    基础.update(额外)
    return 基础


class 结论规则测试(unittest.TestCase):
    def test_强证据单独成规(self):
        结果 = 形成结论(0.01, 元数据("强", "AI", "整图生成",
                                     C2PA={"validation_state": "Valid", "签名者": "示例"}))
        self.assertEqual(结果["结论"], "AI生成")
        self.assertEqual(结果["可靠性"], "高")
        self.assertIn("未校准", 结果["可靠性标注"])

    def test_复合声明进编辑档且不定位(self):
        结果 = 形成结论(0.01, 元数据("强", "AI", "复合AI编辑",
                                     C2PA={"validation_state": "Valid", "签名者": "示例"}))
        self.assertEqual(结果["结论"], "疑似AI编辑或不确定")
        self.assertIn("不给区域定位", 结果["理由"])

    def test_中证据像素反向仍定AI但降可靠性(self):
        结果 = 形成结论(0.02, 元数据("中", "AI", 生成工具关键词命中=["comfyui"]))
        self.assertEqual((结果["结论"], 结果["可靠性"]), ("AI生成", "中"))
        结果2 = 形成结论(0.9, 元数据("中", "AI", 生成工具关键词命中=["comfyui"]))
        self.assertEqual(结果2["可靠性"], "高")

    def test_像素判AI无佐证封顶中(self):
        self.assertEqual(形成结论(0.99, 元数据())["可靠性"], "中")
        低 = 形成结论(0.6, 元数据())
        self.assertEqual((低["结论"], 低["可靠性"]), ("AI生成", "低"))

    def test_相机原图需EXIF齐全(self):
        结果 = 形成结论(0.01, 元数据("弱", "真实", EXIF_Make="Apple", EXIF_Model="iPhone",
                                     EXIF曝光字段=["ExposureTime"]))
        self.assertEqual((结果["结论"], 结果["可靠性"]), ("相机原图", "中"))

    def test_无区分依据合并表述不硬分(self):
        结果 = 形成结论(0.01, 元数据())
        self.assertIn("未能区分", 结果["结论"])
        self.assertEqual(结果["方向"], "真实")

    def test_编辑软件痕迹判非AI数字图像低可靠性(self):
        结果 = 形成结论(0.01, 元数据(EXIF_Software="Adobe Photoshop"))
        self.assertEqual((结果["结论"], 结果["可靠性"]), ("非AI数字图像", "低"))

    def test_像素与相机EXIF强冲突进不确定档(self):
        结果 = 形成结论(0.95, 元数据("弱", "真实", EXIF_Make="Apple", EXIF_Model="iPhone"))
        self.assertEqual(结果["结论"], "疑似AI编辑或不确定")
        self.assertEqual(结果["可靠性"], "低")

    def test_能力边界明示编辑未验证(self):
        结果 = 形成结论(0.01, 元数据())
        self.assertTrue(any("尚未验证" in 句 for 句 in 结果["能力边界"]))
        self.assertTrue(all("方向" in 项 and "强度" in 项 for 项 in 结果["证据清单"]))


if __name__ == "__main__":
    unittest.main()
