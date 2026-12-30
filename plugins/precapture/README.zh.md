[English](README.md) | 简体中文

# PreCap v0.2.0

**静态连拍静音预录环形缓冲（SIGMA fp Ver. 5.02，Loader v4 插件）。**

---

## 使用说明

在拍照（`STILL`）连拍模式下，按住触发键（**半按快门 S1** 或可选背面 **AEL** 键）即可先把画面静默缓存在内存中。全按快门（`S2`）时，缓存的帧会按严格时间顺序（FIFO）排在后续实拍连拍之前写入存储卡；若不按 `S2` 直接松开，缓存帧会被干净丢弃——**0 废片写入，0 DCF 文件编号（`SDIMxxxx`）跳号**。

- **全程静音预录**：在预缓存与排空阶段屏蔽快门提示音消息，松开后没有滞后的尾音咔哒声。
- **消除 18 Hz OSD 闪烁**：预录期间跳过每帧剩余张数刷新。（建议同时将机身菜单里的 **Shutter Blackout** 设为 **OFF**，取景体验最干净。）
- **出厂默认关闭（`Off`）**，安装后请到 `MENU → fpSup → PreCap` 自行开启。
- **安全中止**：按下 `PLAY` / `MENU` / `MODE` 时自动干净中止；在 CINE 模式下自动拒绝；延迟第 0 帧释放以避免原厂空指针异常。
- **已通过真机验证**：v0.2.0 已在 SIGMA fp Ver. 5.02 实机验证（7/7 挂点加载、设置 UI 与断电保存、各拍摄模式与多次开关机）。

---

## 安装与文件校验

前置要求：SD 卡已部署 [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4**（`AutoRun.txt` + `\fpSup\LOADER.BIN`），无需改动 `AutoRun.txt`。

| 文件 | SD 卡路径 | 大小 | SHA-256 |
|---|---|---:|---|
| `PreCap_v0.2.0.BIN` | `\fpSup\PreCap_v0.2.0.BIN` | 13,064 B | `055a7b9c9af9b5c6c15c7e12ad62e074e5a56b6839a1c93652cc3c9eb0369cbf` |
| `PRECAP.BIN` *(可选)* | `\fpSup\UI\PRECAP.BIN` | 136,175 B | `67c41d5c32300e9833c82486dfd4e47cb043dac3ce04986db134832e3bc19ecf` |

> 若省略 `\fpSup\UI\PRECAP.BIN`（或使用 Loader v4 `svc v5`），PreCap 会自动回退为 `fpSup` 首页 4 行紧凑菜单（`PreCap`、`PreCap Frames`、`PreCap Rate`、`PreCap Trig`）。  
> **卸载**：删除 `\fpSup\PreCap_v0.2.0.BIN`（以及可选的 `\fpSup\UI\PRECAP.BIN`）即可。

---

## 菜单项（`MENU → fpSup → PreCap`）

| 设置项 | 可选值 | 默认 | 说明 |
|---|---|---|---|
| **PreCap** | `Off` / `On` | `Off` | 总开关，首次安装默认关闭 |
| **Frames** | `4` / `6` / `8` / `10` | `6` | 预录环形缓冲帧数 |
| **Rate** | `4 fps` / `6 fps` / `10 fps` / `18 fps` | `6 fps` | 采样频率（`250 / 167 / 100 / 55 ms`） |
| **Trigger** | `Half-Press` / `AEL` | `Half-Press` | 按住半按快门（`S1`）或背面 `AEL` 键触发预录 |
| **Timeout** | `10 s` / `30 s` / `60 s` | `30 s` | 最长持续预录超时时间，超时后安全排空 |
| **Drive Mode** | `High Only` / `All Cont` | `High Only` | 仅高速连拍生效，或同时覆盖中/低速连拍 |

设置项保存在 `.BIN` 偏移 `0x38` 的 32 字节校验和 `pc_cfg` 块中，写回前强制校验 `svc->file_is(..., 48)` 与空闲状态，经 uncached 别名、`dcache()` 与回读核验确保持久化安全。

---

## 安全帧数与文件编号说明

基于 SIGMA fp Ver. 5.02 固件反汇编（`MAIN_c0000000.bin`）：
- **DCF 文件编号（`SDIMxxxx`）**：丢弃预录缓存**绝不会推进 `SDIMxxxx` 编号**；编号仅在 `XC_StillCreateYuv::Exec`（`0xC037C580`）分配，严格位于 PreCap 拦截并丢弃缓存帧之后。
- **Class 10 RAW 内存池预算（STILL 下 518.12 MiB）**：
  - **14-bit DNG（约 43.0 MB/槽）**：硬上限 9 帧（需预留 2 个在飞 DMA 槽 + 1 个无损压缩暂存槽）。**默认 `6`** 留有 3 槽的 S2 后连拍余量，**`8`** 为安全上限；在 14-bit DNG 下设为 **`10`** 可能导致连拍卡顿或回退到 51 MB 未压缩 DNG。
  - **12-bit DNG（约 36.9 MB/槽）或纯 JPEG**：**`8`–`10`** 帧均可安全使用（YUV 走 Memory Class 9，RAW+JPEG 与纯 RAW 共享相同的 Class 10 预算）。
  - **Fill Light / HDR / Tone**：每帧额外占用第 2 块 Class 10 缓冲，余量减半，开启这些功能时建议固定使用 **`4`** 帧。

---

## 技术参考（Ver. 5.02）

纯 RAM 运行的 Loader v4 插件（`sup_id = "PCAP"`，`min_svc = 5`，`SL_F_CACHED_OK`，7 × 8 B cave 跳板），与全部 17 个 `ijigen/fpSup` 官方 Loader v4 插件、`AlwaysDMF v0.1.4` 及 `DialGuard v0.1.1` 零挂点冲突。

| 挂点 | 地址 | 原厂指令 | 类型 | 作用 |
|---|---:|---:|---|---|
| A | `0xC038F0E8` | `0xE12FFF33` | `bl` | HIGHCONT 子帧交接 → YUV |
| B | `0xC038F174` | `0xE12FFF33` | `bl` | HIGHCONT 主帧交接 → YUV |
| D | `0xC02DC108` | `0xEB00000A` | `bl` | KeyMon 分发（S1 / S2 / AEL / 中止） |
| S | `0xC0381824` | `0xEB009F55` | `bl` | `SRec_post_0x2C` 入队（全程静音） |
| F | `0xC0452754` | `0xEB00F139` | `bl` | `RecCapacityOsdUpdater::Update`（跳过 18 Hz 闪烁刷新） |
| E | `0xC038F738` | `0xEBFF9FB8` | `bl` | `HIGHCONT_end` 内 `RawStop`（关闭排空并刷新延迟丢弃） |
| C | `0xC03881E8` | `0xE92D4010` | `b` | `ContSpeedIsHigh` 入口（可选中/低速连拍路由） |

---

## 从源码构建与测试

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # 精确 49,245,696 字节（Ver. 5.02）

python3 -B plugins/precapture/build/build_precap_sup.py --out plugins/precapture/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/precapture/build -p "test_precap_sup.py" -v
```
