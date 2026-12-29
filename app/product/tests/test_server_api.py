# -*- coding: utf-8 -*-
"""服务器接口测试：令牌、监听地址、畸形/超大/超像素、格式、批量、改名不变性。

像素检测器用确定性假检测器注入（概率只由 bytes 决定），
真实模型另有冒烟测试与 46 张盲测复现脚本覆盖。
合成图全部在内存生成，项目内不落图片文件。
"""
import hashlib
import http.client
import inspect
import io
import json
import threading
import unittest

from PIL import Image

from product import config as 配置模块
from product.config import 配置
from product.detection_chain import 检测链
from product.server import 创建服务器


class 假检测器:
    """概率只由图片字节哈希决定，与文件名无关。"""

    def AI概率(self, 图片字节: bytes) -> float:
        return int.from_bytes(hashlib.sha256(图片字节).digest()[:2], "big") / 65535

    def 版本信息(self):
        return {"名称": "假检测器（测试）"}


def 合成图字节(格式="PNG", 尺寸=(64, 64), 颜色=(120, 160, 200)):
    缓冲 = io.BytesIO()
    Image.new("RGB", 尺寸, 颜色).save(缓冲, format=格式)
    return 缓冲.getvalue()


def 构造multipart(文件列表):
    边界 = "----test-boundary-7f3a"
    块 = []
    for 文件名, 内容 in 文件列表:
        块.append(f'--{边界}\r\nContent-Disposition: form-data; name="图片"; '
                  f'filename="{文件名}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
                  + 内容 + b"\r\n")
    块.append(f"--{边界}--\r\n".encode())
    return b"".join(块), f"multipart/form-data; boundary={边界}"


class 服务器接口测试(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.配置 = 配置(端口=0, 令牌="test-token-abc123")
        cls.服务器 = 创建服务器(cls.配置, 检测链(假检测器()))
        cls.端口 = cls.服务器.server_address[1]
        cls.线程 = threading.Thread(target=cls.服务器.serve_forever, daemon=True)
        cls.线程.start()

    @classmethod
    def tearDownClass(cls):
        cls.服务器.shutdown()
        cls.服务器.server_close()

    def 请求(self, 方法, 路径, 正文=None, 头=None):
        连接 = http.client.HTTPConnection("127.0.0.1", self.端口, timeout=30)
        连接.request(方法, 路径, body=正文, headers=头 or {})
        响应 = 连接.getresponse()
        数据 = 响应.read()
        连接.close()
        return 响应.status, 数据

    def 上传(self, 路径, 文件列表, 令牌="test-token-abc123"):
        正文, 类型 = 构造multipart(文件列表)
        头 = {"Content-Type": 类型}
        if 令牌 is not None:
            头["X-Access-Token"] = 令牌
        状态, 数据 = self.请求("POST", 路径, 正文, 头)
        return 状态, json.loads(数据)

    def test_只监听回环地址(self):
        self.assertEqual(self.服务器.server_address[0], "127.0.0.1")
        self.assertEqual(配置().监听地址, "127.0.0.1")

    def test_无令牌与错令牌拒绝(self):
        图 = 合成图字节()
        self.assertEqual(self.上传("/api/detect", [("a.png", 图)], 令牌=None)[0], 401)
        self.assertEqual(self.上传("/api/detect", [("a.png", 图)], 令牌="wrong")[0], 401)
        self.assertEqual(self.请求("GET", "/")[0], 401)
        self.assertEqual(self.请求("GET", "/api/health")[0], 401)

    def test_正确令牌单张检测(self):
        状态, 数据 = self.上传("/api/detect", [("照片.png", 合成图字节())])
        self.assertEqual(状态, 200)
        self.assertTrue(数据["成功"])
        self.assertEqual(数据["显示名"], "照片.png")
        结果 = 数据["结果"]
        for 字段 in ("结论", "方向", "可靠性", "证据清单", "模型版本", "能力边界"):
            self.assertIn(字段, 结果)
        self.assertIn("未校准", 结果["可靠性标注"])

    def test_JPG与WebP格式(self):
        for 格式, 名 in (("JPEG", "a.jpg"), ("WEBP", "a.webp")):
            状态, 数据 = self.上传("/api/detect", [(名, 合成图字节(格式))])
            self.assertEqual(状态, 200, 数据)
            self.assertTrue(数据["成功"])

    def test_畸形文件安全报错不崩溃(self):
        for 内容 in (b"", b"not an image at all", 合成图字节()[:40]):
            状态, 数据 = self.上传("/api/detect", [("坏.png", 内容)])
            self.assertIn(状态, (400, 415))
            self.assertFalse(数据["成功"])
        # 服务器仍存活
        状态, _ = self.请求("GET", "/api/health", 头={"X-Access-Token": "test-token-abc123"})
        self.assertEqual(状态, 200)

    def test_不支持格式明确报错(self):
        状态, 数据 = self.上传("/api/detect", [("a.gif", 合成图字节("GIF"))])
        self.assertEqual(状态, 415)
        self.assertIn("不支持", 数据["错误"])

    def test_超大文件拒绝(self):
        原上限 = 配置模块.单文件上限字节
        配置模块.单文件上限字节 = 1024
        try:
            状态, 数据 = self.上传("/api/detect", [("大.png", 合成图字节(尺寸=(400, 400)))])
            self.assertEqual(状态, 413)
            self.assertIn("过大", 数据["错误"])
        finally:
            配置模块.单文件上限字节 = 原上限

    def test_超像素拒绝(self):
        # 单边超限：20001×8 的 PNG 文件本身很小
        状态, 数据 = self.上传("/api/detect", [("宽.png", 合成图字节(尺寸=(20001, 8)))])
        self.assertEqual(状态, 413)
        self.assertIn("像素过大", 数据["错误"])

    def test_批量检测含单张失败不拖垮整批(self):
        文件列表 = [("一.png", 合成图字节(颜色=(10, 20, 30))),
                    ("坏.png", b"junk"),
                    ("二.jpg", 合成图字节("JPEG", 颜色=(200, 30, 30)))]
        状态, 数据 = self.上传("/api/batch", 文件列表)
        self.assertEqual(状态, 200)
        成功数 = [项["成功"] for 项 in 数据["结果列表"]]
        self.assertEqual(成功数, [True, False, True])

    def test_批量超张数拒绝(self):
        文件列表 = [(f"{i}.png", 合成图字节()) for i in range(配置模块.批量上限张数 + 1)]
        状态, _数据 = self.上传("/api/batch", 文件列表)
        self.assertEqual(状态, 413)

    def test_改名不变性(self):
        图 = 合成图字节(颜色=(77, 88, 99))
        结果集 = []
        for 名 in ("相机原图.jpg", "AI生成.png", "随便什么名字.webp", "../../etc/passwd.png"):
            状态, 数据 = self.上传("/api/detect", [(名, 图)])
            self.assertEqual(状态, 200)
            结果 = dict(数据["结果"])
            结果.pop("耗时秒")
            结果集.append(json.dumps(结果, ensure_ascii=False, sort_keys=True))
        self.assertEqual(len(set(结果集)), 1, "同图不同文件名结果必须一致")

    def test_检测入口只收bytes结构隔离(self):
        参数 = list(inspect.signature(检测链.检测).parameters)
        self.assertEqual(参数, ["self", "图片字节"])

    def test_界面与静态文件需令牌且无外部资源(self):
        状态, 数据 = self.请求("GET", "/?token=test-token-abc123")
        self.assertEqual(状态, 200)
        文本 = 数据.decode("utf-8")
        self.assertIn("它不能做什么", 文本)  # 能力边界收进 ⓘ 弹层（新版简洁界面）
        self.assertIn("权先生", 文本)
        self.assertIn("window.__访问令牌__", 文本)  # 令牌注入不破坏 JS 变量名
        self.assertNotIn("http://", 文本.replace("http://127.0.0.1", ""))
        # 零外部资源加载；仅允许 BY-SA 署名的两个用户点击链接（不自动请求）
        for 允许链接 in ("https://huggingface.co/nakas/gpttrace-img-v7",
                         "https://creativecommons.org/licenses/by-sa/4.0/"):
            self.assertIn(允许链接, 文本)
            文本 = 文本.replace(允许链接, "")
        self.assertNotIn("https://", 文本)
        for 路径 in ("/static/style.css?token=test-token-abc123", "/static/app.js?token=test-token-abc123"):
            self.assertEqual(self.请求("GET", 路径)[0], 200)
            self.assertEqual(self.请求("GET", 路径.split("?")[0])[0], 401)


if __name__ == "__main__":
    unittest.main()
