# -*- coding: utf-8 -*-
"""结果导出：JPG/PNG 结果卡、Word(.docx)、PDF、TXT、批量 ZIP/合并。

全部本地生成、零联网、不引入新依赖（标准库 + Pillow）：
- docx：zip + WordprocessingML 自写，含缩略图；
- PDF：标准库自写最小 PDF，页面由 Pillow 渲染为图片嵌入——
  这样中文在任何阅读器都可读（代价：文字不可复制/搜索，如实标注）；
  不用未嵌入的 CJK 字体引用，避免阅读器缺字包时乱码。
- 中文字体：按系统探测（Windows 微软雅黑/黑体，Linux Noto CJK），
  找不到时回退 Pillow 默认字体（中文可能缺字，导出仍生成）。
文件名只用显示名+结论作导出命名，不参与检测（检测早已完成）。
"""
from __future__ import annotations

import io
import os
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

品牌 = "权先生"
产品名 = "AI 图片鉴别器"
页脚 = "权先生 出品 · 结果仅供参考，重要图片建议人工复核"

# 结论 -> 大白话（与前端保持一致）
大白话 = {
    "AI生成": "这张图是 AI 生成",
    "相机原图": "这张图是相机拍的",
    "非AI数字图像": "这张图不是 AI 做的",
    "真实图像（相机原图与非AI数字图像未能区分）": "这张图看起来是真实图片",
    "疑似AI编辑或不确定": "这张图可能被 AI 改过",
}
把握话 = {"高": "把握比较大", "中": "比较有把握，但不是百分之百",
          "低": "把握不大，建议人工再看一眼"}


def 人话结论(结果: dict) -> str:
    return 大白话.get(结果.get("结论", ""), str(结果.get("结论", "无法判断")))


_人话补充 = {
    "AI生成": "画面或文件记录里有 AI 生成的痕迹。",
    "相机原图": "画面和拍摄信息都像相机直接拍的。",
    "非AI数字图像": "更像截图或普通软件做出的图，没有 AI 生成痕迹。",
    "真实图像（相机原图与非AI数字图像未能区分）": "没看出 AI 生成的痕迹，但分不清是相机原图还是截图一类。",
    "疑似AI编辑或不确定": "有些地方对不上，可能是 AI 改过，也可能是看错了。",
}


def 人话解释(结果: dict) -> str:
    把握 = 把握话.get(结果.get("可靠性", ""), "")
    补充 = _人话补充.get(结果.get("结论", ""), "")
    return f"{把握}。{补充}" if 把握 else 补充


# ---------------- 字体 ----------------
_字体候选 = [
    r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]


def _字体(字号: int):
    for 路径 in _字体候选:
        if os.path.exists(路径):
            try:
                return ImageFont.truetype(路径, 字号)
            except Exception:
                continue
    return ImageFont.load_default()


def _换行(绘图, 文本, 字体, 最大宽):
    行列表, 当前 = [], ""
    for 字 in str(文本):
        if 字 == "\n":
            行列表.append(当前); 当前 = ""; continue
        if 绘图.textlength(当前 + 字, font=字体) > 最大宽 and 当前:
            行列表.append(当前); 当前 = 字
        else:
            当前 += 字
    if 当前:
        行列表.append(当前)
    return 行列表 or [""]


def _缩略图(图片字节: bytes, 最大边=520):
    try:
        图 = Image.open(io.BytesIO(图片字节)).convert("RGB")
    except Exception:
        图 = Image.new("RGB", (520, 320), (220, 225, 235))
    图.thumbnail((最大边, 最大边))
    return 图


def _画LOGO(绘图, x, y, 边=44):
    """蓝紫渐变圆角块 + 放大镜瞳孔（简化绘制，与定稿 LOGO 同形）。"""
    for i in range(边):
        t = i / max(边 - 1, 1)
        色 = (int(90 + (191 - 90) * t), int(200 + (90 - 200) * t),
              int(250 + (242 - 250) * t))
        绘图.line([(x, y + i), (x + 边, y + i)], fill=色)
    绘图.rounded_rectangle([x, y, x + 边, y + 边], radius=边 // 4,
                           outline=(255, 255, 255), width=2)
    cx, cy, r = x + 边 * 0.44, y + 边 * 0.44, 边 * 0.25
    绘图.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255), width=max(3, 边 // 10))
    绘图.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(255, 255, 255))
    绘图.line([(cx + r * 0.75, cy + r * 0.75), (x + 边 * 0.82, y + 边 * 0.82)],
              fill=(255, 255, 255), width=max(3, 边 // 9))


# ---------------- 单张结果卡图片 ----------------
def 结果卡图片(显示名: str, 结果: dict, 图片字节: bytes, 格式="PNG") -> bytes:
    宽 = 900
    缩略 = _缩略图(图片字节, 820)
    临时 = Image.new("RGB", (宽, 100), (255, 255, 255))
    绘 = ImageDraw.Draw(临时)
    解释行 = _换行(绘, 人话解释(结果), _字体(30), 宽 - 80)
    高 = 96 + 缩略.height + 24 + 64 + len(解释行) * 42 + 96
    卡 = Image.new("RGB", (宽, 高), (246, 248, 252))
    绘 = ImageDraw.Draw(卡)
    _画LOGO(绘, 40, 26, 48)
    绘.text((102, 34), f"{品牌}  |  {产品名}", font=_字体(32), fill=(29, 29, 31))
    y = 96
    卡.paste(缩略, ((宽 - 缩略.width) // 2, y)); y += 缩略.height + 24
    颜色 = (255, 69, 58) if "AI" in str(结果.get("方向", "")) else (48, 176, 90)
    if "不确定" in str(结果.get("结论", "")):
        颜色 = (230, 150, 20)
    绘.text((40, y), 人话结论(结果), font=_字体(46), fill=颜色); y += 64
    for 行 in 解释行:
        绘.text((40, y), 行, font=_字体(30), fill=(58, 58, 60)); y += 42
    y += 14
    绘.text((40, y), f"{显示名} · {date.today().isoformat()}", font=_字体(24), fill=(110, 110, 115))
    绘.text((40, y + 36), 页脚, font=_字体(24), fill=(110, 110, 115))
    缓冲 = io.BytesIO()
    卡.save(缓冲, "JPEG" if 格式.upper() in ("JPG", "JPEG") else "PNG", quality=92)
    return 缓冲.getvalue()


# ---------------- TXT ----------------
def _单张文本(显示名, 结果):
    行 = [f"【{显示名}】", 人话结论(结果), 人话解释(结果), "",
          f"结论（专业口径）：{结果.get('结论')}；方向：{结果.get('方向')}；"
          f"可靠性：{结果.get('可靠性')}（{结果.get('可靠性标注','')}）",
          "证据清单："]
    for 项 in 结果.get("证据清单", []):
        行.append(f"  - {项.get('名称')}（方向 {项.get('方向')}，强度 {项.get('强度')}）：{项.get('说明')}")
    模型 = 结果.get("模型版本", {}) or {}
    行 += ["", f"模型：{模型.get('名称','')} {模型.get('版本','')}（{模型.get('版本日期','')}）"]
    if 模型.get("署名"):
        行.append(f"署名：{模型['署名']}")
    行 += [
           "能力边界："] + [f"  - {句}" for 句 in 结果.get("能力边界", [])]
    return "\n".join(行)


def 文本报告(条目列表) -> bytes:
    """条目列表 = [(显示名, 结果, 图片字节或None)]"""
    头 = f"{品牌} | {产品名} · 鉴别结果报告\n日期：{date.today().isoformat()} · 共 {len(条目列表)} 张\n"
    正文 = "\n\n".join(_单张文本(名, 果) for 名, 果, _ in 条目列表)
    return (头 + "\n" + 正文 + f"\n\n{页脚}\n").encode("utf-8")


# ---------------- Word .docx（标准库 zip+xml） ----------------
def _段落(文本, 字号=22, 粗=False, 颜色="1D1D1F", 居中=False):
    对齐 = '<w:pPr><w:jc w:val="center"/></w:pPr>' if 居中 else ""
    粗标 = "<w:b/>" if 粗 else ""
    return (f"<w:p>{对齐}<w:r><w:rPr>{粗标}<w:sz w:val=\"{字号}\"/>"
            f"<w:color w:val=\"{颜色}\"/><w:rFonts w:ascii=\"Microsoft YaHei\" "
            f"w:eastAsia=\"Microsoft YaHei\"/></w:rPr>"
            f"<w:t xml:space=\"preserve\">{escape(str(文本))}</w:t></w:r></w:p>")


def _图片段落(关系号, 宽EMU, 高EMU):
    return (f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            f'<wp:extent cx="{宽EMU}" cy="{高EMU}"/><wp:docPr id="{关系号}" name="thumb{关系号}"/>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="{关系号}" name="thumb{关系号}.jpg"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            f'r:embed="rId{关系号}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{宽EMU}" cy="{高EMU}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"/></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            f'</wp:inline></w:drawing></w:r></w:p>')


def Word报告(条目列表) -> bytes:
    段落列表 = [_段落(f"{品牌} | {产品名}", 36, True, 居中=True),
                _段落(f"鉴别结果报告 · {date.today().isoformat()} · 共 {len(条目列表)} 张",
                      22, False, "6E6E73", True)]
    if len(条目列表) > 1:
        段落列表.append(_段落("汇总", 30, True))
        for 名, 果, _ in 条目列表:
            段落列表.append(_段落(f"{名} —— {人话结论(果)}（可靠性 {果.get('可靠性')}）", 22))
    媒体, 关系 = [], []
    for 序号, (名, 果, 图字节) in enumerate(条目列表, 1):
        段落列表.append(_段落(f"{序号}. {名}", 30, True))
        if 图字节:
            缩略 = _缩略图(图字节, 640)
            缓冲 = io.BytesIO(); 缩略.save(缓冲, "JPEG", quality=88)
            媒体.append((f"word/media/thumb{序号}.jpg", 缓冲.getvalue()))
            关系.append((序号, f"media/thumb{序号}.jpg"))
            宽EMU = 4572000
            高EMU = int(宽EMU * 缩略.height / max(缩略.width, 1))
            段落列表.append(_图片段落(序号, 宽EMU, 高EMU))
        颜色 = "FF453A" if "AI" in str(果.get("方向", "")) else "30B05A"
        段落列表.append(_段落(人话结论(果), 34, True, 颜色))
        段落列表.append(_段落(人话解释(果), 22))
        for 行 in _单张文本(名, 果).split("\n")[3:]:
            if 行.strip():
                段落列表.append(_段落(行, 20, False, "3A3A3C"))
    段落列表.append(_段落(页脚, 20, False, "6E6E73", True))
    文档 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{''.join(段落列表)}"
            '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1134" w:bottom="1134" w:left="1134" w:right="1134"/></w:sectPr>'
            "</w:body></w:document>")
    关系XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               + "".join(f'<Relationship Id="rId{号}" '
                         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                         f'Target="{目标}"/>' for 号, 目标 in 关系) + "</Relationships>")
    内容类型 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Default Extension="jpg" ContentType="image/jpeg"/>'
                '<Override PartName="/word/document.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    根关系 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" '
              'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
              'Target="word/document.xml"/></Relationships>')
    缓冲 = io.BytesIO()
    with zipfile.ZipFile(缓冲, "w", zipfile.ZIP_DEFLATED) as 包:
        包.writestr("[Content_Types].xml", 内容类型)
        包.writestr("_rels/.rels", 根关系)
        包.writestr("word/document.xml", 文档)
        包.writestr("word/_rels/document.xml.rels", 关系XML)
        for 路径, 内容 in 媒体:
            包.writestr(路径, 内容)
    return 缓冲.getvalue()


# ---------------- PDF（页面渲染为图片嵌入，中文必可读） ----------------
def _PDF页图片(条目列表):
    """每张图一页（A4 比例 1240x1754 @150dpi），返回 JPEG bytes 列表。"""
    页列表 = []
    for 名, 果, 图字节 in 条目列表:
        页 = Image.new("RGB", (1240, 1754), (255, 255, 255))
        绘 = ImageDraw.Draw(页)
        _画LOGO(绘, 80, 64, 56)
        绘.text((152, 76), f"{品牌}  |  {产品名}", font=_字体(38), fill=(29, 29, 31))
        y = 160
        if 图字节:
            缩略 = _缩略图(图字节, 1080)
            if 缩略.height > 760:
                缩略.thumbnail((1080, 760))
            页.paste(缩略, ((1240 - 缩略.width) // 2, y)); y += 缩略.height + 36
        颜色 = (255, 69, 58) if "AI" in str(果.get("方向", "")) else (48, 176, 90)
        绘.text((80, y), 人话结论(果), font=_字体(54), fill=颜色); y += 84
        for 行 in _换行(绘, 人话解释(果), _字体(34), 1080):
            绘.text((80, y), 行, font=_字体(34), fill=(58, 58, 60)); y += 50
        y += 20
        for 行 in _单张文本(名, 果).split("\n")[3:]:
            for 子行 in _换行(绘, 行, _字体(27), 1080):
                if y > 1620:
                    break
                绘.text((80, y), 子行, font=_字体(27), fill=(90, 90, 95)); y += 40
        绘.text((80, 1660), f"{名} · {date.today().isoformat()} · {页脚}",
                font=_字体(25), fill=(110, 110, 115))
        缓冲 = io.BytesIO(); 页.save(缓冲, "JPEG", quality=88)
        页列表.append(缓冲.getvalue())
    return 页列表


def PDF报告(条目列表) -> bytes:
    页图列表 = _PDF页图片(条目列表)
    对象列表 = []  # (编号, bytes)

    def 加对象(内容: bytes):
        对象列表.append(内容)
        return len(对象列表)

    页对象号 = []
    内容对象号 = []
    图片对象号 = []
    # 先占位：1=Catalog 2=Pages，之后每页 3 个对象
    对象列表 = [b"", b""]
    for 页图 in 页图列表:
        图片号 = 加对象(b"<< /Type /XObject /Subtype /Image /Width 1240 /Height 1754 "
                        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                        b"/Length " + str(len(页图)).encode() + b" >>\nstream\n" + 页图 + b"\nendstream")
        内容流 = f"q 595 0 0 842 0 0 cm /Im{图片号} Do Q".encode()
        内容号 = 加对象(b"<< /Length " + str(len(内容流)).encode() + b" >>\nstream\n"
                        + 内容流 + b"\nendstream")
        页号 = 加对象(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                      f"/Resources << /XObject << /Im{图片号} {图片号} 0 R >> >> "
                      f"/Contents {内容号} 0 R >>".encode())
        页对象号.append(页号)
    对象列表[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    对象列表[1] = ("<< /Type /Pages /Kids [" +
                   " ".join(f"{号} 0 R" for 号 in 页对象号) +
                   f"] /Count {len(页对象号)} >>").encode()
    输出 = bytearray(b"%PDF-1.4\n")
    偏移 = []
    for 号, 内容 in enumerate(对象列表, 1):
        偏移.append(len(输出))
        输出 += f"{号} 0 obj\n".encode() + 内容 + b"\nendobj\n"
    xref位置 = len(输出)
    输出 += f"xref\n0 {len(对象列表) + 1}\n".encode()
    输出 += b"0000000000 65535 f \n"
    for 位 in 偏移:
        输出 += f"{位:010d} 00000 n \n".encode()
    输出 += (f"trailer\n<< /Size {len(对象列表) + 1} /Root 1 0 R >>\n"
             f"startxref\n{xref位置}\n%%EOF").encode()
    return bytes(输出)


# ---------------- 批量 ZIP / 统一入口 ----------------
def _安全文件名(显示名, 结论, 扩展名):
    基名 = Path(str(显示名)).stem or "图片"
    基名 = "".join(字 if 字 not in '\\/:*?"<>|' else "_" for 字 in 基名)[:60]
    return f"{基名}-{结论}.{扩展名}"


def 生成导出(条目列表, 格式: str, 模式: str):
    """返回 (bytes, 文件名, MIME)。模式: single / zip / merged。"""
    格式 = 格式.lower().lstrip(".")
    if 模式 == "zip":
        缓冲 = io.BytesIO()
        with zipfile.ZipFile(缓冲, "w", zipfile.ZIP_DEFLATED) as 包:
            for 名, 果, 图字节 in 条目列表:
                内容, _名, _型 = 生成导出([(名, 果, 图字节)], 格式, "single")
                包.writestr(_安全文件名(名, 果.get("结论", "结果"),
                                        "jpg" if 格式 == "jpg" else 格式), 内容)
        return 缓冲.getvalue(), f"quan-detector-results-{date.today().isoformat()}.zip", "application/zip"
    if 格式 in ("jpg", "jpeg", "png"):
        名, 果, 图字节 = 条目列表[0]
        扩展 = "jpg" if 格式 in ("jpg", "jpeg") else "png"
        return (结果卡图片(名, 果, 图字节 or b"", 扩展),
                _安全文件名(名, 果.get("结论", "结果"), 扩展),
                "image/jpeg" if 扩展 == "jpg" else "image/png")
    if 格式 == "txt":
        名 = (_安全文件名(条目列表[0][0], 条目列表[0][1].get("结论", "结果"), "txt")
              if len(条目列表) == 1 else f"quan-detector-report-{date.today().isoformat()}.txt")
        return 文本报告(条目列表), 名, "text/plain; charset=utf-8"
    if 格式 == "docx":
        名 = (_安全文件名(条目列表[0][0], 条目列表[0][1].get("结论", "结果"), "docx")
              if len(条目列表) == 1 else f"quan-detector-report-{date.today().isoformat()}.docx")
        return (Word报告(条目列表), 名,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    if 格式 == "pdf":
        名 = (_安全文件名(条目列表[0][0], 条目列表[0][1].get("结论", "结果"), "pdf")
              if len(条目列表) == 1 else f"quan-detector-report-{date.today().isoformat()}.pdf")
        return PDF报告(条目列表), 名, "application/pdf"
    raise ValueError(f"不支持的导出格式：{格式}")
