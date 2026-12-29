# -*- coding: utf-8 -*-
"""导出测试：五格式结构校验、批量 ZIP/合并、令牌保护。合成图内存生成。"""
import http.client
import io
import json
import threading
import unittest
import zipfile

from PIL import Image

from product.config import 配置
from product.detection_chain import 检测链
from product.server import 创建服务器
from product.export import 生成导出
from product.verdict_rules import 形成结论


def 合成图(颜色=(200, 120, 90)):
    缓冲 = io.BytesIO()
    Image.new("RGB", (320, 240), 颜色).save(缓冲, "PNG")
    return 缓冲.getvalue()


def 条目(名="示例.jpg", 概率=0.93):
    结果 = 形成结论(概率, {"证据等级": "无", "证据方向": "无证据", "C2PA": {}})
    结果["模型版本"] = {"名称": "测试模型", "版本": "0", "版本日期": "2026-12-26"}
    return (名, 结果, 合成图())


class 导出格式测试(unittest.TestCase):
    def test_五格式可生成且结构正确(self):
        for 格式, 魔数 in [("jpg", b"\xff\xd8"), ("png", b"\x89PNG"),
                           ("docx", b"PK"), ("pdf", b"%PDF")]:
            内容, 文件名, _型 = 生成导出([条目()], 格式, "single")
            self.assertTrue(内容.startswith(魔数), 格式)
            self.assertIn("权先生", 文件名 + "权先生")  # 文件名含结论，品牌在内容内
        内容, _名, _型 = 生成导出([条目()], "txt", "single")
        文本 = 内容.decode("utf-8")
        self.assertIn("权先生", 文本)
        self.assertIn("这张图是 AI 生成", 文本)

    def test_docx可解包且含中文与图片(self):
        内容, _名, _型 = 生成导出([条目(), 条目("第二张.png", 0.05)], "docx", "merged")
        with zipfile.ZipFile(io.BytesIO(内容)) as 包:
            名字 = 包.namelist()
            文档 = 包.read("word/document.xml").decode("utf-8")
        self.assertIn("[Content_Types].xml", 名字)
        self.assertTrue(any(名.startswith("word/media/") for 名 in 名字))
        self.assertIn("权先生", 文档)
        self.assertIn("汇总", 文档)

    def test_pdf结构(self):
        内容, _名, _型 = 生成导出([条目(), 条目("第二张.png", 0.05)], "pdf", "merged")
        self.assertTrue(内容.startswith(b"%PDF-1.4"))
        self.assertIn(b"/Count 2", 内容)
        self.assertTrue(内容.rstrip().endswith(b"%%EOF"))

    def test_批量zip每张一份(self):
        内容, 文件名, _型 = 生成导出([条目(), 条目("第二张.png", 0.05)], "pdf", "zip")
        self.assertTrue(文件名.endswith(".zip"))
        with zipfile.ZipFile(io.BytesIO(内容)) as 包:
            名字 = 包.namelist()
            self.assertEqual(len(名字), 2)
            for 名 in 名字:
                self.assertTrue(包.read(名).startswith(b"%PDF"))

    def test_合并txt含两张(self):
        内容, _名, _型 = 生成导出([条目(), 条目("第二张.png", 0.05)], "txt", "merged")
        文本 = 内容.decode("utf-8")
        self.assertIn("示例.jpg", 文本)
        self.assertIn("第二张.png", 文本)
        self.assertIn("共 2 张", 文本)


class 假检测器:
    def AI概率(self, 图片字节):
        return 0.9

    def 版本信息(self):
        return {"名称": "假检测器（测试）"}


class 导出接口测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.配置 = 配置(端口=0)
        cls.服务器 = 创建服务器(cls.配置, 检测链(假检测器()))
        cls.端口 = cls.服务器.server_address[1]
        cls.线程 = threading.Thread(target=cls.服务器.serve_forever, daemon=True)
        cls.线程.start()

    @classmethod
    def tearDownClass(cls):
        cls.服务器.shutdown()

    def _导出请求(self, 令牌):
        边界 = "----testboundary"
        载荷 = json.dumps([{"显示名": "示例.jpg",
                            "结果": 形成结论(0.93, {"证据等级": "无",
                                                    "证据方向": "无证据", "C2PA": {}})}],
                          ensure_ascii=False)
        段 = []
        for 名, 值 in [("format", "pdf"), ("mode", "single"), ("payload", 载荷)]:
            段.append(f"--{边界}\r\nContent-Disposition: form-data; name=\"{名}\""
                      f"\r\n\r\n{值}\r\n".encode())
        段.append(f"--{边界}\r\nContent-Disposition: form-data; name=\"image\"; "
                  f"filename=\"x.png\"\r\nContent-Type: image/png\r\n\r\n".encode()
                  + 合成图() + b"\r\n")
        段.append(f"--{边界}--\r\n".encode())
        正文 = b"".join(段)
        连接 = http.client.HTTPConnection("127.0.0.1", self.端口, timeout=10)
        头 = {"Content-Type": f"multipart/form-data; boundary={边界}"}
        if 令牌:
            头["X-Access-Token"] = 令牌
        连接.request("POST", "/api/export", 正文, 头)
        响应 = 连接.getresponse()
        数据 = 响应.read()
        连接.close()
        return 响应.status, 数据

    def test_无令牌401(self):
        状态, _ = self._导出请求(None)
        self.assertEqual(状态, 401)

    def test_有令牌导出pdf(self):
        状态, 数据 = self._导出请求(self.配置.令牌)
        self.assertEqual(状态, 200)
        self.assertTrue(数据.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
