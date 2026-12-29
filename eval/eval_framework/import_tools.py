# -*- coding: utf-8 -*-
"""导入工具：扫描项目外目录生成清单条目、去重/污染分析、盲测副本复制。

纪律
----
- 类别、划分、来源、许可证、生成器或设备全部由调用方显式传入（数据整理者
  的标注），本模块绝不根据文件名/文件夹名推断类别。
- 扫描只读图片字节算哈希；原始路径只写进隔离字段。
- 盲测副本复制到项目外目录、改随机哈希名，映射表单独返回。
"""
from __future__ import annotations

import io
import random
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Union

from PIL import Image

from .perceptual_hash import 计算感知哈希, 汉明距离
from .manifest import 清单条目, 类别, 划分, 污染标记, 计算SHA256

路径类型 = Union[str, Path]

# Pillow 能解码的常见格式。HEIC 需额外插件，当前环境不支持，扫到会进失败列表。
支持扩展名 = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"})


@dataclass
class 扫描结果:
    条目列表: list = field(default_factory=list)
    失败列表: list = field(default_factory=list)  # 每项 {"路径": str, "错误": str}


def 扫描目录(根目录: 路径类型, *, 类别值, 划分值, 来源: str, 许可证: str,
             生成器或设备: str, 污染标记值=污染标记.未知, 递归: bool = True) -> 扫描结果:
    """扫描一个目录，为其中每张图生成清单条目（同一组标注）。

    盲测ID 由 SHA256 前 16 位派生（不含类别信息）；同目录内精确重复图
    自动加 -2、-3 后缀以保持 ID 唯一，重复本身由 分析重复 报告。
    无法解码的文件进失败列表，不中断扫描。
    """
    根目录 = Path(根目录)
    if not 根目录.is_dir():
        raise ValueError(f"扫描目录不存在或不是目录：{根目录}")
    候选 = sorted(根目录.rglob("*") if 递归 else 根目录.glob("*"))
    结果 = 扫描结果()
    已用ID = set()
    for 路径 in 候选:
        if not 路径.is_file() or 路径.suffix.lower() not in 支持扩展名:
            continue
        try:
            图片字节 = 路径.read_bytes()
            哈希 = 计算SHA256(图片字节)
            感知 = 计算感知哈希(图片字节)
            with Image.open(io.BytesIO(图片字节)) as 图:
                宽, 高, 格式 = 图.width, 图.height, 图.format
        except Exception as 异常:
            结果.失败列表.append({"路径": str(路径), "错误": str(异常)})
            continue
        盲测ID = f"盲测-{哈希[:16]}"
        序号 = 2
        while 盲测ID in 已用ID:
            盲测ID = f"盲测-{哈希[:16]}-{序号}"
            序号 += 1
        已用ID.add(盲测ID)
        结果.条目列表.append(清单条目(
            盲测ID=盲测ID, SHA256=哈希, 感知哈希=感知,
            类别=类别值, 来源=来源, 许可证=许可证,
            生成器或设备=生成器或设备, 划分=划分值, 污染标记=污染标记值,
            原始路径_禁止传入检测器=str(路径.resolve()),
            宽度=宽, 高度=高, 字节数=len(图片字节), 格式=格式,
        ))
    return 结果


def 分析重复(条目列表: Iterable[清单条目], 汉明阈值: int = 5) -> dict:
    """去重与跨划分污染分析。

    返回 dict：
    - 精确重复组：同 SHA256 的条目组（每组是盲测ID列表）
    - 近重复对：SHA 不同但感知哈希汉明距离 ≤ 阈值的对
      （含盲测ID甲/乙、汉明距离、是否跨划分）
    - 跨划分污染：精确重复或近重复且出现在不同划分的对/组——
      这类样本会让验收成绩虚高，必须处理后才能锁定。
    汉明阈值默认 5（64 位中差 ≤5 位）；阈值越大越容易误报“近重复”，
    建议结合人工抽查。近重复为 O(n²) 两两比较，n 数千以内可接受。
    """
    if not isinstance(汉明阈值, int) or not (0 <= 汉明阈值 <= 64):
        raise ValueError(f"汉明阈值必须是 0–64 的整数，收到：{汉明阈值!r}")
    条目列表 = list(条目列表)
    按哈希分组 = {}
    for 条目 in 条目列表:
        按哈希分组.setdefault(条目.SHA256, []).append(条目)
    精确重复组 = [[项.盲测ID for 项 in 组] for 组 in 按哈希分组.values() if len(组) > 1]

    近重复对 = []
    跨划分污染 = []
    for 组 in 按哈希分组.values():
        if len(组) > 1 and len({项.划分 for 项 in 组}) > 1:
            跨划分污染.append({
                "类型": "精确重复", "盲测ID": [项.盲测ID for 项 in 组],
                "划分": sorted({项.划分.value for 项 in 组}),
            })
    for 甲序号 in range(len(条目列表)):
        for 乙序号 in range(甲序号 + 1, len(条目列表)):
            甲, 乙 = 条目列表[甲序号], 条目列表[乙序号]
            if 甲.SHA256 == 乙.SHA256:
                continue  # 已计入精确重复
            距离 = 汉明距离(甲.感知哈希, 乙.感知哈希)
            if 距离 <= 汉明阈值:
                跨划分 = 甲.划分 is not 乙.划分
                近重复对.append({
                    "盲测ID甲": 甲.盲测ID, "盲测ID乙": 乙.盲测ID,
                    "汉明距离": 距离, "跨划分": 跨划分,
                })
                if 跨划分:
                    跨划分污染.append({
                        "类型": "近重复", "盲测ID": [甲.盲测ID, 乙.盲测ID],
                        "汉明距离": 距离,
                        "划分": sorted({甲.划分.value, 乙.划分.value}),
                    })
    return {
        "条目数": len(条目列表),
        "汉明阈值": 汉明阈值,
        "精确重复组": 精确重复组,
        "近重复对": 近重复对,
        "跨划分污染": 跨划分污染,
    }


def 复制盲测副本(条目列表: Iterable[清单条目], 目标目录: 路径类型, *,
                 项目目录: Optional[路径类型] = None,
                 随机种子: Optional[int] = None) -> list:
    """把条目对应的图片复制为随机哈希名到项目外目标目录。

    - 复制前校验源文件 SHA256 与清单一致，防止拿错文件；
    - 给了 项目目录 时，目标目录位于项目内（或就是项目目录）直接报错，
      落实“项目内零图片数据”；
    - 返回映射列表 [{"盲测ID": ..., "盲测文件名": ...}]，映射只供评测
      运行器读字节，不得把文件名传给检测器；
    - 随机种子仅供测试复现，正式盲测应留空（系统随机）。
    """
    目标目录 = Path(目标目录).resolve()
    if 项目目录 is not None:
        项目目录 = Path(项目目录).resolve()
        if 目标目录 == 项目目录 or 项目目录 in 目标目录.parents:
            raise ValueError(f"盲测副本目标目录在项目目录内，违反项目内零图片规则：{目标目录}")
    目标目录.mkdir(parents=True, exist_ok=True)
    随机源 = random.Random(随机种子)  # 种子为 None 时用系统熵
    映射 = []
    for 条目 in 条目列表:
        if not 条目.原始路径_禁止传入检测器:
            raise ValueError(f"条目 {条目.盲测ID} 没有原始路径，无法复制盲测副本")
        源路径 = Path(条目.原始路径_禁止传入检测器)
        if not 源路径.is_file():
            raise ValueError(f"条目 {条目.盲测ID} 的源文件不存在：{源路径}")
        if 计算SHA256(源路径.read_bytes()) != 条目.SHA256:
            raise ValueError(f"条目 {条目.盲测ID} 源文件 SHA256 与清单不一致，拒绝复制")
        后缀 = 源路径.suffix.lower() if 源路径.suffix.lower() in 支持扩展名 else ".bin"
        while True:
            盲测文件名 = f"{随机源.getrandbits(128):032x}{后缀}"
            if not (目标目录 / 盲测文件名).exists():
                break
        shutil.copyfile(源路径, 目标目录 / 盲测文件名)
        映射.append({"盲测ID": 条目.盲测ID, "盲测文件名": 盲测文件名})
    return 映射
