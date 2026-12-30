# DialGuard v0.1.1

**防止取景时误碰后拨盘改乱曝光：半按快门（S1）+ 后拨盘才调参（SIGMA fp Ver. 5.02，单文件 Loader v4 插件）**  
**Prevents accidental rear-dial exposure bumps in Live View by requiring S1 half-press + rear dial (SIGMA fp Ver. 5.02, single-file Loader v4 plugin).**

> **重要提示 / Default-On Notice**：本插件安装后 **默认开启（`DialGuard = On`，`DG Scope = STILL`）**！开机后在拍照取景时直接转后拨盘不会动参数，按住半按快门（S1）再转即可调节；若想关闭或扩展到 CINE，请进入 `MENU → fpSup`。  
> This plugin ships **`On` by default in `STILL` mode**. Turning the rear dial in Still Live View without holding S1 will do nothing until you half-press S1. Toggle `DialGuard` to `Off` (or switch `DG Scope` to `ALL`) in `MENU → fpSup`.

---

## 直白使用说明 / Plain-Language Guide

### 它解决什么问题？
SIGMA fp 机身紧凑，握持或盲操时拇指非常容易误触屏幕旁边的后拨盘，不知不觉把快门、光圈或曝光补偿转偏。装上 DialGuard 后：
- **不按快门直接转后拨盘**：取景态下忽略，不会误改曝光。
- **食指半按快门（S1）+ 拇指转后拨盘**：顺畅调节光圈、快门、ISO、曝光补偿以及 P 档程序偏移（AF 锁定保持正常，S1→S2 连拍释放顺畅）。
- **其他操作零影响**：前拨盘、MENU、QS、COLOR、TONE、MODE、回放、放大检查全部保持 100% 原厂行为。
- **裁切变焦（Crop Zoom）保护**：若后拨盘分配了裁切变焦，半按 S1 时保持原厂禁用保护，不会触发取景重启卡死。
- **CINE 与录影**：默认仅在拍照（`STILL`）生效；将 `DG Scope` 改为 `ALL` 后 CINE 待机也防误触，但**按 REC 录影（MOV / CinemaDNG）及收尾存盘期间自动放行**。

### Plain-Language Summary (EN)
- Only gates the **rear dial (LCD side) during Live View exposure adjustments**.
- Hold **half-press shutter (S1)** while turning the rear dial to adjust aperture, shutter, ISO, EC, or true **P-mode Program Shift** (`r7=3`).
- **Front dial, MENU, QS, COLOR, TONE, MODE, playback, and zoom review** stay 100% stock.
- **Crop Zoom (`r7=7`)** keeps stock S1-disable protection to avoid Live View restart freezes.
- Default scope is **`STILL`**; switching `DG Scope` to **`ALL`** also gates CINE standby while automatically bypassing during MOV / CinemaDNG recording and flush.

---

## 安装与文件校验 / Install & Checksums

前置要求 / Prerequisite: SD card already set up with [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4** (`AutoRun.txt` + `\fpSup\LOADER.BIN`). Single file — **no `UI\*.BIN` needed**, and no changes to `AutoRun.txt`.

| 文件 / File | 放到 SD 卡哪里 / SD Card Path | 大小 / Size | SHA-256 |
|---|---|---:|---|
| `DialGuard_v0.1.1.BIN` | `\fpSup\DialGuard_v0.1.1.BIN` | 12,672 B | `3f4fc1718888a6e5c338d400308842905b286d761c5e2a4dcfd1c2f569ad11b8` |

> **卸载 / Uninstall**：删除 `\fpSup\DialGuard_v0.1.1.BIN` 即可完全恢复原厂。

---

## 菜单项 / Menu (`MENU → fpSup`)

| 菜单项 / Setting | 类型 / Type | 选项 / Choices | 默认 / Default | 说明 / Behavior |
|---|---|---|---|---|
| **DialGuard** | 开关 / Toggle | `Off` / `On` | **`On`** | 总开关；关闭后立即恢复后拨盘原厂行为 |
| **DG Scope** | 列表 / Choice | `STILL` / `ALL` | `STILL` | `STILL` 仅照片模式生效；`ALL` 同时作用于 CINE 待机（MOV / CinemaDNG 录影及收尾存盘期间始终自动放行） |
| **DG DumpLog** | 动作 / Action | `A:XX B:XX` | — | 按 OK 导出固定 512 B `\fpSup\DIALGRD.TXT`（16 行 × 32 B，`DGRD v0.1.1`），`A` 为 S1 下放行次数、`B` 为未按 S1 拦截次数 |

设置项以 32 字节带旋转异或校验和的 `dg_cfg` 安全写回 `.BIN` 偏移 `0x38`（写回前强制校验 `svc->file_is(..., 48)` 与忙态保护，经 64 B 缓存行对齐的 `c_workspace` uncached 别名 + `dcache()` + 回读验证）。

---

## 技术参考 / Architecture Reference (Ver. 5.02)

Single-file pure-RAM Loader v4 plugin (`sup_id = "DGRD"`, `min_svc = 5`, `SL_F_CACHED_OK`). Zero collisions with all 17 official `ijigen/fpSup` Loader v4 plugins (does not touch `KeyMon 0xC02DC108` or `DialFix 0xC0B4E788`), `AlwaysDMF`, `PreCap`, `CineAF`, `fpMeter`, and `StillQoL`.

| Hook | Address | Stock Word | Role |
|---|---:|---:|---|
| `SITE_REAR` | `0xC0480B7C` | `0xEB00947F` (`bl 0xC04A5D80`) | Live View rear-dial entry; checks `F_KEY_GPIO_GET(1) == 1` or `F_IS_S1_STATE() != 0`. Blocks when S1 is released; sets `in_rear_s1=1` and proceeds when S1 is held. |
| `SITE_GATE` | `0xC04A5E08` | `0xEBFFFDC2` (`bl 0xC04A5518`) | Only when `in_rear_s1 == 1`, bypasses stock S1 lockout (`0xC04A4F28`) while keeping all 4 safety gates intact: key lock (`1`), S2/burst/bulb (`2`), exposure/card write `SysStatus[+0x7C]` (`3`), self-timer/interval (`4`). |

- **P-mode Program Shift vs Crop Zoom**: True Program Shift (`r7=3`) works under S1 through `SITE_GATE`; `0xC04A5948` (`0xC04A59C0`) is actually Crop Zoom (`r7=7`) and is deliberately left unhooked so S1 stays blocked there.
- **Cache Safety**: Two-phase `svc->publish()` in `dg_entry_body` (write 2 × 8 B cave veneers → `publish()` → patch ROM `bl` words → `publish()`).
- **Fail-open Guards**: Bypasses transparently when `GUARD_SETTINGS (0xC31AC588)` bit 0 is clear, `DialGuard = Off`, CINE under `DG Scope = STILL`, or during recording/flush (`MOV_ACTIVE != 0`, `SysStatus[+0x84] != 0`, or `SysStatus[+0x7E] != 0`). Dynamic 8-byte SP alignment on every stub call.

---

## 从源码构建与测试 / Build & Test

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # or sec0_main.decompressed (Ver. 5.02)

python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```
