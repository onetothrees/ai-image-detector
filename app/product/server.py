# -*- coding: utf-8 -*-
"""本地后端：仅标准库 http.server，零新增框架依赖。

安全底线（规格第 6 节）：
- 只监听 127.0.0.1（配置写死，不可改）；
- 随机访问令牌：无/错令牌一律 401（常数时间比较）；日志不记录令牌；
- 文件大小/批量/像素上限在检测链与本层双重把关；
- 畸形文件安全报错 JSON，不崩溃；
- 零遥测、无外部请求；静态文件纯本地。
文件名隔离：multipart 解析出的文件名只作“显示名”回显给界面，
传给检测链的只有 bytes（见 _处理检测），结构上无法参与判断。
"""
from __future__ import annotations

import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import config as 配置模块
from .detection_chain import 图片问题
from .pixel_detector import 模型未就绪
from .export import 生成导出

_静态目录 = Path(__file__).parent / "static"
_静态文件 = {"index.html": "text/html; charset=utf-8",
             "style.css": "text/css; charset=utf-8",
             "app.js": "text/javascript; charset=utf-8"}
# URL 路径与请求头必须 ASCII（HTTP 规范，浏览器对中文头名直接抛错），
# 故路由用英文、磁盘文件与界面文案保持中文
_静态路由 = {"style.css": "style.css", "app.js": "app.js"}


def 解析multipart(正文: bytes, 内容类型: str):
    """最小 multipart/form-data 解析，返回 [(字段名, 显示名或None, bytes)]。

    只处理浏览器 FormData 的标准形态；解析失败抛 ValueError 由上层转 400。
    """
    匹配 = re.search(r'boundary="?([^";]+)"?', 内容类型 or "")
    if not 匹配:
        raise ValueError("缺少 multipart boundary")
    边界 = b"--" + 匹配.group(1).encode()
    部分列表 = []
    for 段 in 正文.split(边界):
        if not 段 or 段 in (b"--", b"--\r\n", b"\r\n"):
            continue
        if 段.startswith(b"\r\n"):
            段 = 段[2:]
        if 段.endswith(b"--"):
            段 = 段[:-2]
        if 段.endswith(b"\r\n"):
            段 = 段[:-2]
        头, 分隔, 内容 = 段.partition(b"\r\n\r\n")
        if not 分隔:
            continue
        头文本 = 头.decode("utf-8", "replace")
        字段 = re.search(r'name="([^"]*)"', 头文本)
        文件名 = re.search(r'filename="([^"]*)"', 头文本)
        显示名 = None
        if 文件名:
            # 只保留基名作显示，剥掉任何路径成分
            显示名 = re.split(r"[\\/]", unquote(文件名.group(1)))[-1][:120] or "未命名图片"
        部分列表.append((字段.group(1) if 字段 else "", 显示名, 内容))
    return 部分列表


def 创建服务器(配置, 检测链实例):
    """返回已绑定 127.0.0.1 的 ThreadingHTTPServer（端口 0 = 随机，测试用）。"""

    class 处理器(BaseHTTPRequestHandler):
        server_version = "AI-Image-Detector/0.1"  # 响应头必须 ASCII
        sys_version = ""
        protocol_version = "HTTP/1.1"

        # 日志不含查询串，避免令牌落日志
        def log_message(self, 格式, *参数):
            import sys
            print(f"[本地后端] {self.command} {urlparse(self.path).path} "
                  f"{参数[1] if len(参数) > 1 else ''}", file=sys.stderr)

        def _令牌正确(self, 查询):
            提供 = (self.headers.get("X-Access-Token")
                    or (self.headers.get("Authorization", "").removeprefix("Bearer ").strip())
                    or (查询.get("token") or [""])[0])
            return bool(提供) and secrets.compare_digest(提供, 配置.令牌)

        def _发JSON(self, 状态码, 对象):
            正文 = json.dumps(对象, ensure_ascii=False).encode("utf-8")
            self.send_response(状态码)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(正文)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(正文)

        def _发静态(self, 文件名):
            路径 = _静态目录 / 文件名
            if 文件名 not in _静态文件 or not 路径.is_file():
                return self._发JSON(404, {"错误": "找不到该页面。"})
            内容 = 路径.read_bytes()
            if 文件名 == "index.html":
                内容 = 内容.replace("__令牌值__".encode(), 配置.令牌.encode())
            self.send_response(200)
            self.send_header("Content-Type", _静态文件[文件名])
            self.send_header("Content-Length", str(len(内容)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(内容)

        def do_GET(self):
            解析 = urlparse(self.path)
            查询 = parse_qs(解析.query)
            if not self._令牌正确(查询):
                return self._发JSON(401, {"错误": "访问令牌缺失或不正确。请用启动时打印的完整地址打开。"})
            if 解析.path in ("/", "/index.html"):
                return self._发静态("index.html")
            if 解析.path.startswith("/static/"):
                return self._发静态(_静态路由.get(解析.path.removeprefix("/static/"), ""))
            if 解析.path == "/api/health":
                from .heic_decode import HEIC状态
                状态 = HEIC状态()
                return self._发JSON(200, {"状态": "正常", "HEIC解码可用": 状态["可用"],
                                          "HEIC解码来源": 状态["来源"],
                                          "HEIC含GPL编码器": 状态["含GPL编码器"],
                                          "单文件上限MiB": 配置模块.单文件上限字节 // 1048576,
                                          "批量上限张数": 配置模块.批量上限张数})
            return self._发JSON(404, {"错误": "未知路径。"})

        def do_POST(self):
            解析 = urlparse(self.path)
            查询 = parse_qs(解析.query)
            if not self._令牌正确(查询):
                return self._发JSON(401, {"错误": "访问令牌缺失或不正确。"})
            if 解析.path not in ("/api/detect", "/api/batch", "/api/export"):
                return self._发JSON(404, {"错误": "未知路径。"})
            try:
                长度 = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                长度 = 0
            if 长度 <= 0:
                return self._发JSON(400, {"错误": "请求体为空。"})
            if 长度 > 配置模块.批量总上限字节 + 1048576:
                return self._发JSON(413, {"错误": "请求体过大，超过批量总上限。"})
            正文 = self.rfile.read(长度)
            try:
                部分列表 = 解析multipart(正文, self.headers.get("Content-Type", ""))
            except ValueError as 异常:
                return self._发JSON(400, {"错误": f"上传格式不正确：{异常}（请用 multipart/form-data）。"})
            if 解析.path == "/api/export":
                return self._处理导出(部分列表)
            文件列表 = [(显示名, 内容) for _字段, 显示名, 内容 in 部分列表 if 显示名 is not None]
            if not 文件列表:
                return self._发JSON(400, {"错误": "没有收到图片文件。"})
            if 解析.path == "/api/detect":
                显示名, 内容 = 文件列表[0]
                状态码, 对象 = self._检测一张(显示名, 内容)
                return self._发JSON(状态码, 对象)
            if len(文件列表) > 配置模块.批量上限张数:
                return self._发JSON(413, {"错误": f"批量上限 {配置模块.批量上限张数} 张，收到 {len(文件列表)} 张。"})
            结果列表 = []
            for 显示名, 内容 in 文件列表:
                _状态码, 对象 = self._检测一张(显示名, 内容)
                结果列表.append(对象)
            return self._发JSON(200, {"结果列表": 结果列表})

        def _处理导出(self, 部分列表):
            """导出：字段 format/mode/payload(JSON) + 图片文件（顺序与 payload 对应）。
            结果 JSON 由前端回传（本机令牌保护下），图片字节只作缩略图。"""
            from urllib.parse import quote
            字段 = {名: 内容.decode("utf-8", "replace")
                    for 名, 显示名, 内容 in 部分列表 if 显示名 is None}
            文件列表 = [内容 for _名, 显示名, 内容 in 部分列表 if 显示名 is not None]
            try:
                载荷 = json.loads(字段.get("payload", "[]"))
                条目列表 = []
                for 序号, 项 in enumerate(载荷):
                    条目列表.append((str(项.get("显示名", "图片"))[:120],
                                     项.get("结果") or {},
                                     文件列表[序号] if 序号 < len(文件列表) else None))
                if not 条目列表:
                    return self._发JSON(400, {"错误": "没有可导出的结果。"})
                内容, 文件名, 类型 = 生成导出(条目列表, 字段.get("format", "txt"),
                                              字段.get("mode", "single"))
            except (ValueError, KeyError, TypeError) as 异常:
                return self._发JSON(400, {"错误": f"导出参数不正确：{异常}"})
            self.send_response(200)
            self.send_header("Content-Type", 类型)
            self.send_header("Content-Length", str(len(内容)))
            self.send_header("Content-Disposition",
                             f"attachment; filename*=UTF-8''{quote(文件名)}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(内容)

        def _检测一张(self, 显示名, 图片字节):
            """显示名只回显；检测链只收到 bytes。单张失败不影响批量其余。"""
            try:
                结果 = 检测链实例.检测(图片字节)
                return 200, {"显示名": 显示名, "成功": True, "结果": 结果}
            except 图片问题 as 异常:
                return 异常.状态码, {"显示名": 显示名, "成功": False, "错误": str(异常)}
            except 模型未就绪 as 异常:
                return 503, {"显示名": 显示名, "成功": False, "错误": str(异常)}
            except Exception as 异常:  # 兜底：安全报错，不崩溃、不泄栈
                import traceback
                traceback.print_exc()
                return 500, {"显示名": 显示名, "成功": False,
                             "错误": f"检测失败（{type(异常).__name__}），请重试或换一张图。"}

    服务器 = ThreadingHTTPServer((配置.监听地址, 配置.端口), 处理器)
    服务器.daemon_threads = True
    return 服务器
