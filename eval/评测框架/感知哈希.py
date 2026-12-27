# -*- coding: utf-8 -*-
"""感知哈希：自实现 64 位 dHash（差分哈希），只依赖 Pillow 解码。

算法说明
--------
1. 图片转灰度，缩放到 9×8（宽 9、高 8）；
2. 每一行比较相邻像素：左像素 > 右像素记 1，否则记 0；
3. 8 行 × 8 次比较 = 64 位，按行优先拼成整数，输出 16 位十六进制字符串。

特性与取舍
----------
- 对缩放、JPEG 重压缩、轻微亮度/对比度变化较稳健，适合找近重复图；
- 对裁剪、旋转、翻转、加边框敏感（截图模拟图与原图的距离可能较大），
  因此它只能作去重/污染筛查，不能作类别判断依据；
- 选 dHash 而非 pHash：实现简单、无需 DCT，行为可解释；代价是抗裁剪更弱。
  后续如需更强稳健性，可再加 pHash 并在清单里另设字段，不要改本字段语义。
"""
from __future__ import annotations

import io

from PIL import Image, ImageOps

# dHash 固定参数：改动会使已有清单的感知哈希全部失效，禁止随意修改。
_宽 = 9
_高 = 8
哈希位数 = 64
哈希十六进制长度 = 16


def 计算感知哈希(图片字节: bytes) -> str:
    """由图片字节计算 64 位 dHash，返回 16 位小写十六进制字符串。

    只接收字节、不接收文件名/路径，与项目硬规则一致。
    图片无法解码时抛出 ValueError（附原始异常信息）。
    """
    if not isinstance(图片字节, (bytes, bytearray)):
        raise TypeError(f"图片字节必须是 bytes，收到 {type(图片字节).__name__}")
    try:
        with Image.open(io.BytesIO(bytes(图片字节))) as 图:
            图 = ImageOps.exif_transpose(图)  # 按 EXIF 方向摆正，避免方向差异误判为不同图
            灰度 = 图.convert("L").resize((_宽, _高), Image.Resampling.BILINEAR)
            像素 = list(灰度.getdata())
    except Exception as 异常:  # Pillow 对畸形文件的异常类型不统一，统一转 ValueError
        raise ValueError(f"图片无法解码，感知哈希计算失败：{异常}") from 异常

    值 = 0
    for 行 in range(_高):
        行首 = 行 * _宽
        for 列 in range(_宽 - 1):
            值 <<= 1
            if 像素[行首 + 列] > 像素[行首 + 列 + 1]:
                值 |= 1
    return f"{值:0{哈希十六进制长度}x}"


def 汉明距离(哈希甲: str, 哈希乙: str) -> int:
    """两个感知哈希（16 位十六进制）之间不同的位数，0 表示完全相同。"""
    for 哈希 in (哈希甲, 哈希乙):
        if not isinstance(哈希, str) or len(哈希) != 哈希十六进制长度:
            raise ValueError(f"感知哈希必须是 {哈希十六进制长度} 位十六进制字符串，收到：{哈希!r}")
        try:
            int(哈希, 16)
        except ValueError:
            raise ValueError(f"感知哈希不是合法十六进制：{哈希!r}") from None
    return bin(int(哈希甲, 16) ^ int(哈希乙, 16)).count("1")
