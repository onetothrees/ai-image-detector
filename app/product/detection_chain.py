# -*- coding: utf-8 -*-
"""检测链：bytes 校验 -> 元数据证据 -> 像素检测 -> 结论规则。

隔离原则（硬规则）：本模块所有入口只收图片 bytes；文件名、路径、
文件夹名在结构上进不来（服务器层把显示名与 bytes 分开传递）。
格式按文件内容嗅探（Pillow 解析结果），不看扩展名。
"""
from __future__ import annotations

import time

from PIL import Image

from . import config as 配置模块
from .heic_decode import HEIC不可用, HEIC状态, 打开图片
from .heic_decode import 像HEIC as _像HEIC
from .metadata_evidence import 元数据证据器
from .verdict_rules import 形成结论

# HEIC 可选组件隔离（第六关 A）：发布包默认不含含 x265(GPLv2) 的
# pillow-heif wheel；解码能力探测/降级/系统编解码预留见 heic_decode.py，
# 分发方案见 packaging/heic-license-and-distribution.md。缺失时明确报错，不静默失败。
HEIC可用 = HEIC状态()["可用"]

Image.MAX_IMAGE_PIXELS = 配置模块.像素上限


class 图片问题(Exception):
    """图片本身的问题，带 HTTP 状态码，服务器层直接转 JSON 报错。"""

    def __init__(self, 消息, 状态码=400):
        super().__init__(消息)
        self.状态码 = 状态码


def 校验图片(图片字节: bytes) -> dict:
    """校验大小/格式/像素并完整解码一次，畸形文件在此安全报错。"""
    if not 图片字节:
        raise 图片问题("空文件：没有收到图片内容。")
    if len(图片字节) > 配置模块.单文件上限字节:
        raise 图片问题(
            f"文件过大：{len(图片字节) / 1048576:.1f} MiB，"
            f"上限 {配置模块.单文件上限字节 // 1048576} MiB。", 413)
    try:
        with 打开图片(图片字节) as 图:
            格式, (宽, 高) = 图.format, 图.size
            if 格式 not in 配置模块.支持格式:
                raise 图片问题(
                    f"不支持的格式：{格式 or '无法识别'}。"
                    "支持 JPG / PNG / WebP" + (" / HEIC。" if HEIC可用 else "；HEIC 需可选组件（见 README）。"),
                    415)
            if 宽 > 配置模块.单边上限 or 高 > 配置模块.单边上限 or 宽 * 高 > 配置模块.像素上限:
                raise 图片问题(
                    f"像素过大：{宽}×{高}，上限单边 {配置模块.单边上限}、"
                    f"总像素 {配置模块.像素上限 // 10000} 万。", 413)
            图.load()  # 完整解码，截断/畸形文件在此暴露
    except 图片问题:
        raise
    except HEIC不可用 as 异常:
        raise 图片问题(str(异常), 415)
    except Image.DecompressionBombError:
        raise 图片问题("像素过大（疑似解压炸弹），已拒绝。", 413)
    except Exception as 异常:
        if _像HEIC(图片字节) and not HEIC可用:
            from .heic_decode import 降级文案
            raise 图片问题(降级文案(), 415)
        raise 图片问题(f"图片无法解码（文件损坏或格式异常）：{type(异常).__name__}。")
    return {"格式": 格式, "宽度": 宽, "高度": 高, "字节数": len(图片字节)}


class 检测链:
    """组合元数据证据层与像素检测器；像素检测器可注入（便于测试）。"""

    def __init__(self, 像素检测器):
        self.像素检测器 = 像素检测器
        self.元数据器 = 元数据证据器()

    def 检测(self, 图片字节: bytes) -> dict:
        """只收 bytes。返回完整结果 dict（不含文件名，显示名由服务器层附加）。"""
        开始 = time.perf_counter()
        基本信息 = 校验图片(图片字节)
        元数据 = self.元数据器.证据(图片字节)
        概率 = self.像素检测器.AI概率(图片字节)
        检测器 = self.像素检测器
        结果 = 形成结论(
            概率, 元数据,
            证据名称=getattr(检测器, "证据名称", "像素检测"),
            强AI阈值=getattr(检测器, "强AI阈值", 0.85),
            强真实阈值=getattr(检测器, "强真实阈值", 0.15),
            像素说明=getattr(检测器, "像素说明", "官方阈值 0.5；分数未校准"))
        结果.update({
            "图片信息": 基本信息,
            "元数据摘要": {
                "证据等级": 元数据["证据等级"],
                "证据方向": 元数据["证据方向"],
                "C2PA": 元数据["C2PA"],
                "C2PA_AI来源类别": 元数据.get("C2PA_AI来源类别", "无"),
                "EXIF_Make": 元数据["EXIF_Make"],
                "EXIF_Model": 元数据["EXIF_Model"],
                "EXIF_Software": 元数据["EXIF_Software"],
                "生成工具关键词命中": 元数据["生成工具关键词命中"],
            },
            "模型版本": (self.像素检测器.版本信息()
                         if hasattr(self.像素检测器, "版本信息") else {"名称": "注入的测试检测器"}),
            "HEIC解码可用": HEIC可用,
            "HEIC解码来源": HEIC状态()["来源"],
            "耗时秒": round(time.perf_counter() - 开始, 3),
        })
        return 结果
