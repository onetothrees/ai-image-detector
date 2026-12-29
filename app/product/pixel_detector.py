# -*- coding: utf-8 -*-
"""像素检测路：Community Forensics commfor-model-384（第五关产品版）。

出处（2026-12-26 第三关核查，详见《gate3-candidate-test-report.md》）：
- 仓库 https://github.com/JeongsooP/Community-Forensics commit ee5b71d，代码 MIT
- 权重 https://huggingface.co/OwensLab/commfor-model-384 commit 6076002，
  模型卡 license: mit；model.safetensors 87,262,324 B，
  SHA256 b89f36275f3bf5e2b040eee36597a8f19db051bff9a473a9cf7b2466284fb387
- 架构 models.py:6 ViTClassifier：timm vit_small_patch16_384，head Linear(384,1) 单 logit
- 官方预处理 dataloader.py:269-314（test 模式）：convert RGB → Resize 短边440
  （保宽高比，torchvision 默认 BILINEAR）→ CenterCrop 384 → [0,1] →
  ImageNet 归一化 mean[0.485,0.456,0.406] std[0.229,0.224,0.225]
- 标签 real:0 / fake:1，sigmoid(logit)=P(AI生成)，官方阈值 0.5
- 无 EXIF 方向校正（官方行为，照抄并记录；竖拍原图可能受影响，已知限制）

本文件由第三关 `candidate_adapters/commfor.py` 迁入，预处理与加载逻辑逐字保持，
保证 46 张开发集口径可复现；产品化增补：可配置模型目录/设备、
权重哈希核验、线程锁（批量并发安全）、版本信息输出。
不导入官方仓库代码；权重以 safetensors 加载（无 pickle 代码执行面）。
接口只收 bytes，严禁文件名/路径参与判断。
"""
from __future__ import annotations

import hashlib
import io
import threading
import time
from pathlib import Path

# 官方预处理（禁止手改，改动即偏离官方口径，须重新实测）
_归一化均值 = [0.485, 0.456, 0.406]
_归一化标准差 = [0.229, 0.224, 0.225]

模型信息 = {
    "名称": "Community Forensics commfor-model-384",
    "版本": "HF OwensLab/commfor-model-384 @6076002",
    "版本日期": "2026-12-26（第三关核查钉版）",
    "许可": "MIT（代码与权重）",
    "期望权重SHA256": "b89f36275f3bf5e2b040eee36597a8f19db051bff9a473a9cf7b2466284fb387",
    # 第六关 ONNX 导出（opset17，由上钉版权重导出，两次导出逐字节一致；
    # 与 PyTorch 概率最大差 1.64e-05，46 张复现 41/46，见 packaging/onnx-validation.md）
    "期望ONNX_SHA256": "e7714951fd13ff34f061d89cf9451e053aeb53f5b1273ef2b4eef2b3de10b625",
}


class 模型未就绪(Exception):
    """权重缺失/损坏等部署问题，与图片本身的问题区分。"""


class CommFor像素检测器:
    """bytes -> P(AI生成)。模型懒加载；推理串行化保证线程安全。"""

    名称 = "CommunityForensics-384"
    证据名称 = "像素检测（CommFor-384）"
    强AI阈值 = 0.85
    强真实阈值 = 0.15
    像素说明 = ("官方阈值 0.5；该路真实侧稳、AI 召回弱"
                "且怕重压缩，分数未校准")

    def __init__(self, 权重路径, 设备="auto"):
        self.权重路径 = Path(权重路径)
        self.设备偏好 = 设备
        self._模型 = None
        self._变换 = None
        self._设备 = None
        self._锁 = threading.Lock()
        self.加载秒数 = None
        self.权重SHA256 = None

    def _选设备(self, torch):
        if self.设备偏好 == "cuda" or (self.设备偏好 == "auto" and torch.cuda.is_available()):
            if torch.cuda.is_available():
                return torch.device("cuda")
            # 显式要求 CUDA 但不可用：回退 CPU 并在版本信息里如实标注实际设备
        return torch.device("cpu")

    def _PIL预处理(self, 图):
        """无 torch 的等价预处理（PIL+numpy），与 torchvision 逐元素一致。

        Resize 长边 int 截断、CenterCrop 偏移 round()（非整除），
        2026-12-26 实测定位，勿改（见 packaging/export_onnx.py 注释）。
        """
        import numpy as np
        from PIL import Image

        图 = 图.convert("RGB")
        宽, 高 = 图.size
        if 宽 <= 高:
            新宽, 新高 = 440, int(440 * 高 / 宽)
        else:
            新宽, 新高 = int(440 * 宽 / 高), 440
        图 = 图.resize((新宽, 新高), Image.BILINEAR)
        左, 上 = round((新宽 - 384) / 2), round((新高 - 384) / 2)
        图 = 图.crop((左, 上, 左 + 384, 上 + 384))
        数组 = np.asarray(图, dtype=np.float32) / 255.0
        数组 = 数组.transpose(2, 0, 1)
        均值 = np.array(_归一化均值, dtype=np.float32).reshape(3, 1, 1)
        标准差 = np.array(_归一化标准差, dtype=np.float32).reshape(3, 1, 1)
        return ((数组 - 均值) / 标准差)[None].astype(np.float32)

    def _加载ONNX(self):
        """ONNX 路：DirectML 优先（Windows GPU），失败/不可用回退 CPU。

        遵守 ORT DirectML 官方硬约束：关 mem_pattern、顺序执行、
        batch 固定 1。实际 provider 如实记录，GPU 未真机验证前不宣称加速。
        """
        try:
            import onnxruntime as ort
        except ImportError as 异常:
            raise 模型未就绪(f"onnxruntime 未安装：{异常}。见 README 依赖清单。") from 异常
        开始 = time.perf_counter()
        哈希 = hashlib.sha256()
        with open(self.权重路径, "rb") as 文件:
            for 块 in iter(lambda: 文件.read(1 << 20), b""):
                哈希.update(块)
        self.权重SHA256 = 哈希.hexdigest()
        可用 = ort.get_available_providers()
        候选 = []
        if self.设备偏好 in ("auto", "directml", "gpu") and "DmlExecutionProvider" in 可用:
            候选.append("DmlExecutionProvider")
        候选.append("CPUExecutionProvider")
        选项 = ort.SessionOptions()
        选项.enable_mem_pattern = False
        选项.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        try:
            选项.add_free_dimension_override_by_name("batch", 1)
        except Exception:
            pass
        会话 = None
        最后异常 = None
        for provider in [候选, ["CPUExecutionProvider"]]:
            try:
                会话 = ort.InferenceSession(str(self.权重路径), 选项, providers=provider)
                break
            except Exception as 异常:  # DirectML 建会话失败回退纯 CPU
                最后异常 = 异常
        if 会话 is None:
            raise 模型未就绪(f"ONNX 会话创建失败：{最后异常}")
        self._设备 = 会话.get_providers()[0]
        self._模型 = 会话
        self.加载秒数 = time.perf_counter() - 开始
        return 会话

    def _加载(self):
        if self._模型 is not None:
            return self._模型
        with self._锁:
            if self._模型 is not None:
                return self._模型
            if not self.权重路径.is_file():
                raise 模型未就绪(
                    f"找不到模型权重：{self.权重路径}。"
                    "请确认模型包已放在配置的模型目录（环境变量 AI_DETECTOR_MODEL_DIR）。")
            if self.权重路径.suffix.lower() == ".onnx":
                return self._加载ONNX()
            try:
                import timm
                import torch
                from safetensors.torch import load_file
                from torchvision import transforms
            except ImportError as 异常:
                raise 模型未就绪(f"推理依赖未安装：{异常}。见 README 依赖清单。") from 异常

            开始 = time.perf_counter()
            # 权重哈希核验：与钉版不一致时如实记录（可能是新版模型包），不静默
            哈希 = hashlib.sha256()
            with open(self.权重路径, "rb") as 文件:
                for 块 in iter(lambda: 文件.read(1 << 20), b""):
                    哈希.update(块)
            self.权重SHA256 = 哈希.hexdigest()

            self._设备 = self._选设备(torch)
            模型 = timm.create_model(
                "vit_small_patch16_384.augreg_in21k_ft_in1k",
                pretrained=False, num_classes=1,
            )
            状态 = load_file(str(self.权重路径))
            # 官方键名带 vit. 前缀（ViTClassifier.vit），剥掉后严格核键
            状态 = {k[4:] if k.startswith("vit.") else k: v for k, v in 状态.items()}
            缺失, 多余 = 模型.load_state_dict(状态, strict=False)
            if 缺失 or 多余:
                raise 模型未就绪(f"权重键不匹配：缺失={缺失} 多余={多余}")
            模型.eval().to(self._设备)
            self._变换 = transforms.Compose([
                transforms.Resize(440),  # 短边440，默认 BILINEAR（官方 dataloader.py:305）
                transforms.CenterCrop(384),
                transforms.ToTensor(),  # [0,1]
                transforms.Normalize(mean=_归一化均值, std=_归一化标准差),
            ])
            self._模型 = 模型
            self.加载秒数 = time.perf_counter() - 开始
            return 模型

    def AI概率(self, 图片字节: bytes) -> float:
        """只收图片字节，返回 P(AI生成) ∈ [0,1]。"""
        import math

        from .heic_decode import 打开图片

        模型 = self._加载()
        if self.权重路径.suffix.lower() == ".onnx":
            with 打开图片(图片字节) as 图:
                张量 = self._PIL预处理(图)
            输入名 = 模型.get_inputs()[0].name
            with self._锁:  # DirectML 要求单线程 Run，沿用串行锁
                logit = float(模型.run(None, {输入名: 张量})[0].ravel()[0])
            return 1.0 / (1.0 + math.exp(-logit))
        import torch

        with 打开图片(图片字节) as 图:
            张量 = self._变换(图.convert("RGB")).unsqueeze(0).to(self._设备)
        with self._锁, torch.no_grad():
            logit = 模型(张量)
        return float(torch.sigmoid(logit).item())

    def 版本信息(self) -> dict:
        信息 = dict(模型信息)
        信息["实际权重SHA256"] = self.权重SHA256
        期望 = (模型信息["期望ONNX_SHA256"]
                if self.权重路径.suffix.lower() == ".onnx"
                else 模型信息["期望权重SHA256"])
        信息["权重与钉版一致"] = (
            None if self.权重SHA256 is None else self.权重SHA256 == 期望)
        信息["推理运行时"] = ("ONNX Runtime" if self.权重路径.suffix.lower() == ".onnx"
                              else "PyTorch")
        信息["推理设备"] = str(self._设备) if self._设备 else "未加载"
        return 信息


# ---------------- GPTTrace v7（新主力，2026-12-26 用户批准接入） ----------------
# 出处：HF nakas/gpttrace-img-v7，权重 CC BY-SA 4.0（可商用、须署名、
# 改编权重同许可分享）；骨干 PE-Core-L/14（Apache-2.0）448px 全量微调。
# 官方 ONNX（fp16 权重）633,575,167 B，opset 17 / IR 8，输入固定
# pixel_values [2,3,448,448]（双视图），输出 logit [2] + mask。
# 官方预处理（照模型卡，禁止手改）：中心裁视图（短边缩放448后中心裁448）
# + 全图压448，双视图平均 logit 减 offset 1.699，>0 判 AI；
# mean/std 均为 0.5，BICUBIC，不做 EXIF 旋转。
# 46 开发集盲测（选型口径）：44/46、AI召回18/19、相机误报0/21、
# JPEG-Q50召回19/19、截图模拟18/19（见《finetune-prep-gpttrace-and-data.md》）。
# 分数口径：P=sigmoid(平均logit-1.699)，官方阈值对应 P=0.5；
# 该分数未校准（AI 图典型约0.70-0.78、真实图典型<0.25），可靠性分带
# 按此先验（强AI>=0.65），校准集建成后回补。
GPTTrace模型信息 = {
    "名称": "GPTTrace img-v7",
    "版本": "HF nakas/gpttrace-img-v7（fp16w ONNX，opset17）",
    "版本日期": "2026-12-26（接入钉版）",
    "许可": "CC BY-SA 4.0（权重；骨干 PE-Core-L Apache-2.0）",
    "期望ONNX_SHA256": "879949bf015d0e2556d26f54eb588ed60097dba15b25cd5e3dfc5627c99019d2",
    "署名": ("像素模型 GPTTrace img-v7 by nakas（andrewnakas），"
             "https://huggingface.co/nakas/gpttrace-img-v7 ，"
             "权重以 CC BY-SA 4.0 许可（https://creativecommons.org/licenses/by-sa/4.0/），"
             "本产品原样使用未改编该权重。"),
}


class GPTTraceV7像素检测器:
    """bytes -> P(AI生成)。官方双视图预处理，只收 bytes。"""

    名称 = "GPTTrace-v7"
    证据名称 = "像素检测（GPTTrace v7）"
    强AI阈值 = 0.65      # 未校准先验分带（见上注释），非拟合阈值
    强真实阈值 = 0.15
    像素说明 = ("官方阈值对应 P=0.5（双视图平均 logit 减 offset 1.699）；"
                "46张开发集选型口径召回18/19、相机误报0/21、抗压缩/截图不崩，"
                "分数未校准")

    def __init__(self, 权重路径, 设备="auto"):
        self.权重路径 = Path(权重路径)
        self.设备偏好 = 设备
        self._会话 = None
        self._锁 = threading.Lock()
        self.加载秒数 = None
        self.权重SHA256 = None
        self._设备 = None

    def _加载(self):
        if self._会话 is not None:
            return self._会话
        with self._锁:
            if self._会话 is not None:
                return self._会话
            if not self.权重路径.is_file():
                raise 模型未就绪(
                    f"找不到 GPTTrace v7 权重：{self.权重路径}。"
                    "请运行下载脚本或确认模型包在配置的模型目录"
                    "（环境变量 AI_DETECTOR_MODEL_DIR）；"
                    "也可设 AI_DETECTOR_PIXEL_MODEL=commfor 用降级路。")
            try:
                import onnxruntime as ort
            except ImportError as 异常:
                raise 模型未就绪(f"onnxruntime 未安装：{异常}。见 README 依赖清单。") from 异常
            开始 = time.perf_counter()
            哈希 = hashlib.sha256()
            with open(self.权重路径, "rb") as 文件:
                for 块 in iter(lambda: 文件.read(1 << 20), b""):
                    哈希.update(块)
            self.权重SHA256 = 哈希.hexdigest()
            可用 = ort.get_available_providers()
            候选 = []
            if self.设备偏好 in ("auto", "directml", "gpu") and "DmlExecutionProvider" in 可用:
                候选.append("DmlExecutionProvider")
            候选.append("CPUExecutionProvider")
            选项 = ort.SessionOptions()
            选项.enable_mem_pattern = False       # DirectML 官方硬约束
            选项.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            # 注意：v7 输入 batch 固定为 2（双视图），不得做 batch=1 覆盖
            会话, 最后异常 = None, None
            for provider in [候选, ["CPUExecutionProvider"]]:
                try:
                    会话 = ort.InferenceSession(str(self.权重路径), 选项, providers=provider)
                    break
                except Exception as 异常:
                    最后异常 = 异常
            if 会话 is None:
                raise 模型未就绪(f"GPTTrace v7 ONNX 会话创建失败：{最后异常}")
            self._设备 = 会话.get_providers()[0]
            self._会话 = 会话
            self.加载秒数 = time.perf_counter() - 开始
            return 会话

    def AI概率(self, 图片字节: bytes) -> float:
        """只收图片字节，返回 P(AI生成) ∈ [0,1]（官方 offset 口径）。"""
        import math

        import numpy as np
        from PIL import Image

        from .heic_decode import 打开图片

        会话 = self._加载()
        with 打开图片(图片字节) as 图:
            图 = 图.convert("RGB")
            宽, 高 = 图.size
            比例 = 448 / min(宽, 高)
            缩 = 图.resize((round(宽 * 比例), round(高 * 比例)), Image.BICUBIC)
            宽2, 高2 = 缩.size
            左, 上 = (宽2 - 448) // 2, (高2 - 448) // 2
            中心 = 缩.crop((左, 上, 左 + 448, 上 + 448))
            全图 = 图.resize((448, 448), Image.BICUBIC)

        def _数组(视图):
            数组 = np.asarray(视图, dtype=np.float32) / 255.0
            数组 = (数组 - np.float32(0.5)) / np.float32(0.5)
            return 数组.transpose(2, 0, 1)[None]

        批次 = np.concatenate([_数组(中心), _数组(全图)])
        输入名 = 会话.get_inputs()[0].name
        with self._锁:  # DirectML 单线程 Run
            输出 = 会话.run(None, {输入名: 批次})[0]
        logit = float(np.asarray(输出).ravel()[:2].mean()) - 1.699
        return 1.0 / (1.0 + math.exp(-logit))

    def 版本信息(self) -> dict:
        信息 = dict(GPTTrace模型信息)
        信息["实际权重SHA256"] = self.权重SHA256
        信息["权重与钉版一致"] = (
            None if self.权重SHA256 is None
            else self.权重SHA256 == GPTTrace模型信息["期望ONNX_SHA256"])
        信息["推理运行时"] = "ONNX Runtime"
        信息["推理设备"] = str(self._设备) if self._设备 else "未加载"
        return 信息


def 选择像素检测器(配置实例):
    """主力 GPTTrace v7；权重缺失或显式指定时降级 CommFor-384。

    AI_DETECTOR_PIXEL_MODEL=gpttrace|commfor|auto（默认 auto：
    v7 权重在位用 v7，否则 CommFor 小包/无 GPU 降级路）。
    """
    偏好 = getattr(配置实例, "像素模型偏好", "auto")
    if 偏好 != "commfor" and 配置实例.GPTTrace权重路径.is_file():
        return GPTTraceV7像素检测器(配置实例.GPTTrace权重路径, 设备=配置实例.设备)
    if 偏好 == "gpttrace":
        return GPTTraceV7像素检测器(配置实例.GPTTrace权重路径, 设备=配置实例.设备)
    return CommFor像素检测器(配置实例.CommFor权重路径, 设备=配置实例.设备)
