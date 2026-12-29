# -*- coding: utf-8 -*-
"""HEIC/HEIF 解码的可选组件隔离层（第六关 A：许可证处理）。

背景（2026-12-26 一手核实，详见 packaging/heic-license-and-distribution.md）：
- pillow-heif 代码 BSD-3-Clause，但 PyPI 二进制 wheel 打包了 x265
  HEVC 编码器（GPLv2），wheel 整体为 GPLv2；libheif/libde265 为
  LGPLv3。本产品只解码、不用编码，发布包默认**不含**该 wheel。
- 因此 HEIC 解码是可选组件：装了合规的仅解码构建（自构建
  libheif+libde265、去掉 x265）或开发环境 wheel 时可用；缺失时
  明确报错降级（提示转 JPG），绝不静默失败、绝不假装支持。
- Windows 系统编解码（HEIF Image Extensions 免费 + HEVC Video
  Extensions 通常收费/OEM 预装，经 WIC/WinRT 调用）是备选路径，
  接口在此预留，但云端 Linux 无法验证，**待真机验证**，实现前
  一律如实报告不可用。

环境变量（ASCII，按 HTTP/shell 规范）：
- AI_DETECTOR_HEIC：auto（默认，先可选组件）/ optional（只用可选
  组件）/ system（只用系统编解码，待真机验证）/ off（禁用 HEIC）。
- AI_DETECTOR_HEIC_STRICT=1：拒绝含 x265/GPL 编码器的可选组件
  （发布包门禁模拟：即使误装 GPL wheel 也不启用 HEIC）。
"""
from __future__ import annotations

import io
import os
import sys
import threading

from PIL import Image

_锁 = threading.Lock()
_状态缓存: dict | None = None

_HEIC品牌 = (b"heic", b"heix", b"hevc", b"mif1", b"mif2", b"heim", b"heis")


class HEIC不可用(Exception):
    """HEIC 解码路径不可用（缺可选组件/系统路径未验证/被禁用）。"""


def 像HEIC(数据: bytes) -> bool:
    """按 ISOBMFF ftyp 品牌嗅探，只看内容不看文件名（硬规则）。"""
    return len(数据) >= 12 and 数据[4:8] == b"ftyp" and 数据[8:12] in _HEIC品牌


def _含GPL编码器(组件信息: dict | None) -> bool:
    """libheif_info() 的 encoders 里出现 x265 即含 GPL 编码器。"""
    if not 组件信息:
        return False
    编码器 = 组件信息.get("encoders") or {}
    文本 = " ".join([str(k) for k in 编码器] + [str(v) for v in 编码器.values()])
    return "x265" in 文本.lower()


def _模式() -> str:
    模式 = os.environ.get("AI_DETECTOR_HEIC", "auto").strip().lower()
    return 模式 if 模式 in ("auto", "optional", "system", "off") else "auto"


def _严格模式() -> bool:
    return os.environ.get("AI_DETECTOR_HEIC_STRICT", "").strip() in ("1", "true", "yes")


def _探测可选组件() -> dict:
    """尝试 pillow_heif / pi_heif 可选组件；返回状态片段，不抛异常。"""
    for 模块名 in ("pillow_heif", "pi_heif"):
        try:
            模块 = __import__(模块名)
        except Exception:
            continue
        信息 = None
        try:
            信息 = 模块.libheif_info()
        except Exception:
            信息 = None
        含GPL = _含GPL编码器(信息)
        if 含GPL and _严格模式():
            # 发布门禁：含 GPL 编码器的 wheel 不启用（也不注册 opener）
            return {"可用": False, "来源": "无", "含GPL编码器": True,
                    "组件": 模块名, "libheif版本": (信息 or {}).get("libheif"),
                    "说明": "检测到含 x265(GPLv2) 编码器的 HEIC 组件，"
                            "严格模式下拒绝启用；发布包应改用仅解码构建。"}
        try:
            模块.register_heif_opener()
        except Exception as 异常:
            return {"可用": False, "来源": "无", "含GPL编码器": 含GPL,
                    "组件": 模块名, "libheif版本": (信息 or {}).get("libheif"),
                    "说明": f"HEIC 可选组件注册失败：{type(异常).__name__}。"}
        return {"可用": True, "来源": "可选组件", "含GPL编码器": 含GPL,
                "组件": 模块名, "libheif版本": (信息 or {}).get("libheif"),
                "说明": ("可选组件含 x265(GPLv2) 编码器，仅限开发环境；"
                         "发布包不得包含（见packaging/heic-license-and-distribution.md）。"
                         if 含GPL else "仅解码可选组件（无 GPL 编码器）。")}
    return {"可用": False, "来源": "无", "含GPL编码器": False,
            "组件": None, "libheif版本": None,
            "说明": "未安装 HEIC 解码可选组件（发布包默认不含 GPL 组件）。"}


def HEIC状态() -> dict:
    """HEIC 解码能力状态（进程内缓存；健康检查与结果页如实展示）。"""
    global _状态缓存
    if _状态缓存 is not None:
        return dict(_状态缓存)
    with _锁:
        if _状态缓存 is None:
            模式 = _模式()
            if 模式 == "off":
                状态 = {"可用": False, "来源": "无", "含GPL编码器": False,
                        "组件": None, "libheif版本": None,
                        "说明": "HEIC 已被配置禁用（AI_DETECTOR_HEIC=off）。"}
            elif 模式 == "system":
                状态 = {"可用": False, "来源": "系统编解码（待真机验证）",
                        "含GPL编码器": False, "组件": None, "libheif版本": None,
                        "说明": "Windows 系统编解码路径尚未实现/未真机验证，"
                                "当前不可用（见 heic_decode.py TODO）。"}
            else:
                状态 = _探测可选组件()
                if not 状态["可用"] and sys.platform == "win32" and 模式 == "auto":
                    状态["说明"] += ("Windows 系统编解码路径待真机验证，"
                                     "当前版本尚不能调用。")
            状态["模式"] = 模式
            状态["严格模式"] = _严格模式()
            _状态缓存 = 状态
    return dict(_状态缓存)


def 降级文案() -> str:
    """HEIC 不可用时给用户的明确报错（转 JPG / 装可选组件）。"""
    状态 = HEIC状态()
    return ("这是 HEIC/HEIF 图片，但当前版本没有可用的 HEIC 解码组件"
            f"（{状态['说明']}）"
            "请先在手机或电脑上转成 JPG 再检测；"
            "或按 README 安装 HEIC 解码可选组件（仅解码构建）。")


def _系统解码HEIC(图片字节: bytes) -> Image.Image:
    """TODO(第六关/真机)：Windows 系统编解码解码 HEIC —— 未实现。

    可行路径（一手核实见 packaging/heic-license-and-distribution.md）：
    1. WIC：CLSID_WICHeifDecoder（Microsoft 官方 wincodec 文档列明），
       经 COM IWICImagingFactory::CreateDecoderFromStream 喂内存流，
       取帧转 BGRA/RGB；Python 侧需 comtypes 或自写小原生助手进程。
       前提：用户机装有 HEIF Image Extensions（免费）+ HEVC Video
       Extensions（Microsoft 支持页标 $0.99，或 OEM 预装免费版），
       缺 HEVC 时解码失败须明确提示，不得静默。
    2. WinRT：Windows.Graphics.Imaging.BitmapDecoder（HeifDecoderId
       系编码器侧；解码按流自动选 codec），Python 侧需 winrt 包，
       其许可证与打包体积另行核查。
    3. PowerShell + WPF PresentationCore 子进程兜底：零新依赖，但要
       落临时文件（与“只收 bytes”隔离冲突，须内存/管道方案）、
       进程开销与杀软误报风险，优先级最低。

    真机验证清单（云端 Linux 无法验证，不得假装已通）：
    - 无扩展 / 仅 HEIF 扩展 / 双扩展 / OEM 免费 HEVC 四种机器状态；
    - iPhone 原图（10-bit、HDR、深度图、网格平铺）像素与方向
      （EXIF Orientation 是否被系统自动应用，与官方预处理口径对齐）；
    - EXIF Make/Model 能否从系统路径拿到（元数据层依赖；拿不到则
      须自解析 HEIF box 里的 Exif item，见 metadata_evidence.py TODO）；
    - 畸形 HEIC 的报错形态与超时；大图内存上限与本产品像素上限对齐。
    """
    raise HEIC不可用(降级文案())


def 解码HEIC(图片字节: bytes) -> Image.Image:
    """HEIC bytes -> 已完整解码的 PIL 图（format 标 HEIF）。不可用抛 HEIC不可用。"""
    状态 = HEIC状态()
    if 状态["可用"] and 状态["来源"] == "可选组件":
        with Image.open(io.BytesIO(图片字节)) as 图:
            图.load()
            副本 = 图.copy()
        副本.format = "HEIF"
        return 副本
    if sys.platform == "win32" and 状态["模式"] in ("auto", "system"):
        return _系统解码HEIC(图片字节)
    raise HEIC不可用(降级文案())


def 打开图片(图片字节: bytes) -> Image.Image:
    """统一开图入口：HEIC 走隔离层，其余走 Pillow。返回值可用作上下文管理器。

    校验/像素检测都经此入口，未来系统编解码落地时只改本模块。
    """
    if 像HEIC(图片字节):
        状态 = HEIC状态()
        if not (状态["可用"] and 状态["来源"] == "可选组件"):
            return 解码HEIC(图片字节)  # 抛 HEIC不可用（明确降级）
    return Image.open(io.BytesIO(图片字节))
