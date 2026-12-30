English | [简体中文](README.zh.md)

# PreCap v0.2.0

**Silent pre-capture ring buffer for Still Continuous shooting (SIGMA fp Ver. 5.02, Loader v4 plugin).**

---

## Overview

In Still Continuous drive mode, holding the trigger (**Half-Press** or optional **AEL** back button) silently buffers frames into RAM before you fully press the shutter (`S2`). Pressing `S2` writes the buffered frames ahead of the live burst in strict chronological (FIFO) order. Letting go without pressing `S2` discards the buffer cleanly — **0 files written and 0 DCF file-number (`SDIMxxxx`) skips**.

- **100% silent pre-capture**: suppresses shutter-sound messages throughout pre-buffering and draining (no trailing click).
- **18 Hz OSD flicker suppression**: skips per-frame capacity-counter redraws while pre-capturing. *(Tip: set the camera's stock **Shutter Blackout** option to **OFF** for the cleanest Live View.)*
- **Ships `Off` by default** — enable it in `MENU → fpSup → PreCap`.
- **Safe auto-abort**: cleanly aborts on `PLAY` / `MENU` / `MODE`, refuses CINE mode, and defers frame-0 drops to avoid stock NULL dereferences.
- **Verified on hardware**: v0.2.0 tested on SIGMA fp Ver. 5.02 (7/7 hooks loaded, UI & persistence, shooting modes, power cycles).

---

## Install & Checksums

Prerequisite: SD card already set up with [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4** (`AutoRun.txt` + `\fpSup\LOADER.BIN`). No changes to `AutoRun.txt` are required.

| File | SD Card Path | Size | SHA-256 |
|---|---|---:|---|
| `PreCap_v0.2.0.BIN` | `\fpSup\PreCap_v0.2.0.BIN` | 13,064 B | `055a7b9c9af9b5c6c15c7e12ad62e074e5a56b6839a1c93652cc3c9eb0369cbf` |
| `PRECAP.BIN` *(optional)* | `\fpSup\UI\PRECAP.BIN` | 136,175 B | `67c41d5c32300e9833c82486dfd4e47cb043dac3ce04986db134832e3bc19ecf` |

> If `\fpSup\UI\PRECAP.BIN` is omitted (or on Loader v4 `svc v5`), PreCap automatically falls back to 4 compact rows on the `fpSup` Home page (`PreCap`, `PreCap Frames`, `PreCap Rate`, `PreCap Trig`).  
> **Uninstall**: delete `\fpSup\PreCap_v0.2.0.BIN` (and `\fpSup\UI\PRECAP.BIN` if installed).

---

## Menu (`MENU → fpSup → PreCap`)

| Setting | Choices | Default | Behavior |
|---|---|---|---|
| **PreCap** | `Off` / `On` | `Off` | Master switch; ships `Off` on fresh install |
| **Frames** | `4` / `6` / `8` / `10` | `6` | Pre-capture ring depth |
| **Rate** | `4 fps` / `6 fps` / `10 fps` / `18 fps` | `6 fps` | Sampling cadence (`250 / 167 / 100 / 55 ms`) |
| **Trigger** | `Half-Press` / `AEL` | `Half-Press` | Hold shutter half-press (`S1`) or back `AEL` button to buffer |
| **Timeout** | `10 s` / `30 s` / `60 s` | `30 s` | Maximum pre-buffer hold duration before clean drain |
| **Drive Mode** | `High Only` / `All Cont` | `High Only` | High-speed continuous only, or route Medium/Low continuous too |

Settings persist in-place inside a checksummed 32-byte `pc_cfg` block at file offset `0x38` (guarded by `svc->file_is(..., 48)`, idle/busy checks, uncached alias, `dcache()`, and read-back verification).

---

## Safe Ring-Depth & DCF Guidance

From SIGMA fp Ver. 5.02 firmware disassembly (`MAIN_c0000000.bin`):
- **DCF file numbering (`SDIMxxxx`)**: Discarding a pre-capture buffer **never advances `SDIMxxxx`**; numbers are allocated only inside `XC_StillCreateYuv::Exec` (`0xC037C580`), strictly after PreCap intercepts and discards buffered frames.
- **Class 10 RAW pool budget (518.12 MiB in STILL)**:
  - **14-bit DNG (~43.0 MB/slot)**: 9-frame hard ceiling (reserving 2 in-flight DMA slots + 1 lossless DNG compression scratch slot). **Default `6`** leaves 3 slots of post-S2 burst headroom; **`8`** is the safe maximum. Setting **`10`** in 14-bit DNG can stall the burst or fall back to uncompressed 51 MB DNG.
  - **12-bit DNG (~36.9 MB/slot) or JPEG-only**: **`8`–`10`** frames are safe (YUV uses Memory Class 9, so RAW+JPEG shares the same Class 10 budget as RAW-only).
  - **Fill Light / HDR / Tone**: these allocate a second Class 10 buffer per frame, halving headroom — stick to **`4`** frames when active.

---

## Architecture Reference (Ver. 5.02)

Pure RAM Loader v4 plugin (`sup_id = "PCAP"`, `min_svc = 5`, `SL_F_CACHED_OK`, 7 × 8-byte cave veneers). Zero collisions with all 17 official `ijigen/fpSup` Loader v4 plugins, `AlwaysDMF v0.1.4`, and `DialGuard v0.1.1`.

| Site | Address | Stock Word | Patch | Purpose |
|---|---:|---:|---|---|
| A | `0xC038F0E8` | `0xE12FFF33` | `bl` | HIGHCONT sub-frame hand-off → YUV |
| B | `0xC038F174` | `0xE12FFF33` | `bl` | HIGHCONT main-frame hand-off → YUV |
| D | `0xC02DC108` | `0xEB00000A` | `bl` | KeyMon dispatch (S1 / S2 / AEL / abort) |
| S | `0xC0381824` | `0xEB009F55` | `bl` | `SRec_post_0x2C` enqueue (100% silent) |
| F | `0xC0452754` | `0xEB00F139` | `bl` | `RecCapacityOsdUpdater::Update` (18 Hz flicker skip) |
| E | `0xC038F738` | `0xEBFF9FB8` | `bl` | `RawStop` in `HIGHCONT_end` (drain close + defer flush) |
| C | `0xC03881E8` | `0xE92D4010` | `b` | `ContSpeedIsHigh` prologue (optional Med/Low Cont routing) |

---

## Build & Test

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # exact 49,245,696 bytes (Ver. 5.02)

python3 -B plugins/precapture/build/build_precap_sup.py --out plugins/precapture/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/precapture/build -p "test_precap_sup.py" -v
```
