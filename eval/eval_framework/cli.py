# -*- coding: utf-8 -*-
"""命令行入口：python -m eval_framework <子命令> ...

子命令：扫描 / 校验清单 / 锁定 / 验证锁定 / 指标 / 档位列表。
在项目根目录（ai-image-detector/）下运行。详见 README.md。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .import_tools import 扫描目录, 分析重复, 复制盲测副本
from .degradation import 标准档位
from .metrics import 验收判定, 格式化验收报告, 读评测记录
from .manifest import 类别, 划分, 污染标记, 校验清单, 写清单, 读清单
from .locking import 生成锁定文件, 验证锁定, 读取清单带锁定检查

项目目录 = Path(__file__).resolve().parent.parent


def _加标注参数(解析器):
    解析器.add_argument("--目录", required=True, help="项目外图片目录")
    解析器.add_argument("--类别", required=True, choices=[项.value for 项 in 类别])
    解析器.add_argument("--划分", required=True, choices=[项.value for 项 in 划分])
    解析器.add_argument("--来源", required=True, help="如：自采手机拍摄")
    解析器.add_argument("--许可证", required=True, help="如：自有版权 / CC BY 4.0")
    解析器.add_argument("--生成器或设备", required=True, help="如：某生成器 vX / 某手机型号")
    解析器.add_argument("--污染标记", default=污染标记.未知.value,
                        choices=[项.value for 项 in 污染标记])
    解析器.add_argument("--不递归", action="store_true", help="只扫目录第一层")


def _命令扫描(参数) -> int:
    结果 = 扫描目录(参数.目录, 类别值=参数.类别, 划分值=参数.划分,
                    来源=参数.来源, 许可证=参数.许可证,
                    生成器或设备=参数.生成器或设备, 污染标记值=参数.污染标记,
                    递归=not 参数.不递归)
    for 失败 in 结果.失败列表:
        print(f"扫描失败：{失败['路径']}（{失败['错误']}）", file=sys.stderr)
    条目列表 = 结果.条目列表
    if 参数.追加 and Path(参数.输出清单).exists():
        # 追加模式同样过锁定门禁：往含锁定集的清单追加属变更锁定内容。
        已有 = 读取清单带锁定检查(参数.输出清单, 模式=参数.模式,
                                  显式解锁=参数.解锁锁定集)
        已有ID = {项.盲测ID for 项 in 已有}
        for 条目 in 条目列表:
            if 条目.盲测ID in 已有ID:
                print(f"警告：盲测ID与已有清单重复（可能重复导入）：{条目.盲测ID}",
                      file=sys.stderr)
        条目列表 = 已有 + 条目列表
    写清单(条目列表, 参数.输出清单)
    print(f"已写清单 {参数.输出清单}：本次扫描 {len(结果.条目列表)} 条，"
          f"失败 {len(结果.失败列表)} 个，清单共 {len(条目列表)} 条")
    报告 = 分析重复(条目列表, 汉明阈值=参数.汉明阈值)
    print(f"精确重复组 {len(报告['精确重复组'])}，近重复对 {len(报告['近重复对'])}"
          f"（汉明阈值 {参数.汉明阈值}），跨划分污染 {len(报告['跨划分污染'])}")
    for 污染 in 报告["跨划分污染"]:
        print(f"  跨划分污染：{污染}", file=sys.stderr)
    if 参数.盲测副本目录:
        映射 = 复制盲测副本(结果.条目列表, 参数.盲测副本目录, 项目目录=项目目录)
        映射路径 = Path(参数.盲测副本目录) / "盲测映射.json"
        映射路径.write_text(json.dumps(映射, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        print(f"盲测副本 {len(映射)} 个已复制到 {参数.盲测副本目录}，映射表 {映射路径}")
    return 1 if (结果.失败列表 or 报告["跨划分污染"]) else 0


def _命令校验清单(参数) -> int:
    条目列表 = 读取清单带锁定检查(参数.清单, 模式=参数.模式,
                                  显式解锁=参数.解锁锁定集,
                                  锁定文件路径=参数.锁定文件)
    结果 = 校验清单(条目列表)
    报告 = 分析重复(条目列表, 汉明阈值=参数.汉明阈值)
    print(f"条目数 {len(条目列表)}；精确重复组 {len(报告['精确重复组'])}，"
          f"近重复对 {len(报告['近重复对'])}，跨划分污染 {len(报告['跨划分污染'])}")
    for 警告 in 结果["警告"]:
        print(f"警告：{警告}")
    for 错误 in 结果["错误"]:
        print(f"错误：{错误}", file=sys.stderr)
    for 污染 in 报告["跨划分污染"]:
        print(f"跨划分污染：{污染}", file=sys.stderr)
    return 1 if (结果["错误"] or 报告["跨划分污染"]) else 0


def _命令锁定(参数) -> int:
    条目列表 = 读清单(参数.清单)
    内容 = 生成锁定文件(条目列表, 参数.锁定文件, 锁定版本=参数.版本)
    print(f"已锁定 {内容['条目数']} 条，版本 {内容['锁定版本']}，"
          f"校验和 {内容['内容校验和SHA256'][:16]}…，锁定文件 {参数.锁定文件}")
    return 0


def _命令验证锁定(参数) -> int:
    条目列表 = 读清单(参数.清单)
    内容 = 验证锁定(条目列表, 参数.锁定文件)
    print(f"锁定校验通过：版本 {内容['锁定版本']}，{内容['条目数']} 条")
    return 0


def _命令指标(参数) -> int:
    记录列表 = 读评测记录(参数.记录)
    判定 = 验收判定(记录列表)
    print(格式化验收报告(判定))
    return 0 if 判定["整体"] == "通过" else 1


def _命令档位列表(参数) -> int:
    for 名称 in 标准档位:
        print(名称)
    return 0


def 主函数(参数列表=None) -> int:
    解析器 = argparse.ArgumentParser(prog="eval_framework", description="AI 图片鉴别器评测框架")
    子命令 = 解析器.add_subparsers(dest="子命令", required=True)

    扫描 = 子命令.add_parser("扫描", help="扫描项目外目录生成/追加清单")
    _加标注参数(扫描)
    扫描.add_argument("--输出清单", required=True)
    扫描.add_argument("--追加", action="store_true", help="追加到已有清单")
    扫描.add_argument("--汉明阈值", type=int, default=5)
    扫描.add_argument("--盲测副本目录", default=None, help="项目外目录，复制随机名盲测副本")
    扫描.add_argument("--模式", default="开发", choices=["开发", "校准", "调参", "验收"])
    扫描.add_argument("--解锁锁定集", action="store_true")
    扫描.set_defaults(函数=_命令扫描)

    校验 = 子命令.add_parser("校验清单", help="校验清单并报告重复/跨划分污染")
    校验.add_argument("--清单", required=True)
    校验.add_argument("--汉明阈值", type=int, default=5)
    校验.add_argument("--模式", default="开发", choices=["开发", "校准", "调参", "验收"])
    校验.add_argument("--解锁锁定集", action="store_true")
    校验.add_argument("--锁定文件", default=None)
    校验.set_defaults(函数=_命令校验清单)

    锁定 = 子命令.add_parser("锁定", help="生成锁定校验和文件")
    锁定.add_argument("--清单", required=True)
    锁定.add_argument("--锁定文件", required=True)
    锁定.add_argument("--版本", default="1")
    锁定.set_defaults(函数=_命令锁定)

    验证 = 子命令.add_parser("验证锁定", help="验证清单与锁定文件一致")
    验证.add_argument("--清单", required=True)
    验证.add_argument("--锁定文件", required=True)
    验证.set_defaults(函数=_命令验证锁定)

    指标 = 子命令.add_parser("指标", help="由评测记录 JSONL 出验收报告")
    指标.add_argument("--记录", required=True)
    指标.set_defaults(函数=_命令指标)

    档位 = 子命令.add_parser("档位列表", help="列出标准破坏档位")
    档位.set_defaults(函数=_命令档位列表)

    参数 = 解析器.parse_args(参数列表)
    try:
        return 参数.函数(参数)
    except (ValueError, PermissionError) as 异常:
        print(f"错误：{异常}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(主函数())
