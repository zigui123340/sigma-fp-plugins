[English](README.md) | 简体中文

# sigma-fp-plugins

**SIGMA fp（固件 Ver. 5.02）独立第三方 Loader v4 插件集合**，运行于 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) 的 Loader v4 环境之上。纯 RAM 运行、不刷写固件，关机或删除文件即可还原原厂状态。

> 本仓库为独立第三方作品，**与 SIGMA Corporation 或 `ijigen/fpSup` 官方无隶属关系**，也不分发 `LOADER.BIN`、`AutoRun.txt`、`SUPMGR.BIN` 或任何原厂固件镜像。

---

## 插件列表

| 插件 | 版本 | 说明 | 下载 | 文档 |
|---|---|---|---|---|
| **PreCap** (`PCAP`) | `v0.2.0` | 静态连拍静音预录环形缓冲（4–10 帧、4–18 fps、支持半按快门或 AEL 触发，放弃 0 废片且不跳号）。默认 **Off**。 | [Release `precap-v0.2.0`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/precap-v0.2.0) | [README](plugins/precapture/README.zh.md) |
| **AlwaysDMF** (`ADMF`) | `v0.1.4` | L 卡口镜头在 AF-S / AF-C / CINE 常时 AF 下**不用半按快门、不用开原厂 AF+MF，直接拧对焦环即可手动微调**；停手自动交还自动对焦。默认 **Off**。 | [Release `always-dmf-v0.1.4`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/always-dmf-v0.1.4) | [README](plugins/always-dmf/README.zh.md) |
| **DialGuard** (`DGRD`) | `v0.1.1` | 防止取景时误碰屏幕侧**后拨盘**改乱曝光：改为**半按快门（S1）再转后拨盘**才会调节。前拨盘、MENU、QS、回放等完全不受影响。**注意：默认开启（On / STILL）**。 | [Release `dial-guard-v0.1.1`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/dial-guard-v0.1.1) | [README](plugins/dial-guard/README.zh.md) |

---

## 插件介绍

### PreCap — 静态连拍静音预录
- **解决什么问题**：抓拍瞬间动作时，往往等你把快门完全按下去（`S2`），最好的那一帧已经过去了。
- **装上以后会怎样**：
  - 按住**半按快门（`S1`）**或可选背面 **AEL** 键即可按 4–18 fps 静音预缓存 4–10 帧；全按 `S2` 后，缓存帧会按时间顺序排在实拍连拍之前写入存储卡。
  - 不按 `S2` 直接松开即干净丢弃——**0 废片写入，0 `SDIMxxxx` 编号跳号**。
  - 预录期间消除 18 Hz 剩余张数闪烁（建议同时将机身菜单 **Shutter Blackout** 设为 **OFF**）。
  - **默认关闭（`Off`）**，安装后请到 `MENU → fpSup → PreCap` 开启（14-bit DNG 默认 `6` 帧、安全上限 `8` 帧）。

### AlwaysDMF — 随时手拧对焦环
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
  - **重要提示**：`DialGuard` 出厂**默认开启（`On`）**！如果装上后暂时不习惯，直接进 `MENU → fpSup` 把 `DialGuard` 切到 `Off` 即可。

---

## 三步安装

1. **先准备好官方 Loader v4 SD 卡**  
   前往 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) 的 `fpSup-Merge v4` 工具制作带 Loader v4（`AutoRun.txt` + `\fpSup\LOADER.BIN`）的 SD 卡。本仓库不分发 Loader 文件。
2. **下载 `.BIN` 并拷入 SD 卡**  
   - **PreCap**：将 `PreCap_v0.2.0.BIN` 放到 `\fpSup\`，可选将 `PRECAP.BIN` 放到 `\fpSup\UI\`（不放也能用，自动回退为首页 4 行菜单）。
   - **AlwaysDMF**：将 `AlwaysDMF_v0.1.4.BIN` 放到 `\fpSup\`，可选将 `ALWAYSDMF.BIN` 放到 `\fpSup\UI\`（不放也能用，自动回退为首页 4 行菜单）。
   - **DialGuard**：只需将 `DialGuard_v0.1.1.BIN` 放到 `\fpSup\`（单文件，不需要额外 `UI\` 文件）。
   - **不需要改动 `AutoRun.txt`**。
3. **开机使用 / 卸载**  
   开机后进入 `MENU → fpSup` 调整开关（设置会安全写回 `.BIN` 文件并断电保存）。不需要时直接删除对应的 `.BIN` 文件即可完全恢复原厂。

---

## 兼容性与安全性

- **零挂点冲突**：PreCap（7 Hooks）、AlwaysDMF（7 Hooks）与 DialGuard（2 Hooks）彼此独立且可同时共存，并与全部 17 个 `ijigen/fpSup` 官方 Loader v4 插件（包括 `DialFix`、`Lossless`、`Desqueeze`、`TapToZoom`、`RES-Custom`、`LUT`、`RAW-View`、`Gyro2`、`ScreenFlip`、`Stop-FX`、`EarlyFlush`、`UnlockWriter`、`USB-Shell`、`QS-Share`、`COL-Share`、`SensorLab`、`LOADER`）零挂点冲突。
- **验证情况**：全部 ROM 挂点字与行为均对照 SIGMA fp Ver. 5.02 固件核实，并附带 Unicorn ARMv7 仿真测试套件（PreCap **30/30 PASS** 且已通过真机验证，AlwaysDMF **21/21 PASS**，DialGuard **15/15 PASS**）。
- **风险与免责声明**：插件在内存中动态修改固件运行状态，本软件按“原样”（AS IS）提供，不作任何担保。请确认固件版本为 **Ver. 5.02**；断电或拔电池可无条件恢复原厂。

---

## 与 `ijigen/fpSup` 的关系与源码构建

本仓库**不包含** `fpSup` 的加载器或构建工具代码，构建时通过环境变量指向外部的 `ijigen/fpSup` 克隆与用户自行准备的 Ver. 5.02 主固件解压镜像（UI 构建器需要精确 49,245,696 字节的 `MAIN_c0000000.bin`）：

```bash
# 1. 准备外部依赖（本仓库不包含）
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin     # 精确 49,245,696 字节（Ver. 5.02）
# 可选：额外扫描挂点冲突的 .BIN 目录
# export PEER_BIN_DIR=/path/to/other/fpSup

# 2. 构建 PreCap v0.2.0（+ 可选 UI/PRECAP.BIN）并运行 30 项测试
python3 -B plugins/precapture/build/build_precap_sup.py --out plugins/precapture/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/precapture/build -p "test_precap_sup.py" -v

# 3. 构建 AlwaysDMF v0.1.4（+ 可选 UI/ALWAYSDMF.BIN）并运行 21 项测试
python3 -B plugins/always-dmf/build/build_dmf_sup.py --out plugins/always-dmf/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/always-dmf/build -p "test_*.py" -v

# 4. 构建 DialGuard v0.1.1 并运行 15 项测试
python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```

---

## 许可与致谢

- 本仓库原创插件代码遵循 **GPL-3.0-or-later**，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
- 感谢 **bei（[`ijigen/fpSup`](https://github.com/ijigen/fpSup)）** 提供 Loader v4（`FSB4` / `FT4S`）架构、`sloader4.h` ABI 与主机端汇编/构建工具。
