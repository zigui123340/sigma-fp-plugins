[English](README.md) | 简体中文

# DialGuard v0.1.1

**防止取景时误碰后拨盘改乱曝光：半按快门（S1）+ 后拨盘才调参（SIGMA fp Ver. 5.02，单文件 Loader v4 插件）**

> **重要提示**：本插件安装后 **默认开启（`DialGuard = On`，`DG Scope = STILL`）**！开机后在拍照取景时直接转后拨盘不会动参数，按住半按快门（S1）再转即可调节；若想关闭或扩展到 CINE，请进入 `MENU → fpSup`。

---

## 使用说明

### 它解决什么问题？
SIGMA fp 机身紧凑，握持或盲操时拇指非常容易误触屏幕旁边的后拨盘，不知不觉把快门、光圈或曝光补偿转偏。装上 DialGuard 后：
- **不按快门直接转后拨盘**：取景态下忽略，不会误改曝光。
- **食指半按快门（S1）+ 拇指转后拨盘**：顺畅调节光圈、快门、ISO、曝光补偿以及 P 档程序偏移（AF 锁定保持正常，S1→S2 连拍释放顺畅）。
- **其他操作零影响**：前拨盘、MENU、QS、COLOR、TONE、MODE、回放、放大检查全部保持 100% 原厂行为。
- **裁切变焦（Crop Zoom）保护**：若后拨盘分配了裁切变焦，半按 S1 时保持原厂禁用保护，不会触发取景重启卡死。
- **CINE 与录影**：默认仅在拍照（`STILL`）生效；将 `DG Scope` 改为 `ALL` 后 CINE 待机也防误触，但**按 REC 录影（MOV / CinemaDNG）及收尾存盘期间自动放行**。

---

## 安装与文件校验

前置要求：SD 卡已部署 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4**（`AutoRun.txt` + `\fpSup\LOADER.BIN`）。单文件即可运行，**不需要额外 `UI\*.BIN`**，也无需改动 `AutoRun.txt`。

| 文件 | SD 卡路径 | 大小 | SHA-256 |
|---|---|---:|---|
| `DialGuard_v0.1.1.BIN` | `\fpSup\DialGuard_v0.1.1.BIN` | 12,672 B | `3f4fc1718888a6e5c338d400308842905b286d761c5e2a4dcfd1c2f569ad11b8` |

> **卸载**：删除 `\fpSup\DialGuard_v0.1.1.BIN` 即可完全恢复原厂。

---

## 菜单项（`MENU → fpSup`）

| 菜单项 | 类型 | 选项 | 默认 | 说明 |
|---|---|---|---|---|
| **DialGuard** | 开关 | `Off` / `On` | **`On`** | 总开关；关闭后立即恢复后拨盘原厂行为 |
| **DG Scope** | 列表 | `STILL` / `ALL` | `STILL` | `STILL` 仅照片模式生效；`ALL` 同时作用于 CINE 待机（MOV / CinemaDNG 录影及收尾存盘期间始终自动放行） |
| **DG DumpLog** | 动作 | `A:XX B:XX` | — | 按 OK 导出固定 512 B `\fpSup\DIALGRD.TXT`（16 行 × 32 B，`DGRD v0.1.1`），`A` 为 S1 下放行次数、`B` 为未按 S1 拦截次数 |

设置项以 32 字节带旋转异或校验和的 `dg_cfg` 安全写回 `.BIN` 偏移 `0x38`（写回前强制校验 `svc->file_is(..., 48)` 与忙态保护，经 64 B 缓存行对齐的 `c_workspace` uncached 别名 + `dcache()` + 回读验证）。

---

## 技术参考（Ver. 5.02）

单文件纯 RAM 运行的 Loader v4 插件（`sup_id = "DGRD"`，`min_svc = 5`，`SL_F_CACHED_OK`），与全部 17 个 `ijigen/fpSup` 官方 Loader v4 插件（不触碰 `KeyMon 0xC02DC108` 或 `DialFix 0xC0B4E788`）、`AlwaysDMF`、`PreCap`、`CineAF`、`fpMeter` 及 `StillQoL` 零挂点冲突。

| 挂点 | 地址 | 原厂指令 | 作用 |
|---|---:|---:|---|
| `SITE_REAR` | `0xC0480B7C` | `0xEB00947F` (`bl 0xC04A5D80`) | 取景态后拨盘入口；检测 `F_KEY_GPIO_GET(1) == 1` 或 `F_IS_S1_STATE() != 0`。未按 S1 直接拦截；按住 S1 置位 `in_rear_s1=1` 后放行 |
| `SITE_GATE` | `0xC04A5E08` | `0xEBFFFDC2` (`bl 0xC04A5518`) | 仅在 `in_rear_s1 == 1` 时跳过原厂 S1 屏蔽（`0xC04A4F28`），保留 4 项安全门控：按键锁（`1`）、S2/连拍/B 门（`2`）、曝光/存卡 `SysStatus[+0x7C]`（`3`）、定时/间隔自拍（`4`） |

- **P 档程序偏移 vs 裁切变焦**：真正的程序偏移（`r7=3`）已通过 `SITE_GATE` 在 S1 下正常工作；`0xC04A5948`（`0xC04A59C0`）实际是裁切变焦（Crop Zoom，`r7=7`），刻意不挂钩以在 S1 下维持原厂禁止。
- **缓存一致性**：`dg_entry_body` 采用两阶段 `svc->publish()`（写完 2 个 8 B cave 跳板后先 `publish()`，再修补 ROM `bl` 指令，随后第二次 `publish()`）。
- **失败放行保护**：`GUARD_SETTINGS (0xC31AC588)` bit 0 为 0、`DialGuard = Off`、`DG Scope = STILL` 下的 CINE 模式，以及录影/收尾存盘期间（`MOV_ACTIVE != 0`、`SysStatus[+0x84] != 0` 或 `SysStatus[+0x7E] != 0`）均自动原样放行。每个桩调用前动态 8 字节对齐 SP。

---

## 从源码构建与测试

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # 精确 49,245,696 字节（Ver. 5.02）

python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```
