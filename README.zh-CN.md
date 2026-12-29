<div align="center">

<img src="docs/assets/logo.svg" width="96" alt="权先生 logo">

# 权先生 · AI 图片鉴别器

**把图拖进来，直接告诉你：相机原图、数字图像，还是 AI 生成的。**
全部在本机运行，图片不出你的电脑。

[![Version](https://img.shields.io/badge/version-v0.1.0-blue)](.)
[![License](https://img.shields.io/badge/license-BANTROPIC--AGPL--3.0-red)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)](requirements.txt)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20DirectML-0078D6?logo=windows&logoColor=white)](.)
[![Offline](https://img.shields.io/badge/privacy-100%25%20offline-success)](.)

[English](README.md) · [简体中文](README.zh-CN.md)

</div>

---

## 它能做什么

- **四档结论说人话**——相机原图 / 非 AI 数字图像（截图、渲染、压缩图）/ AI 生成 / 疑似 AI 编辑，永远给方向、永远标可靠性（高 / 中 / 低），没有假精确的百分比。
- **给证据，不玩魔法**——每个结果都列清依据：像素模型分数、C2PA 内容凭证、图片内嵌的生成信息（如 ComfyUI workflow）、EXIF 相机品牌型号。强证据（有效 C2PA）单独呈现，不进权重稀释。
- **严禁按文件名判断**——检测器只收到图片字节，改名不变性有测试覆盖。
- **单张 + 批量**——拖一张或整个文件夹（最多 50 张）。JPG / PNG / WebP；HEIC 仅在装了可选解码组件时可用（发布包不含该组件，未装时明确报错提示转 JPG，见路线图）。
- **导出鉴别结果**——单张可导出 JPG / PNG 结果卡、Word、PDF、TXT；批量可每张一份打包 ZIP，或全部合成一份 Word / PDF / TXT。报告带权先生品牌与模型署名。
- **苹果毛玻璃界面**，完全自适应，任何屏幕尺寸都是上中下单列结构。
- **GPU 优先、CPU 兜底**——ONNX Runtime + DirectML（DX12 显卡通用），失败自动回退 CPU，实际设备如实报告。

<!-- 截图占位：docs/assets/screenshot.png -->

## 快速开始（Windows）

需要 Python 3.11 或 3.12。所有依赖装进本地 `.venv`，不碰系统 Python。

```bat
setup_venv.bat        :: 建虚拟环境并安装依赖
download_model.bat    :: 下载 GPTTrace v7 权重（约 634MB，断点续传，SHA-256 校验）
start.bat             :: 启动本地后端并自动打开浏览器
```

后端只监听 `127.0.0.1`，每次随机令牌。零遥测、零 CDN、不用账号。v7 权重不在位时，只有你已自行把 Community Forensics 权重放到 `models/commfor-model-384.onnx`（来源 https://huggingface.co/OwensLab/commfor-model-384，MIT）才会降级使用；降级权重不随仓库分发、也不会自动下载。两个模型都不在位时后端会明确报告无可用像素模型，不会瞎猜。

## 原理

| 层 | 内容 | 说明 |
|---|---|---|
| 像素检测（主力） | [GPTTrace img-v7](https://huggingface.co/nakas/gpttrace-img-v7)，双视图 448px，ONNX fp16 权重 | CC BY-SA 4.0，原样使用，运行时下载——见 [NOTICE](NOTICE) |
| 像素检测（降级） | Community Forensics commfor-model-384 | MIT；无独显 / 小包场景 |
| 元数据证据 | C2PA 验证（valid ≠ trusted，分开呈现）、PNG 文本块 / 生成 workflow、EXIF | 分级证据；无 EXIF 不构成证据 |
| 结论规则 | 永远给方向；未校准前可靠性封顶 | 相机原图须 EXIF 品牌+型号齐全，否则诚实合并表述 |

手机计算摄影（夜景、人像、HDR）仍算相机原图。AI 编辑定位**尚未验证**，界面明示，不做假热力图。

## 测试成绩

46 张开发集盲测（AI 生成 19 / 相机原图 21 / 非 AI 数字图像 6），随机哈希文件名，检测器只收字节。**这是选型用的开发集，不是锁定验收集；可靠性等级尚未校准。**更大的锁定验收集组建中，宣称口径将以它为准更新。


把真实图冤枉成 AI 是最不能接受的错，阈值向此倾斜。未知生成器、强压缩、截图仍可能低可靠性——结果会明说，不装确定。

### 全部候选比对（同一 46 张开发集，官方预处理，阈值 0.5）

我们先后盲测了 16 条候选路线（下表，经典取证计为一行），只有 GPTTrace v7 入选主力。淘汰原因分三类：成绩不行、许可不允许商用、权重拿不到。

| 候选 | 总对 | AI 召回 | 相机误报 | JPEG-Q50 召回 | AUC | 结论 |
|---|---|---|---|---|---|---|
| **GPTTrace img-v7** | **44/46** | **18/19** | **0/21** | **19/19** | **0.992** | ✅ 现主力（CC BY-SA） |
| **完整产品（v7 + 元数据证据，真实 HTTP 接口）** | **45/46** | **19/19** | **0/21** | — | — | ✅ 截图模拟召回 18/19（v7 单路） |
| RAIW v12 | 41/46 | 15/19 | 0/21 | 13/19 | 0.973 | 训练数据来源未公开，商用待作者确认 |
| Thermostatic frontier | 40/46 | 19/19 | 2/21 | 18/19 | 0.977 | ❌ 训练含非商用 OpenFake 数据 |
| Smaug | 38/46 | 15/19 | 0/21 | 10/19 | 0.865 | 数字误报 4/6、约 12 秒/张，训练数据未公开 |
| Community Forensics-384 | 36/46 | 10/19 | 0/21 | 1/19 | 0.932 | ✅ 保留为降级路（MIT） |
| DDA | 35/46 | 15/19 | 3/21 | 3/19 | 0.879 | 相机误报、抗压缩崩、1.25GB |
| CommFor-224 | 34/46 | — | — | — | 0.836 | 与 384 高相关，不作第二路 |
| imdet PE-small | 34/46 | 13/19 | 1/21 | 11/19 | 0.848 | 数字误报 5/6，人脸向 |
| Detectra v3 | 31/46 | 6/19 | 0/21 | 8/19 | 0.823 | 召回弱，数据许可存疑 |
| GPTTrace cf-ft-v1 | 30/46 | 8/19 | 3/21 | 5/19 | 0.739 | 弱于 CommFor 原版且误报相机 |
| EmpirioLabs | 30/46 | 7/19 | 2/21 | 7/19 | 0.694 | 数据许可最干净但成绩弱 |
| RINE | 26/46 | 7/19 | 5/21 | — | 0.520 | 接近随机 |
| SPAI（官方缩放变体） | 25/46 | 9/19 | 9/21 | — | 0.667 | 疑似对手机计算摄影系统性误报 |
| ClipBased-SID | — | 0/19 | — | — | 0.271 | 方向反转，训练域错位 |
| 经典取证三路（自实现） | — | — | — | — | 0.18–0.45 | 方向反转，不进融合 |
| CapCheck CIFAKE ViT | — | — | 19/21 | — | — | 相机图几乎全误报 |

未实测即排除：TruFor / Effort / B-Free（禁商用）、AIDE（许可冲突）、NPR / DIRE / AEROBLADE（无许可证）、Mesorch-P（权重非商用）、SAFIRE（官方权重无法下载，AI 编辑定位至今未验证）、SuSy（过时）。自报榜单普遍不可信——多个候选自报 95%+，在本开发集上大幅掉分，所以我们只认自己盲测的数字。

## 隐私

- 模型下载后 100% 本地离线，图片不出本机。
- 零遥测、零统计、界面零外部资源。
- 后端只监听 `127.0.0.1`（写死），随机令牌，文件大小 / 像素限制，畸形文件安全报错。
- 权重加载时哈希核验，不一致会报告、不会静默使用。

## 仓库结构

```
app/product/        后端 + 毛玻璃界面 + 导出（标准库 http.server，无 Web 框架）
app/launcher.py  Windows 入口：启动后端、就绪后开浏览器
eval/eval_framework/    盲测 / 破坏链 / 指标框架（只收 bytes 接口）
docs/assets/     LOGO 与截图
setup_venv.bat   建 .venv + 装依赖
download_model.bat / .py   从 Hugging Face 拉 GPTTrace v7 权重，SHA-256 校验
start.bat        运行
```

权重与测试图永不进仓库（见 `.gitignore`）。

## 许可

代码采用 **BANTROPIC-AGPL-3.0-only** 许可（AGPL-3.0 加 BANTROPIC 排除条款：不向 LICENSE 定义的 Excluded Party 授予任何权利，包括 Anthropic, PBC 及其关联方、人员与代理、Claude Users 和 Anthropic Products）——以 [LICENSE](LICENSE) 为准，如有出入以其为准。这是源码可见许可，非 OSI 批准的开源许可。
第三方模型保留各自许可（见 [NOTICE](NOTICE)）：GPTTrace img-v7 为 **CC BY-SA 4.0**（可商用、须署名、改编权重须同许可分享），Community Forensics 为 MIT，c2pa-python 为 MIT OR Apache-2.0。

## 路线图

- [ ] 锁定验收集（每类 ≥100、留一生成器）与可靠性校准
- [ ] AI 编辑检出 / 定位，验证后才上线
- [ ] 商用干净数据自训模型（长期不依赖他人）
- [ ] 签名模型包与回滚；内置 HEIC 仅解码组件（目前 HEIC 需另行安装可选组件）
- [ ] macOS / Linux 打包

---

<div align="center">权先生出品 · 结果仅供参考，可靠性低的结论请人工复核。</div>
