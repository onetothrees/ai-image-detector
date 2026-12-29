# -*- coding: utf-8 -*-
"""C2PA / 元数据分级证据层（第五关产品版）。

出处：由第三关 `candidate_adapters/metadata_evidence.py` 原样迁入并做两处产品化修改——
(1) C2PA 检查补 HEIF 的 MIME；(2) 额外输出 C2PA_AI来源类别
（整图生成 / 复合AI编辑 / 无），供结论规则区分“AI 生成”与
“疑似 AI 编辑”；分级口径与第三关实测完全一致，保证 41/46 口径可复现。

只收 bytes，输出分级证据报告（不是 AI 概率、不进权重总分稀释，
见项目规格硬规则2）。分级口径（事前定，未用 46 张拟合）：
- 强AI证据：C2PA manifest 经 c2pa-python 验证有效（validation_state
  非 Invalid）且 digitalSourceType 为 trainedAlgorithmicMedia /
  compositeWithTrainedAlgorithmicMedia；或 XMP 中同字段明示
  （无签名时降为中，见下）。
- 中AI证据：XMP digitalSourceType 明示 AI 来源但无有效 C2PA 签名；
  或 EXIF Software / PNG 文本块明示生成工具
  （Stable Diffusion / ComfyUI / Midjourney / DALL·E 等关键词，
  或 SD 惯用的 parameters 文本块）。
- 弱真实证据：EXIF Make+Model 齐全（可伪造，只作弱证据；
  附带记录曝光参数是否齐全，不单独升级）。
- 无证据：以上皆无。**没有 EXIF/C2PA 不构成任何证据**，
  绝不因缺失推向 AI 方向。

工具与许可：c2pa-python 0.39.2（MIT/Apache-2.0 双许可，官方
contentauth/c2pa-python，PyPI 安装于隔离 venv）；Pillow 解析
EXIF/PNG 文本/量化表。valid != trusted：本适配器只报
validation_state 与签名者字段是否存在，信任列表判定留产品层。
隐私：不输出 GPS、序列号、精确时间、提示词全文；PNG 文本只报
键名/长度/关键词命中类别，EXIF 只报 Make/Model/Software 值。
严禁文件名/路径参与判断。
"""
from __future__ import annotations

import io
import re
import struct

from PIL import Image
from PIL.ExifTags import TAGS

_生成工具关键词 = [
    "stable diffusion", "comfyui", "midjourney", "dall-e", "dall·e",
    "dalle", "flux", "firefly", "imagen", "gpt-image", "qwen-image",
    "automatic1111", "invokeai", "novelai", "leonardo", "ideogram",
    "trainedalgorithmicmedia",
]


def _关键词命中(文本: str) -> list:
    小写 = 文本.lower()
    return [词 for 词 in _生成工具关键词 if 词 in 小写]


def _PNG块(数据: bytes) -> list:
    """返回 [(块类型, 载荷)]，仅解析结构不解压 IDAT。"""
    块列表 = []
    if not 数据.startswith(b"\x89PNG\r\n\x1a\n"):
        return 块列表
    位置 = 8
    while 位置 + 8 <= len(数据):
        长度 = struct.unpack(">I", 数据[位置:位置 + 4])[0]
        类型 = 数据[位置 + 4:位置 + 8].decode("latin1")
        载荷 = 数据[位置 + 8:位置 + 8 + 长度]
        块列表.append((类型, 载荷))
        位置 += 12 + 长度
        if 类型 == "IEND":
            break
    return 块列表


def _JPEG段(数据: bytes) -> dict:
    """扫描 JPEG/MPO 段标记：APPn、DQT 量化表、COM。只到 SOS 为止。"""
    结果 = {"APP段": [], "量化表数": 0, "量化表首值": [], "有COM": False}
    if not 数据.startswith(b"\xff\xd8"):
        return 结果
    位置 = 2
    while 位置 + 4 <= len(数据):
        if 数据[位置] != 0xFF:
            break
        标记 = 数据[位置 + 1]
        if 标记 in (0xDA, 0xD9):  # SOS / EOI，之后是熵编码数据
            break
        长度 = struct.unpack(">H", 数据[位置 + 2:位置 + 4])[0]
        载荷 = 数据[位置 + 4:位置 + 2 + 长度]
        if 0xE0 <= 标记 <= 0xEF:
            头 = 载荷[:29].split(b"\x00")[0].decode("latin1", "replace")
            结果["APP段"].append(f"APP{标记 - 0xE0}:{头}")
        elif 标记 == 0xDB:  # DQT
            结果["量化表数"] += 1
            if len(载荷) > 1:
                结果["量化表首值"].append(int(载荷[1]))
        elif 标记 == 0xFE:
            结果["有COM"] = True
        位置 += 2 + 长度
    return 结果


def _C2PA检查(数据: bytes, 格式: str) -> dict:
    """c2pa-python 真验证；未安装时退化为 JUMBF 标记扫描并明示未验证。"""
    结果 = {"有manifest": False, "validation_state": None,
            "digitalSourceType": [], "签名者": None, "检查方式": None}
    try:
        import c2pa
    except ImportError:
        结果["检查方式"] = "标记扫描（c2pa-python未安装，未验证签名）"
        结果["有manifest"] = b"jumb" in 数据 or b"c2pa" in 数据.lower()
        return 结果
    结果["检查方式"] = "c2pa-python Reader.try_create"
    mime = {"PNG": "image/png", "JPEG": "image/jpeg",
            "MPO": "image/jpeg", "WEBP": "image/webp",
            "HEIF": "image/heif"}.get(格式)
    try:
        阅读器 = c2pa.Reader.try_create(mime, io.BytesIO(数据))
    except Exception as 异常:  # 畸形/不支持格式：如实记录，不冒充无 manifest
        结果["错误"] = f"{type(异常).__name__}: {异常}"[:200]
        return 结果
    if 阅读器 is None:
        return 结果
    with 阅读器:
        结果["有manifest"] = True
        try:
            结果["validation_state"] = 阅读器.get_validation_state()
        except Exception:
            pass
        文本 = ""
        try:
            文本 = 阅读器.json()
        except Exception:
            pass
        结果["digitalSourceType"] = sorted(set(
            re.findall(r"digitalSourceType\"\s*:\s*\"([^\"]+)\"", 文本)))
        匹配 = re.search(r"\"issuer\"\s*:\s*\"([^\"]+)\"", 文本)
        if 匹配:
            结果["签名者"] = 匹配.group(1)[:80]
    return 结果


class 元数据证据器:
    """bytes -> 分级证据 dict。"""

    名称 = "元数据证据层-C2PA/EXIF/PNG文本"

    def 证据(self, 图片字节: bytes) -> dict:
        数据 = bytes(图片字节)
        # TODO(第六关/真机)：HEIC 走 Windows 系统编解码时此处 Pillow 无
        # opener 会失败；届时 EXIF 须自解析 HEIF box 的 Exif item 或经
        # WIC metadata query 读取，不能依赖解码后像素图。当前 HEIC 仅在
        # 可选组件可用时进入本层（校验层先行拦截），故行为不变。
        with Image.open(io.BytesIO(数据)) as 图:
            格式 = 图.format
            尺寸 = list(图.size)
            文本块 = {}
            if hasattr(图, "text"):
                try:
                    文本块 = dict(图.text)
                except Exception:
                    文本块 = {}
            for 键, 值 in (图.info or {}).items():
                if isinstance(值, str) and 键 not in 文本块:
                    文本块[键] = 值
            exif原始 = {}
            try:
                exif = 图.getexif()
                if exif:
                    exif原始 = {TAGS.get(k, str(k)): v for k, v in exif.items()}
                    try:
                        ifd = exif.get_ifd(0x8769)  # Exif IFD：曝光参数等
                        for k, v in ifd.items():
                            exif原始.setdefault(TAGS.get(k, str(k)), v)
                    except Exception:
                        pass
            except Exception:
                exif原始 = {}
            量化表 = getattr(图, "quantization", None)

        png块计数 = {}
        for 类型, _载荷 in _PNG块(数据):
            png块计数[类型] = png块计数.get(类型, 0) + 1
        jpeg段 = _JPEG段(数据)
        # XMP：APP1 段或 PNG iTXt 中，粗扫描 digitalSourceType/CreatorTool
        xmp来源类型 = sorted(set(re.findall(
            r"digitalSourceType[\"'>\s:=]+([A-Za-z]+)",
            数据.decode("latin1", "ignore"))))
        c2pa结果 = _C2PA检查(数据, 格式)

        def _文本值(键):
            值 = exif原始.get(键)
            if isinstance(值, bytes):
                值 = 值.decode("utf-8", "replace")
            return str(值).strip("\x00 ")[:80] if 值 else None

        make, model, software = _文本值("Make"), _文本值("Model"), _文本值("Software")
        曝光字段 = [k for k in ("ExposureTime", "FNumber", "ISOSpeedRatings",
                                "FocalLength", "DateTimeOriginal")
                    if k in exif原始]
        png文本摘要 = []
        工具命中 = _关键词命中(software or "")
        for 键, 值 in 文本块.items():
            if 键 in ("exif", "icc_profile", "dpi"):
                continue
            命中 = _关键词命中(f"{键} {值}")
            工具命中.extend(命中)
            png文本摘要.append({"键": str(键)[:60], "值长度": len(str(值)),
                                "生成工具关键词": sorted(set(命中))})
        工具命中 = sorted(set(工具命中))
        有parameters块 = any(键.lower() == "parameters" for 键 in 文本块)

        # ---- 分级（事前口径，见模块 docstring）----
        ai来源类型 = [t for t in c2pa结果["digitalSourceType"] + xmp来源类型
                      if "trainedAlgorithmicMedia" in t]
        # 来源类别：compositeWithTrainedAlgorithmicMedia 表示在真实图上
        # 复合了 AI 成分（AI 编辑声明），与整图生成分开，供结论层使用
        if any("composite" in t.lower() for t in ai来源类型):
            ai来源类别 = "复合AI编辑"
        elif ai来源类型:
            ai来源类别 = "整图生成"
        else:
            ai来源类别 = "无"
        if (c2pa结果["有manifest"] and ai来源类型
                and c2pa结果["validation_state"] not in (None, "Invalid")):
            等级, 方向 = "强", "AI"
        elif ai来源类型 or 工具命中 or 有parameters块:
            等级, 方向 = "中", "AI"
        elif make and model:
            等级, 方向 = "弱", "真实"
        else:
            等级, 方向 = "无", "无证据"

        return {
            "格式": 格式,
            "尺寸": 尺寸,
            "C2PA": c2pa结果,
            "XMP_digitalSourceType": xmp来源类型,
            "EXIF字段数": len(exif原始),
            "EXIF_Make": make,
            "EXIF_Model": model,
            "EXIF_Software": software,
            "EXIF曝光字段": 曝光字段,
            "PNG块计数": png块计数,
            "PNG文本块": png文本摘要,
            "JPEG段": jpeg段,
            "Pillow量化表数": len(量化表) if 量化表 else 0,
            "生成工具关键词命中": 工具命中,
            "有parameters文本块": 有parameters块,
            "证据等级": 等级,
            "证据方向": 方向,
            "C2PA_AI来源类别": ai来源类别,
        }
