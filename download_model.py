# -*- coding: utf-8 -*-
"""一键下载 GPTTrace v7 官方 ONNX 权重并校验哈希（标准库，断点续传）。

来源：https://huggingface.co/nakas/gpttrace-img-v7 （CC BY-SA 4.0，
作者 nakas / andrewnakas；本产品原样使用未改编该权重）。
文件 onnx/model_fp16w.onnx，633,575,167 B，
SHA256 879949bf015d0e2556d26f54eb588ed60097dba15b25cd5e3dfc5627c99019d2。
用法：python download_gpttrace_model.py [模型目录]（默认脚本同级 models/，
或上级目录的 models/）。下载中断重跑即续传；哈希不对绝不启用。
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

地址 = ("https://huggingface.co/nakas/gpttrace-img-v7/resolve/main/"
        "onnx/model_fp16w.onnx")
期望大小 = 633_575_167
期望哈希 = "879949bf015d0e2556d26f54eb588ed60097dba15b25cd5e3dfc5627c99019d2"


def 哈希(路径):
    摘要 = hashlib.sha256()
    with open(路径, "rb") as 文件:
        for 块 in iter(lambda: 文件.read(1 << 20), b""):
            摘要.update(块)
    return 摘要.hexdigest()


def main():
    if len(sys.argv) > 1:
        目录 = Path(sys.argv[1])
    else:
        同级 = Path(__file__).resolve().parent
        目录 = 同级 / "models" if (同级 / "models").is_dir() else 同级.parent / "models"
    目录.mkdir(parents=True, exist_ok=True)
    目标 = 目录 / "gpttrace-img-v7.onnx"
    if 目标.is_file() and 目标.stat().st_size == 期望大小 and 哈希(目标) == 期望哈希:
        print(f"模型已在位且哈希正确：{目标}")
        return 0
    临时 = 目录 / "gpttrace-img-v7.onnx.part"
    已下 = 临时.stat().st_size if 临时.is_file() else 0
    if 已下 > 期望大小:
        临时.unlink()
        已下 = 0
    请求 = urllib.request.Request(地址, headers={
        "User-Agent": "ai-image-detector-model-download/1.0",
        **({"Range": f"bytes={已下}-"} if 已下 else {})})
    print(f"下载 GPTTrace v7（约 634MB，CC BY-SA 4.0）-> {目标}")
    if 已下:
        print(f"断点续传：已下 {已下 / 1048576:.0f} MiB")
    with urllib.request.urlopen(请求, timeout=60) as 响应:
        续传 = 已下 and 响应.status == 206
        模式 = "ab" if 续传 else "wb"
        总计 = 已下 if 续传 else 0
        with open(临时, 模式) as 文件:
            while True:
                块 = 响应.read(1 << 20)
                if not 块:
                    break
                文件.write(块)
                总计 += len(块)
                print(f"\r{总计 / 1048576:.0f} / {期望大小 / 1048576:.0f} MiB"
                      f"（{总计 * 100 // 期望大小}%）", end="", flush=True)
    print()
    if 临时.stat().st_size != 期望大小:
        print("下载未完成，重跑本脚本可断点续传。")
        return 1
    实际 = 哈希(临时)
    if 实际 != 期望哈希:
        print(f"哈希不匹配（{实际}），拒绝启用；请删除 .part 后重下。")
        return 1
    临时.replace(目标)
    print(f"完成，哈希校验通过：{目标}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
