# -*- coding: utf-8 -*-
"""破坏链：模拟图片传播中的劣化，输入输出均为 bytes，参数可配置、种子固定可复现。

统一约定
--------
- 所有破坏先按 EXIF 方向摆正、转 RGB（透明底合成白底），输出丢弃全部元数据。
  注意：这意味着破坏后 EXIF/C2PA 等元数据证据必然消失——破坏链测的是
  像素层稳健性，元数据通道要单独测，不要混为一谈。
- 除 JPEG/WebP 转码档外，输出 PNG（无损），避免二次压缩污染单一变量。
- 噪声用固定种子的均匀噪声（幅度参数控制），同种子同输入输出逐字节一致。
- 截图模拟是近似：缩放 + 纯色边框 + 顶部状态栏色块/圆点，只模拟
  “画面被缩放并嵌进界面”的几何与压缩效果，不模拟真实系统 UI 字体、
  图标细节、摩尔纹、二次拍摄等。报告里引用截图档成绩时须注明近似性。
"""
from __future__ import annotations

import io
import random
from dataclasses import dataclass
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

默认最大像素 = 50_000_000  # 防畸形大图吃内存；评测图一般远小于此


def _解码(图片字节: bytes, 最大像素: int = 默认最大像素) -> Image.Image:
    if not isinstance(图片字节, (bytes, bytearray)):
        raise TypeError(f"图片字节必须是 bytes，收到 {type(图片字节).__name__}")
    try:
        with Image.open(io.BytesIO(bytes(图片字节))) as 图:
            if 图.width * 图.height > 最大像素:
                raise ValueError(f"图片像素数 {图.width}×{图.height} 超过上限 {最大像素}")
            图 = ImageOps.exif_transpose(图)
            if 图.mode in ("RGBA", "LA", "P"):
                图 = 图.convert("RGBA")
                白底 = Image.new("RGBA", 图.size, (255, 255, 255, 255))
                图 = Image.alpha_composite(白底, 图)
            return 图.convert("RGB")
    except ValueError:
        raise
    except Exception as 异常:
        raise ValueError(f"图片无法解码：{异常}") from 异常


def _编码(图: Image.Image, 格式: str = "PNG", 质量: Optional[int] = None) -> bytes:
    缓冲 = io.BytesIO()
    if 格式 == "JPEG":
        图.save(缓冲, format="JPEG", quality=质量 if 质量 is not None else 90)
    elif 格式 == "WEBP":
        图.save(缓冲, format="WEBP", quality=质量 if 质量 is not None else 90)
    else:
        图.save(缓冲, format="PNG")
    return 缓冲.getvalue()


def _校验比例(比例: float, 名称: str, 上限: float = 1.0):
    if not isinstance(比例, (int, float)) or isinstance(比例, bool) or not (0 < 比例 <= 上限):
        raise ValueError(f"{名称}必须是 (0, {上限}] 的数，收到：{比例!r}")


def JPEG压缩(图片字节: bytes, 质量: int = 75) -> bytes:
    """JPEG 重压缩。质量 1–100，越低破坏越重。"""
    if not isinstance(质量, int) or isinstance(质量, bool) or not (1 <= 质量 <= 100):
        raise ValueError(f"JPEG 质量必须是 1–100 的整数，收到：{质量!r}")
    return _编码(_解码(图片字节), "JPEG", 质量)


def WebP转码(图片字节: bytes, 质量: int = 80) -> bytes:
    """WebP 转码（社交平台常见）。质量 1–100。"""
    if not isinstance(质量, int) or isinstance(质量, bool) or not (1 <= 质量 <= 100):
        raise ValueError(f"WebP 质量必须是 1–100 的整数，收到：{质量!r}")
    return _编码(_解码(图片字节), "WEBP", 质量)


def 缩放(图片字节: bytes, 比例: float = 0.5) -> bytes:
    """等比缩放。比例 <1 缩小（常见），>1 放大（上限 4）。"""
    _校验比例(比例, "缩放比例", 上限=4.0)
    图 = _解码(图片字节)
    新宽 = max(1, round(图.width * 比例))
    新高 = max(1, round(图.height * 比例))
    return _编码(图.resize((新宽, 新高), Image.Resampling.LANCZOS))


def 裁剪(图片字节: bytes, 保留比例: float = 0.8) -> bytes:
    """中心裁剪，宽高各保留 保留比例（0–1）。"""
    _校验比例(保留比例, "裁剪保留比例")
    图 = _解码(图片字节)
    新宽 = max(1, round(图.width * 保留比例))
    新高 = max(1, round(图.height * 保留比例))
    左 = (图.width - 新宽) // 2
    上 = (图.height - 新高) // 2
    return _编码(图.crop((左, 上, 左 + 新宽, 上 + 新高)))


def 截图模拟(图片字节: bytes, 缩放比例: float = 0.75, 边框宽度: int = 12,
             状态栏高度: int = 36, 输出JPEG质量: Optional[int] = 85) -> bytes:
    """截图模拟（近似）：画面缩放后嵌入边框，顶部加状态栏色块与圆点，
    默认再 JPEG 压缩模拟截图分享的二次压缩；输出JPEG质量=None 则输出 PNG。

    近似性说明：不模拟真实系统 UI、字体、图标、通知栏细节与摩尔纹，
    只复现“缩放 + 界面边框 + 二次压缩”的主要劣化因素。
    """
    _校验比例(缩放比例, "截图缩放比例")
    if not isinstance(边框宽度, int) or 边框宽度 < 0:
        raise ValueError(f"边框宽度必须是非负整数，收到：{边框宽度!r}")
    if not isinstance(状态栏高度, int) or 状态栏高度 < 0:
        raise ValueError(f"状态栏高度必须是非负整数，收到：{状态栏高度!r}")
    图 = _解码(图片字节)
    内宽 = max(1, round(图.width * 缩放比例))
    内高 = max(1, round(图.height * 缩放比例))
    内图 = 图.resize((内宽, 内高), Image.Resampling.LANCZOS)
    总宽 = 内宽 + 边框宽度 * 2
    总高 = 内高 + 边框宽度 * 2 + 状态栏高度
    画布 = Image.new("RGB", (总宽, 总高), (24, 24, 28))  # 深色边框/状态栏底
    画布.paste(内图, (边框宽度, 边框宽度 + 状态栏高度))
    if 状态栏高度 > 0:
        笔 = ImageDraw.Draw(画布)
        # 状态栏示意元素：左侧时间色块、右侧信号/电量色块与圆点（非真实 UI）
        栏上 = 边框宽度
        栏下 = 边框宽度 + 状态栏高度
        块高 = max(4, 状态栏高度 // 3)
        块上 = 栏上 + (状态栏高度 - 块高) // 2
        笔.rectangle([边框宽度 + 10, 块上, 边框宽度 + 58, 块上 + 块高], fill=(230, 230, 230))
        右 = 总宽 - 边框宽度 - 10
        笔.rectangle([右 - 34, 块上, 右, 块上 + 块高], outline=(230, 230, 230), width=2)
        笔.rectangle([右 - 30, 块上 + 2, 右 - 12, 块上 + 块高 - 2], fill=(230, 230, 230))
        for 序号 in range(3):
            圆心x = 右 - 52 - 序号 * 16
            圆心y = (栏上 + 栏下) // 2
            半径 = max(2, 状态栏高度 // 8)
            笔.ellipse([圆心x - 半径, 圆心y - 半径, 圆心x + 半径, 圆心y + 半径],
                       fill=(230, 230, 230))
    if 输出JPEG质量 is not None:
        if not isinstance(输出JPEG质量, int) or not (1 <= 输出JPEG质量 <= 100):
            raise ValueError(f"输出JPEG质量必须是 1–100 整数或 None，收到：{输出JPEG质量!r}")
        return _编码(画布, "JPEG", 输出JPEG质量)
    return _编码(画布)


def 模糊(图片字节: bytes, 半径: float = 1.5) -> bytes:
    """高斯模糊。半径越大越糊。"""
    if not isinstance(半径, (int, float)) or isinstance(半径, bool) or 半径 < 0:
        raise ValueError(f"模糊半径必须是非负数，收到：{半径!r}")
    return _编码(_解码(图片字节).filter(ImageFilter.GaussianBlur(radius=float(半径))))


def 加噪声(图片字节: bytes, 幅度: int = 12, 种子: int = 42) -> bytes:
    """加均匀噪声：每像素每通道加 [-幅度, +幅度] 的均匀随机量。

    用固定种子生成随机字节 + Pillow 查表/加法（C 实现），大图也快；
    同种子同输入输出逐字节可复现。幅度 0–127。
    """
    if not isinstance(幅度, int) or isinstance(幅度, bool) or not (0 <= 幅度 <= 127):
        raise ValueError(f"噪声幅度必须是 0–127 的整数，收到：{幅度!r}")
    图 = _解码(图片字节)
    if 幅度 == 0:
        return _编码(图)
    随机源 = random.Random(种子)
    # 单通道噪声图：随机字节经查表映射到 [128-幅度, 128+幅度]，再与原图相加减 128。
    噪声字节 = 随机源.randbytes(图.width * 图.height)
    噪声图 = Image.frombytes("L", 图.size, 噪声字节)
    查表 = [128 + round((值 - 127.5) / 127.5 * 幅度) for 值 in range(256)]
    噪声图 = 噪声图.point(查表).convert("RGB")
    结果 = ImageChops.add(图, 噪声图, scale=1.0, offset=-128)
    return _编码(结果)


@dataclass
class 破坏档位:
    """一个可命名的破坏预设：函数 + 参数。应用时可叠加种子（仅噪声用）。"""

    名称: str
    函数: object
    参数: dict

    def 应用(self, 图片字节: bytes, 种子: int = 42) -> bytes:
        参数 = dict(self.参数)
        if self.函数 is 加噪声:
            参数.setdefault("种子", 种子)
        return self.函数(图片字节, **参数)


# 标准破坏档位：报告时逐档单独出指标（见 指标.破坏链分档指标），不报单一总分。
标准档位 = {
    档位.名称: 档位 for 档位 in [
        破坏档位("原始", lambda 字节: bytes(字节), {}),
        破坏档位("JPEG-Q90", JPEG压缩, {"质量": 90}),
        破坏档位("JPEG-Q75", JPEG压缩, {"质量": 75}),
        破坏档位("JPEG-Q50", JPEG压缩, {"质量": 50}),
        破坏档位("JPEG-Q30", JPEG压缩, {"质量": 30}),
        破坏档位("WebP-Q80", WebP转码, {"质量": 80}),
        破坏档位("缩放-0.5", 缩放, {"比例": 0.5}),
        破坏档位("缩放-0.25", 缩放, {"比例": 0.25}),
        破坏档位("裁剪-中心80%", 裁剪, {"保留比例": 0.8}),
        破坏档位("裁剪-中心60%", 裁剪, {"保留比例": 0.6}),
        破坏档位("截图模拟", 截图模拟, {}),
        破坏档位("模糊-轻", 模糊, {"半径": 1.0}),
        破坏档位("模糊-重", 模糊, {"半径": 2.5}),
        破坏档位("噪声-轻", 加噪声, {"幅度": 8}),
        破坏档位("噪声-重", 加噪声, {"幅度": 20}),
    ]
}


def 应用档位(图片字节: bytes, 档位名: str, 种子: int = 42) -> bytes:
    """按标准档位名应用破坏。未知档位报错并列出可选档位。"""
    if 档位名 not in 标准档位:
        raise ValueError(f"未知破坏档位：{档位名!r}，可选：{'、'.join(标准档位)}")
    return 标准档位[档位名].应用(图片字节, 种子=种子)


def 应用破坏链(图片字节: bytes, 档位名列表, 种子: int = 42) -> bytes:
    """依次叠加多个档位（如 ["缩放-0.5", "JPEG-Q75"] 模拟社交压缩）。"""
    结果 = bytes(图片字节)
    for 档位名 in 档位名列表:
        结果 = 应用档位(结果, 档位名, 种子=种子)
    return 结果
