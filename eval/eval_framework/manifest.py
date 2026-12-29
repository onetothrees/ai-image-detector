# -*- coding: utf-8 -*-
"""数据清单（manifest）：格式定义、校验与读写。

设计要点（对应项目规格硬规则）
--------------------------------
- 清单只存元数据与哈希，不存图片本体；图片永远放在项目目录之外。
- ``原始路径_禁止传入检测器`` 是隔离字段：仅供导入/盲测运行器在本地读字节，
  字段名本身即警告——检测器接口只接收 bytes，任何代码不得把该字段（或由它
  派生的文件名、文件夹名）传给检测器或用于类别判断。
- 类别/划分/可靠性/污染标记用枚举固定取值，写错直接报错，不靠约定俗成。
- 读写支持 JSONL（推荐，一行一条，便于增量追加与 diff）与 JSON 数组两种格式，
  按文件后缀区分；未知字段、缺字段、格式错误一律报错并指出行号。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional, Union

路径类型 = Union[str, Path]


class 类别(str, Enum):
    """四档结论/真值类别，与项目规格第 2 节一致。"""

    相机原图 = "相机原图"
    非AI数字图像 = "非AI数字图像"  # 截图、渲染、扫描、压缩图等
    AI生成 = "AI生成"              # 整图生成
    疑似AI编辑 = "疑似AI编辑"      # 局部改动、换脸、消除、扩图、AI 放大等


# 真实图 = 非 AI 的两类；真实图误报率的分母（见 metrics.py 的定义说明）。
真实类别集合 = frozenset({类别.相机原图, 类别.非AI数字图像})
AI类别集合 = frozenset({类别.AI生成, 类别.疑似AI编辑})


class 划分(str, Enum):
    开发 = "开发"          # 冒烟/调试，可反复看
    校准 = "校准"          # 调权重/阈值用
    锁定验收 = "锁定验收"  # 冻结后调参不许碰，只在验收时跑（见 locking.py）


class 可靠性(str, Enum):
    高 = "高"
    中 = "中"
    低 = "低"  # 低 = 倾向性结论，建议人工复核


class 污染标记(str, Enum):
    无 = "无"              # 确认未被调参/选型用过
    已知污染 = "已知污染"  # 用过（如旧项目 46 张开发集），不得作验收
    未知 = "未知"          # 未核实，默认保守值


_SHA256正则 = re.compile(r"^[0-9a-f]{64}$")
_感知哈希正则 = re.compile(r"^[0-9a-f]{16}$")
_盲测ID正则 = re.compile(r"^[\w\-]{4,64}$", re.UNICODE)


def _转枚举(值, 枚举类, 字段名):
    if isinstance(值, 枚举类):
        return 值
    try:
        return 枚举类(值)
    except (ValueError, TypeError):
        可选 = " / ".join(项.value for 项 in 枚举类)
        raise ValueError(f"{字段名}取值不合法：{值!r}，可选：{可选}") from None


def _非空字符串(值, 字段名):
    if not isinstance(值, str) or not 值.strip():
        raise ValueError(f"{字段名}必须是非空字符串，收到：{值!r}")
    return 值.strip()


@dataclass
class 清单条目:
    """清单中的一条记录（一张图）。构造时即校验，非法条目无法存在。"""

    盲测ID: str
    SHA256: str
    感知哈希: str
    类别: 类别
    来源: str               # 如“自采手机拍摄”“某生成器官网生成”“MagicBrush 筛选子集”
    许可证: str             # 如“自有版权”“CC BY 4.0”“生成器服务条款允许商用”
    生成器或设备: str       # AI 类填生成器名+版本，真实类填设备名；确实不知填“未知”
    划分: 划分
    污染标记: 污染标记 = 污染标记.未知
    # 隔离字段：仅供本地读字节。禁止传入检测器，禁止据此判断类别。
    原始路径_禁止传入检测器: Optional[str] = None
    宽度: Optional[int] = None
    高度: Optional[int] = None
    字节数: Optional[int] = None
    格式: Optional[str] = None   # 如 JPEG/PNG，仅作记录，不作判断依据
    备注: str = ""

    def __post_init__(self):
        if not isinstance(self.盲测ID, str) or not _盲测ID正则.match(self.盲测ID):
            raise ValueError(f"盲测ID不合法（4–64 位字母/数字/下划线/连字符/中文）：{self.盲测ID!r}")
        if not isinstance(self.SHA256, str) or not _SHA256正则.match(self.SHA256):
            raise ValueError(f"SHA256必须是 64 位小写十六进制：{self.SHA256!r}")
        if not isinstance(self.感知哈希, str) or not _感知哈希正则.match(self.感知哈希):
            raise ValueError(f"感知哈希必须是 16 位小写十六进制（64 位 dHash）：{self.感知哈希!r}")
        self.类别 = _转枚举(self.类别, 类别, "类别")
        self.划分 = _转枚举(self.划分, 划分, "划分")
        self.污染标记 = _转枚举(self.污染标记, 污染标记, "污染标记")
        self.来源 = _非空字符串(self.来源, "来源")
        self.许可证 = _非空字符串(self.许可证, "许可证")
        self.生成器或设备 = _非空字符串(self.生成器或设备, "生成器或设备")
        if self.原始路径_禁止传入检测器 is not None:
            self.原始路径_禁止传入检测器 = _非空字符串(
                self.原始路径_禁止传入检测器, "原始路径_禁止传入检测器")
        for 字段名 in ("宽度", "高度", "字节数"):
            值 = getattr(self, 字段名)
            if 值 is not None and (not isinstance(值, int) or isinstance(值, bool) or 值 <= 0):
                raise ValueError(f"{字段名}必须是正整数或 None，收到：{值!r}")

    def 转字典(self, 含原始路径: bool = True) -> dict:
        数据 = {
            "盲测ID": self.盲测ID,
            "SHA256": self.SHA256,
            "感知哈希": self.感知哈希,
            "类别": self.类别.value,
            "来源": self.来源,
            "许可证": self.许可证,
            "生成器或设备": self.生成器或设备,
            "划分": self.划分.value,
            "污染标记": self.污染标记.value,
            "宽度": self.宽度,
            "高度": self.高度,
            "字节数": self.字节数,
            "格式": self.格式,
            "备注": self.备注,
        }
        if 含原始路径:
            数据["原始路径_禁止传入检测器"] = self.原始路径_禁止传入检测器
        return 数据

    @classmethod
    def 从字典(cls, 数据: dict) -> "清单条目":
        if not isinstance(数据, dict):
            raise ValueError(f"清单条目必须是对象，收到：{type(数据).__name__}")
        必填 = ["盲测ID", "SHA256", "感知哈希", "类别", "来源", "许可证", "生成器或设备", "划分"]
        缺失 = [名 for 名 in 必填 if 名 not in 数据]
        if 缺失:
            raise ValueError(f"清单条目缺少必填字段：{'、'.join(缺失)}")
        允许 = set(必填) | {"污染标记", "原始路径_禁止传入检测器",
                            "宽度", "高度", "字节数", "格式", "备注"}
        未知字段 = set(数据) - 允许
        if 未知字段:
            raise ValueError(f"清单条目含未知字段（防拼写错误）：{'、'.join(sorted(未知字段))}")
        return cls(
            盲测ID=数据["盲测ID"], SHA256=数据["SHA256"], 感知哈希=数据["感知哈希"],
            类别=数据["类别"], 来源=数据["来源"], 许可证=数据["许可证"],
            生成器或设备=数据["生成器或设备"], 划分=数据["划分"],
            污染标记=数据.get("污染标记", 污染标记.未知),
            原始路径_禁止传入检测器=数据.get("原始路径_禁止传入检测器"),
            宽度=数据.get("宽度"), 高度=数据.get("高度"),
            字节数=数据.get("字节数"), 格式=数据.get("格式"),
            备注=数据.get("备注", "") or "",
        )


def 计算SHA256(图片字节: bytes) -> str:
    return hashlib.sha256(bytes(图片字节)).hexdigest()


def 校验清单(条目列表: Iterable[清单条目]) -> dict:
    """跨条目校验，返回 {"错误": [...], "警告": [...]}，不抛异常。

    错误：盲测ID 重复；同一 SHA256 出现在不同划分（跨划分污染）。
    警告：同一 SHA256 在同一划分重复；锁定验收条目带已知污染标记。
    近重复（感知哈希）检查见 导入工具.分析重复。
    """
    条目列表 = list(条目列表)
    错误, 警告 = [], []
    已见ID = {}
    for 条目 in 条目列表:
        if 条目.盲测ID in 已见ID:
            错误.append(f"盲测ID重复：{条目.盲测ID}")
        已见ID[条目.盲测ID] = 条目
    按哈希分组 = {}
    for 条目 in 条目列表:
        按哈希分组.setdefault(条目.SHA256, []).append(条目)
    for 哈希, 组 in 按哈希分组.items():
        if len(组) < 2:
            continue
        划分集合 = {项.划分 for 项 in 组}
        IDs = "、".join(项.盲测ID for 项 in 组)
        if len(划分集合) > 1:
            错误.append(f"跨划分污染：SHA256 {哈希[:12]}… 出现在多个划分（{IDs}）")
        else:
            警告.append(f"同划分内精确重复：SHA256 {哈希[:12]}…（{IDs}）")
    for 条目 in 条目列表:
        if 条目.划分 is 划分.锁定验收 and 条目.污染标记 is 污染标记.已知污染:
            警告.append(f"锁定验收条目带已知污染标记，不应作验收：{条目.盲测ID}")
    return {"错误": 错误, "警告": 警告}


def 写清单(条目列表: Iterable[清单条目], 路径: 路径类型) -> Path:
    """写清单：后缀 .jsonl 写 JSONL，.json 写 JSON 数组，其余报错。"""
    路径 = Path(路径)
    条目列表 = list(条目列表)
    路径.parent.mkdir(parents=True, exist_ok=True)
    if 路径.suffix == ".jsonl":
        内容 = "".join(json.dumps(项.转字典(), ensure_ascii=False) + "\n" for 项 in 条目列表)
    elif 路径.suffix == ".json":
        内容 = json.dumps([项.转字典() for 项 in 条目列表], ensure_ascii=False, indent=2) + "\n"
    else:
        raise ValueError(f"清单文件后缀必须是 .jsonl 或 .json，收到：{路径.name}")
    路径.write_text(内容, encoding="utf-8")
    return 路径


def 读清单(路径: 路径类型) -> list:
    """读清单（.jsonl / .json）。格式错误抛 ValueError 并指出位置。

    注意：本函数不做锁定检查；含锁定验收条目的清单应经 锁定.读取清单带锁定检查 读取。
    """
    路径 = Path(路径)
    文本 = 路径.read_text(encoding="utf-8")
    条目列表 = []
    if 路径.suffix == ".jsonl":
        for 行号, 行 in enumerate(文本.splitlines(), start=1):
            if not 行.strip():
                continue
            try:
                数据 = json.loads(行)
            except json.JSONDecodeError as 异常:
                raise ValueError(f"{路径} 第 {行号} 行不是合法 JSON：{异常}") from 异常
            try:
                条目列表.append(清单条目.从字典(数据))
            except ValueError as 异常:
                raise ValueError(f"{路径} 第 {行号} 行清单条目不合法：{异常}") from 异常
    elif 路径.suffix == ".json":
        try:
            数据列表 = json.loads(文本)
        except json.JSONDecodeError as 异常:
            raise ValueError(f"{路径} 不是合法 JSON：{异常}") from 异常
        if not isinstance(数据列表, list):
            raise ValueError(f"{路径} 顶层必须是数组")
        for 序号, 数据 in enumerate(数据列表):
            try:
                条目列表.append(清单条目.从字典(数据))
            except ValueError as 异常:
                raise ValueError(f"{路径} 第 {序号} 项清单条目不合法：{异常}") from 异常
    else:
        raise ValueError(f"清单文件后缀必须是 .jsonl 或 .json，收到：{路径.name}")
    return 条目列表
