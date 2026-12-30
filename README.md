# sigma-fp-plugins

**SIGMA fp（固件 Ver. 5.02）独立第三方 Loader v4 插件集合**，运行于 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) 的 Loader v4 环境之上。纯 RAM 运行、不刷写固件，关机或删除文件即可还原原厂状态。

Independent third-party **Loader v4 plugins for the SIGMA fp (firmware Ver. 5.02)**, designed to run on top of [`ijigen/fpSup`](https://github.com/ijigen/fpSup) Loader v4. Pure RAM only — nothing is flashed to NAND/ROM; power off or delete the `.BIN` files to restore stock behavior completely.

> 本仓库为独立第三方作品，**与 SIGMA Corporation 或 `ijigen/fpSup` 官方无隶属关系**，也不分发 `LOADER.BIN`、`AutoRun.txt`、`SUPMGR.BIN` 或任何原厂固件镜像。  
> Independent third-party project — **not affiliated with SIGMA Corporation or `ijigen/fpSup`**, and does **not** redistribute `LOADER.BIN`, `AutoRun.txt`, `SUPMGR.BIN`, or any SIGMA firmware image.

---

## 插件列表 / Plugin Catalog

| 插件 / Plugin | 版本 / Version | 一句话说明 / Summary | 下载 / Download | 文档 / Docs |
|---|---|---|---|---|
| **AlwaysDMF** (`ADMF`) | `v0.1.4` | L 卡口镜头在 AF-S / AF-C / CINE 常时 AF 下**不用半按快门、不用开原厂 AF+MF，直接拧对焦环即可手动微调**；停手自动交还自动对焦。默认 **Off**。<br>Turn L-mount focus ring anytime in AF-S / AF-C / CINE Constant AF without half-pressing S1 or enabling stock AF+MF; auto-resumes AF-C after you stop. Default **Off**. | [Release `always-dmf-v0.1.4`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/always-dmf-v0.1.4) | [README](plugins/always-dmf/README.md) |
| **DialGuard** (`DGRD`) | `v0.1.1` | 防止取景时误碰屏幕侧**后拨盘**改乱曝光：改为**半按快门（S1）再转后拨盘**才会调节。前拨盘、MENU、QS、回放等完全不受影响。**注意：默认开启（On / STILL）**。<br>Prevents accidental rear-dial exposure bumps in Live View by requiring half-press S1 + rear dial. Front dial, MENU, QS, playback, and Crop Zoom protection remain stock. **Note: ships `On` by default (`STILL` scope).** | [Release `dial-guard-v0.1.1`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/dial-guard-v0.1.1) | [README](plugins/dial-guard/README.md) |

> 相关插件 / Related plugin: **PreCap `v0.2.0`**（静态高速连拍静音预录 / silent high-speed continuous pre-capture）目前发布在 [`zigui123340/fpSup` Release `precap-v0.2.0`](https://github.com/zigui123340/fpSup/releases/tag/precap-v0.2.0)。

---

## 直白介绍 / Plain-Language Overview

### AlwaysDMF — 随时直拧对焦环
- **解决什么问题**：平时用 AF-S 或 CINE 连续对焦时，想临时手拧对焦环拉一下焦点，要么得切物理 MF 开关，要么得半按快门配合原厂 AF+MF，拍视频和抓拍都不顺手。
- **装上以后会怎样**：
  - 打开 `AF-S Ring` 后，待机直接拧环就响应，也能正常弹出原厂 MF 辅助放大/峰值。
  - 打开 `AF-C Ring` 后，连续对焦（含 CINE 录影中）随时拧环立刻切手控，停手 `1.0s / 1.5s / 2.0s`（默认 `1.5s`）后自动把对焦交还给相机继续追焦。
  - **默认全部关闭（`Off`）**，安装后先去 `MENU → fpSup → AlwaysDMF` 自行开启。
  - 自动跳过老式不支持直驱的镜头，物理 AF/MF 拨杆切到 MF 时原厂行为优先。

### DialGuard — 后拨盘防误触
- **解决什么问题**：SIGMA fp 机身小，手握时拇指很容易误碰屏幕旁边的后拨盘，导致曝光参数悄悄变了。
- **装上以后会怎样**：
  - 在取景画面下，**不按快门直接转后拨盘不会改变曝光**；**食指半按快门（S1）再转后拨盘**可以正常调光圈/快门/ISO/曝光补偿/P 档程序偏移。
  - 前拨盘、MENU、QS、COLOR、TONE、MODE、回放、放大检查全部保持 100% 原厂行为。
  - 默认只在 **STILL（拍照）** 生效（`DG Scope = STILL`）；改成 `ALL` 后 CINE 待机也会防误触，但**按 REC 录影（MOV / CinemaDNG）期间自动放行**。
  - **重要提示**：`DialGuard` 出厂**默认开启（`On`）**！如果你装上后暂时不习惯，直接进 `MENU → fpSup` 把 `DialGuard` 切到 `Off` 即可。

---

## 三步安装 / 3-Step Installation

1. **先准备好官方 Loader v4 SD 卡**  
   前往 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) 的 `fpSup-Merge v4` 工具制作带 Loader v4（`AutoRun.txt` + `\fpSup\LOADER.BIN`）的 SD 卡。本仓库不分发 Loader 文件。
2. **下载 `.BIN` 并拷入 SD 卡**  
   - **AlwaysDMF**：将 `AlwaysDMF_v0.1.4.BIN` 放到 `\fpSup\`，可选将 `ALWAYSDMF.BIN` 放到 `\fpSup\UI\`（不放也能用，只是菜单铺在首页 4 行）。
   - **DialGuard**：只需将 `DialGuard_v0.1.1.BIN` 放到 `\fpSup\`（单文件，不需要额外 `UI\` 文件）。
   - **不需要改动 `AutoRun.txt`**。
3. **开机使用 / 卸载**  
   开机后进入 `MENU → fpSup` 调整开关（设置会安全写回 `.BIN` 文件并断电保存）。不需要时直接删除对应的 `.BIN` 文件即可完全恢复原厂。

---

## 兼容性与安全性 / Compatibility & Safety

- **零挂点冲突 / Zero Hook Collisions**：AlwaysDMF（7 Hooks）与 DialGuard（2 Hooks）彼此独立，且已通过与以下插件的静态挂点碰撞检查：
  - 全部 17 个 `ijigen/fpSup` 官方 Loader v4 插件（包括 `DialFix`、`Lossless`、`Desqueeze`、`TapToZoom`、`RES-Custom`、`LUT`、`RAW-View`、`Gyro2`、`ScreenFlip`、`Stop-FX`、`EarlyFlush`、`UnlockWriter`、`USB-Shell`、`QS-Share`、`COL-Share`、`SensorLab`、`LOADER`）
  - `PreCap v0.2.0`
- **离线验证 / Verification**：全部 ROM 挂点字与行为均对照 SIGMA fp Ver. 5.02 固件核实，并附带 Unicorn ARMv7 仿真测试套件（AlwaysDMF **21/21 PASS**，DialGuard **15/15 PASS**）。
- **风险与免责声明 / Disclaimer**：插件在内存中动态修改固件运行状态，本软件按“原样”（AS IS）提供，不作任何担保。请确认固件版本为 **Ver. 5.02**；断电或拔电池可无条件恢复原厂。

---

## 与 `ijigen/fpSup` 的关系 & 从源码构建 / Building from Source

本仓库**不包含** `fpSup` 的加载器或构建工具代码，构建时通过环境变量指向外部的 `ijigen/fpSup` 克隆与用户自行准备的 Ver. 5.02 主固件解压镜像：

```bash
# 1. Prepare external dependencies (not bundled here)
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin     # or sec0_main.decompressed (Ver. 5.02)
# Optional: extra directories of .BIN files to audit for hook collisions
# export PEER_BIN_DIR=/path/to/other/fpSup

# 2. Build AlwaysDMF v0.1.4 (+ optional UI/ALWAYSDMF.BIN) and run 21 tests
python3 -B plugins/always-dmf/build/build_dmf_sup.py --out plugins/always-dmf/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/always-dmf/build -p "test_*.py" -v

# 3. Build DialGuard v0.1.1 and run 15 tests
python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```

---

## 许可与致谢 / License & Credits

- 本仓库原创插件代码遵循 **GPL-3.0-or-later**，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
- 感谢 **bei（[`ijigen/fpSup`](https://github.com/ijigen/fpSup)）** 提供 Loader v4（`FSB4` / `FT4S`）架构、`sloader4.h` ABI 与主机端汇编/构建工具。
