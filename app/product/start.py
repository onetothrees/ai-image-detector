# -*- coding: utf-8 -*-
"""启动入口：python -m product.start [--端口 8765] [--模型目录 路径] [--设备 cpu|cuda|auto]

只监听 127.0.0.1；启动后打印带随机令牌的本机地址，用浏览器打开即可。
图片不出本机，零遥测。Ctrl+C 停止。
"""
from __future__ import annotations

import argparse
import io
import threading
from pathlib import Path

from .config import 配置
from .detection_chain import 检测链
from .server import 创建服务器
from .pixel_detector import 选择像素检测器


def _预热(检测器):
    """后台用内存合成图预加载模型，首张检测不等待加载；失败只提示不退出。"""
    try:
        from PIL import Image
        缓冲 = io.BytesIO()
        Image.new("RGB", (64, 64), (128, 128, 128)).save(缓冲, format="PNG")
        检测器.AI概率(缓冲.getvalue())
        print("[本地后端] 模型预热完成。", flush=True)
    except Exception as 异常:
        print(f"[本地后端] 模型预热失败（首张检测时会重试并报错）：{异常}", flush=True)


def main():
    解析器 = argparse.ArgumentParser(description="AI 图片鉴别器本地后端（只监听 127.0.0.1）")
    解析器.add_argument("--端口", type=int, default=None)
    解析器.add_argument("--模型目录", default=None, help="模型包目录（项目外），或 model.safetensors 路径")
    解析器.add_argument("--设备", choices=["cpu", "cuda", "auto"], default=None)
    参数 = 解析器.parse_args()

    配置实例 = 配置()
    if 参数.端口 is not None:
        配置实例.端口 = 参数.端口
    if 参数.模型目录:
        配置实例.模型目录 = Path(参数.模型目录).expanduser()
    if 参数.设备:
        配置实例.设备 = 参数.设备

    检测器 = 选择像素检测器(配置实例)
    服务器 = 创建服务器(配置实例, 检测链(检测器))
    实际端口 = 服务器.server_address[1]
    print("AI 图片鉴别器已启动（只监听 127.0.0.1，图片不出本机，零遥测）", flush=True)
    print(f"请用浏览器打开：http://127.0.0.1:{实际端口}/?token={配置实例.令牌}", flush=True)
    print(f"像素模型：{检测器.名称}；权重：{检测器.权重路径}", flush=True)
    threading.Thread(target=_预热, args=(检测器,), daemon=True).start()
    try:
        服务器.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。", flush=True)
    finally:
        服务器.server_close()


if __name__ == "__main__":
    main()
