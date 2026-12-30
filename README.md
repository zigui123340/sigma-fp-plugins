English | [简体中文](README.zh.md)

# sigma-fp-plugins

Independent third-party **Loader v4 plugins for the SIGMA fp (firmware Ver. 5.02)**, designed to run on top of [`ijigen/fpSup`](https://github.com/ijigen/fpSup) Loader v4. Pure RAM only — nothing is flashed to NAND/ROM; power off or delete the `.BIN` files to restore stock behavior completely.

> Independent third-party project — **not affiliated with SIGMA Corporation or `ijigen/fpSup`**. This repository does **not** redistribute `LOADER.BIN`, `AutoRun.txt`, `SUPMGR.BIN`, or any SIGMA firmware image.

---

## Plugin Catalog

| Plugin | Version | Summary | Download | Docs |
|---|---|---|---|---|
| **PreCap** (`PCAP`) | `v0.2.0` | Silent pre-capture ring buffer for Still Continuous shooting (4–10 frames, 4–18 fps, Half-Press or AEL trigger, 0 files & 0 DCF skips on cancel). Default **Off**. | [Release `precap-v0.2.0`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/precap-v0.2.0) | [README](plugins/precapture/README.md) |
| **AlwaysDMF** (`ADMF`) | `v0.1.4` | Turn modern L-mount focus rings anytime in AF-S / AF-C / CINE Constant AF without half-pressing S1 or enabling stock `AF+MF`; auto-resumes AF-C after you stop. Default **Off**. | [Release `always-dmf-v0.1.4`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/always-dmf-v0.1.4) | [README](plugins/always-dmf/README.md) |
| **DialGuard** (`DGRD`) | `v0.1.1` | Prevents accidental rear-dial exposure changes in Live View by requiring half-press S1 + rear dial. Front dial, MENU, QS, playback, and Crop Zoom protection remain stock. **Note: ships `On` by default (`STILL` scope).** | [Release `dial-guard-v0.1.1`](https://github.com/zigui123340/sigma-fp-plugins/releases/tag/dial-guard-v0.1.1) | [README](plugins/dial-guard/README.md) |

---

## Overview

### PreCap — Silent Still Continuous Pre-Capture
- **Problem**: When shooting fleeting moments in Still Continuous mode, the moment often happens just before you finish pressing the shutter all the way (`S2`).
- **Behavior**:
  - Hold **Half-Press (`S1`)** or optional **AEL** to buffer 4–10 frames silently at 4–18 fps; press `S2` to save the buffered frames ahead of the live burst in chronological order.
  - Release without pressing `S2` to discard cleanly — **0 files written and 0 `SDIMxxxx` file-number skips**.
  - Eliminates 18 Hz capacity-counter OSD flicker while buffering (also set stock **Shutter Blackout** to **OFF** for the cleanest Live View).
  - **Ships `Off` by default** — configure in `MENU → fpSup → PreCap` (`14-bit DNG`: default `6`, safe max `8`).

### AlwaysDMF — Always-On Manual Focus Ring
- **Problem**: In AF-S or CINE Constant AF, manually nudging focus normally requires flipping the physical `AF/MF` switch or half-pressing S1 with stock `AF+MF` enabled.
- **Behavior**:
  - With **AF-S Ring** enabled, turning the focus ring responds immediately during standby and triggers stock MF Assist (magnification/peaking) when enabled in camera settings.
  - With **AF-C Ring** enabled, continuous AF (including during movie recording) yields to manual focus the moment you turn the ring, then resumes after `1.0s / 1.5s / 2.0s` (default `1.5s`).
  - **All switches default to `Off`** — enable what you want in `MENU → fpSup → AlwaysDMF`.
  - Older unsupported lenses are bypassed automatically, and the physical `AF/MF` switch in `MF` always wins.

### DialGuard — Rear Dial Accidental-Touch Guard
- **Problem**: On a compact body, a thumb resting near the LCD easily bumps the rear dial and shifts exposure unintentionally.
- **Behavior**:
  - In Live View, **turning the rear dial alone does nothing**; **half-pressing S1 while turning the rear dial** adjusts aperture, shutter speed, ISO, exposure compensation, and true P-mode Program Shift normally.
  - Front dial, MENU, QS, COLOR, TONE, MODE, playback, and zoom review remain 100% stock.
  - Default scope is **`STILL`** (`DG Scope = STILL`); switching to **`ALL`** also gates CINE standby while **automatically bypassing during MOV / CinemaDNG recording and flush**.
  - **Default-On Notice**: `DialGuard` ships **`On` by default**. If you prefer stock behavior, switch it to `Off` in `MENU → fpSup`.

---

## Installation

1. **Prepare an official Loader v4 SD card**  
   Use [`ijigen/fpSup`](https://github.com/ijigen/fpSup) (`fpSup-Merge v4`) to create a card with `AutoRun.txt` and `\fpSup\LOADER.BIN`. This repository does not bundle Loader files.
2. **Copy `.BIN` files from Releases**  
   - **PreCap**: place `PreCap_v0.2.0.BIN` in `\fpSup\`, and optionally `PRECAP.BIN` in `\fpSup\UI\` (omitting it falls back to 4 rows on the `fpSup` Home page).
   - **AlwaysDMF**: place `AlwaysDMF_v0.1.4.BIN` in `\fpSup\`, and optionally `ALWAYSDMF.BIN` in `\fpSup\UI\` (omitting it falls back to 4 rows on the `fpSup` Home page).
   - **DialGuard**: place `DialGuard_v0.1.1.BIN` in `\fpSup\` (single file, no `UI\` pack required).
   - **No changes to `AutoRun.txt` are needed.**
3. **Configure or Uninstall**  
   Boot the camera and open `MENU → fpSup` (settings persist inside each `.BIN` file). Delete the `.BIN` file(s) to uninstall completely.

---

## Compatibility & Safety

- **Zero Hook Collisions**: PreCap (7 hooks), AlwaysDMF (7 hooks), and DialGuard (2 hooks) all coexist cleanly with zero hook collisions against each other and all 17 official `ijigen/fpSup` Loader v4 plugins (`DialFix`, `Lossless`, `Desqueeze`, `TapToZoom`, `RES-Custom`, `LUT`, `RAW-View`, `Gyro2`, `ScreenFlip`, `Stop-FX`, `EarlyFlush`, `UnlockWriter`, `USB-Shell`, `QS-Share`, `COL-Share`, `SensorLab`, `LOADER`).
- **Verification**: All hook sites and behaviors are verified against SIGMA fp Ver. 5.02 firmware and Unicorn ARMv7 emulation tests (PreCap **30/30 PASS** + hardware-verified, AlwaysDMF **21/21 PASS**, DialGuard **15/15 PASS**).
- **Disclaimer**: These plugins modify running camera state in RAM only. Provided "AS IS" without warranty. Confirm firmware **Ver. 5.02** before use; powering off or removing the battery unconditionally restores stock firmware.

---

## Relationship with `ijigen/fpSup` & Building from Source

This repository does **not** vendor `fpSup` loader code or build tooling. Builds point to an external `ijigen/fpSup` checkout and a user-supplied Ver. 5.02 decompressed main firmware image (`MAIN_c0000000.bin`, exact size 49,245,696 bytes — required by the UI builders):

```bash
# 1. External dependencies (not bundled here)
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin     # 49,245,696 bytes (Ver. 5.02)
# Optional: extra directories of .BIN files to audit for hook collisions
# export PEER_BIN_DIR=/path/to/other/fpSup

# 2. Build PreCap v0.2.0 (+ optional UI/PRECAP.BIN) and run 30 tests
python3 -B plugins/precapture/build/build_precap_sup.py --out plugins/precapture/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/precapture/build -p "test_precap_sup.py" -v

# 3. Build AlwaysDMF v0.1.4 (+ optional UI/ALWAYSDMF.BIN) and run 21 tests
python3 -B plugins/always-dmf/build/build_dmf_sup.py --out plugins/always-dmf/release --with-ui --write-build-json
python3 -B -m unittest discover -s plugins/always-dmf/build -p "test_*.py" -v

# 4. Build DialGuard v0.1.1 and run 15 tests
python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```

---

## License & Credits

- Original plugin code is licensed under **GPL-3.0-or-later** — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
- Credits to **bei ([`ijigen/fpSup`](https://github.com/ijigen/fpSup))** for the Loader v4 (`FSB4` / `FT4S`) architecture, `sloader4.h` ABI, and host-side build tooling.
