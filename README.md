<div align="center">

<img src="docs/assets/logo.svg" width="96" alt="权先生 logo">

# 权先生 · AI Image Detector

**Drop an image in. Get a straight answer: camera photo, digital image, or AI-generated.**
Everything runs locally — your images never leave your computer.

[![Version](https://img.shields.io/badge/version-v0.1.0-blue)](.)
[![License](https://img.shields.io/badge/license-BANTROPIC--AGPL--3.0-red)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)](requirements.txt)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20DirectML-0078D6?logo=windows&logoColor=white)](.)
[![Offline](https://img.shields.io/badge/privacy-100%25%20offline-success)](.)

[English](README.md) · [简体中文](README.zh-CN.md)

</div>

---

## What it does

- **Four-way verdict in plain language** — camera original / non-AI digital image (screenshot, render, compressed) / AI-generated / suspected AI-edited, always with a direction and a reliability level (high / medium / low). No fake precision, no bare percentages.
- **Evidence, not magic** — every result lists why: pixel-model score, C2PA content credentials, embedded generation metadata (e.g. ComfyUI workflows), EXIF camera make/model. Strong evidence (valid C2PA) is reported separately, never diluted into a weighted score.
- **Never judges by filename** — the detector only ever receives image bytes. Rename-invariance is covered by tests.
- **Single + batch** — drag one image or a whole folder (up to 50). JPG / PNG / WebP; HEIC via optional component.
- **Export the verdict** — single result as JPG / PNG card, Word, PDF or TXT; batch as a ZIP of per-image reports or one combined Word / PDF / TXT. Reports carry the 权先生 branding and model attribution.
- **Apple-style frosted-glass UI**, fully responsive, top–middle–bottom single column at every screen size.
- **GPU-first, CPU fallback** — ONNX Runtime with DirectML (any DX12 GPU) preferred, automatic CPU fallback, actual device reported honestly.

<!-- Screenshot placeholder: docs/assets/screenshot.png -->

## Quick start (Windows)

Requires Python 3.11 or 3.12. All dependencies install into a local `.venv` — nothing touches your system Python.

```bat
setup_venv.bat        :: create .venv and install dependencies
download_model.bat    :: download GPTTrace v7 weights (~634 MB, resumable, SHA-256 verified)
start.bat             :: start the local backend and open the browser
```

The backend listens on `127.0.0.1` only, with a random per-run access token. No telemetry, no CDN, no account. If the v7 weights are absent it automatically falls back to the smaller Community Forensics model.

## How it works

| Layer | What | Notes |
|---|---|---|
| Pixel detector (main) | [GPTTrace img-v7](https://huggingface.co/nakas/gpttrace-img-v7), dual-view 448px, ONNX fp16 weights | CC BY-SA 4.0, used unmodified, downloaded at runtime — see [NOTICE](NOTICE) |
| Pixel detector (fallback) | Community Forensics commfor-model-384 | MIT; for no-GPU / small-package use |
| Metadata evidence | C2PA verification (valid ≠ trusted, reported separately), PNG text chunks / generation workflows, EXIF | Tiered evidence; missing EXIF is never treated as evidence |
| Verdict rules | Direction always given; reliability capped while uncalibrated | Camera-original requires EXIF make + model; otherwise an honest merged verdict |

Phone computational photography (night mode, portrait, HDR) still counts as camera original. AI-edit localization is **not yet verified** and the UI says so — no fake heatmaps.

## Test results

Blind test on our 46-image development set (19 AI-generated / 21 camera originals / 6 non-AI digital), random-hash filenames, detector receives bytes only. **This is a development set used for model selection — not a locked acceptance set — and reliability levels are not yet calibrated.** A larger locked acceptance set is being assembled; claims will be updated against it.

| Model (pixel only, threshold 0.5) | Correct | AI recall | Camera false-AI | JPEG-Q50 recall | Screenshot-sim recall | AUC |
|---|---|---|---|---|---|---|
| Community Forensics-384 (previous main) | 36/46 | 10/19 | 0/21 | 1/19 | 5/19 | 0.932 |
| RAIW v12 | 41/46 | 15/19 | 0/21 | 13/19 | 7/19 | 0.973 |
| **GPTTrace img-v7 (current main)** | **44/46** | **18/19** | **0/21** | **19/19** | **18/19** | **0.992** |
| **Full product (v7 + metadata evidence, via real HTTP API)** | **45/46** | **19/19** | **0/21** | — | — | — |

False-accusing a real photo is treated as the worst error; thresholds lean against it. Unknown generators, heavy compression and screenshots may still yield low reliability — the result says so instead of pretending.

## Privacy

- 100% local and offline after model download; images never leave the machine.
- Zero telemetry, zero analytics, zero external resources in the UI.
- Backend binds `127.0.0.1` only (hard-coded), random token, file-size / pixel limits, malformed files fail safely.
- Model weights are hash-verified on load; a mismatch is reported, not silently used.

## Repository layout

```
app/产品/        backend + frosted-glass UI + export (stdlib http.server, no web framework)
app/launcher.py  Windows entry: starts backend, opens browser when ready
eval/评测框架/    blind-test / degradation-chain / metrics framework (bytes-only interface)
docs/assets/     logo and screenshots
setup_venv.bat   create .venv + install dependencies
download_model.bat / .py   fetch GPTTrace v7 weights from Hugging Face, SHA-256 verified
start.bat        run
```

Weights and test images are never committed (see `.gitignore`).

## License

Code is licensed under **BANTROPIC-AGPL-3.0-only** (AGPL-3.0 plus the BANTROPIC Exclusion: no rights are granted to Anthropic, PBC or its affiliates) — see [LICENSE](LICENSE). This is a source-available license, not OSI-approved open source.
Third-party models keep their own licenses (see [NOTICE](NOTICE)): GPTTrace img-v7 is **CC BY-SA 4.0** (commercial use allowed with attribution; adapted weights must be shared alike), Community Forensics is MIT, c2pa-python is MIT OR Apache-2.0.

## Roadmap

- [ ] Locked acceptance set (≥100/class, leave-one-generator-out) and calibrated reliability
- [ ] AI-edit detection/localization, verified before it ships
- [ ] Self-trained model on commercially clean data (long-term independence)
- [ ] Signed model packs with rollback; HEIC decode-only component
- [ ] macOS / Linux packaging

---

<div align="center">权先生出品 · Results are for reference — always review low-reliability verdicts manually.</div>
