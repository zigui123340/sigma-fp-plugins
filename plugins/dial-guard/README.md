English | [简体中文](README.zh.md)

# DialGuard v0.1.1

**Prevents accidental rear-dial exposure bumps in Live View by requiring S1 half-press + rear dial (SIGMA fp Ver. 5.02, single-file Loader v4 plugin).**

> **Default-On Notice**: This plugin ships **`On` by default in `STILL` mode**. Turning the rear dial in Still Live View without holding S1 will do nothing until you half-press S1. Toggle `DialGuard` to `Off` (or switch `DG Scope` to `ALL`) in `MENU → fpSup`.

---

## Overview

- Only gates the **rear dial (LCD side) during Live View exposure adjustments**.
- Hold **half-press shutter (S1)** while turning the rear dial to adjust aperture, shutter speed, ISO, exposure compensation, or true **P-mode Program Shift** (`r7=3`). AF lock and S1→S2 burst release remain smooth.
- **Front dial, MENU, QS, COLOR, TONE, MODE, playback, and zoom review** stay 100% stock.
- **Crop Zoom (`r7=7`)** keeps stock S1-disable protection to avoid Live View restart freezes.
- Default scope is **`STILL`**; switching `DG Scope` to **`ALL`** also gates CINE standby while automatically bypassing during MOV / CinemaDNG recording and flush.

---

## Install & Checksum

Prerequisite: SD card already set up with [`ijigen/fpSup`](https://github.com/ijigen/fpSup) **Loader v4** (`AutoRun.txt` + `\fpSup\LOADER.BIN`). Single file — **no `UI\*.BIN` needed**, and no changes to `AutoRun.txt`.

| File | SD Card Path | Size | SHA-256 |
|---|---|---:|---|
| `DialGuard_v0.1.1.BIN` | `\fpSup\DialGuard_v0.1.1.BIN` | 12,672 B | `3f4fc1718888a6e5c338d400308842905b286d761c5e2a4dcfd1c2f569ad11b8` |

> **Uninstall**: delete `\fpSup\DialGuard_v0.1.1.BIN` to restore stock behavior completely.

---

## Menu (`MENU → fpSup`)

| Item | Type | Choices | Default | Behavior |
|---|---|---|---|---|
| **DialGuard** | Toggle | `Off` / `On` | **`On`** | Master switch; `Off` immediately restores stock rear-dial behavior |
| **DG Scope** | Choice | `STILL` / `ALL` | `STILL` | `STILL` applies to photo mode only; `ALL` also gates CINE standby (always bypasses during MOV / CinemaDNG recording and flush) |
| **DG DumpLog** | Action | `A:XX B:XX` | — | Press OK to write fixed 512 B `\fpSup\DIALGRD.TXT` (16 lines × 32 B, `DGRD v0.1.1`): `A` = allowed under S1, `B` = blocked without S1 |

Settings persist in a 32-byte checksummed `dg_cfg` block at offset `0x38` inside the `.BIN` file (guarded by `svc->file_is(..., 48)`, busy checks, 64-byte cache-line-aligned uncached alias, `dcache()`, and read-back verification).

---

## Architecture Reference (Ver. 5.02)

Single-file pure-RAM Loader v4 plugin (`sup_id = "DGRD"`, `min_svc = 5`, `SL_F_CACHED_OK`). Zero collisions with all 17 official `ijigen/fpSup` Loader v4 plugins (does not touch `KeyMon 0xC02DC108` or `DialFix 0xC0B4E788`), `AlwaysDMF`, `PreCap`, `CineAF`, `fpMeter`, and `StillQoL`.

| Hook | Address | Stock Word | Role |
|---|---:|---:|---|
| `SITE_REAR` | `0xC0480B7C` | `0xEB00947F` (`bl 0xC04A5D80`) | Live View rear-dial entry; checks `F_KEY_GPIO_GET(1) == 1` or `F_IS_S1_STATE() != 0`. Blocks when S1 is released; sets `in_rear_s1=1` and proceeds when S1 is held. |
| `SITE_GATE` | `0xC04A5E08` | `0xEBFFFDC2` (`bl 0xC04A5518`) | Only when `in_rear_s1 == 1`, bypasses stock S1 lockout (`0xC04A4F28`) while keeping all 4 safety gates intact: key lock (`1`), S2/burst/bulb (`2`), exposure/card write `SysStatus[+0x7C]` (`3`), self-timer/interval (`4`). |

- **P-mode Program Shift vs Crop Zoom**: True Program Shift (`r7=3`) works under S1 through `SITE_GATE`; `0xC04A5948` (`0xC04A59C0`) is actually Crop Zoom (`r7=7`) and is deliberately left unhooked so S1 stays blocked there.
- **Cache Safety**: Two-phase `svc->publish()` in `dg_entry_body` (write 2 × 8 B cave veneers → `publish()` → patch ROM `bl` words → `publish()`).
- **Fail-open Guards**: Bypasses transparently when `GUARD_SETTINGS (0xC31AC588)` bit 0 is clear, `DialGuard = Off`, CINE under `DG Scope = STILL`, or during recording/flush (`MOV_ACTIVE != 0`, `SysStatus[+0x84] != 0`, or `SysStatus[+0x7E] != 0`). Dynamic 8-byte SP alignment on every stub call.

---

## Build & Test

```bash
export FPSUP_ROOT=/path/to/ijigen-fpSup
export FP_ROM=/path/to/MAIN_c0000000.bin   # exact 49,245,696 bytes (Ver. 5.02)

python3 -B plugins/dial-guard/build/build_dialguard_sup.py --out plugins/dial-guard/release --write-build-json
python3 -B -m unittest discover -s plugins/dial-guard/build -p "test_*.py" -v
```
