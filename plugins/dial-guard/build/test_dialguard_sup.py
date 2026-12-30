#!/usr/bin/env python3
r"""Offline Unicorn emulation tests for DialGuard v0.1.1 (Loader v4 sup).

    python3 -B -m unittest test_dialguard_sup -v

Maps real Sigma fp Ver. 5.02 ROM bytes for:
  - 0xC0480B68 (StandbyLiveViewZoomStateNormal::+0x34, SITE_REAR at 0xC0480B7C)
  - 0xC04A5D80 (Rear Dial Live View handler)
  - 0xC04A5DE0 (Shared Live View exposure dial handler, SITE_GATE at 0xC04A5E08)
  - 0xC04A5518 (Stock Live View dial gate)
  - 0xC04A4F28 (Stock SysStatus[+0x220] == 1 check)
  - 0xC04A5948 (Stock Crop Zoom availability gate — UNHOOKED at 0xC04A59C0!)

Covers all original scenarios + all 8 v0.1.1 audit fixes + SP 8-byte alignment
+ build reproducibility.
"""
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_dialguard_sup as B  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE  # noqa: E402
from unicorn import arm_const as REG  # noqa: E402

SL_OK, SL_KEEP, SL_RELEASE = 0, 0, 1
SL_EXCL = 2
SL_ROW_TOGGLE, SL_ROW_LIST, SL_ROW_ACTION = 2, 3, 4
SL_ALIAS = 0x80000000

STACK = 0x10000000
STOP = 0x10100000
BLOCK = 0xC4000000
BLOCK_UCA = BLOCK - SL_ALIAS
CAVE = 0xC0720000
SVC = 0x45000000
SVC_FN = 0x47000000
MOCK_RAM = 0x53000000

SVC_VERSION = 0x00
SVC_CLAIM = 0x08
SVC_CAVE = 0x14
SVC_PUBLISH = 0x18
SVC_UNCACHED = 0x2C
SVC_SELF_PATH = 0x30
SVC_FILE_IS = 0x34
SVC_PAGE_ADD = 0x40
SVC_PAGE_REFRESH = 0x44
SVC_PAGE_COUNT = 0x48
SVC_PAGE_ROW = 0x4C

SITE_REAR, STOCK_REAR, _ = B.SITES['REAR']
SITE_GATE, STOCK_GATE, _ = B.SITES['GATE']
CROPZOOM_S1_SITE = 0xC04A59C0
STOCK_CROPZOOM_S1 = 0xEBFFFD58  # bl #0xc04a4f28 (must stay stock-unhooked!)

ROM_BASE = 0xC0000000
ROM_BYTES = B.ROM.read_bytes()

# Firmware routine addresses
F_DCACHE = 0xC000E91C
F_ICACHE = 0xC000EABC
F_SYS_STATUS_MGR = 0xC00178D8
F_SYS_STATUS_SNAP = 0xC0017AC8
F_UI_CFG_MGR = 0xC0021C00
F_UI_CFG_SNAP = 0xC0021C40
F_SETTINGS = 0xC0057AE8
F_IS_CINE = 0xC0058340
F_KEY_GPIO_GET = 0xC02DCFD0
F_REAR_WRAP = 0xC0480B68
F_DIAL_MGR = 0xC049A938
F_DIAL2_DIR = 0xC049A990
F_DIAL2_OBJ = 0xC049AA78
F_DIAL2_EN = 0xC049AF60
F_CROP_MGR = 0xC049BBC0
F_CROP_ADJ = 0xC049BCC0
F_GATE_CINE_OK = 0xC04A4D20
F_IS_TIMER_BUSY = 0xC04A4EB8
F_IS_S1_STATE = 0xC04A4F28
F_IS_BUSY_SHOT = 0xC04A4F48
F_CROP_CHK1 = 0xC04A4F88
F_CROP_CHK2 = 0xC04A50A8
F_CROP_CHK3 = 0xC04A5110
F_CROP_CHK4 = 0xC04ADBE0
F_CROP_CHK5 = 0xC04AE148
F_CROP_CHK6 = 0xC0517CC8
F_CROP_CHK7 = 0xC04BBB08
F_CROP_CHK8 = 0xC04BC3C8
F_CROP_CHK9 = 0xC04FBDF8
F_CROP_CHK10 = 0xC005E360
F_CROP_CHK11 = 0xC04A4EF8
F_DIAL_GATE = 0xC04A5518
F_CROPZOOM_GATE = 0xC04A5948
F_REAR_DIAL = 0xC04A5D80
F_DIAL_EXPOSURE = 0xC04A5DE0
F_IS_LOCKED = 0xC04A7618
F_OSD_NOTIFY = 0xC04A83D0

# File I/O
F_CTOR = 0xC0365E90
F_DTOR = 0xC0365ED0
F_OPEN = 0xC0365FB0
F_CLOSE = 0xC0366020
F_READ = 0xC0366060
F_WRITE = 0xC03660E8
F_SEEK = 0xC03661E0

# Globals
SYS_MGR_OBJ = 0xC3033834
SYS_SNAP_OBJ = 0xC303384C
ADDR_REC_FLAGS = 0xC30338C8     # SysStatus[+0x7C..+0x7F]
ADDR_MOVIE_REC = 0xC30338D0     # SysStatus[+0x84]
GUARD_SYSSTATUS = 0xC3033FFC
GUARD_SETTINGS_OLD = 0xC31AC570
GUARD_SETTINGS = 0xC31AC588     # Final Settings __cxa_guard (0xC0057BE0)
MOV_SELECTOR = 0xC347D1D4
MOVREC_DEFAULT = 0xC347E08F
XMP_FOBJ_PTR = 0xC358E140
MOV_ACTIVE = 0xC35A952C

# dg_state offsets
S_ENABLED = 0x00
S_SCOPE = 0x04
S_IN_REAR_S1 = 0x08
S_N_TOTAL = 0x0C
S_N_ALLOW = 0x10
S_N_BLOCK_NOS1 = 0x14
S_N_BLOCK_GATE = 0x18
S_N_OFF_PASS = 0x1C
S_N_CINE_SKIP = 0x20
S_N_REC_SKIP = 0x24
S_N_SAFE_SKIP = 0x28
S_RESERVED_2C = 0x2C
S_LAST_DELTA = 0x30
S_LAST_GPIO = 0x34
S_LAST_SYS220 = 0x38
S_LAST_GATE_FAIL = 0x3C
S_LAST_CINE = 0x40
S_DUMPS = 0x44
S_DUMP_FAILS = 0x48


class DialGuardHarness:
    def __init__(self, sup: bytes, info: dict, *, svc_version=5,
                 claim_fail_site=None, cave_fail=False, corrupt_cfg=False,
                 expose_page_iter=True):
        self.sup = bytearray(sup)
        if corrupt_cfg:
            self.sup[B.DG_CFG_FILE_OFF + 28] ^= 0xFF
        self.info = info
        self.state_addr = BLOCK + info['state_block_off']
        self.cfg_addr = BLOCK + info['cfg_file_off']
        self.claim_fail_site = claim_fail_site
        self.cave_fail = cave_fail

        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.mem_map(STACK, 0x10000)
        self.uc.mem_map(STOP, 0x1000)
        self.uc.mem_map(BLOCK, 0x10000)
        self.uc.mem_map(BLOCK_UCA, 0x10000)
        self.uc.mem_map(0xC0000000, 0x800000)
        self.uc.mem_map(0xC3000000, 0x700000)
        self.uc.mem_map(SVC, 0x1000)
        self.uc.mem_map(SVC_FN, 0x1000)
        self.uc.mem_map(MOCK_RAM, 0x10000)

        self.uc.mem_write(BLOCK, bytes(self.sup))
        self.uc.mem_write(BLOCK_UCA, bytes(self.sup))

        # Copy REAL ROM code slices for Standby -> RearDial -> Exposure -> Gate & CropZoom gate
        for start, end in (
            (0xC0480B68, 0xC0480B84),  # StandbyLiveViewZoomStateNormal::+0x34
            (0xC04A4F28, 0xC04A4F48),  # F_IS_S1_STATE (reads SysStatus[+0x220] == 1)
            (0xC04A5518, 0xC04A5578),  # F_DIAL_GATE
            (0xC04A5948, 0xC04A5AF4),  # F_CROPZOOM_GATE (must stay unhooked!)
            (0xC04A5D80, 0xC04A5FD0),  # F_REAR_DIAL + F_DIAL_EXPOSURE
        ):
            self.uc.mem_write(start, ROM_BYTES[start - ROM_BASE:end - ROM_BASE])

        # Sanity-check real ROM words match expected stock words
        assert self.r32(SITE_REAR) == STOCK_REAR
        assert self.r32(SITE_GATE) == STOCK_GATE
        assert self.r32(CROPZOOM_S1_SITE) == STOCK_CROPZOOM_S1

        # Initial firmware BSS state
        self.w32(GUARD_SETTINGS, 1)
        self.w32(GUARD_SETTINGS_OLD, 1)
        self.w32(GUARD_SYSSTATUS, 1)
        self.w32(ADDR_REC_FLAGS, 0)         # SysStatus[+0x7C..+0x7F]
        self.uc.mem_write(ADDR_MOVIE_REC, b'\x00')  # SysStatus[+0x84]
        self.uc.mem_write(SYS_SNAP_OBJ + 0x9C, b'\x00')
        self.w32(SYS_SNAP_OBJ + 0x220, 0)
        self.uc.mem_write(MOV_ACTIVE, b'\x00')
        self.w32(MOV_SELECTOR, 0)
        self.uc.mem_write(MOVREC_DEFAULT, b'\x00')
        self.w32(XMP_FOBJ_PTR, 0)

        # Mock DialMgr + Dial2 adjuster object with vtable+0x0C hooked in Python
        self.dial_mgr = MOCK_RAM + 0x300
        self.dial_obj = MOCK_RAM + 0x400
        self.dial_vt = MOCK_RAM + 0x500
        self.dial_adj_fn = MOCK_RAM + 0x600
        self.w32(self.dial_mgr + 4, 0)      # r7 = 0 (ExpComp; 3 = Program Shift)
        self.w32(self.dial_obj + 0, self.dial_vt)
        self.w32(self.dial_vt + 0x0C, self.dial_adj_fn)
        self.w32(self.dial_adj_fn, 0xE12FFF1E)  # bx lr

        # Mock standby_ctx (+4 -> lv_ctx)
        self.standby_ctx = MOCK_RAM + 0x700
        self.lv_ctx = MOCK_RAM + 0x740
        self.w32(self.standby_ctx + 4, self.lv_ctx)

        # Mock UI cfg snap (for 0xC04A5948+0x58c)
        self.ui_cfg_snap = MOCK_RAM + 0x800
        self.w32(self.ui_cfg_snap + 0x58C, 0)

        # Mock service table
        self.w32(SVC + SVC_VERSION, svc_version)
        self.svc_stubs = {
            SVC_CLAIM: SVC_FN + 0x00,
            SVC_CAVE: SVC_FN + 0x04,
            SVC_PUBLISH: SVC_FN + 0x08,
            SVC_UNCACHED: SVC_FN + 0x0C,
            SVC_SELF_PATH: SVC_FN + 0x10,
            SVC_FILE_IS: SVC_FN + 0x14,
            SVC_PAGE_ADD: SVC_FN + 0x18,
            SVC_PAGE_REFRESH: SVC_FN + 0x1C,
            SVC_PAGE_COUNT: SVC_FN + 0x20,
            SVC_PAGE_ROW: SVC_FN + 0x24,
        }
        for off, fn in self.svc_stubs.items():
            if not expose_page_iter and off in (SVC_PAGE_COUNT, SVC_PAGE_ROW):
                self.w32(SVC + off, 0)
            else:
                self.w32(SVC + off, fn)
            self.w32(fn, 0xE12FFF1E)

        self.self_path_str = f'\\fpSup\\{B.BIN_NAME}\0'.encode('ascii')
        self.self_path_addr = MOCK_RAM + 0x100
        self.uc.mem_write(self.self_path_addr, self.self_path_str)

        self.fs: dict[str, bytearray] = {
            f'\\fpSup\\{B.BIN_NAME}': bytearray(self.sup),
        }
        self.open_files: dict[int, tuple[str, int]] = {}
        self.file_is_ok = True

        # Dynamic mock knobs
        self.is_cine = 0
        self.settings_ptr = MOCK_RAM + 0x200
        self.gpio_s1 = 2            # 1=pressed, 2=released, 0=error
        self.is_locked = 0
        self.is_busy_shot = 0
        self.is_timer_busy = 0
        self.dial_reverse = 0
        self.dial_func_id = 0       # r7 in 0xC04A5DE0 (0=ExpComp, 3=Program Shift, 7=Crop Zoom)
        self.check_sp_align = True
        self.sp_align_errors: list[tuple[int, int]] = []

        # Optional mid-flight fault injection callbacks (for busy-race tests)
        self.on_file_is = None
        self.on_dcache = None
        self.on_open = None
        self.on_seek = None

        # Telemetry recorded by mocks
        self.claims = []
        self.cave_ptr = CAVE
        self.publishes = 0
        self.publish_snapshots: list[dict] = []
        self.icaches = 0
        self.dcaches = 0
        self.rows: list[dict] = []
        self.page_row_ptrs: list[int] = []  # live sorted row pointers for page_count/page_row
        self.refreshes: list[int] = []
        self.adj_calls: list[tuple[int, int, int]] = []  # (obj, delta, in_rear_s1)
        self.osd_calls: list[int] = []
        self.crop_calls: list[tuple[int, int]] = []
        self.rear_dial_entries = 0
        self.stock_gate_entries = 0
        self.stock_s1_entries = 0
        self.io_events: list[str] = []

        self.handlers = {
            self.svc_stubs[SVC_CLAIM]: self._svc_claim,
            self.svc_stubs[SVC_CAVE]: self._svc_cave,
            self.svc_stubs[SVC_PUBLISH]: self._svc_publish,
            self.svc_stubs[SVC_UNCACHED]: self._svc_uncached,
            self.svc_stubs[SVC_SELF_PATH]: self._svc_self_path,
            self.svc_stubs[SVC_FILE_IS]: self._svc_file_is,
            self.svc_stubs[SVC_PAGE_ADD]: self._svc_page_add,
            self.svc_stubs[SVC_PAGE_REFRESH]: self._svc_page_refresh,
            self.svc_stubs[SVC_PAGE_COUNT]: self._svc_page_count,
            self.svc_stubs[SVC_PAGE_ROW]: self._svc_page_row,
            F_DCACHE: self._fw_dcache,
            F_ICACHE: self._fw_icache,
            F_SYS_STATUS_MGR: lambda: self._ret(SYS_MGR_OBJ),
            F_SYS_STATUS_SNAP: lambda: self._ret(SYS_SNAP_OBJ),
            F_UI_CFG_MGR: lambda: self._ret(self.ui_cfg_snap),
            F_UI_CFG_SNAP: lambda: self._ret(self.ui_cfg_snap),
            F_SETTINGS: lambda: self._ret(self.settings_ptr),
            F_IS_CINE: lambda: self._ret(self.is_cine),
            F_KEY_GPIO_GET: self._fw_gpio_get,
            F_DIAL_MGR: self._fw_dial_mgr,
            F_DIAL2_DIR: lambda: self._ret(self.dial_reverse),
            F_DIAL2_OBJ: lambda: self._ret(self.dial_obj),
            F_DIAL2_EN: lambda: self._ret(1),
            F_GATE_CINE_OK: lambda: self._ret(1),
            F_IS_LOCKED: self._fw_is_locked,
            F_IS_BUSY_SHOT: lambda: self._ret(self.is_busy_shot),
            F_IS_TIMER_BUSY: lambda: self._ret(self.is_timer_busy),
            F_OSD_NOTIFY: self._fw_osd,
            F_CROP_MGR: lambda: self._ret(MOCK_RAM + 0x900),
            F_CROP_ADJ: self._fw_crop_adj,
            F_CROP_CHK1: lambda: self._ret(0),
            F_CROP_CHK2: lambda: self._ret(1),
            F_CROP_CHK3: lambda: self._ret(1),
            F_CROP_CHK4: lambda: self._ret(0),
            F_CROP_CHK5: lambda: self._ret(0),
            F_CROP_CHK6: lambda: self._ret(0),
            F_CROP_CHK7: lambda: self._ret(0),
            F_CROP_CHK8: lambda: self._ret(0),
            F_CROP_CHK9: lambda: self._ret(0),
            F_CROP_CHK10: lambda: self._ret(0),
            F_CROP_CHK11: lambda: self._ret(0),
            self.dial_adj_fn: self._fw_dial_adj,
            F_CTOR: self._fw_ctor,
            F_DTOR: self._fw_dtor,
            F_OPEN: self._fw_open,
            F_CLOSE: self._fw_close,
            F_READ: self._fw_read,
            F_WRITE: self._fw_write,
            F_SEEK: self._fw_seek,
        }
        # Stub out bx lr only on leaf mocked functions (NOT real ROM slices!)
        for addr in (
            F_DCACHE, F_ICACHE, F_SYS_STATUS_MGR, F_SYS_STATUS_SNAP,
            F_UI_CFG_MGR, F_UI_CFG_SNAP, F_SETTINGS, F_IS_CINE,
            F_KEY_GPIO_GET, F_DIAL_MGR, F_DIAL2_DIR, F_DIAL2_OBJ,
            F_DIAL2_EN, F_GATE_CINE_OK, F_IS_LOCKED, F_IS_BUSY_SHOT,
            F_IS_TIMER_BUSY, F_OSD_NOTIFY, F_CROP_MGR, F_CROP_ADJ,
            F_CROP_CHK1, F_CROP_CHK2, F_CROP_CHK3,
            F_CROP_CHK4, F_CROP_CHK5, F_CROP_CHK6, F_CROP_CHK7,
            F_CROP_CHK8, F_CROP_CHK9, F_CROP_CHK10, F_CROP_CHK11,
            F_CTOR, F_DTOR, F_OPEN, F_CLOSE, F_READ, F_WRITE, F_SEEK,
        ):
            self.w32(addr, 0xE12FFF1E)

        self.uc.hook_add(UC_HOOK_CODE, self._on_code)

    def r32(self, a: int) -> int:
        return struct.unpack('<I', self.uc.mem_read(a, 4))[0]

    def r32s(self, a: int) -> int:
        return struct.unpack('<i', self.uc.mem_read(a, 4))[0]

    def w32(self, a: int, v: int):
        self.uc.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def r_cstr(self, a: int, cap=128) -> str:
        raw = bytes(self.uc.mem_read(a, cap))
        nul = raw.find(b'\0')
        return (raw[:nul] if nul >= 0 else raw).decode('ascii', errors='replace')

    def _ret(self, val=None):
        if val is not None:
            self.uc.reg_write(REG.UC_ARM_REG_R0, val & 0xFFFFFFFF)
        lr = self.uc.reg_read(REG.UC_ARM_REG_LR)
        self.uc.reg_write(REG.UC_ARM_REG_PC, lr)

    def _sync_alias(self):
        data = bytes(self.uc.mem_read(BLOCK, self.info['block']))
        self.uc.mem_write(BLOCK_UCA, data)

    def _on_code(self, uc, addr, size, user_data):
        if addr == F_REAR_DIAL:
            self.rear_dial_entries += 1
        elif addr == F_DIAL_GATE:
            self.stock_gate_entries += 1
        elif addr == F_IS_S1_STATE:
            self.stock_s1_entries += 1

        fn = self.handlers.get(addr)
        if fn is not None:
            if self.check_sp_align:
                lr = self.uc.reg_read(REG.UC_ARM_REG_LR)
                if BLOCK <= lr < BLOCK + self.info['block']:
                    sp = self.uc.reg_read(REG.UC_ARM_REG_SP)
                    if sp & 7:
                        self.sp_align_errors.append((addr, sp))
            fn()

    def _svc_claim(self):
        r1 = self.uc.reg_read(REG.UC_ARM_REG_R1)
        r2 = self.uc.reg_read(REG.UC_ARM_REG_R2)
        r3 = self.uc.reg_read(REG.UC_ARM_REG_R3)
        sp = self.uc.reg_read(REG.UC_ARM_REG_SP)
        kind = self.r32(sp)
        stock = self.r32(r3)
        self.claims.append((r1, r2, stock, kind))
        if self.claim_fail_site == r1:
            self._ret(-1)
        else:
            self._ret(SL_OK)

    def _svc_cave(self):
        if self.cave_fail:
            self._ret(0)
            return
        n = self.uc.reg_read(REG.UC_ARM_REG_R1)
        out = self.cave_ptr
        self.cave_ptr += (n + 7) & ~7
        self._ret(out)

    def _svc_publish(self):
        self.publishes += 1
        self.publish_snapshots.append(dict(
            v0_op=self.r32(CAVE + 0),
            v0_dst=self.r32(CAVE + 4),
            v1_op=self.r32(CAVE + 8),
            v1_dst=self.r32(CAVE + 12),
            site_rear=self.r32(SITE_REAR),
            site_gate=self.r32(SITE_GATE),
        ))
        self._ret()

    def _svc_uncached(self):
        p = self.uc.reg_read(REG.UC_ARM_REG_R1)
        self._sync_alias()
        self._ret((p - SL_ALIAS) if p >= 0xC0000000 else p)

    def _svc_self_path(self):
        self._ret(self.self_path_addr)

    def _svc_file_is(self):
        if self.on_file_is:
            self.on_file_is()
        self._ret(SL_OK if self.file_is_ok else -4)

    def _svc_page_add(self):
        rp = self.uc.reg_read(REG.UC_ARM_REG_R1)
        kind, n_choices = struct.unpack('<HH', self.uc.mem_read(rp, 4))
        title_p, val_p, get_p, set_p, choices_p, open_p, arg_p = struct.unpack(
            '<7I', self.uc.mem_read(rp + 4, 28)
        )
        choices = [self.r_cstr(self.r32(choices_p + 4 * i)) for i in range(n_choices)] if choices_p else []
        idx = len(self.rows)
        self.rows.append(dict(
            ptr=rp, kind=kind, n_choices=n_choices,
            title=self.r_cstr(title_p), value_ptr=val_p,
            get=get_p, set=set_p, choices=choices, open=open_p, arg=arg_p,
        ))
        self.page_row_ptrs.append(rp)
        self._ret(idx)

    def _svc_page_refresh(self):
        self.refreshes.append(self.uc.reg_read(REG.UC_ARM_REG_R1))
        self._ret()

    def _svc_page_count(self):
        self._ret(len(self.page_row_ptrs))

    def _svc_page_row(self):
        idx = self.uc.reg_read(REG.UC_ARM_REG_R1)
        self._ret(self.page_row_ptrs[idx] if idx < len(self.page_row_ptrs) else 0)

    def _fw_dcache(self):
        self.dcaches += 1
        self._sync_alias()
        if self.on_dcache:
            self.on_dcache()
        self._ret()

    def _fw_icache(self):
        self.icaches += 1
        self._ret()

    def _fw_gpio_get(self):
        key_id = self.uc.reg_read(REG.UC_ARM_REG_R0)
        assert key_id == 1, f'expected key_id=1 (S1), got {key_id}'
        self._ret(self.gpio_s1)

    def _fw_dial_mgr(self):
        self.w32(self.dial_mgr + 4, self.dial_func_id)
        self._ret(self.dial_mgr)

    def _fw_is_locked(self):
        arg = self.uc.reg_read(REG.UC_ARM_REG_R0)
        assert arg == 1, f'expected is_locked(1), got {arg}'
        self._ret(self.is_locked)

    def _fw_osd(self):
        self.osd_calls.append(self.uc.reg_read(REG.UC_ARM_REG_R0))
        self._ret()

    def _fw_dial_adj(self):
        obj = self.uc.reg_read(REG.UC_ARM_REG_R0)
        delta = struct.unpack('<i', struct.pack('<I', self.uc.reg_read(REG.UC_ARM_REG_R1)))[0]
        self.adj_calls.append((obj, delta, self.r32(self.state_addr + S_IN_REAR_S1)))
        self._ret()

    def _fw_crop_adj(self):
        delta = struct.unpack('<i', struct.pack('<I', self.uc.reg_read(REG.UC_ARM_REG_R1)))[0]
        self.crop_calls.append((delta, self.r32(self.state_addr + S_IN_REAR_S1)))
        self._ret(0)

    def _fw_ctor(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        self.io_events.append('CTOR')
        self.open_files.pop(fo, None)
        self._ret()

    def _fw_dtor(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        self.io_events.append('DTOR')
        self.open_files.pop(fo, None)
        self._ret()

    def _fw_open(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        path_p = self.uc.reg_read(REG.UC_ARM_REG_R1)
        mode = self.uc.reg_read(REG.UC_ARM_REG_R2)
        path = self.r_cstr(path_p)
        self.io_events.append('OPEN')
        if mode == 7 and path not in self.fs:
            self.fs[path] = bytearray()
        if path in self.fs:
            self.open_files[fo] = (path, 0)
            if self.on_open:
                self.on_open()
            self._ret(1)
        else:
            self._ret(0)

    def _fw_close(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        self.io_events.append('CLOSE')
        self.open_files.pop(fo, None)
        self._ret(1)

    def _fw_seek(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        off = self.uc.reg_read(REG.UC_ARM_REG_R1)
        whence = self.uc.reg_read(REG.UC_ARM_REG_R2)
        self.io_events.append('SEEK')
        if fo not in self.open_files:
            self._ret(0)
            return
        path, pos = self.open_files[fo]
        new_pos = off if whence == 0 else pos + off
        self.open_files[fo] = (path, new_pos)
        if self.on_seek:
            self.on_seek()
        self._ret(1)

    def _fw_write(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        buf = self.uc.reg_read(REG.UC_ARM_REG_R1)
        n = self.uc.reg_read(REG.UC_ARM_REG_R2)
        self.io_events.append('WRITE')
        if fo not in self.open_files:
            self._ret(0)
            return
        path, pos = self.open_files[fo]
        data = bytes(self.uc.mem_read(buf, n))
        f = self.fs[path]
        if pos + n > len(f):
            f.extend(b'\0' * (pos + n - len(f)))
        f[pos:pos + n] = data
        self.open_files[fo] = (path, pos + n)
        self._ret(1)

    def _fw_read(self):
        fo = self.uc.reg_read(REG.UC_ARM_REG_R0)
        buf = self.uc.reg_read(REG.UC_ARM_REG_R1)
        n = self.uc.reg_read(REG.UC_ARM_REG_R2)
        out_n = self.uc.reg_read(REG.UC_ARM_REG_R3)
        self.io_events.append('READ')
        if fo not in self.open_files:
            self._ret(0)
            return
        path, pos = self.open_files[fo]
        f = self.fs[path]
        chunk = bytes(f[pos:pos + n])
        self.uc.mem_write(buf, chunk)
        if out_n:
            self.w32(out_n, len(chunk))
        self.open_files[fo] = (path, pos + len(chunk))
        self._ret(1)

    def run_entry(self) -> int:
        self.uc.reg_write(REG.UC_ARM_REG_R0, BLOCK)
        self.uc.reg_write(REG.UC_ARM_REG_R1, SVC)
        self.uc.reg_write(REG.UC_ARM_REG_SP, STACK + 0x8000)
        self.uc.reg_write(REG.UC_ARM_REG_LR, STOP)
        self.uc.emu_start(BLOCK + 0x30, STOP, count=200000)
        return self.uc.reg_read(REG.UC_ARM_REG_R0)

    def call_rear_wrap(self, delta: int = 1, *, sp: int = STACK + 0x8000) -> dict:
        """Call real ROM StandbyLiveViewZoomStateNormal::+0x34 (0xC0480B68)."""
        sentinel = {r: 0xA0000000 + i for i, r in enumerate((
            REG.UC_ARM_REG_R4, REG.UC_ARM_REG_R5, REG.UC_ARM_REG_R6,
            REG.UC_ARM_REG_R7, REG.UC_ARM_REG_R8, REG.UC_ARM_REG_R9,
            REG.UC_ARM_REG_R10, REG.UC_ARM_REG_R11,
        ))}
        for r, v in sentinel.items():
            self.uc.reg_write(r, v)
        self.uc.reg_write(REG.UC_ARM_REG_R0, self.standby_ctx)
        self.uc.reg_write(REG.UC_ARM_REG_R1, delta & 0xFFFFFFFF)
        self.uc.reg_write(REG.UC_ARM_REG_SP, sp)
        self.uc.reg_write(REG.UC_ARM_REG_LR, STOP)
        prev_chk = self.check_sp_align
        self.check_sp_align = True
        self.sp_align_errors.clear()
        self.uc.emu_start(F_REAR_WRAP, STOP, count=200000)
        self.check_sp_align = prev_chk
        after = {r: self.uc.reg_read(r) for r in sentinel}
        assert after == sentinel, f'callee-saved clobber: {after} != {sentinel}'
        assert self.uc.reg_read(REG.UC_ARM_REG_SP) == sp, 'SP not restored!'
        assert not self.sp_align_errors, f'SP misaligned at fw calls: {self.sp_align_errors}'
        return after

    def call_bl_site(self, site: int, *, sp: int = STACK + 0x8000) -> int:
        """Verify patched `bl veneer` at `site` and execute the veneer with lr=STOP."""
        w = self.r32(site)
        assert (w & 0xFF000000) == 0xEB000000, f'site {site:#x} is not bl: {w:#x}'
        disp = (w & 0x00FFFFFF) << 2
        if disp & 0x02000000:
            disp -= 0x04000000
        veneer = site + 8 + disp

        sentinel = {r: 0xB0000000 + i for i, r in enumerate((
            REG.UC_ARM_REG_R4, REG.UC_ARM_REG_R5, REG.UC_ARM_REG_R6,
            REG.UC_ARM_REG_R7, REG.UC_ARM_REG_R8, REG.UC_ARM_REG_R9,
            REG.UC_ARM_REG_R10, REG.UC_ARM_REG_R11,
        ))}
        for r, v in sentinel.items():
            self.uc.reg_write(r, v)
        self.uc.reg_write(REG.UC_ARM_REG_SP, sp)
        self.uc.reg_write(REG.UC_ARM_REG_LR, STOP)
        self.sp_align_errors.clear()
        self.uc.emu_start(veneer, STOP, count=200000)
        after = {r: self.uc.reg_read(r) for r in sentinel}
        assert after == sentinel, f'callee-saved clobber: {after} != {sentinel}'
        assert self.uc.reg_read(REG.UC_ARM_REG_SP) == sp, 'SP not restored!'
        assert not self.sp_align_errors, f'SP misaligned at fw calls: {self.sp_align_errors}'
        return self.uc.reg_read(REG.UC_ARM_REG_R0)

    def call_cropzoom_gate(self, *, sp: int = STACK + 0x8000) -> int:
        self.uc.reg_write(REG.UC_ARM_REG_SP, sp)
        self.uc.reg_write(REG.UC_ARM_REG_LR, STOP)
        self.uc.emu_start(F_CROPZOOM_GATE, STOP, count=200000)
        return self.uc.reg_read(REG.UC_ARM_REG_R0)

    def call_ui_fn(self, fn_addr: int, *args, sp: int = STACK + 0x6004) -> int:
        sentinel = {r: 0xC0000000 + i for i, r in enumerate((
            REG.UC_ARM_REG_R4, REG.UC_ARM_REG_R5, REG.UC_ARM_REG_R6,
            REG.UC_ARM_REG_R7, REG.UC_ARM_REG_R8, REG.UC_ARM_REG_R9,
            REG.UC_ARM_REG_R10, REG.UC_ARM_REG_R11,
        ))}
        for r, v in sentinel.items():
            self.uc.reg_write(r, v)
        regs = (REG.UC_ARM_REG_R0, REG.UC_ARM_REG_R1, REG.UC_ARM_REG_R2, REG.UC_ARM_REG_R3)
        for reg, val in zip(regs, args):
            self.uc.reg_write(reg, val & 0xFFFFFFFF)
        self.uc.reg_write(REG.UC_ARM_REG_SP, sp)
        self.uc.reg_write(REG.UC_ARM_REG_LR, STOP)
        self.sp_align_errors.clear()
        self.uc.emu_start(fn_addr, STOP, count=200000)
        after = {r: self.uc.reg_read(r) for r in sentinel}
        assert after == sentinel, f'UI callee-saved clobber: {after} != {sentinel}'
        assert self.uc.reg_read(REG.UC_ARM_REG_SP) == sp, 'UI SP not restored!'
        assert not self.sp_align_errors, f'UI SP misaligned at fw calls: {self.sp_align_errors}'
        return self.uc.reg_read(REG.UC_ARM_REG_R0)


class TestDialGuardSup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sup, cls.info = B.build()

    def _boot(self, **kw) -> DialGuardHarness:
        h = DialGuardHarness(self.sup, self.info, **kw)
        rc = h.run_entry()
        self.assertEqual(rc, SL_KEEP)
        return h

    # 1. Entry install: 2 claims, 16 B cave, two-phase publish(), 0 F_ICACHE, 64B workspace align
    def test_01_entry_install_two_phase_publish_and_alignment(self):
        self.assertEqual(self.info['workspace_block_off'] % 64, 0)
        h = self._boot()
        self.assertEqual(h.claims, [
            (SITE_REAR, 4, STOCK_REAR, SL_EXCL),
            (SITE_GATE, 4, STOCK_GATE, SL_EXCL),
        ])
        self.assertEqual(h.cave_ptr - CAVE, 16)
        self.assertEqual(h.publishes, 2)
        self.assertEqual(h.icaches, 0)

        # Verify 1st publish() happened AFTER veneers written and BEFORE either ROM bl patched
        p1, p2 = h.publish_snapshots
        exp_rear_stub = BLOCK + 0x30 + self.info['stubs']['REAR']
        exp_gate_stub = BLOCK + 0x30 + self.info['stubs']['GATE']
        self.assertEqual(p1['v0_op'], 0xE51FF004)
        self.assertEqual(p1['v0_dst'], exp_rear_stub)
        self.assertEqual(p1['v1_op'], 0xE51FF004)
        self.assertEqual(p1['v1_dst'], exp_gate_stub)
        self.assertEqual(p1['site_rear'], STOCK_REAR)
        self.assertEqual(p1['site_gate'], STOCK_GATE)

        # Verify 2nd publish() happened AFTER both ROM bl sites patched
        self.assertNotEqual(p2['site_rear'], STOCK_REAR)
        self.assertNotEqual(p2['site_gate'], STOCK_GATE)

        # Verify both patched BL words branch to the 2 veneers, and CropZoom site is UNTOUCHED
        for idx, site in enumerate((SITE_REAR, SITE_GATE)):
            w = h.r32(site)
            self.assertEqual(w & 0xFF000000, 0xEB000000)
            disp = (w & 0x00FFFFFF) << 2
            if disp & 0x02000000:
                disp -= 0x04000000
            self.assertEqual(site + 8 + disp, CAVE + idx * 8)
            self.assertEqual(h.r32(CAVE + idx * 8), 0xE51FF004)
        self.assertEqual(h.r32(CROPZOOM_S1_SITE), STOCK_CROPZOOM_S1)

        self.assertEqual(len(h.rows), 3)
        self.assertEqual([r['title'] for r in h.rows], ['DialGuard', 'DG Scope', 'DG DumpLog'])
        self.assertEqual(h.rows[0]['kind'], SL_ROW_TOGGLE)
        self.assertEqual(h.rows[1]['kind'], SL_ROW_LIST)
        self.assertEqual(h.rows[1]['choices'], ['STILL', 'ALL'])
        self.assertEqual(h.rows[2]['kind'], SL_ROW_ACTION)
        self.assertEqual(h.r32(h.state_addr + S_ENABLED), 1)
        self.assertEqual(h.r32(h.state_addr + S_SCOPE), 0)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 2. Rollback safety
    def test_02_refusal_safety(self):
        for fail_site in (SITE_REAR, SITE_GATE):
            h = DialGuardHarness(self.sup, self.info, claim_fail_site=fail_site)
            self.assertEqual(h.run_entry(), SL_RELEASE)
            self.assertEqual(h.r32(SITE_REAR), STOCK_REAR)
            self.assertEqual(h.r32(SITE_GATE), STOCK_GATE)
            self.assertEqual(h.publishes, 0)

        h = DialGuardHarness(self.sup, self.info, cave_fail=True)
        self.assertEqual(h.run_entry(), SL_RELEASE)
        self.assertEqual(h.r32(SITE_REAR), STOCK_REAR)
        self.assertEqual(h.r32(SITE_GATE), STOCK_GATE)
        self.assertEqual(h.publishes, 0)

        h = DialGuardHarness(self.sup, self.info, svc_version=4)
        self.assertEqual(h.run_entry(), SL_RELEASE)
        self.assertEqual(h.claims, [])

    # 3. Rear Dial with S1 NOT held (both SP alignments)
    def test_03_block_when_s1_not_held_sp_alignments(self):
        h = self._boot()
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 0)

        h.call_rear_wrap(1, sp=STACK + 0x8000)
        h.call_rear_wrap(-1, sp=STACK + 0x8004)
        h.uc.reg_write(REG.UC_ARM_REG_R0, h.lv_ctx)
        h.uc.reg_write(REG.UC_ARM_REG_R1, 2)
        h.call_bl_site(SITE_REAR, sp=STACK + 0x7004)

        self.assertEqual(h.rear_dial_entries, 0)
        self.assertEqual(h.adj_calls, [])
        self.assertEqual(h.r32(h.state_addr + S_N_TOTAL), 3)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 3)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)
        self.assertEqual(h.r32s(h.state_addr + S_LAST_DELTA), 2)
        self.assertEqual(h.r32(h.state_addr + S_LAST_GPIO), 2)
        self.assertEqual(h.r32(h.state_addr + S_LAST_SYS220), 0)

    # 4. Rear Dial with S1 held — full real ROM path 0xC0480B68 -> 0xC04A5D80 -> 0xC04A5DE0
    def test_04_allow_when_s1_held_real_rom(self):
        h = self._boot()
        h.gpio_s1 = 1
        h.w32(SYS_SNAP_OBJ + 0x220, 1)

        h.call_rear_wrap(1, sp=STACK + 0x8000)
        h.call_rear_wrap(-1, sp=STACK + 0x8004)

        self.assertEqual(h.rear_dial_entries, 2)
        self.assertEqual(h.stock_gate_entries, 0)  # bypassed stock 0xC04A5518!
        self.assertEqual(h.adj_calls, [
            (h.dial_obj, 1, 1),
            (h.dial_obj, -1, 1),
        ])
        self.assertEqual(h.r32(h.state_addr + S_N_ALLOW), 2)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 0)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_GATE), 0)
        self.assertEqual(h.r32(h.state_addr + S_LAST_GATE_FAIL), 0)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 5. Either GPIO S1 OR SysStatus+0x220 S1 unlocks Rear Dial
    def test_05_either_gpio_or_sys220_allows(self):
        h = self._boot()
        h.gpio_s1 = 1
        h.w32(SYS_SNAP_OBJ + 0x220, 0)
        h.call_rear_wrap(1)
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 1)
        h.call_rear_wrap(-1)

        self.assertEqual(len(h.adj_calls), 2)
        self.assertEqual(h.r32(h.state_addr + S_N_ALLOW), 2)
        self.assertEqual(h.r32(h.state_addr + S_LAST_GPIO), 2)
        self.assertEqual(h.r32(h.state_addr + S_LAST_SYS220), 1)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 6. All 4 non-S1 safety gates block cleanly with exact fail codes
    def test_06_four_safety_gates_block(self):
        cases = [
            (1, dict(is_locked=1)),
            (2, dict(is_busy_shot=1)),
            (3, dict(sys7c=1)),
            (4, dict(is_timer_busy=1)),
        ]
        for expected_code, cfg in cases:
            h = self._boot()
            h.gpio_s1 = 1
            h.w32(SYS_SNAP_OBJ + 0x220, 1)
            h.is_locked = cfg.get('is_locked', 0)
            h.is_busy_shot = cfg.get('is_busy_shot', 0)
            h.uc.mem_write(SYS_SNAP_OBJ + 0x7C, bytes([cfg.get('sys7c', 0)]))
            h.is_timer_busy = cfg.get('is_timer_busy', 0)

            h.call_rear_wrap(1)
            self.assertEqual(h.adj_calls, [], f'gate code {expected_code} failed to block')
            self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_GATE), 1)
            self.assertEqual(h.r32(h.state_addr + S_LAST_GATE_FAIL), expected_code)
            self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 7. Front Dial (in_rear_s1 == 0) delegates verbatim to stock gate
    def test_07_front_dial_uses_stock(self):
        h = self._boot()
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

        h.w32(SYS_SNAP_OBJ + 0x220, 0)
        self.assertEqual(h.call_bl_site(SITE_GATE, sp=STACK + 0x8004), 1)

        h.w32(SYS_SNAP_OBJ + 0x220, 1)
        self.assertEqual(h.call_bl_site(SITE_GATE, sp=STACK + 0x8000), 0)
        self.assertEqual(h.stock_gate_entries, 2)
        self.assertEqual(h.stock_s1_entries, 2)

    # 8. [P0 fix] Crop Zoom (0xC04A5948) stays stock-blocked under S1; real Program Shift (r7=3) works!
    def test_08_cropzoom_blocked_and_program_shift_works_under_s1(self):
        h = self._boot()

        # Real ROM 0xC04A5948 (Crop Zoom gate): allowed when S1=0, BLOCKED when S1=1
        # EVEN when in_rear_s1 == 1!
        h.w32(SYS_SNAP_OBJ + 0x220, 0)
        self.assertEqual(h.call_cropzoom_gate(), 1)

        h.w32(SYS_SNAP_OBJ + 0x220, 1)
        self.assertEqual(h.call_cropzoom_gate(), 0)

        h.w32(h.state_addr + S_IN_REAR_S1, 1)
        self.assertEqual(h.call_cropzoom_gate(), 0)
        h.w32(h.state_addr + S_IN_REAR_S1, 0)

        # Real Program Shift (r7 = 3 in 0xC04A5DE0) works under S1 via SITE_GATE alone
        h.dial_func_id = 3
        h.is_cine = 0
        h.gpio_s1 = 1
        h.w32(SYS_SNAP_OBJ + 0x220, 1)
        h.call_rear_wrap(1)
        self.assertEqual(h.adj_calls, [(h.dial_obj, 1, 1)])
        self.assertEqual(h.osd_calls, [1])
        self.assertEqual(h.r32(h.state_addr + S_N_ALLOW), 1)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 9. Master switch Off -> passes straight through to stock Rear Dial
    def test_09_master_off_passthrough(self):
        h = self._boot()
        h.w32(h.state_addr + S_ENABLED, 0)
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 0)

        h.call_rear_wrap(1)
        self.assertEqual(h.rear_dial_entries, 1)
        self.assertEqual(h.stock_gate_entries, 1)
        self.assertEqual(h.adj_calls, [(h.dial_obj, 1, 0)])
        self.assertEqual(h.r32(h.state_addr + S_N_OFF_PASS), 1)
        self.assertEqual(h.r32(h.state_addr + S_IN_REAR_S1), 0)

    # 10. [P1 fix] CINE scope & movie-rec bypass (MOV + CinemaDNG + MovieSaving; NOT still [+0x9C]!)
    def test_10_cine_scope_and_movie_recording_bypass(self):
        h = self._boot()
        h.is_cine = 1
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 0)

        # scope == STILL -> CINE passes through
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_CINE_SKIP), 1)
        self.assertEqual(len(h.adj_calls), 1)

        # scope == ALL, standby (not recording) -> gated
        h.w32(h.state_addr + S_SCOPE, 1)
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 1)
        self.assertEqual(len(h.adj_calls), 1)

        # SysStatus[+0x9C] (still capture/write) must NOT trigger movie-rec bypass!
        h.uc.mem_write(SYS_SNAP_OBJ + 0x9C, b'\x01')
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_REC_SKIP), 0)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 2)
        self.assertEqual(len(h.adj_calls), 1)
        h.uc.mem_write(SYS_SNAP_OBJ + 0x9C, b'\x00')

        # SysStatus[+0x84] (MovieRecording: MOV & CinemaDNG) -> auto-bypass even with MOV_ACTIVE=0
        h.uc.mem_write(SYS_SNAP_OBJ + 0x84, b'\x01')
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_REC_SKIP), 1)
        self.assertEqual(len(h.adj_calls), 2)
        h.uc.mem_write(SYS_SNAP_OBJ + 0x84, b'\x00')

        # SysStatus[+0x7E] (MovieSaving tail) -> auto-bypass
        h.uc.mem_write(SYS_SNAP_OBJ + 0x7E, b'\x01')
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_REC_SKIP), 2)
        self.assertEqual(len(h.adj_calls), 3)
        h.uc.mem_write(SYS_SNAP_OBJ + 0x7E, b'\x00')

        # MOV_ACTIVE != 0 -> auto-bypass
        h.uc.mem_write(MOV_ACTIVE, b'\x01')
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_REC_SKIP), 3)
        self.assertEqual(len(h.adj_calls), 4)
        h.uc.mem_write(MOV_ACTIVE, b'\x00')

        # STILL mode with SysStatus[+0x9C] == 1 -> still gated without S1!
        h.is_cine = 0
        h.uc.mem_write(SYS_SNAP_OBJ + 0x9C, b'\x01')
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_REC_SKIP), 3)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 3)
        self.assertEqual(len(h.adj_calls), 4)

    # 11. [P2 fix] Final Settings guard (0xC31AC588) bit 0 check
    def test_11_settings_guard_0xC31AC588_fail_open(self):
        h = self._boot()
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 0)

        # Bit 0 == 0 (value 0) -> fail-open
        h.w32(GUARD_SETTINGS, 0)
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_SAFE_SKIP), 1)
        self.assertEqual(len(h.adj_calls), 1)

        # Bit 0 == 0 (value 2, non-zero but bit 0 clear) -> fail-open
        h.w32(GUARD_SETTINGS, 2)
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_SAFE_SKIP), 2)
        self.assertEqual(len(h.adj_calls), 2)

        # Final guard 0xC31AC588 ready (bit 0 == 1) even if old 0xC31AC570 is 0 -> actively gates
        h.w32(GUARD_SETTINGS_OLD, 0)
        h.w32(GUARD_SETTINGS, 1)
        h.call_rear_wrap(1)
        self.assertEqual(h.r32(h.state_addr + S_N_SAFE_SKIP), 2)
        self.assertEqual(h.r32(h.state_addr + S_N_BLOCK_NOS1), 1)
        self.assertEqual(len(h.adj_calls), 2)

    # 12. UI callbacks, safe persistence (0x38), corrupt cfg reset, DIALGRD.TXT v0.1.1 dump
    def test_12_ui_persistence_and_dump(self):
        h = self._boot(corrupt_cfg=True)
        self.assertEqual(h.r32(h.state_addr + S_ENABLED), 1)
        self.assertEqual(h.r32(h.state_addr + S_SCOPE), 0)
        cfg_bytes = bytes(h.uc.mem_read(h.cfg_addr, B.DG_CFG_SIZE))
        self.assertEqual(struct.unpack_from('<I', cfg_bytes, 28)[0], B.dg_cfg_checksum(cfg_bytes))

        r_en, r_sc, r_dmp = h.rows
        self.assertEqual(h.call_ui_fn(r_en['get'], r_en['arg']), 1)
        self.assertEqual(h.call_ui_fn(r_sc['get'], r_sc['arg']), 0)

        # Change DG Scope -> ALL (1): persists to virtual SD at offset 0x38 (odd & even SP)
        self.assertEqual(h.call_ui_fn(r_sc['set'], r_sc['arg'], 1, sp=STACK + 0x6004), 0)
        self.assertEqual(h.r32(h.state_addr + S_SCOPE), 1)
        disk_bin = h.fs[f'\\fpSup\\{B.BIN_NAME}']
        disk_cfg = bytes(disk_bin[B.DG_CFG_FILE_OFF:B.DG_CFG_FILE_OFF + B.DG_CFG_SIZE])
        self.assertEqual(disk_cfg[8], 1)
        self.assertEqual(disk_cfg[9], 1)
        self.assertEqual(struct.unpack_from('<I', disk_cfg, 28)[0], B.dg_cfg_checksum(disk_cfg))

        # Toggle DialGuard -> Off (0) while file_is fails: RAM updates, disk NOT touched
        h.file_is_ok = False
        self.assertEqual(h.call_ui_fn(r_en['set'], r_en['arg'], 0, sp=STACK + 0x6000), 0)
        self.assertEqual(h.r32(h.state_addr + S_ENABLED), 0)
        self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 8], 1)

        # Toggle back to On (1) while MOV_ACTIVE busy: RAM updates, disk NOT touched
        h.file_is_ok = True
        h.uc.mem_write(MOV_ACTIVE, b'\x01')
        self.assertEqual(h.call_ui_fn(r_en['set'], r_en['arg'], 1), 0)
        self.assertEqual(h.r32(h.state_addr + S_ENABLED), 1)
        self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 8], 1)

        # Dump refused while busy -> ERR + refresh row 2
        self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 1)
        self.assertEqual(h.r_cstr(r_dmp['value_ptr']), 'ERR')
        self.assertEqual(h.r32(h.state_addr + S_DUMP_FAILS), 1)

        # Clear busy, trigger a few dial events, dump fixed 512 B DIALGRD.TXT
        h.uc.mem_write(MOV_ACTIVE, b'\x00')
        h.gpio_s1 = 1
        h.w32(SYS_SNAP_OBJ + 0x220, 1)
        h.call_rear_wrap(1)
        h.gpio_s1 = 2
        h.w32(SYS_SNAP_OBJ + 0x220, 0)
        h.call_rear_wrap(-1)

        self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg'], sp=STACK + 0x6004), 0)
        self.assertEqual(h.r32(h.state_addr + S_DUMPS), 1)
        self.assertEqual(h.r_cstr(r_dmp['value_ptr']), 'OK A:01 B:01')
        self.assertIn(2, h.refreshes)

        dump = bytes(h.fs['\\fpSup\\DIALGRD.TXT'])
        self.assertEqual(len(dump), 512)
        text = dump.decode('ascii')
        lines = text.split('\n')
        self.assertEqual(len(lines), 17)  # 16 lines ending in '\n'
        self.assertTrue(lines[0].startswith('DGRD v0.1.1 EN=1 SC=1'))
        self.assertTrue(lines[1].startswith('TOTL=0x00000002'))
        self.assertTrue(lines[2].startswith('ALLW=0x00000001'))
        self.assertTrue(lines[3].startswith('NOS1=0x00000001'))
        self.assertTrue(lines[9].startswith('RFSD=0x00000002'))
        self.assertTrue(lines[10].startswith('DELT=0xFFFFFFFF'))

    # 13. [P1 fix] Hardened dg_busy() checks 0xC30338C8 (still) & 0xC30338D0 (movie) + mid-I/O races
    def test_13_hardened_dg_busy_and_double_checks(self):
        # 13a. Static entry refusal on 0xC30338C8 (each of the 4 bytes) and 0xC30338D0
        for label, addr, val in (
            ('still_exp',  ADDR_REC_FLAGS, 0x00000001),
            ('still_save', ADDR_REC_FLAGS, 0x00000100),
            ('mov_save',   ADDR_REC_FLAGS, 0x00010000),
            ('still_proc', ADDR_REC_FLAGS, 0x01000000),
            ('movie_rec',  ADDR_MOVIE_REC, 1),
        ):
            h = self._boot()
            r_en, r_sc, r_dmp = h.rows
            h.w32(GUARD_SYSSTATUS, 1)
            if addr == ADDR_REC_FLAGS:
                h.w32(ADDR_REC_FLAGS, val)
            else:
                h.uc.mem_write(ADDR_MOVIE_REC, bytes([val]))

            h.io_events.clear()
            self.assertEqual(h.call_ui_fn(r_sc['set'], r_sc['arg'], 1), 0)
            self.assertEqual(h.io_events, [], f'save should not touch I/O during {label}')
            self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 9], 0)

            h.io_events.clear()
            self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 1)
            self.assertEqual(h.io_events, [], f'dump should not touch I/O during {label}')
            self.assertNotIn('\\fpSup\\DIALGRD.TXT', h.fs)

        # 13b. Guard bit 0 == 0 ignores 0xC30338C8 / 0xC30338D0 (no false refusal)
        h = self._boot()
        r_en, r_sc, r_dmp = h.rows
        h.w32(GUARD_SYSSTATUS, 0)
        h.w32(ADDR_REC_FLAGS, 0x01010101)
        h.uc.mem_write(ADDR_MOVIE_REC, b'\x01')
        self.assertEqual(h.call_ui_fn(r_sc['set'], r_sc['arg'], 1), 0)
        self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 9], 1)

        # 13c. Mid-flight busy flip right before CTOR (after file_is for save; after dcache for dump)
        h = self._boot()
        r_en, r_sc, r_dmp = h.rows
        h.on_file_is = lambda: h.w32(ADDR_REC_FLAGS, 0x00000100)
        h.io_events.clear()
        self.assertEqual(h.call_ui_fn(r_sc['set'], r_sc['arg'], 1), 0)
        self.assertEqual(h.io_events, [])  # CTOR never called!
        self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 9], 0)

        h = self._boot()
        r_en, r_sc, r_dmp = h.rows
        h.on_dcache = lambda: h.uc.mem_write(ADDR_MOVIE_REC, b'\x01')
        h.io_events.clear()
        self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 1)
        self.assertEqual(h.io_events, [])  # CTOR never called!
        self.assertNotIn('\\fpSup\\DIALGRD.TXT', h.fs)

        # 13d. Mid-flight busy flip right before WRITE (after OPEN & after SEEK):
        #      must NOT call WRITE, and MUST cleanly CLOSE + DTOR!
        for stage in ('open', 'seek'):
            h = self._boot()
            r_en, r_sc, r_dmp = h.rows
            if stage == 'open':
                h.on_open = lambda: h.w32(ADDR_REC_FLAGS, 1)
            else:
                h.on_seek = lambda: h.w32(ADDR_REC_FLAGS, 1)
            h.io_events.clear()
            self.assertEqual(h.call_ui_fn(r_sc['set'], r_sc['arg'], 1), 0)
            self.assertNotIn('WRITE', h.io_events)
            self.assertIn('CLOSE', h.io_events)
            self.assertIn('DTOR', h.io_events)
            self.assertEqual(h.open_files, {})
            self.assertEqual(h.fs[f'\\fpSup\\{B.BIN_NAME}'][B.DG_CFG_FILE_OFF + 9], 0)

            h = self._boot()
            r_en, r_sc, r_dmp = h.rows
            if stage == 'open':
                h.on_open = lambda: h.uc.mem_write(ADDR_MOVIE_REC, b'\x01')
            else:
                h.on_seek = lambda: h.uc.mem_write(ADDR_MOVIE_REC, b'\x01')
            h.io_events.clear()
            self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 1)
            self.assertNotIn('WRITE', h.io_events)
            self.assertIn('CLOSE', h.io_events)
            self.assertIn('DTOR', h.io_events)
            self.assertEqual(h.open_files, {})
            self.assertEqual(h.r32(h.state_addr + S_DUMPS), 0)
            self.assertEqual(h.r32(h.state_addr + S_DUMP_FAILS), 1)

    # 14. [P2 fix] Dynamic DG DumpLog row lookup when earlier-alphabetical rows shift indices
    def test_14_dynamic_dump_row_refresh_after_sort_shift(self):
        h = self._boot()
        r_en, r_sc, r_dmp = h.rows

        # Simulate SUPMGR.BIN + AlwaysDMF + CineAF rows inserted ahead of DG DumpLog
        # (boot-time row_idx[2] was 2, now &u->rows[2] lives at index 5!)
        h.page_row_ptrs = [
            MOCK_RAM + 0x1000,  # 0: SupManager (SMGR pinned)
            MOCK_RAM + 0x1040,  # 1: AlwaysDMF
            MOCK_RAM + 0x1080,  # 2: CineAF Log (old index 2!)
            MOCK_RAM + 0x10C0,  # 3: CineAF
            r_sc['ptr'],        # 4: DG Scope
            r_dmp['ptr'],       # 5: DG DumpLog  <-- moved here!
            r_en['ptr'],        # 6: DialGuard
        ]
        h.refreshes.clear()

        # Both busy refusal and successful dump must refresh index 5 (NOT stale 2!)
        h.w32(ADDR_REC_FLAGS, 1)
        self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 1)
        self.assertEqual(h.refreshes, [5])

        h.w32(ADDR_REC_FLAGS, 0)
        self.assertEqual(h.call_ui_fn(r_dmp['open'], r_dmp['arg']), 0)
        self.assertEqual(h.refreshes, [5, 5])

        # Fallback when page_count/page_row are absent (minimal svc) still uses row_idx[2]
        h2 = self._boot(expose_page_iter=False)
        h2.refreshes.clear()
        self.assertEqual(h2.call_ui_fn(h2.rows[2]['open'], h2.rows[2]['arg']), 0)
        self.assertEqual(h2.refreshes, [2])

    # 15. Build reproducibility
    def test_15_build_reproducible(self):
        sup2, info2 = B.build()
        self.assertEqual(sup2, self.sup)
        self.assertEqual(info2['sha256'], self.info['sha256'])


if __name__ == '__main__':
    unittest.main()
