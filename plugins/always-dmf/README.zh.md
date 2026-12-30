[English](README.md) | 简体中文

# AlwaysDMF v0.1.4

**让 L 卡口镜头在 AF-S / AF-C / CINE 常时 AF 下随时直接拧对焦环（SIGMA fp Ver. 5.02，Loader v4 插件）**

---

## 使用说明

### 它解决什么问题？
原厂在 AF-S 或 CINE 连续对焦模式下，想临时手动拉一下焦点通常需要半按快门配合 `AF+MF`，或伸手拨物理 `AF/MF` 开关。装上 AlwaysDMF 后：
- **AF-S / 普通 CINE 待机**：不用按快门、不用开原厂 `AF+MF`，直接拧对焦环就能微调对焦（机身若开了 MF 辅助放大/峰值也会照常弹出）。半按 S1 对焦时自动让位给相机 AF，松开后继续保持随时可拧。
- **AF-C / CINE 常时 AF（含录影中）**：平时自动对焦照常工作；一拧对焦环立刻接管手动对焦，停手后等待设定的时间（`1.0s` / `1.5s` / `2.0s`，默认 `1.5s`）自动交还给相机继续追焦。倒计时期间再拧环会重新计时，半按 S1 或拨物理 MF 会立即取消倒计时。
- **出厂默认全部关闭（`Off`）**，装完后请进入 `MENU → fpSup → AlwaysDMF` 自行打开需要的开关。
- **自动避让**：不支持直驱的老镜头会自动跳过；物理 `AF/MF` 开关切到 MF 时保持原厂优先。

---

## 安装与文件校验

前置要求：SD 卡已部署 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4**（`AutoRun.txt` + `\fpSup\LOADER.BIN`），无需改动 `AutoRun.txt`。

| 文件 | SD 卡路径 | 大小 | SHA-256 |
|---|---|---:|---|
| `AlwaysDMF_v0.1.4.BIN` | `\fpSup\AlwaysDMF_v0.1.4.BIN` | 17,088 B | `89225310968bdf495bc8a5854ddf64d44a2a9838a81f5fd66abedf5ff4642e41` |
| `ALWAYSDMF.BIN` *(可选)* | `\fpSup\UI\ALWAYSDMF.BIN` | 85,563 B | `5a5190abef30319cb92bdf45cb6c2c349b42a78730f9b544da7a58f7803c7d3d` |

> 若省略 `\fpSup\UI\ALWAYSDMF.BIN`（或使用 Loader v4 `svc v5`），插件会自动把 4 个选项直接显示在 `fpSup` 首页（`DMF AF-S`、`DMF AF-C`、`DMF Ret`、`DMF Log`）。  
> **卸载**：删除 `\fpSup\AlwaysDMF_v0.1.4.BIN`（以及可选的 `\fpSup\UI\ALWAYSDMF.BIN`）即可。

---

## 菜单项（`MENU → fpSup → AlwaysDMF`）

| 设置项 | 可选值 | 默认 | 说明 |
|---|---|---|---|
| **AF-S Ring** | `Off` / `On` | `Off` | STILL AF-S 与 CINE 非 CAF 待机直拧对焦环 |
| **AF-C Ring** | `Off` / `On` | `Off` | STILL AF-C / Pre-AF 与 CINE 常时 AF（含录影中）直拧接管 |
| **AF-C Return** | `1.0s` / `1.5s` / `2.0s` | `1.5s` | 停手后自动恢复连续 AF 的等待时间（60 / 90 / 120 ticks @ 60 Hz） |
| **AlwaysDMF Log** | Action | — | 导出固定 2048 B 诊断日志 `\fpSup\ALWAYSDMF.LOG`（录影/写入中自动拒绝并返回 `BUSY`） |

---

## 技术参考（Ver. 5.02）

纯 RAM 运行的 Loader v4 插件（`sup_id = "ADMF"`，`min_svc = 5`），与全部 17 个 `ijigen/fpSup` 官方 Loader v4 插件、`DialGuard`、`PreCap`、`CineAF` 零挂点冲突（仅挂 `RecMgr` 与 `CamSch`）。

| # | ROM 地址 | 原厂目标 | 任务 | 作用 |
|---|---|---|---|---|
| 1 | `0xC039B070` | `0xC039B5D8` | `RecMgr` | 在 `rec_st ∈ {1=THR, 5=REC}` 内直接接管非 S1 拧环（跳过原厂 `F_RING_EVT` 并抑制 `cmd=0x14`）：置 `afc_owned=1`，调 `0xC039A050(r5,0,0)` 停止 `AfMgrContinuous`，再调 `0xC039B7B0(r5,1)` |
| 2 | `0xC039B0C4` | `0xC039B220` | `RecMgr` | AF-C 下降沿倒计时装填/取消、拔镜/MF 清理，以及 `cmd=0x31` 恢复（`0xC039B7B0(r4,0)` + 接管前活跃时调 `0xC0399CC8`/`0xC0399E88` 重启 `AfMgrContinuous`） |
| 3 | `0xC039B7C4` | `0xC03AB240` | `RecMgr` | 无副作用合成 `AF+MF=1` 读取（`&dmf_fake_one_byte - 0x1F4`），限定在活跃场景或 `state∈{2,3}` / `afc_owned==1` |
| 4 | `0xC039BA58` | `0xC039BAC0` | `RecMgr` | AF-S 待机提级（`target 1 → 3`）、AF-C 待机提级（`target 1 → 2 RingDetect`）与外部事件取消倒计时 |
| 5 | `0xC0219D2C` | `0xC0219C58` | `CamSch` (60 Hz) | 空闲快路径；倒计时到期或菜单/开机节流同步时投递 360 B `cmd=0x31`（`busy=0`）唤醒 `RecMgr` |
| 6 | `0xC038A394` | `0xC039B7B0` | `AfMgr` | `afc_owned==1` 期间屏蔽过期的 `AfContinuous` observer `event=5` |
| 7 | `0xC0390178` | `0xC039B7B0` | `RecMgr` | `afc_owned==1` 期间屏蔽过期的 `cmd=0x2F` `AfContinuous` `event=5` |

### v0.1.4 关键修复
- 恢复 Ver. 5.02 真实的 Pre-AF / CINE 常时 AF 标志 `ldrb [cfg+0x1C0]`（`+0xE8` 实为人脸/眼部检测；移除 `AfMgr+0x222C==2` 回退）。
- 将 `stub_ring_evt`、`ip_do_return` 与 `ip_sync` 严格门控到 `rec_st ∈ {1=THR, 5=REC}`，保证半按 `WAITAF/HOLD/RECHOLD` 和菜单/回放保持 100% 原厂。
- 在符合条件的纯非 S1 拧环中跳过原厂 `F_RING_EVT`：无论原厂 `AF+MF` 开关如何，先置 `afc_owned=1` 再同步停止 `AfMgrContinuous`（`0xC039A050(r5,0,0)`），避免 Hook 6 竞态与 `cmd=0x14`（`THR::slot 12 = 0xC0393BE0`）取消。
- 若接管前 `[rec_ctrl+0x14]==2`（`afc_was_active`），自动交还时经 `0xC0399CC8(r5,2,0)` + `0xC0399E88(r5,2,0,0)` 真正重启 `AfMgrContinuous`。
- 当 `0xC035FF28` 马达忙把目标 `2/3` 延迟到 `[rec_ctrl+0x48]` 时自动重试 `ip_sync`。
- **ARMv7 安全**：0 VFP/NEON、0 `sdiv`/`udiv`、0 `.rodata`、每个桩动态 `bic sp, #7`、双阶段 `svc->publish()`、跨 `CamSch`/`RecMgr` 使用 `dmb sy`。

---

## 从源码构建与测试

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # 精确 49,245,696 字节（Ver. 5.02）

python3 -B plugins/always-dmf/build/build_dmf_sup.py --out plugins/always-dmf/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/always-dmf/build -p "test_*.py" -v
```
