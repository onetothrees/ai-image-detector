# -*- coding: utf-8 -*-
"""分发形态启动入口：构建时复制为 app/launcher.py（ASCII 名供 start.bat 调用）。

职责：
- 把 app/ 加入 sys.path，启动 product.start 的后端（只监听 127.0.0.1）；
- 后台轮询 /api/health（带令牌），就绪后自动打开浏览器到令牌 URL；
  打开失败不影响后端，控制台已打印地址可手动打开；
- 端口/令牌/模型目录由 start.bat 经自检结果注入环境变量
  （AI_DETECTOR_PORT / AI_DETECTOR_TOKEN / AI_DETECTOR_MODEL_DIR），
  与 product/config.py 的既有约定一致，本文件不另设配置通道。

直接在云端仓库里运行本文件时，app/ 布局不存在，会明确报错；
云端开发请用 ``python -m product.start``（见 product/README.md）。
"""
from __future__ import annotations

import os
import secrets
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _就绪后开浏览器(端口: int, 令牌: str, 超时秒: float = 60.0):
    """轮询健康检查，就绪后打开浏览器。模型预热在后端后台进行，不阻塞开页。"""
    截止 = time.monotonic() + 超时秒
    while time.monotonic() < 截止:
        try:
            请求 = urllib.request.Request(
                f"http://127.0.0.1:{端口}/api/health",
                headers={"X-Access-Token": 令牌})
            with urllib.request.urlopen(请求, timeout=2) as 响应:
                if 响应.status == 200:
                    break
        except Exception:
            time.sleep(0.3)
    else:
        print("[启动] 后端在超时内未就绪，请看上方报错；"
              f"也可手动打开 http://127.0.0.1:{端口}/?token={令牌}", flush=True)
        return
    地址 = f"http://127.0.0.1:{端口}/?token={令牌}"
    print(f"[启动] 后端已就绪，正在打开浏览器：{地址}", flush=True)
    try:
        webbrowser.open(地址)
    except Exception as 异常:
        print(f"[启动] 自动打开浏览器失败（{异常}），请手动打开上面的地址。", flush=True)


def main() -> int:
    app目录 = Path(__file__).resolve().parent
    if not (app目录 / "product" / "start.py").is_file():
        print("[启动] 未找到 app/product/start.py：本入口只用于分发包布局，"
              "云端开发请用 python -m 产品.启动。", file=sys.stderr)
        return 3
    sys.path.insert(0, str(app目录))

    端口 = int(os.environ.get("AI_DETECTOR_PORT", "8765"))
    令牌 = os.environ.get("AI_DETECTOR_TOKEN", "")
    if not 令牌:
        # start.bat 路径不预生成令牌：此处生成并注入环境变量，
        # 后端配置读同一变量，保证自动打开的 URL 与后端一致。
        令牌 = secrets.token_urlsafe(24)
        os.environ["AI_DETECTOR_TOKEN"] = 令牌
    threading.Thread(target=_就绪后开浏览器, args=(端口, 令牌), daemon=True).start()

    from product.start import main as 后端主函数
    后端主函数()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
