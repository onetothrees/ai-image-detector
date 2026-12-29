# -*- coding: utf-8 -*-
"""产品配置：全部可由环境变量覆盖，权重/图片绝不进项目目录。

环境变量：
- AI_DETECTOR_MODEL_DIR：模型包目录（内含 commfor-model-384/model.safetensors），
  或直接指向 model.safetensors 文件。默认指向项目外的云端权重目录；
  第六关打包时改为安装目录旁的模型包位置（见 README）。
- AI_DETECTOR_PORT：监听端口（默认 8765；0 表示随机端口，测试用）。
- AI_DETECTOR_TOKEN：固定访问令牌（默认每次启动随机生成，推荐保持随机）。
- AI_DETECTOR_DEVICE：cpu / cuda / auto（默认 auto：有 CUDA 用 CUDA，否则 CPU；
  DirectML 在第六关 Windows 打包时接入，本关不占用用户 GPU）。
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

# 默认模型目录在项目外（硬规则：权重不进项目目录）
_默认模型目录 = Path.home() / "workspace/models/ai-image-detector/weights"

# 安全与资源上限（规格第 6 节：限制文件大小与像素数）
单文件上限字节 = 32 * 1024 * 1024          # 32 MiB / 张
批量上限张数 = 50
批量总上限字节 = 256 * 1024 * 1024         # 256 MiB / 批
像素上限 = 60_000_000                      # 6000 万像素，防解压炸弹
单边上限 = 20_000

支持格式 = ("JPEG", "MPO", "PNG", "WEBP", "HEIF")  # MPO 为 iPhone JPEG 家族


@dataclass
class 配置:
    模型目录: Path = field(default_factory=lambda: Path(
        os.environ.get("AI_DETECTOR_MODEL_DIR", str(_默认模型目录))).expanduser())
    端口: int = field(default_factory=lambda: int(os.environ.get("AI_DETECTOR_PORT", "8765")))
    令牌: str = field(default_factory=lambda: os.environ.get("AI_DETECTOR_TOKEN") or secrets.token_urlsafe(24))
    设备: str = field(default_factory=lambda: os.environ.get("AI_DETECTOR_DEVICE", "auto").lower())
    # 像素主力：auto（GPTTrace v7 在位用 v7，否则 CommFor 降级）/ gpttrace / commfor
    像素模型偏好: str = field(default_factory=lambda: os.environ.get("AI_DETECTOR_PIXEL_MODEL", "auto").lower())
    # 监听地址写死回环，刻意不提供配置项：后端只监听 127.0.0.1（规格硬底线）
    监听地址: str = "127.0.0.1"

    def _找权重(self, 候选名, 默认名):
        路径 = self.模型目录
        if 路径.is_file():
            return 路径
        for 名 in 候选名:
            if (路径 / 名).is_file():
                return 路径 / 名
        return 路径 / 默认名  # 不存在时报错信息指向此处

    @property
    def GPTTrace权重路径(self) -> Path:
        """新主力 GPTTrace v7（CC BY-SA 4.0，约 634MB，项目外）。"""
        return self._找权重(
            ("gpttrace-img-v7.onnx", "v7-fp16w.onnx",
             "gpttrace/gpttrace-img-v7.onnx", "gpttrace/v7-fp16w.onnx"),
            "gpttrace-img-v7.onnx")

    @property
    def CommFor权重路径(self) -> Path:
        """降级路 CommFor-384（MIT，约 87MB；无 GPU/小包）。"""
        return self._找权重(
            ("commfor-model-384.onnx", "model.onnx",
             "commfor-model-384/model.onnx",
             "commfor-model-384/model.safetensors", "model.safetensors"),
            "commfor-model-384.onnx")

    @property
    def 权重路径(self) -> Path:
        """当前生效像素路的权重（兼容旧调用）。"""
        if self.像素模型偏好 != "commfor" and self.GPTTrace权重路径.is_file():
            return self.GPTTrace权重路径
        if self.像素模型偏好 == "gpttrace":
            return self.GPTTrace权重路径
        return self.CommFor权重路径
