# AI 图片鉴别器 · 产品（第五关：本地后端 + 界面）

本地 Python 后端 + 玻璃网页界面，完全离线、零遥测、图片不出本机。
检测链：GPTTrace img-v7 像素检测（主力，CC BY-SA 4.0，署名见界面ⓘ/导出报告；
权重缺失时自动降级 CommFor-384）+ C2PA/元数据分级证据层。
**AI 编辑检出尚未验证**（定位路权重未到手），界面与结果均明示；
可靠性等级**未校准（校准集组建中）**，按方法可靠性先验给出。

## 云端启动

```bash
cd ~/workspace/projects/ai-image-detector
~/workspace/.venv-ai-detector/bin/python -m product.start
# 打印带随机令牌的地址，如 http://127.0.0.1:8765/?token=xxxx，用浏览器打开
```

可选参数：`--端口 8765`、`--模型目录 <路径>`、`--设备 cpu|cuda|auto`。
后端只监听 127.0.0.1（写死不可改）；无/错令牌一律拒绝；
启动后后台预热模型，首张检测免等加载。Ctrl+C 停止。

## 配置（环境变量）

| 变量 | 默认 | 说明 |
|---|---|---|
| `AI_DETECTOR_MODEL_DIR` | `~/workspace/models/ai-image-detector/weights` | 模型包目录（内含 `gpttrace-img-v7.onnx` 主力 / `commfor-model-384.onnx` 降级）；权重绝不进项目目录 |
| `AI_DETECTOR_PIXEL_MODEL` | `auto` | `auto`（v7 在位用 v7，否则 CommFor）/ `gpttrace` / `commfor`（无 GPU/小包降级） |
| `AI_DETECTOR_PORT` | `8765` | 监听端口（0=随机） |
| `AI_DETECTOR_TOKEN` | 每次随机 | 固定令牌（不推荐，随机更安全） |
| `AI_DETECTOR_DEVICE` | `auto` | `cpu`/`cuda`/`auto`；DirectML 第六关接入 |

上限（`product/config.py`）：单文件 32 MiB、批量 50 张/256 MiB、
单边 20000 像素、总像素 6000 万。格式按内容嗅探：JPG（含 iPhone MPO）/
PNG/WebP/HEIC（可选组件，见下）；其余明确报错。

## 接口

- `GET /?token=…` 界面；`GET /api/health` 健康检查
- `POST /api/detect` multipart 单文件（字段名 `image`）
- `POST /api/batch` multipart 多文件，逐张独立成败
- 令牌经 `X-Access-Token` 头或 `?token=` 传递（URL/请求头按 HTTP 规范用 ASCII，界面与代码命名为中文）
- 文件名只作显示名回显，检测链只收到图片 bytes（结构隔离 + 改名不变性测试）

## 结论规则速览（详见 `product/verdict_rules.py`）

强 C2PA 证据单独成规（复合声明→疑似AI编辑或不确定）；中元数据证据
（生成工具痕迹）定 AI 方向、像素同向升可靠性；无元数据以像素概率 0.5 阈值定方向（v7 官方 offset 口径），
判 AI/判真实可靠性均封顶“中”（未校准）。
相机原图须 EXIF Make+Model 齐全；证据不足时“真实图像（相机原图与
非AI数字图像未能区分）”合并表述，不硬分。

## HEIC 结论（第六关 A 已处理）

HEIC 解码已隔离为可选组件（`product/heic_decode.py`）：发布包默认不含
含 x265(GPLv2) 编码器的 pillow-heif wheel；缺组件时 HEIC 明确
报错（415，提示转 JPG / 装可选组件），不静默失败。
一手核实：pillow-heif 代码 BSD-3-Clause、wheel 整体 GPLv2
（捆绑 libheif 1.23.7/libde265 1.1.3 为 LGPLv3、x265 4.3 为
GPLv2）；官方轻量版 pi-heif 已停产不得用。分发首选自构建仅解码
组件（libheif+libde265、去 x265、LGPL 动态链接形态随包），
备选 Windows 系统扩展（HEIF 免费 + HEVC 通常 $0.99/OEM 预装，
经 WIC/WinRT 调用，接口已预留、待真机验证）；HEVC 专利面待
法务复核。详见 `packaging/heic-license-and-distribution.md` 与
`packaging/license-ledger.md`。
配置：`AI_DETECTOR_HEIC=auto|optional|system|off`；
`AI_DETECTOR_HEIC_STRICT=1` 拒绝含 GPL 编码器的组件（发布门禁）。
`/api/health` 与检测结果如实报告 HEIC 可用性/来源/是否含 GPL
编码器。当前云端 venv 装有 GPL wheel 故开发可用，严格模式下
会被拒绝（有子进程测试覆盖降级路径）。

## 第六关 Windows 打包衔接点

- 依赖清单（当前 venv 实测版本）：Python 3.12、onnxruntime-directml 1.24.4（Windows）、numpy 2.5.5、
  Pillow 13.0.0、c2pa-python 0.39.2、cryptography 51.0.1；
  pillow-heif 1.9.0 为可选且发布包不含其 GPL wheel（见上）。后端本体只用标准库，
  无 Web 框架依赖，打包面小。
- GPU/CPU 路径（第六关定版 ONNX）：权重优先 `.onnx`，onnxruntime
  DirectML（DX12）优先、失败自动回退 CPU，实际 provider 如实报告；
  `AI_DETECTOR_DEVICE=auto|directml|cpu|cuda`。云端 CPU ONNX 单张
  中位 0.72 秒（46 张全链）；GPU 未真机验证，不宣称加速。
  safetensors/PyTorch 路保留开发兼容，不随发布包分发。
- 模型包位置：运行时从 `AI_DETECTOR_MODEL_DIR` 加载，默认项目外；
  打包时指向安装目录旁 `models/`（独立版本化、签名校验、回滚按规格
  第 6 节）；权重 SHA256 启动加载时核验并在结果中报告是否与钉版一致。
- 入口：`product/start.py` 即打包入口（打印令牌地址；Windows 版改为
  自动打开浏览器 + 托盘/快捷方式，令牌机制不变）。
- 已知待办：EXIF 方向校正（官方预处理无此步，竖拍图可能受影响，
  改动须重新实测）；校准集建成后回补阈值/可靠性校准；
  AI 编辑定位路（SAFIRE 等）验证后接入第四档。

## 自测

```bash
~/workspace/.venv-ai-detector/bin/python -m unittest discover -s product/tests -t .
~/workspace/.venv-ai-detector/bin/python -m product.blind_repro   # 46 张端到端复现
python3 -m unittest discover -s tests -t .                 # 框架原有测试
```

结果见 `product/test-report.md`。
