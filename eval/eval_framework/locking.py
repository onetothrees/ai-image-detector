# -*- coding: utf-8 -*-
"""锁定机制：锁定验收集的校验和与读取门禁。

规则（项目规格第 5 节）
----------------------
- 锁定 = 生成校验和文件，冻结条目的盲测ID/哈希/类别/划分/来源/许可证/
  生成器或设备/污染标记；之后任何改动都会被校验发现。
- 校验和不含原始路径与备注：图片在项目外搬家不应使锁定失效，
  但换图（哈希变）、改标签、改划分必然失效。
- 读取含锁定验收条目的清单必须显式解锁（显式解锁=True），且模式只能是
  “验收”；调参/校准/开发模式读取锁定集直接报错——锁定后调参不许碰，
  要改阈值就换新版验收集并重新锁定、记版本。
"""
from __future__ import annotations

import hashlib
import json
import warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Union

from .manifest import 清单条目, 划分, 读清单

路径类型 = Union[str, Path]
锁定格式版本 = 1
允许模式 = ("开发", "校准", "调参", "验收")


def 计算内容校验和(条目列表: Iterable[清单条目]) -> str:
    """对条目核心字段的规范化序列化算 SHA256（不含原始路径/备注）。

    规范化：按盲测ID排序，每条取核心字段 dict，JSON 键排序、紧凑分隔，
    逐行拼接后 UTF-8 编码。条目顺序变化不影响校验和。
    """
    行列表 = []
    for 条目 in sorted(条目列表, key=lambda 项: 项.盲测ID):
        核心 = 条目.转字典(含原始路径=False)
        核心.pop("备注", None)
        行列表.append(json.dumps(核心, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":")))
    return hashlib.sha256("\n".join(行列表).encode("utf-8")).hexdigest()


def 生成锁定文件(条目列表: Iterable[清单条目], 锁定文件路径: 路径类型,
                 锁定版本: str = "1") -> dict:
    """生成锁定校验和文件（JSON），返回其内容 dict。

    锁定文件本身只含统计与校验和，不含图片、不含原始路径，可进仓库。
    """
    条目列表 = list(条目列表)
    if not 条目列表:
        raise ValueError("空清单不能锁定")
    内容 = {
        "锁定格式版本": 锁定格式版本,
        "锁定版本": str(锁定版本),
        "生成时间UTC": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "条目数": len(条目列表),
        "类别统计": dict(sorted(Counter(项.类别.value for 项 in 条目列表).items())),
        "划分统计": dict(sorted(Counter(项.划分.value for 项 in 条目列表).items())),
        "内容校验和SHA256": 计算内容校验和(条目列表),
        "校验和说明": "覆盖盲测ID/SHA256/感知哈希/类别/来源/许可证/生成器或设备/"
                      "划分/污染标记/尺寸/格式；不含原始路径与备注。",
    }
    路径 = Path(锁定文件路径)
    路径.parent.mkdir(parents=True, exist_ok=True)
    路径.write_text(json.dumps(内容, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 内容


def 验证锁定(条目列表: Iterable[清单条目], 锁定文件路径: 路径类型) -> dict:
    """校验条目与锁定文件是否一致。一致返回锁定内容，不一致抛 ValueError。"""
    条目列表 = list(条目列表)
    路径 = Path(锁定文件路径)
    try:
        内容 = json.loads(路径.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as 异常:
        raise ValueError(f"锁定文件无法读取：{路径}（{异常}）") from 异常
    if 内容.get("锁定格式版本") != 锁定格式版本:
        raise ValueError(f"锁定格式版本不匹配：文件为 {内容.get('锁定格式版本')!r}，"
                         f"当前框架为 {锁定格式版本}")
    实际校验和 = 计算内容校验和(条目列表)
    if 实际校验和 != 内容.get("内容校验和SHA256") or len(条目列表) != 内容.get("条目数"):
        raise ValueError(
            "锁定校验失败：清单内容与锁定文件不一致（可能改过标签/划分/哈希或增删条目）。"
            f"锁定版本 {内容.get('锁定版本')}，锁定条目数 {内容.get('条目数')}，"
            f"当前条目数 {len(条目列表)}。如确需变更，请换新版验收集并重新锁定。")
    return 内容


def 读取清单带锁定检查(清单路径: 路径类型, *, 模式: str = "开发",
                       显式解锁: bool = False,
                       锁定文件路径: Optional[路径类型] = None) -> list:
    """读清单并执行锁定门禁，返回条目列表。

    - 清单不含锁定验收条目：任何模式直接返回；
    - 含锁定验收条目：
      - 模式为 开发/校准/调参 → 直接报错（锁定后调参不许碰）；
      - 模式为 验收 但未显式解锁 → 报错，要求显式解锁=True；
      - 模式为 验收 且显式解锁 → 放行并发出警告留痕；
        给了锁定文件时先验证校验和，不一致报错。
    """
    if 模式 not in 允许模式:
        raise ValueError(f"模式必须是 {'/'.join(允许模式)} 之一，收到：{模式!r}")
    条目列表 = 读清单(清单路径)
    锁定条目数 = sum(1 for 项 in 条目列表 if 项.划分 is 划分.锁定验收)
    if 锁定条目数 == 0:
        return 条目列表
    if 模式 != "验收":
        raise PermissionError(
            f"清单含 {锁定条目数} 条锁定验收样本，{模式}模式禁止读取锁定集。"
            "调参请用开发/校准划分；验收请用模式='验收'并显式解锁。")
    if not 显式解锁:
        raise PermissionError(
            f"清单含 {锁定条目数} 条锁定验收样本，读取需显式解锁（显式解锁=True / --解锁锁定集）。")
    if 锁定文件路径 is not None:
        验证锁定(条目列表, 锁定文件路径)
    warnings.warn(f"正在以验收模式读取锁定集（{锁定条目数} 条锁定验收样本），"
                  "本次结果应记入验收报告；改阈值须换新版验收集。", UserWarning, stacklevel=2)
    return 条目列表
