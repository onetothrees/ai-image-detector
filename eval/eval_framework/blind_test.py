# -*- coding: utf-8 -*-
"""盲测运行器与改名不变性测试。

硬规则落地方式：检测器协议只有一个参数——图片字节。文件名、路径、
文件夹名在接口层面根本不存在，检测器想用也拿不到。改名不变性测试
在此基础上验证同一字节在不同名字下结果一致（防有状态/随机检测器
或运行器偷偷把名字塞进字节等意外）。
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional, Protocol, Union, runtime_checkable

from .manifest import 清单条目, 类别, 可靠性, _转枚举


@dataclass
class 检测结果:
    """检测器对一张图的结论：类别 + 可靠性（高/中/低）+ 可选说明。"""

    类别: 类别
    可靠性: 可靠性
    说明: str = ""
    模型版本: str = ""

    def __post_init__(self):
        self.类别 = _转枚举(self.类别, 类别, "检测结果.类别")
        self.可靠性 = _转枚举(self.可靠性, 可靠性, "检测结果.可靠性")


@runtime_checkable
class 检测器协议(Protocol):
    """检测器接口：只接收图片字节，返回 检测结果。

    实现方注意：不得通过闭包、全局变量等侧信道获取文件名/路径再判断，
    那违反项目硬规则；改名不变性测试与代码审查共同把关。
    """

    def 检测(self, 图片字节: bytes) -> 检测结果:
        ...


# 检测器可以是带 检测 方法的对象，也可以是普通函数 bytes -> 检测结果。
检测器类型 = Union[检测器协议, Callable[[bytes], 检测结果]]


def _取检测函数(检测器) -> Callable[[bytes], 检测结果]:
    函数 = getattr(检测器, "检测", None)
    if callable(函数):
        return 函数
    if callable(检测器):
        return 检测器
    raise TypeError("检测器必须是带 检测(图片字节) 方法的对象，或 bytes->检测结果 的函数")


def 校验检测器接口(检测器) -> None:
    """静态检查检测器签名：除 self 外只能有一个位置参数，且参数名不得
    暗示文件名/路径。签名无法内省时（如某些 C 扩展）跳过静态检查，
    改由改名不变性测试在运行时把关。
    """
    函数 = _取检测函数(检测器)
    try:
        签名 = inspect.signature(函数)
    except (ValueError, TypeError):
        return
    参数列表 = [参 for 参 in 签名.parameters.values()
                if 参.kind in (参.POSITIONAL_ONLY, 参.POSITIONAL_OR_KEYWORD)]
    if len(参数列表) != 1:
        raise TypeError(
            f"检测器必须只接收一个参数（图片字节），当前签名：{签名}")
    参数名 = 参数列表[0].name.lower()
    禁词 = ("name", "path", "file", "文件名", "路径", "文件")
    if any(词 in 参数名 for 词 in 禁词):
        raise TypeError(f"检测器参数名暗示接收文件名/路径，违反盲测规则：{参数列表[0].name}")


def 调用检测器(检测器, 图片字节: bytes) -> 检测结果:
    """以纯字节调用检测器并校验返回值类型。"""
    if not isinstance(图片字节, (bytes, bytearray)):
        raise TypeError(f"传给检测器的必须是 bytes，收到 {type(图片字节).__name__}")
    结果 = _取检测函数(检测器)(bytes(图片字节))
    if not isinstance(结果, 检测结果):
        raise TypeError(f"检测器必须返回 检测结果，收到 {type(结果).__name__}")
    return 结果


@dataclass
class 评测记录:
    """一条评测结果：真值（来自清单）与预测（来自检测器）对照。

    真实类别/生成器或设备/划分只存在于记录里算指标，运行器从不把它们
    传给检测器。
    """

    盲测ID: str
    真实类别: 类别
    预测类别: 类别
    可靠性: 可靠性
    生成器或设备: str = "未知"
    划分: str = ""
    破坏档位: str = "原始"

    def __post_init__(self):
        self.真实类别 = _转枚举(self.真实类别, 类别, "评测记录.真实类别")
        self.预测类别 = _转枚举(self.预测类别, 类别, "评测记录.预测类别")
        self.可靠性 = _转枚举(self.可靠性, 可靠性, "评测记录.可靠性")

    @property
    def 是否判对(self) -> bool:
        return self.真实类别 is self.预测类别

    def 转字典(self) -> dict:
        return {
            "盲测ID": self.盲测ID,
            "真实类别": self.真实类别.value,
            "预测类别": self.预测类别.value,
            "可靠性": self.可靠性.value,
            "生成器或设备": self.生成器或设备,
            "划分": self.划分,
            "破坏档位": self.破坏档位,
        }

    @classmethod
    def 从字典(cls, 数据: dict) -> "评测记录":
        return cls(
            盲测ID=数据["盲测ID"], 真实类别=数据["真实类别"],
            预测类别=数据["预测类别"], 可靠性=数据["可靠性"],
            生成器或设备=数据.get("生成器或设备", "未知"),
            划分=数据.get("划分", ""), 破坏档位=数据.get("破坏档位", "原始"),
        )


def 运行盲测(检测器, 条目与字节: Iterable, 破坏档位: str = "原始") -> list:
    """对 (清单条目, 图片字节) 序列逐个盲测，返回 评测记录 列表。

    字节由调用方备好（如读盲测副本、或破坏链输出）；条目的真值信息
    只用于组装记录，不进检测器。破坏档位标记这批字节经过的破坏，
    供 指标.破坏链分档指标 分组。
    """
    校验检测器接口(检测器)
    记录列表 = []
    for 条目, 图片字节 in 条目与字节:
        结果 = 调用检测器(检测器, 图片字节)
        记录列表.append(评测记录(
            盲测ID=条目.盲测ID, 真实类别=条目.类别,
            预测类别=结果.类别, 可靠性=结果.可靠性,
            生成器或设备=条目.生成器或设备, 划分=条目.划分.value,
            破坏档位=破坏档位,
        ))
    return 记录列表


def 运行盲测文件(检测器, 条目列表: Iterable[清单条目],
                 盲测目录: Optional[Union[str, Path]] = None,
                 盲测映射: Optional[Iterable[dict]] = None) -> list:
    """从文件读字节跑盲测。

    - 给了 盲测目录+盲测映射（导入工具.复制盲测副本 的输出）：读随机名副本；
    - 否则读条目隔离字段指向的原始文件（仅本地评测，字节仍是唯一输入）。
    """
    条目列表 = list(条目列表)
    if 盲测目录 is not None:
        if 盲测映射 is None:
            raise ValueError("给了盲测目录就必须给盲测映射（盲测ID -> 盲测文件名）")
        映射表 = {项["盲测ID"]: 项["盲测文件名"] for 项 in 盲测映射}
        条目与字节 = []
        for 条目 in 条目列表:
            if 条目.盲测ID not in 映射表:
                raise ValueError(f"盲测映射缺少条目：{条目.盲测ID}")
            路径 = Path(盲测目录) / 映射表[条目.盲测ID]
            条目与字节.append((条目, 路径.read_bytes()))
    else:
        条目与字节 = []
        for 条目 in 条目列表:
            if not 条目.原始路径_禁止传入检测器:
                raise ValueError(f"条目 {条目.盲测ID} 没有原始路径，也未给盲测副本")
            条目与字节.append((条目, Path(条目.原始路径_禁止传入检测器).read_bytes()))
    return 运行盲测(检测器, 条目与字节)


@dataclass
class 改名不变性报告:
    是否一致: bool
    各名字结果: dict = field(default_factory=dict)  # 名字 -> (类别, 可靠性)
    说明: str = ""


def 测试改名不变性(检测器, 名字与字节: dict) -> 改名不变性报告:
    """同一图片字节在多个名字下结果必须一致。

    输入是 {名字: 字节}：先校验各名字下字节完全相同（否则测试本身无效，
    直接报错），再逐个只把字节传给检测器——名字从不进入检测器——
    最后比较 (类别, 可靠性) 是否全部相同。名字可以故意取带类别暗示的
    如“AI生成图.png”“相机原图.jpg”，结果仍须一致。
    """
    if len(名字与字节) < 2:
        raise ValueError("改名不变性测试至少需要两个名字")
    字节集合 = {bytes(字节) for 字节 in 名字与字节.values()}
    if len(字节集合) != 1:
        raise ValueError("各名字下的字节不完全相同，改名不变性测试无效")
    校验检测器接口(检测器)
    唯一字节 = 字节集合.pop()
    各名字结果 = {}
    for 名字 in 名字与字节:
        结果 = 调用检测器(检测器, 唯一字节)  # 名字只作报告键，不传给检测器
        各名字结果[名字] = (结果.类别.value, 结果.可靠性.value)
    是否一致 = len(set(各名字结果.values())) == 1
    说明 = ("同一字节在所有名字下结论一致" if 是否一致
            else "同一字节在不同名字下结论不一致：检测器可能有状态/随机性，或偷用了名字信息")
    return 改名不变性报告(是否一致=是否一致, 各名字结果=各名字结果, 说明=说明)
