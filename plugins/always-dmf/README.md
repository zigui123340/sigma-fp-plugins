# AlwaysDMF v0.1.4

**让 L 卡口镜头在 AF-S / AF-C / CINE 常时 AF 下随时直接拧对焦环（SIGMA fp Ver. 5.02，Loader v4 插件）**  
**Always-on manual focus ring override for L-mount lenses in AF-S, AF-C, and CINE Constant AF (SIGMA fp Ver. 5.02, Loader v4 plugin).**

---

## 直白使用说明 / Plain-Language Guide

### 它解决什么问题？
原厂在 AF-S 或 CINE 连续对焦模式下，想临时手动拉一下焦点通常需要半按快门配合 `AF+MF`，或伸手拨物理 `AF/MF` 开关。装上 AlwaysDMF 后：
- **AF-S / 普通 CINE 待机**：不用按快门、不用开原厂 `AF+MF`，直接拧对焦环就能微调对焦（机身若开了 MF 辅助放大/峰值也会照常弹出）。半按 S1 对焦时自动让位给相机 AF，松开后继续保持随时可拧。
- **AF-C / CINE 常时 AF（含录影中）**：平时自动对焦照常工作；一拧对焦环立刻接管手动对焦，停手后等待设定的时间（`1.0s` / `1.5s` / `2.0s`，默认 `1.5s`）自动交还给相机继续追焦。倒计时期间再拧环会重新计时，半按 S1 或拨物理 MF 会立即取消倒计时。
- **出厂默认全部关闭（`Off`）**，装完后请进入 `MENU → fpSup → AlwaysDMF` 自行打开需要的开关。
- **自动避让**：不支持直驱的老镜头会自动跳过；物理 `AF/MF` 开关切到 MF 时保持原厂优先。

### Plain-Language Summary (EN)
Turn the focus ring on modern L-mount lenses anytime — without half-pressing S1 or enabling stock `AF+MF`:
- **AF-S Ring** (`Off` by default): keeps the focus ring live in STILL AF-S & CINE non-CAF standby, yields cleanly during S1 AF scan, and pops native MF Assist if enabled.
- **AF-C Ring** (`Off` by default): leaves AF-C / CINE Constant AF (including during recording) active until you turn the ring, then hands control to your hand immediately and automatically resumes CAF after **AF-C Return** (`1.0s` / `1.5s` / `2.0s`, default `1.5s`).
- Turning the ring again resets the timer; half-pressing S1, switching physical MF, or detaching the lens cancels immediately. Older unsupported lenses are bypassed automatically.

---

## 安装与文件校验 / Install & Checksums

前置要求 / Prerequisite: SD card already set up with [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4** (`AutoRun.txt` + `\fpSup\LOADER.BIN`). No changes to `AutoRun.txt` are required.

| 文件 / File | 放到 SD 卡哪里 / SD Card Path | 大小 / Size | SHA-256 |
|---|---|---:|---|
| `AlwaysDMF_v0.1.4.BIN` | `\fpSup\AlwaysDMF_v0.1.4.BIN` | 17,088 B | `89225310968bdf495bc8a5854ddf64d44a2a9838a81f5fd66abedf5ff4642e41` |
| `ALWAYSDMF.BIN` *(可选 / optional)* | `\fpSup\UI\ALWAYSDMF.BIN` | 85,563 B | `5a5190abef30319cb92bdf45cb6c2c349b42a78730f9b544da7a58f7803c7d3d` |

> 若省略 `\fpSup\UI\ALWAYSDMF.BIN`（或使用 Loader v4 `svc v5`），插件会自动把 4 个选项直接显示在 `fpSup` 首页（`DMF AF-S`、`DMF AF-C`、`DMF Ret`、`DMF Log`）。  
> **卸载 / Uninstall**：删除 `\fpSup\AlwaysDMF_v0.1.4.BIN`（以及可选的 `\fpSup\UI\ALWAYSDMF.BIN`）即可。

---

## 菜单项 / Menu (`MENU → fpSup → AlwaysDMF`)

| 设置项 / Setting | 可选值 / Choices | 默认 / Default | 说明 / Behavior |
|---|---|---|---|
| **AF-S Ring** | `Off` / `On` | `Off` | STILL AF-S 与 CINE 非 CAF 待机直拧对焦环 |
| **AF-C Ring** | `Off` / `On` | `Off` | STILL AF-C / Pre-AF 与 CINE 常时 AF（含录影中）直拧接管 |
| **AF-C Return** | `1.0s` / `1.5s` / `2.0s` | `1.5s` | 停手后自动恢复连续 AF 的等待时间（60 / 90 / 120 ticks @ 60 Hz） |
| **AlwaysDMF Log** | Action | — | 导出固定 2048 B 诊断日志 `\fpSup\ALWAYSDMF.LOG`（录影/写入中自动拒绝并返回 `BUSY`） |

---

## 技术参考 / Architecture Reference (Ver. 5.02)

Pure RAM Loader v4 plugin (`sup_id = "ADMF"`, `min_svc = 5`). Zero collisions with all 17 official `ijigen/fpSup` Loader v4 plugins, `DialGuard`, `PreCap`, and `CineAF` (`RecMgr` + `CamSch` only).

| # | ROM Site | Stock Target | Task | Purpose |
|---|---|---|---|---|
| 1 | `0xC039B070` | `0xC039B5D8` | `RecMgr` | Direct non-S1 ring takeover in `rec_st ∈ {1=THR, 5=REC}` (skips stock `F_RING_EVT` & suppresses `cmd=0x14`): claims `afc_owned=1`, calls `0xC039A050(r5,0,0)` to stop `AfMgrContinuous`, calls `0xC039B7B0(r5,1)` |
| 2 | `0xC039B0C4` | `0xC039B220` | `RecMgr` | AF-C falling-edge countdown arm/cancel, detach/MF cleanup, and `cmd=0x31` return (`0xC039B7B0(r4,0)` + `0xC0399CC8`/`0xC0399E88` to restart `AfMgrContinuous` when active prior to takeover) |
| 3 | `0xC039B7C4` | `0xC03AB240` | `RecMgr` | Non-mutating synthetic `AF+MF=1` read (`&dmf_fake_one_byte - 0x1F4`) scoped to active scene or `state∈{2,3}` / `afc_owned==1` |
| 4 | `0xC039BA58` | `0xC039BAC0` | `RecMgr` | AF-S standby promotion (`target 1 → 3`), AF-C standby promotion (`target 1 → 2 RingDetect`), & external-event countdown cancel |
| 5 | `0xC0219D2C` | `0xC0219C58` | `CamSch` (60 Hz) | Fast path when idle; posts 360 B `cmd=0x31` (`busy=0`) wakeup to `RecMgr` on countdown expiry or throttled menu/boot sync |
| 6 | `0xC038A394` | `0xC039B7B0` | `AfMgr` | Suppresses stale `AfContinuous` observer `event=5` kicks while `afc_owned==1` |
| 7 | `0xC0390178` | `0xC039B7B0` | `RecMgr` | Suppresses stale `cmd=0x2F` `AfContinuous` `event=5` kicks while `afc_owned==1` |

### v0.1.4 关键修复 / v0.1.4 Fixes
- Restored true Ver. 5.02 Pre-AF / CINE Constant AF flag `ldrb [cfg+0x1C0]` (`+0xE8` is Face/Eye detection; removed `AfMgr+0x222C==2` fallback).
- Gated `stub_ring_evt`, `ip_do_return`, and `ip_sync` strictly to `rec_st ∈ {1=THR, 5=REC}` so half-press `WAITAF/HOLD/RECHOLD` and menu/PB remain 100% stock.
- Skipped stock `F_RING_EVT` on eligible pure non-S1 turns: claims `afc_owned=1` before synchronously stopping `AfMgrContinuous` (`0xC039A050(r5,0,0)`) regardless of stock `AF+MF`, preventing Hook 6 races and `cmd=0x14` (`THR::slot 12 = 0xC0393BE0`) cancellation.
- Restarted real `AfMgrContinuous` on auto-return via `0xC0399CC8(r5,2,0)` + `0xC0399E88(r5,2,0,0)` when `[rec_ctrl+0x14]==2` before takeover (`afc_was_active`).
- Retried `ip_sync` when `0xC035FF28` motor-busy defers target `2/3` into `[rec_ctrl+0x48]`.
- **ARMv7 safety**: 0 VFP/NEON, 0 `sdiv`/`udiv`, 0 `.rodata`, dynamic `bic sp, #7` in every stub, dual `svc->publish()`, `dmb sy` across `CamSch`/`RecMgr`.

---

## 从源码构建与测试 / Build & Test

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # or sec0_main.decompressed (Ver. 5.02)

python3 -B plugins/always-dmf/build/build_dmf_sup.py --out plugins/always-dmf/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/always-dmf/build -p "test_*.py" -v
```
