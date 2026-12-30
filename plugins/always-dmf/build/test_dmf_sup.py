#!/usr/bin/env python3
"""test_dmf_sup.py -- Static safety & Unicorn ARMv7 emulation suite for AlwaysDMF v0.1.0.

    python3 -B test_dmf_sup.py -v
"""
from __future__ import annotations

import hashlib
import pathlib
import struct
import sys
import unittest

from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_MODE_ARM,
    Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
    UC_ARM_REG_R11,
    UC_ARM_REG_SP,
)

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_dmf_sup as B  # noqa: E402
import build_dmf_ui as BUI  # noqa: E402

# Emulated memory layout
BLOCK_BASE = 0x40001000
ROM_PAGE_A = 0xC0219000   # covers 0xC0219D2C (HEARTBEAT)
ROM_PAGE_B = 0xC039B000   # covers 0xC039B070, 0xC039B0C4, 0xC039B7C4, 0xC039BA58
CAVE_BASE  = 0xC039F000   # within +-32MB BL range of both ROM pages
STUB_PAGE  = 0xC000E000   # firmware stub trampolines
RAM_LOW    = 0xC3033000   # SysStatus (0xC30338C8..0xC3033FFC)
RAM_CINE   = 0xC31AE000   # CinemaMode guard (0xC31AE3A8)
RAM_CINEV  = 0xC31C0000   # CinemaMode value (0xC31C01B0)
RAM_AFMGR  = 0xC3206000   # AfMgr guard/cmode (0xC3206704/0xC32067E8)
RAM_MOV1   = 0xC3476000   # MovRec sel21 (0xC3476609)
RAM_MOV2   = 0xC347D000   # MovRec selector/default (0xC347D1D4/0xC347E08F)
RAM_REC    = 0xC358E000   # RecMgrLensCtrl (0xC358E1E8), guard (0xC358E250), XMP (0xC358E140)
RAM_MOV3   = 0xC35A9000   # MOV_ACTIVE (0xC35A952C)
HEAP_BASE  = 0x41000000   # svc struct, fake settings, fake mf_info, file store
STACK_BASE = 0x42000000
STACK_SIZE = 0x20000
SENTINEL   = 0x400FE000

# Firmware stub addresses (exact Ver. 5.02 ROM addresses)
FW_MEMSET       = 0xC0015058
FW_DCACHE       = 0xC000E91C
FW_AF_TICK      = 0xC02083B0
FW_LV_METERING  = 0xC0219C58
FW_IS_OLD_LENS  = 0xC0362558
FW_F_CTOR       = 0xC0365E90
FW_F_DTOR       = 0xC0365ED0
FW_F_OPEN       = 0xC0365FB0
FW_F_CLOSE      = 0xC0366020
FW_F_READ       = 0xC0366060
FW_F_WRITE      = 0xC03660E8
FW_F_SEEK       = 0xC03661E0
FW_RECMGR_INST  = 0xC0388990
FW_PREPARE_AF   = 0xC0399CC8
FW_START_AF     = 0xC0399E88
FW_STOP_AF      = 0xC039A050
FW_INFO_POST    = 0xC039B220
FW_RING_EVT     = 0xC039B5D8
FW_MF_STATE_FSM = 0xC039B7B0
FW_APPLY_MF_ST  = 0xC039BAC0
FW_MF_ASSIST_OK = 0xC039BC70
FW_IS_MF        = 0xC03A5D20
FW_RECMGR_POST  = 0xC03A9558
FW_GET_SETTINGS = 0xC03AB240

# State field offsets (must match dmf_abi.h & dmf.S)
S_INIT_DONE     = 0x00
S_AFS_RING      = 0x04
S_AFC_RING      = 0x08
S_AFC_RET_TICKS = 0x0C
S_AFC_OWNED     = 0x10
S_REL_PENDING   = 0x14
S_REL_DEADLINE  = 0x18
S_LAST_IS_CAF   = 0x1C
S_LAST_MF_STATE = 0x20
S_LAST_REC      = 0x24
S_CNT_RING_EVT  = 0x28
S_CNT_AFC_TAKE  = 0x2C
S_CNT_AFS_PROMO = 0x30
S_CNT_AFS_AST   = 0x34
S_CNT_ARM       = 0x38
S_CNT_RE_TURN   = 0x3C
S_CNT_HB_FIRE   = 0x40
S_CNT_AFC_RET   = 0x44
S_CNT_EXT_CXL   = 0x48
S_CNT_FSM_OVR   = 0x4C
S_CNT_OLD_SKIP  = 0x50
S_CNT_REC_TAKE  = 0x54
S_CNT_REC_RET   = 0x58
S_DUMPS         = 0x5C
S_DUMP_FAILS    = 0x60
S_NEED_SYNC     = 0x64
S_CNT_SYNC      = 0x68
S_CNT_AF_SUPP   = 0x6C
S_LAST_CXL_INFO = 0x70
S_AFC_WAS_ACT   = 0x74

SUP_BYTES, SUP_INFO = B.build()
UI_BYTES, UI_INFO = BUI.build()


class Harness:
    """Self-contained Unicorn ARMv7 environment for AlwaysDMF v0.1.0."""

    def __init__(self, sup_bytes: bytes = SUP_BYTES):
        self.sup_bytes = bytearray(sup_bytes)
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)

        # Map pages
        pages = [
            (BLOCK_BASE & ~0xFFF, 0x20000),
            (SENTINEL & ~0xFFF,   0x2000),
            (0xC000E000,          0x2000),   # DCACHE
            (0xC0015000,          0x2000),   # MEMSET
            (0xC0208000,          0x2000),   # AF_TICK
            (0xC0219000,          0x2000),   # HEARTBEAT + LV_METERING
            (0xC0362000,          0x6000),   # IS_OLD_LENS + XC_File
            (0xC0388000,          0xA000),   # RECMGR_INST + AF_OBS_FSM (0xC038A394) + AF_RES_FSM (0xC0390178)
            (0xC0399000,          0x8000),   # PREPARE/START/STOP_AF + RecMgr sites + CAVE_BASE (0xC039F000)
            (0xC03A5000,          0x8000),   # IS_MF + RECMGR_POST + GET_SETTINGS
            (RAM_LOW,             0x1000),
            (RAM_CINE,            0x1000),
            (RAM_CINEV,           0x1000),
            (RAM_AFMGR,           0x1000),
            (RAM_MOV1,            0x1000),
            (RAM_MOV2,            0x2000),
            (RAM_REC,             0x1000),
            (RAM_MOV3,            0x1000),
            (HEAP_BASE,           0x10000),
            (STACK_BASE,          STACK_SIZE),
        ]
        for addr, sz in pages:
            self.mu.mem_map(addr, sz)

        # Load plugin block & stock ROM BL words
        self.mu.mem_write(BLOCK_BASE, bytes(self.sup_bytes))
        for _name, (addr, orig, _k) in B.SITES.items():
            self.mu.mem_write(addr, struct.pack('<I', orig))

        # Write `bx lr` at all stubbed firmware addresses
        self.fw_addrs = {
            FW_MEMSET, FW_DCACHE, FW_AF_TICK, FW_LV_METERING, FW_IS_OLD_LENS,
            FW_F_CTOR, FW_F_DTOR, FW_F_OPEN, FW_F_CLOSE, FW_F_READ, FW_F_WRITE, FW_F_SEEK,
            FW_RECMGR_INST, FW_PREPARE_AF, FW_START_AF, FW_STOP_AF,
            FW_INFO_POST, FW_RING_EVT, FW_MF_STATE_FSM, FW_APPLY_MF_ST,
            FW_MF_ASSIST_OK, FW_IS_MF, FW_RECMGR_POST, FW_GET_SETTINGS,
        }
        for a in self.fw_addrs:
            self.mu.mem_write(a, struct.pack('<I', 0xE12FFF1E))  # bx lr

        # Heap layout:
        # +0x0000: sl_svc struct (64 B)
        # +0x0100: svc trampolines (16 * 4 B)
        # +0x0200: settings_holder (16 B) -> ptr to settings (+0x0300)
        # +0x0300: settings struct (0x240 B: +0x1BC=focus_mode, +0x1C0=pre_af, +0x1F4=af_mf)
        # +0x0600: lens_info (32 B)
        # +0x0700: new_mf_info (32 B: +2=attached, +3=sw, +4=busy)
        # +0x0800: self_path ASCII string
        # +0x0900: rec_mgr singleton dummy
        self.svc_addr = HEAP_BASE + 0x0000
        self.svc_tramp = HEAP_BASE + 0x0100
        self.holder_addr = HEAP_BASE + 0x0200
        self.settings_addr = HEAP_BASE + 0x0300
        self.lens_info_addr = HEAP_BASE + 0x0600
        self.mf_info_addr = HEAP_BASE + 0x0700
        self.self_path_addr = HEAP_BASE + 0x0800
        self.recmgr_obj_addr = HEAP_BASE + 0x0900
        self.rec_ctrl_addr = 0xC358E1E8

        # Default guards & structs initialized
        self.w8(0xC3033FFC, 1)            # SysStatus guard = 1
        self.w32(0xC31AE3A8, 1)           # CinemaMode guard = 1
        self.w32(0xC31C01B0, 0)           # STILL by default
        self.w8(0xC32067E8, 1)            # AfMgr guard = 1
        self.w32(0xC3206704, 0)           # AfMgr cmode = 0
        self.w8(0xC358E250, 1)            # RecMgrLensCtrl guard = 1
        self.w32(self.rec_ctrl_addr + 0x04, self.lens_info_addr)
        self.w32(self.rec_ctrl_addr + 0x08, self.holder_addr)
        self.w32(self.rec_ctrl_addr + 0x30, 1)    # PowerOff / standby default
        self.w8(self.rec_ctrl_addr + 0x34 + 2, 1) # cached attached = 1
        self.w8(self.rec_ctrl_addr + 0x36, 1)     # attached = 1
        self.w8(self.rec_ctrl_addr + 0x45, 0)     # no lens error
        self.w32(self.rec_ctrl_addr + 0x48, 5)    # deferred target sentinel = NoChange
        self.w32(self.holder_addr + 0x04, self.settings_addr)
        self.mu.mem_write(self.self_path_addr, b'\\fpSup\\AlwaysDMF_v0.1.4.BIN\0')

        # Build sl_svc v5 table (no UI pack -> fallback mode)
        self.svc_version = 5
        self.claim_fail_at = None
        self.cave_fail = False
        self.claims: list[tuple[int, int]] = []
        self.publish_events: list[tuple[str, int]] = []
        self.page_rows: list[int] = []
        self.refreshed_rows: list[int] = []
        self._build_svc_table()

        # Runtime mock state
        self.tick = 1000
        self.is_mf = 0
        self.is_old_lens = 0
        self.mf_assist_ok = 1
        self.lv_meter_ret = 0x1234
        self.ring_evt_ret = 0
        self.info_post_ret = 0
        self.recmgr_inst_ok = True
        self.recmgr_post_ok = 1
        self.prepare_af_ok = 1
        self.apply_mf_st_defer = False
        self.on_recmgr_post = None
        self.on_ring_evt = None
        self.on_stop_af = None
        self.on_mf_state_fsm = None
        self.calls: list[tuple] = []
        self.posted_msgs: list[bytes] = []

        # Virtual file store for self-writeback & ALWAYSDMF.LOG
        self.files: dict[str, bytearray] = {
            '\\fpSup\\AlwaysDMF_v0.1.4.BIN': bytearray(self.sup_bytes),
        }
        self.file_is_ok = True
        self._open_file: tuple[str, int] | None = None

        self.mu.hook_add(UC_HOOK_CODE, self._on_code)

    def _build_svc_table(self):
        # sl_svc layout (sloader4.h):
        # +0x00 version, +0x04 n_rows?, +0x08 claim, +0x0C ?, +0x10 ?, +0x14 cave,
        # +0x18 publish, +0x1C page_add, +0x20 page_refresh, +0x24 self_path,
        # +0x28 file_is, +0x2C uncached, +0x30 page_count, +0x34 page_row
        # Verify exact offsets from sloader4.h? Let's match exact Loader v4 struct!
        # Wait: let's parse sloader4.h offsets directly so there is zero guesswork.
        self.svc_slots: dict[int, str] = {}
        offs = _sloader4_svc_offsets()
        self.w32(self.svc_addr + 0, self.svc_version)
        idx = 0
        for name in ('claim', 'cave_alloc', 'publish', 'log', 'self',
                     'uncached', 'self_path', 'file_is',
                     'page_add', 'page_refresh', 'page_count', 'page_row',
                     'file_read', 'borrow', 'ui_go'):
            assert name in offs, f'missing sl_svc field {name}'
            taddr = self.svc_tramp + idx * 4
            self.mu.mem_write(taddr, struct.pack('<I', 0xE12FFF1E))
            self.w32(self.svc_addr + offs[name], taddr)
            self.svc_slots[taddr] = name
            idx += 1

    def w32(self, a: int, v: int):
        self.mu.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def r32(self, a: int) -> int:
        return struct.unpack('<I', self.mu.mem_read(a, 4))[0]

    def w8(self, a: int, v: int):
        self.mu.mem_write(a, bytes([v & 0xFF]))

    def r8(self, a: int) -> int:
        return self.mu.mem_read(a, 1)[0]

    @property
    def state_addr(self) -> int:
        return BLOCK_BASE + SUP_INFO['state_block_off']

    @property
    def cfg_addr(self) -> int:
        return BLOCK_BASE + SUP_INFO['cfg_file_off']

    def r_state(self, off: int) -> int:
        return self.r32(self.state_addr + off)

    def w_state(self, off: int, v: int):
        self.w32(self.state_addr + off, v)

    def _on_code(self, uc: Uc, addr: int, size: int, _user):
        # Check svc calls
        if addr in self.svc_slots:
            name = self.svc_slots[addr]
            r0 = uc.reg_read(UC_ARM_REG_R0)
            r1 = uc.reg_read(UC_ARM_REG_R1)
            r2 = uc.reg_read(UC_ARM_REG_R2)
            r3 = uc.reg_read(UC_ARM_REG_R3)
            sp = uc.reg_read(UC_ARM_REG_SP)
            assert sp % 8 == 0, f'svc->{name} called with unaligned SP {sp:#x}'
            if name == 'claim':
                self.claims.append((r1, r2))
                if self.claim_fail_at == r1:
                    uc.reg_write(UC_ARM_REG_R0, 1)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'cave_alloc':
                uc.reg_write(UC_ARM_REG_R0, 0 if self.cave_fail else CAVE_BASE)
            elif name == 'log':
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'self':
                uc.reg_write(UC_ARM_REG_R0, self.self_path_addr)
            elif name == 'file_read':
                uc.reg_write(UC_ARM_REG_R0, -5 & 0xFFFFFFFF)  # SL_IO
            elif name == 'borrow':
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'ui_go':
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'publish':
                # Snapshot whether any ROM site has been patched yet
                patched = sum(
                    1 for _n, (sa, orig, _k) in B.SITES.items()
                    if self.r32(sa) != orig
                )
                self.publish_events.append(('publish', patched))
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'page_add':
                idx = len(self.page_rows)
                self.page_rows.append(r1)
                uc.reg_write(UC_ARM_REG_R0, idx)
            elif name == 'page_refresh':
                self.refreshed_rows.append(r1)
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif name == 'self_path':
                uc.reg_write(UC_ARM_REG_R0, self.self_path_addr)
            elif name == 'file_is':
                uc.reg_write(UC_ARM_REG_R0, 0 if self.file_is_ok else 1)
            elif name == 'uncached':
                uc.reg_write(UC_ARM_REG_R0, r1)  # identity in emulator
            elif name == 'page_count':
                uc.reg_write(UC_ARM_REG_R0, len(self.page_rows))
            elif name == 'page_row':
                uc.reg_write(UC_ARM_REG_R0, self.page_rows[r1] if r1 < len(self.page_rows) else 0)
            return

        if addr not in self.fw_addrs:
            return

        sp = uc.reg_read(UC_ARM_REG_SP)
        assert sp % 8 == 0, f'FW 0x{addr:08X} called with unaligned SP {sp:#x}'
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r3 = uc.reg_read(UC_ARM_REG_R3)

        if addr == FW_MEMSET:
            uc.mem_write(r0, bytes([r1 & 0xFF]) * r2)
            uc.reg_write(UC_ARM_REG_R0, r0)
        elif addr == FW_DCACHE:
            pass
        elif addr == FW_AF_TICK:
            uc.reg_write(UC_ARM_REG_R0, self.tick & 0xFFFFFFFF)
        elif addr == FW_LV_METERING:
            self.calls.append(('LV_METERING', r0))
            uc.reg_write(UC_ARM_REG_R0, self.lv_meter_ret)
        elif addr == FW_IS_OLD_LENS:
            uc.reg_write(UC_ARM_REG_R0, self.is_old_lens)
        elif addr == FW_MF_ASSIST_OK:
            uc.reg_write(UC_ARM_REG_R0, self.mf_assist_ok)
        elif addr == FW_IS_MF:
            uc.reg_write(UC_ARM_REG_R0, self.is_mf)
        elif addr == FW_GET_SETTINGS:
            uc.reg_write(UC_ARM_REG_R0, self.r32(r0 + 4) if r0 else 0)
        elif addr == FW_PREPARE_AF:
            self.calls.append(('PREPARE_AF', r0, r1, r2))
            uc.reg_write(UC_ARM_REG_R0, self.prepare_af_ok)
        elif addr == FW_START_AF:
            self.calls.append(('START_AF', r0, r1, r2, r3))
            if r0:
                self.w32(r0 + 0x14, r1)
            if r1 == 2:
                self.w32(0xC3206704, 2)
            uc.reg_write(UC_ARM_REG_R0, 1)
        elif addr == FW_STOP_AF:
            if self.on_stop_af is not None:
                self.on_stop_af(self, r0, r1, r2)
            self.calls.append(('STOP_AF', r0, r1, r2))
            if r0:
                self.w32(r0 + 0x14, 0)
            self.w32(0xC3206704, 0)
            uc.reg_write(UC_ARM_REG_R0, 1)
        elif addr == FW_RING_EVT:
            self.calls.append(('RING_EVT', r0, r1, r2, r3))
            if self.on_ring_evt is not None:
                self.on_ring_evt(self, r0, r1, r2, r3)
            uc.reg_write(UC_ARM_REG_R0, self.ring_evt_ret)
        elif addr == FW_INFO_POST:
            self.calls.append(('INFO_POST', r0, r1, r2))
            uc.reg_write(UC_ARM_REG_R0, self.info_post_ret)
        elif addr == FW_APPLY_MF_ST:
            self.calls.append(('APPLY_MF_ST', r0, r1))
            if r0 and r1 != 5 and not self.apply_mf_st_defer:
                self.w32(r0 + 0x30, r1)
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == FW_MF_STATE_FSM:
            self.calls.append(('MF_STATE_FSM', r0, r1))
            if self.on_mf_state_fsm is not None:
                self.on_mf_state_fsm(self, r0, r1)
            # Mirror real 0xC039B7B0 key side effects
            if r1 == 1:
                self.w8(0xC30338D1, 1)
                if r0:
                    self.w32(r0 + 0x30, 3)
            elif r1 == 0:
                self.w8(0xC30338D1, 0)
                if r0:
                    self.w32(r0 + 0x30, 0 if self.is_mf else 1)
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == FW_RECMGR_INST:
            uc.reg_write(UC_ARM_REG_R0, self.recmgr_obj_addr if self.recmgr_inst_ok else 0)
        elif addr == FW_RECMGR_POST:
            msg = bytes(uc.mem_read(r1, 0x168))
            if self.on_recmgr_post is not None:
                self.on_recmgr_post(self)
            self.calls.append(('RECMGR_POST', r0, len(msg), self.recmgr_post_ok))
            if self.recmgr_post_ok:
                self.posted_msgs.append(msg)
            uc.reg_write(UC_ARM_REG_R0, 1 if self.recmgr_post_ok else 0)
        elif addr == FW_F_CTOR:
            uc.reg_write(UC_ARM_REG_R0, r0)
        elif addr == FW_F_DTOR:
            self._open_file = None
            uc.reg_write(UC_ARM_REG_R0, r0)
        elif addr == FW_F_OPEN:
            raw = bytes(uc.mem_read(r1, 64))
            path = raw.split(b'\0', 1)[0].decode('ascii', 'ignore')
            if path not in self.files:
                self.files[path] = bytearray()
            self._open_file = (path, 0)
            uc.reg_write(UC_ARM_REG_R0, 1)
        elif addr == FW_F_SEEK:
            if self._open_file is not None:
                self._open_file = (self._open_file[0], r1)
                uc.reg_write(UC_ARM_REG_R0, 1)
            else:
                uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == FW_F_WRITE:
            if self._open_file is not None:
                path, pos = self._open_file
                data = bytes(uc.mem_read(r1, r2))
                buf = self.files[path]
                if pos + len(data) > len(buf):
                    buf.extend(b'\0' * (pos + len(data) - len(buf)))
                buf[pos:pos + len(data)] = data
                self._open_file = (path, pos + len(data))
                uc.reg_write(UC_ARM_REG_R0, 1)
            else:
                uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == FW_F_READ:
            if self._open_file is not None:
                path, pos = self._open_file
                buf = self.files[path]
                chunk = bytes(buf[pos:pos + r2])
                uc.mem_write(r1, chunk)
                if r3:
                    self.w32(r3, len(chunk))
                self._open_file = (path, pos + len(chunk))
                uc.reg_write(UC_ARM_REG_R0, 1)
            else:
                uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == FW_F_CLOSE:
            self._open_file = None
            uc.reg_write(UC_ARM_REG_R0, 1)

    def call(self, pc: int, args: tuple[int, ...] = (), *, sp_mod8: int = 0) -> int:
        sp0 = STACK_BASE + STACK_SIZE - 0x200 - sp_mod8
        saved_in = {
            UC_ARM_REG_R4: 0x44440004,
            UC_ARM_REG_R5: 0x55550005,
            UC_ARM_REG_R6: 0x66660006,
            UC_ARM_REG_R7: 0x77770007,
            UC_ARM_REG_R8: 0x88880008,
            UC_ARM_REG_R9: 0x99990009,
            UC_ARM_REG_R10: 0xAAAA000A,
            UC_ARM_REG_R11: 0xBBBB000B,
        }
        for reg, val in saved_in.items():
            self.mu.reg_write(reg, val)
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.mu.reg_write(reg, val & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_SP, sp0)
        self.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
        self.mu.emu_start(pc, SENTINEL, count=200000)
        assert self.mu.reg_read(UC_ARM_REG_PC) == SENTINEL, 'did not reach SENTINEL'
        assert self.mu.reg_read(UC_ARM_REG_SP) == sp0, f'SP corrupted: {self.mu.reg_read(UC_ARM_REG_SP):#x} != {sp0:#x}'
        for reg, val in saved_in.items():
            got = self.mu.reg_read(reg)
            assert got == val, f'callee-saved reg {reg} clobbered: {got:#x} != {val:#x}'
        return self.mu.reg_read(UC_ARM_REG_R0)

    def run_entry(self) -> int:
        return self.call(BLOCK_BASE + B.B4.SL4_HEADER_LEN, (BLOCK_BASE, self.svc_addr))

    def stub_addr(self, name: str) -> int:
        return BLOCK_BASE + B.B4.SL4_HEADER_LEN + SUP_INFO['stubs'][name]

    def set_scene(self, *, is_cine: int = 0, focus_mode: int = 0, pre_af: int = 0,
                  face_det: int = 0, stock_afmf: int = 0, afmgr_cmode: int = 0,
                  rec: int = 0, s1_busy: int = 0):
        self.w32(0xC31C01B0, is_cine)
        self.w32(self.settings_addr + 0xE8, face_det)    # Face/Eye detection (0/1/2)
        self.w8(self.settings_addr + 0x1C0, pre_af)      # Pre-AF / CINE Constant AF (0/1)
        self.w32(self.settings_addr + 0x1BC, focus_mode) # 0=AF-S, 1=AF-C, 2=MF
        self.w8(self.settings_addr + 0x1F4, stock_afmf)
        self.w32(0xC3206704, afmgr_cmode)
        self.w8(0xC30338D0, rec)
        self.w8(0xC30338EA, s1_busy)

    def set_mf_info(self, *, attached: int = 1, sw: int = 0, busy: int = 0, old_busy: int = 0):
        self.mu.mem_write(self.mf_info_addr, bytes(20))
        self.w8(self.mf_info_addr + 2, attached)
        self.w8(self.mf_info_addr + 3, sw)
        self.w8(self.mf_info_addr + 4, busy)
        self.w8(self.rec_ctrl_addr + 0x38, old_busy)


def _sloader4_svc_offsets() -> dict[str, int]:
    """Read exact struct sl_svc field offsets from fpSup/loader-v4/sloader4.h."""
    hdr = B.V4 / 'sloader4.h'
    text = hdr.read_text()
    import re
    m = re.search(r'struct\s+sl_svc\s*\{(.*?)\};', text, re.S)
    assert m is not None, 'struct sl_svc not found'
    body = re.sub(r'/\*.*?\*/', '', m.group(1), flags=re.S)
    body = re.sub(r'//[^\n]*', '', body)
    offs = {}
    pos = 0
    for stmt in body.split(';'):
        stmt = stmt.strip()
        if not stmt:
            continue
        mf = re.search(r'\(\*\s*(\w+)\s*\)', stmt)
        if mf:
            offs[mf.group(1)] = pos
            pos += 4
        else:
            mp = re.search(r'(\w+)\s*$', stmt)
            if mp:
                offs[mp.group(1)] = pos
                pos += 4
    assert offs['claim'] == 8 and offs['cave_alloc'] == 20 and offs['publish'] == 24
    assert offs['uncached'] == 44 and offs['self_path'] == 48 and offs['file_is'] == 52
    assert offs['page_add'] == 64 and offs['ui_go'] == 100
    return offs


class AlwaysDmfTests(unittest.TestCase):
    def test_01_static_binary_and_ui_repro(self):
        sup2, info2 = B.build()
        self.assertEqual(sup2, SUP_BYTES)
        self.assertEqual(info2['sha256'], SUP_INFO['sha256'])
        self.assertEqual(SUP_BYTES[:4], b'FSB4')
        self.assertEqual(SUP_BYTES[20:24], b'ADMF')
        cfg = SUP_BYTES[0x38:0x58]
        magic, ver = struct.unpack_from('<II', cfg, 0)
        self.assertEqual((magic, ver, cfg[8], cfg[9], cfg[10]), (0x464D4441, 1, 0, 0, 1))
        self.assertEqual(struct.unpack_from('<I', cfg, 28)[0], 0xB5E208D3)
        self.assertEqual(UI_BYTES[:4], b'FT4S')
        self.assertGreater(SUP_INFO['scanned_peer_bins'], 150)

    def test_02_entry_install_dual_publish_and_reject(self):
        h = Harness()
        rc = h.run_entry()
        self.assertEqual(rc, 0)  # SL_KEEP
        self.assertEqual(h.r_state(S_INIT_DONE), 1)
        self.assertEqual(len(h.claims), 7)
        # Dual publish: first after veneers (0 ROM sites patched), second after all 7 sites patched!
        self.assertEqual(h.publish_events, [('publish', 0), ('publish', 7)])
        for name, (addr, orig, _k) in B.SITES.items():
            word = h.r32(addr)
            self.assertNotEqual(word, orig, f'{name} not patched')
            self.assertEqual(word >> 24, 0xEB, f'{name} not ARM BL')
        self.assertEqual(len(h.page_rows), 4)  # fallback registered 4 Home rows

        # Reject when svc == NULL or claim fails or cave fails
        h2 = Harness()
        self.assertEqual(h2.call(BLOCK_BASE + 0x30, (BLOCK_BASE, 0)), 1)
        h3 = Harness()
        h3.claim_fail_at = 0xC039BA58
        self.assertEqual(h3.run_entry(), 1)
        h4 = Harness()
        h4.cave_fail = True
        self.assertEqual(h4.run_entry(), 1)

    def test_03_corrupted_cfg_resets_to_defaults(self):
        bad = bytearray(SUP_BYTES)
        bad[0x38 + 8] = 1
        bad[0x38 + 28] ^= 0xFF  # break checksum
        h = Harness(bytes(bad))
        self.assertEqual(h.run_entry(), 0)
        self.assertEqual(h.r_state(S_AFS_RING), 0)
        self.assertEqual(h.r_state(S_AFC_RING), 0)
        self.assertEqual(h.r_state(S_AFC_RET_TICKS), 90)
        self.assertEqual(h.r32(h.cfg_addr + 28), 0xB5E208D3)

    def test_04_off_mode_pure_passthrough_sp_mod8_4(self):
        h = Harness()
        h.run_entry()
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        # Invoke all 5 stubs with incoming SP % 8 == 4
        self.assertEqual(h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4), 0)
        self.assertEqual(h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4), 0)
        self.assertEqual(h.call(h.stub_addr('FSM_CFG'), (h.holder_addr,), sp_mod8=4), h.settings_addr)
        self.assertEqual(h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4), 0)
        self.assertEqual(h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4), h.lv_meter_ret)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 1)
        self.assertEqual(h.r_state(S_CNT_AFS_PROMO), 0)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 0)
        self.assertEqual(h.r_state(S_CNT_FSM_OVR), 0)

    def test_05_afs_standby_promote_s1_cycle_and_assist(self):
        h = Harness()
        h.run_entry()
        h.w_state(S_AFS_RING, 1)
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)

        # 1. Standby return (target=1) -> promoted to 3 (MfDrive), zero latency
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1))
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)
        self.assertEqual(h.r_state(S_CNT_AFS_PROMO), 1)

        # 2. User turns ring in AF-S standby (state==3, [0xC30338D1]==0) -> sets [+0x85]=1
        #    and returns 0 so 0xC039B194 does NOT post cmd=0x14 (S1-not-held ReturnThr killer!).
        h.calls.clear()
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r8(0xC30338D1), 1)
        self.assertEqual(h.r_state(S_CNT_AFS_AST), 1)

        # 3. FSM_CFG returns synthetic AF+MF=1 ptr without mutating real settings RAM!
        cfg_ret = h.call(h.stub_addr('FSM_CFG'), (h.holder_addr,))
        self.assertNotEqual(cfg_ret, h.settings_addr)
        self.assertEqual(h.r8(cfg_ret + 0x1F4), 1)
        self.assertEqual(h.r8(h.settings_addr + 0x1F4), 0)

        # 4. S1Start (target=2) passes straight through -> PowerOff (2) for AF scan
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 2))
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 2)

        # 5. CINE with Constant AF OFF is also AF-S scene -> promoted to 3!
        h.set_scene(is_cine=1, focus_mode=0, pre_af=0, stock_afmf=0, afmgr_cmode=0)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1))
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)

        # 6. CINE with Constant AF ON -> NOT promoted (keeps RingDetect=1)
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, stock_afmf=0, afmgr_cmode=2)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1))
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 1)

    def test_06_afs_first_touch_before_s1_and_old_lens_skip(self):
        h = Harness()
        h.run_entry()
        h.w_state(S_AFS_RING, 1)
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)  # still in RingDetect right after menu enable
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertIn(('APPLY_MF_ST', h.rec_ctrl_addr, 3), h.calls)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)

        # Old lens -> pure passthrough
        h.calls.clear()
        h.is_old_lens = 1
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 1)
        self.assertEqual(h.r_state(S_CNT_OLD_SKIP), 1)
        self.assertEqual(h.call(h.stub_addr('FSM_CFG'), (h.holder_addr,)), h.settings_addr)

    def test_07_afc_full_takeover_return_and_wraparound(self):
        h = Harness()
        h.run_entry()
        h.w_state(S_AFC_RING, 1)
        h.w_state(S_AFC_RET_TICKS, 90)  # 1.5s
        # CINE Constant AF + recording active!
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, stock_afmf=0, afmgr_cmode=2, rec=1)
        h.w32(h.rec_ctrl_addr + 0x30, 1)  # RingDetect
        h.tick = 0xFFFFFFC0               # test 32-bit wraparound across deadline!

        # 1. User turns ring (busy=1) -> 1->3 via APPLY_MF_ST then MF_STATE_FSM(1)
        # During movie recording (rec=1), assist popup MUST NOT return 1!
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)
        self.assertEqual(h.r8(0xC30338D1), 1)
        self.assertEqual(h.r_state(S_AFC_OWNED), 1)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 1)
        self.assertEqual(h.r_state(S_CNT_REC_TAKE), 1)

        # 2. User stops turning ring (old_busy=1 -> new_busy=0) -> arms deadline
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=1)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 1)
        expected_dl = (0xFFFFFFC0 + 90) & 0xFFFFFFFF  # 0x0000001A (wrapped!)
        self.assertEqual(h.r_state(S_REL_DEADLINE), expected_dl)
        self.assertEqual(h.r_state(S_CNT_ARM), 1)

        # 3. Heartbeat before deadline (even after 0xFFFFFFFF wrap!) -> does NOT fire
        h.tick = 0xFFFFFFF0
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,))
        h.tick = 0x00000019
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,))
        self.assertEqual(h.r_state(S_REL_PENDING), 1)
        self.assertEqual(len(h.posted_msgs), 0)

        # 4. User resumes turning ring mid-countdown -> cancels deadline!
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertEqual(h.r_state(S_CNT_RE_TURN), 1)

        # 5. User stops again -> re-arms at tick 0x00000020 + 90 = 0x7A
        h.tick = 0x00000020
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=1)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 1)

        # 6. Heartbeat at tick 0x7A -> fires cmd=0x31 wakeup ONCE!
        h.tick = 0x00000020 + 90
        h.w8(h.rec_ctrl_addr + 0x38, 1)  # even if stale cached busy==1, msg MUST force 0!
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,))
        self.assertEqual(h.r_state(S_REL_PENDING), 2)
        self.assertEqual(h.r_state(S_CNT_HB_FIRE), 1)
        self.assertEqual(len(h.posted_msgs), 1)
        msg = h.posted_msgs[0]
        self.assertEqual(struct.unpack_from('<I', msg, 4)[0], 0x31)
        self.assertEqual(struct.unpack_from('<I', msg, 0xC)[0], 1)
        self.assertEqual(msg[0xC8 + 2], 1)  # attached copied
        self.assertEqual(msg[0xC8 + 4], 0)  # busy forced to 0!

        # 7. Next heartbeat tick while pending==2 does NOT double-post
        h.tick += 1
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,))
        self.assertEqual(len(h.posted_msgs), 1)

        # 8. RecMgr consumes cmd=0x31 -> INFO_POST calls MF_STATE_FSM(r4, 0) to resume CAF!
        h.calls.clear()
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 1)
        self.assertEqual(h.r8(0xC30338D1), 0)
        self.assertEqual(h.r_state(S_AFC_OWNED), 0)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertEqual(h.r_state(S_CNT_AFC_RET), 1)
        self.assertEqual(h.r_state(S_CNT_REC_RET), 1)

    def test_08_external_interrupts_cancel_countdown_and_fsm_scene_isolation(self):
        h = Harness()
        h.run_entry()
        h.w_state(S_AFC_RING, 1)
        h.set_scene(is_cine=0, focus_mode=1, pre_af=0, stock_afmf=0)  # STILL AF-C

        # Takeover + arm
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr))
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=1)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr))
        self.assertEqual(h.r_state(S_REL_PENDING), 1)

        # S1Start (target=2 via APPLY_ST) cancels countdown immediately!
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 2))
        self.assertEqual(h.r_state(S_AFC_OWNED), 0)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertEqual(h.r_state(S_CNT_EXT_CXL), 1)

        # Lens detach cancels countdown immediately
        h.w_state(S_AFC_OWNED, 1)
        h.w_state(S_REL_PENDING, 1)
        h.set_mf_info(attached=0, sw=0, busy=0, old_busy=0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr))
        self.assertEqual(h.r_state(S_AFC_OWNED), 0)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertEqual(h.r_state(S_CNT_EXT_CXL), 2)

        # Scene isolation in FSM_CFG: afc_ring=1, afs_ring=0 in STILL AF-S (state==1) -> NO override!
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        self.assertEqual(h.call(h.stub_addr('FSM_CFG'), (h.holder_addr,)), h.settings_addr)

        # Even if both switches turned Off while still in state 3 -> FSM_CFG overrides so exit succeeds!
        h.w_state(S_AFC_RING, 0)
        h.w_state(S_AFS_RING, 0)
        h.w32(h.rec_ctrl_addr + 0x30, 3)
        ret = h.call(h.stub_addr('FSM_CFG'), (h.holder_addr,))
        self.assertEqual(h.r8(ret + 0x1F4), 1)

    def test_09_fallback_ui_persistence_and_log_dump_busy_guard(self):
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        self.assertEqual(len(h.page_rows), 4)

        # Parse sl_row offsets from sloader4.h (kind, n_choices, title, value, get, set, choices, open, arg)
        row0 = h.page_rows[0]  # DMF AF-S toggle
        row1 = h.page_rows[1]  # DMF AF-C toggle
        row2 = h.page_rows[2]  # DMF Ret list (1.0s / 1.5s / 2.0s)
        row3 = h.page_rows[3]  # DMF Log action

        # Inspect struct sl_row layout dynamically
        row_offs = _sloader4_row_offsets()
        set0 = h.r32(row0 + row_offs['set'])
        arg0 = h.r32(row0 + row_offs['arg'])
        set1 = h.r32(row1 + row_offs['set'])
        set2 = h.r32(row2 + row_offs['set'])
        open3 = h.r32(row3 + row_offs['open'])

        # Toggle AF-S On, AF-C On, Return = 2.0s (idx 2 -> 120 ticks)
        self.assertEqual(h.call(set0, (arg0, 1)), 0)
        self.assertEqual(h.call(set1, (arg0, 1)), 0)
        self.assertEqual(h.call(set2, (arg0, 2)), 0)
        self.assertEqual(h.r_state(S_AFS_RING), 1)
        self.assertEqual(h.r_state(S_AFC_RING), 1)
        self.assertEqual(h.r_state(S_AFC_RET_TICKS), 120)

        # Verify persisted 32B config in virtual .BIN file at 0x38
        persisted = bytes(h.files['\\fpSup\\AlwaysDMF_v0.1.4.BIN'][0x38:0x58])
        self.assertEqual((persisted[8], persisted[9], persisted[10]), (1, 1, 2))
        self.assertEqual(struct.unpack_from('<I', persisted, 28)[0], B.dmf_cfg_checksum(persisted))

        # Dump ALWAYSDMF.LOG while idle -> 2048 B written cleanly!
        h.w_state(S_CNT_AFC_TAKE, 7)
        h.w_state(S_CNT_AFC_RET, 6)
        self.assertEqual(h.call(open3, (arg0,)), 0)
        self.assertEqual(h.r_state(S_DUMPS), 1)
        log = bytes(h.files['\\fpSup\\ALWAYSDMF.LOG'])
        self.assertEqual(len(log), 2048)
        log_txt = log.decode('ascii')
        self.assertIn('# ALWAYSDMF v0.1.4 afs=1 afc=1 ret=120', log_txt)
        self.assertIn('AFC  take=7 arm=0 ret=6 re=0 hb=0', log_txt)

        # Dump while MovieRecording==1 -> safely refused!
        h.w8(0xC30338D0, 1)
        self.assertEqual(h.call(open3, (arg0,)), 1)
        self.assertEqual(h.r_state(S_DUMP_FAILS), 1)

    def test_10_rom_bl_site_through_cave_veneers_end_to_end(self):
        """Execute all 5 patched ROM BL instructions -> cave veneers -> stubs -> return."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFS_RING, 1)
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)

        def call_rom_bl(site_addr: int, args: tuple[int, ...], sp_mod8: int = 4) -> int:
            sp0 = STACK_BASE + STACK_SIZE - 0x200 - sp_mod8
            for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
                h.mu.reg_write(reg, val & 0xFFFFFFFF)
            h.mu.reg_write(UC_ARM_REG_SP, sp0)
            h.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
            h.mu.emu_start(site_addr, site_addr + 4, count=200000)
            self.assertEqual(h.mu.reg_read(UC_ARM_REG_PC), site_addr + 4)
            self.assertEqual(h.mu.reg_read(UC_ARM_REG_SP), sp0)
            return h.mu.reg_read(UC_ARM_REG_R0)

        # 1. APPLY_ST at 0xC039BA58 promotes target 1 -> 3 via cave veneer
        self.assertEqual(call_rom_bl(0xC039BA58, (h.rec_ctrl_addr, 1)), 0)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)

        # 2. RING_EVT at 0xC039B070 sets [+0x85]=1 & returns 0 (suppressing cmd=0x14!)
        self.assertEqual(call_rom_bl(0xC039B070, (h.rec_ctrl_addr, 1, 0, h.mf_info_addr)), 0)
        self.assertEqual(h.r8(0xC30338D1), 1)

        # 3. INFO_POST at 0xC039B0C4 runs cleanly via cave veneer
        self.assertEqual(call_rom_bl(0xC039B0C4, (h.rec_ctrl_addr, 1, h.mf_info_addr)), 0)

        # 4. FSM_CFG at 0xC039B7C4 returns synthetic AF+MF=1 ptr via cave veneer
        cfg_ret = call_rom_bl(0xC039B7C4, (h.holder_addr,))
        self.assertEqual(h.r8(cfg_ret + 0x1F4), 1)

        # 5. HEARTBEAT at 0xC0219D2C returns LV_METERING result via cave veneer
        self.assertEqual(call_rom_bl(0xC0219D2C, (0xC2F17DD0,), sp_mod8=0), h.lv_meter_ret)

    def test_11_state_offsets_and_abi_match(self):
        """Verify dmf.S S_* .equ offsets match dmf_abi.h struct dmf_state 1:1."""
        import re
        abi = B.ABI_H.read_text()
        asm = B.SRC.read_text()
        m = re.search(r'struct\s+dmf_state\s*\{(.*?)\};', abi, re.S)
        self.assertIsNotNone(m)
        body = re.sub(r'/\*.*?\*/', '', m.group(1), flags=re.S)
        fields = [ln.strip() for ln in body.splitlines() if ln.strip().startswith('uint32_t')]
        asm_equs = dict(re.findall(r'\.equ\s+(S_\w+)\s*,\s*(0x[0-9A-Fa-f]+|\d+)', asm))
        self.assertEqual(len(asm_equs), 30)
        for idx, (sym, off_str) in enumerate(asm_equs.items()):
            self.assertEqual(int(off_str, 0), idx * 4, f'{sym} offset mismatch')
        # First 30 uint32_t fields precede `reserved[2]`
        self.assertEqual(len(fields), 31)
        self.assertIn('reserved[2]', fields[-1])

    def test_12_heartbeat_post_queue_full_retries_and_respects_concurrent_cancel(self):
        """MEDIUM #1: 0xC03A9558 returning 0 (lack RecFunc) must re-arm unless cancelled."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)
        h.w_state(S_AFC_OWNED, 1)
        h.w_state(S_REL_PENDING, 1)
        h.w_state(S_REL_DEADLINE, 1000)
        h.tick = 1000

        # 1. Queue full -> returns 0 -> re-arms back to DMF_REL_ARMED (1), no fire count
        h.recmgr_post_ok = 0
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 1)
        self.assertEqual(h.r_state(S_CNT_HB_FIRE), 0)
        self.assertEqual(len(h.posted_msgs), 0)

        # 2. RecMgr singleton NULL -> returns 0 -> stays armed for retry
        h.recmgr_inst_ok = False
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 1)
        self.assertEqual(h.r_state(S_CNT_HB_FIRE), 0)

        # 3. Next frame queue has room -> succeeds (returns 1) -> transitions to 2!
        h.recmgr_inst_ok = True
        h.recmgr_post_ok = 1
        h.tick = 1001
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 2)
        self.assertEqual(h.r_state(S_CNT_HB_FIRE), 1)
        self.assertEqual(len(h.posted_msgs), 1)

        # 4. Concurrent cancel during failed post must NOT resurrect DMF_REL_ARMED!
        h.w_state(S_AFC_OWNED, 1)
        h.w_state(S_REL_PENDING, 1)
        h.recmgr_post_ok = 0
        h.on_recmgr_post = lambda env: env.w_state(S_REL_PENDING, 0)  # user re-turned ring
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)

        h.w_state(S_AFC_OWNED, 1)
        h.w_state(S_REL_PENDING, 1)
        h.on_recmgr_post = lambda env: env.w_state(S_AFC_OWNED, 0)  # S1/detach cancelled
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_REL_PENDING), 2)  # did NOT re-arm to 1

    def test_13_ring_evt_apply_mf_st_deferred_skips_takeover_and_retries(self):
        """MEDIUM #2: 0xC039BAC0 deferred by 0xC035FF28() must not claim afc_owned or call event=1."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)
        h.set_scene(is_cine=0, focus_mode=1, pre_af=0, stock_afmf=0)  # STILL AF-C
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)

        # 1. AF-C deferred: [r5+0x30] stays 1 -> must abort before afc_owned=1 & MF_STATE_FSM(1)
        h.apply_mf_st_defer = True
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertIn(('APPLY_MF_ST', h.rec_ctrl_addr, 3), h.calls)
        self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r_state(S_AFC_OWNED), 0)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 0)
        self.assertEqual(h.r8(0xC30338D1), 0)

        # 2. Next ring packet after transition clears -> succeeds cleanly (r0==0, no cmd=0x14)!
        h.calls.clear()
        h.apply_mf_st_defer = False
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)
        self.assertEqual(h.r_state(S_AFC_OWNED), 1)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 1)
        self.assertEqual(h.r8(0xC30338D1), 1)

        # 3. AF-S first-touch promote deferred -> skips event=1, retries next turn
        h.calls.clear()
        h.w_state(S_AFS_RING, 1)
        h.w_state(S_AFC_OWNED, 0)
        h.w8(0xC30338D1, 0)
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, stock_afmf=0)  # STILL AF-S
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.apply_mf_st_defer = True
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r_state(S_CNT_AFS_PROMO), 0)
        self.assertEqual(h.r_state(S_CNT_AFS_AST), 0)

        h.calls.clear()
        h.apply_mf_st_defer = False
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r_state(S_CNT_AFS_PROMO), 1)
        self.assertEqual(h.r_state(S_CNT_AFS_AST), 1)

    def test_14_info_post_return_gates_non_lv_and_capture_busy(self):
        """MEDIUM #3: ip_do_return must skip MF_STATE_FSM(0) when rec_st==0 or [0xC30338C8]!=0."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)

        def arm_posted():
            h.calls.clear()
            h.w32(h.rec_ctrl_addr + 0x30, 3)
            h.w8(0xC30338D1, 1)
            h.w_state(S_AFC_OWNED, 1)
            h.w_state(S_REL_PENDING, 2)

        # 1. Non-LV (rec_st == 0: menu / playback / power-off) -> clears flags, skips FSM(0)
        arm_posted()
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_AFC_OWNED), 0)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
        self.assertEqual(h.r_state(S_CNT_AFC_RET), 0)

        # 2. All 4 capture/saving busy bytes in 0xC30338C8..CB -> skips FSM(0)
        for val in (0x00000001, 0x00000100, 0x00010000, 0x01000000):
            arm_posted()
            h.w32(0xC30338C8, val)
            h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
            self.assertEqual(h.r_state(S_AFC_OWNED), 0)
            self.assertEqual(h.r_state(S_REL_PENDING), 0)
            self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
            self.assertEqual(h.r_state(S_CNT_AFC_RET), 0)
        h.w32(0xC30338C8, 0)

        # 3. SysStatus guard == 0 -> conservatively skips FSM(0)
        arm_posted()
        h.w8(0xC3033FFC, 0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
        h.w8(0xC3033FFC, 1)

        # 4. Active LV + idle 0xC30338C8 + CINE MovieRecording==1 -> MUST still return CAF!
        arm_posted()
        h.w8(0xC30338D0, 1)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
        self.assertEqual(h.r_state(S_CNT_AFC_RET), 1)
        self.assertEqual(h.r_state(S_CNT_REC_RET), 1)

    def test_15_afc_ringdetect_state2_promotion_and_takeover_cycle(self):
        """v0.1.4: true ROM state 1=PowerOff(cmd=2), 2=RingDetect(cmd=0), +0x1C0=CAF."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)
        h.w_state(S_AFS_RING, 0)

        # CINE Constant AF detected purely via [cfg+0x1C0]==1 (even when face_det==0 & AfMgr+0x222C==0!)
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, face_det=0, stock_afmf=0, afmgr_cmode=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)  # currently in PowerOff (1)

        # 1. APPLY_ST(target=1 PowerOff) promotes to 2 (RingDetect) so lens reports busy=1!
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 2)
        self.assertEqual(h.r_state(S_LAST_IS_CAF), 1)
        self.assertEqual(h.r_state(S_LAST_MF_STATE), 2)
        self.assertEqual(h.r_state(S_CNT_AFS_PROMO), 0)

        # 2. User turns ring in state 2 (RingDetect) -> directly invokes MF_STATE_FSM(1)
        #    and returns 0 (MUST NOT post cmd=0x14 which kills MfDrive when S1 not held!)
        h.calls.clear()
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertNotIn(('APPLY_MF_ST', h.rec_ctrl_addr, 3), h.calls)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)
        self.assertEqual(h.r_state(S_AFC_OWNED), 1)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 1)

        # 3. STILL Pre-AF ([cfg+0x1C0]==1 with focus_mode==0) also promotes 1 -> 2!
        h.set_scene(is_cine=0, focus_mode=0, pre_af=1, face_det=0, stock_afmf=0)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 2)

    def test_16_stock_afmf_on_coexistence_claims_afc_owned(self):
        """v0.1.4: even with stock AF+MF==On, pure preview turn bypasses stock F_RING_EVT & returns 0."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, stock_afmf=1, rec=0)
        h.w32(h.rec_ctrl_addr + 0x30, 2)  # RingDetect
        h.w32(h.rec_ctrl_addr + 0x14, 2)  # AfMgrContinuous running
        h.w8(0xC30338D1, 0)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)

        # Track ownership flag at the exact moment STOP_AF runs
        owned_at_stop = []
        h.on_stop_af = lambda env, _r0, _r1, _r2: owned_at_stop.append(env.r_state(S_AFC_OWNED))
        h.ring_evt_ret = 1  # would cause cmd=0x14 if stock F_RING_EVT ran!

        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertEqual([c for c in h.calls if c[0] == 'RING_EVT'], [])  # stock skipped!
        self.assertEqual(owned_at_stop, [1])  # claimed BEFORE F_STOP_AF!
        self.assertIn(('STOP_AF', h.rec_ctrl_addr, 0, 0), h.calls)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
        self.assertEqual(h.r_state(S_AFC_OWNED), 1)
        self.assertEqual(h.r_state(S_AFC_WAS_ACT), 1)
        self.assertEqual(h.r_state(S_CNT_AFC_TAKE), 1)

        # Follow-up ring packet while already owned & armed cancels countdown & returns 0
        h.calls.clear()
        h.w_state(S_REL_PENDING, 1)
        rc2 = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc2, 0)
        self.assertEqual(h.r_state(S_REL_PENDING), 0)
        self.assertEqual(h.r_state(S_CNT_RE_TURN), 1)
        self.assertEqual(h.calls, [])

    def test_17_menu_toggle_and_boot_need_sync_lifecycle(self):
        """Toggling AF-C/AF-S in menu or booting with persisted On syncs RecMgr once in LV."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        self.assertEqual(h.r_state(S_NEED_SYNC), 0)  # shipped defaults all Off

        # 1. Toggle AF-C Ring On via UI callback -> sets S_NEED_SYNC = 1
        row_offs = _sloader4_row_offsets()
        row1 = h.page_rows[1]
        set1 = h.r32(row1 + row_offs['set'])
        arg1 = h.r32(row1 + row_offs['arg'])
        self.assertEqual(h.call(set1, (arg1, 1)), 0)
        self.assertEqual(h.r_state(S_NEED_SYNC), 1)

        # 2. Heartbeat throttles sync to (tick & 0xF) == 0
        h.tick = 1001
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(len(h.posted_msgs), 0)
        self.assertEqual(h.r_state(S_NEED_SYNC), 1)

        # At tick 1008 (0x3F0, low nibble 0) -> posts cmd=0x31 with S_NEED_SYNC = 2
        h.tick = 0x3F0
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(len(h.posted_msgs), 1)
        self.assertEqual(h.r_state(S_NEED_SYNC), 2)
        self.assertEqual(h.r_state(S_CNT_HB_FIRE), 0)  # sync does not bump AF-C return count

        # 3. If RecMgr is still in menu (rec_st == 0), defer back to S_NEED_SYNC = 1!
        h.calls.clear()
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_NEED_SYNC), 1)
        self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)

        # 4. User exits menu to LV (rec_st == 1): next throttled tick posts & executes FSM(0)!
        h.tick = 0x400
        h.call(h.stub_addr('HEARTBEAT'), (0xC2F17DD0,), sp_mod8=4)
        self.assertEqual(h.r_state(S_NEED_SYNC), 2)
        h.calls.clear()
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(h.r_state(S_NEED_SYNC), 0)
        self.assertEqual(h.r_state(S_CNT_SYNC), 1)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)

        # 5. Booting with persisted afc_ring=1 automatically arms S_NEED_SYNC = 1
        persisted_bin = bytes(h.files['\\fpSup\\AlwaysDMF_v0.1.4.BIN'])
        h2 = Harness(persisted_bin)
        self.assertEqual(h2.run_entry(), 0)
        self.assertEqual(h2.r_state(S_AFC_RING), 1)
        self.assertEqual(h2.r_state(S_NEED_SYNC), 1)

    def test_18_af_continuous_event5_suppressed_while_afc_owned(self):
        """v0.1.2: Hooks 6 & 7 (0xC038A394 / 0xC0390178) suppress AfContinuous ev=5 while owned."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)

        def call_rom_bl(site_addr: int, args: tuple[int, ...], sp_mod8: int = 4) -> int:
            sp0 = STACK_BASE + STACK_SIZE - 0x200 - sp_mod8
            for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1), args):
                h.mu.reg_write(reg, val & 0xFFFFFFFF)
            h.mu.reg_write(UC_ARM_REG_SP, sp0)
            h.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
            h.mu.emu_start(site_addr, site_addr + 4, count=200000)
            self.assertEqual(h.mu.reg_read(UC_ARM_REG_PC), site_addr + 4)
            self.assertEqual(h.mu.reg_read(UC_ARM_REG_SP), sp0)
            return h.mu.reg_read(UC_ARM_REG_R0)

        # 1. When NOT owned (S_AFC_OWNED == 0), both sites pass through to MF_STATE_FSM(5)!
        h.calls.clear()
        call_rom_bl(0xC038A394, (h.rec_ctrl_addr, 5), sp_mod8=4)
        call_rom_bl(0xC0390178, (h.rec_ctrl_addr, 5), sp_mod8=0)
        self.assertEqual(h.calls.count(('MF_STATE_FSM', h.rec_ctrl_addr, 5)), 2)
        self.assertEqual(h.r_state(S_CNT_AF_SUPP), 0)

        # 2. While S_AFC_OWNED == 1, both sites suppress event=5 (lens stays in state 3!)
        h.calls.clear()
        h.w32(h.rec_ctrl_addr + 0x30, 3)
        h.w_state(S_AFC_OWNED, 1)
        call_rom_bl(0xC038A394, (h.rec_ctrl_addr, 5), sp_mod8=4)
        call_rom_bl(0xC0390178, (h.rec_ctrl_addr, 5), sp_mod8=0)
        self.assertEqual(h.calls.count(('MF_STATE_FSM', h.rec_ctrl_addr, 5)), 0)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)
        self.assertEqual(h.r_state(S_AFC_OWNED), 1)
        self.assertEqual(h.r_state(S_CNT_AF_SUPP), 2)

    def test_19_face_det_vs_constant_af_1c0_isolation(self):
        """v0.1.4 Bug #3: +0xE8 (Face/Eye) must NOT trigger AF-C; only +0x1C0 / +0x1BC==1."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFS_RING, 1)
        h.w_state(S_AFC_RING, 1)

        # 1. STILL AF-S + Face/Eye=2 + Pre-AF=0 -> AF-S (caf=0), promotes 1->3!
        h.set_scene(is_cine=0, focus_mode=0, pre_af=0, face_det=2, stock_afmf=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4)
        self.assertEqual(h.r_state(S_LAST_IS_CAF), 0)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)

        # 2. CINE + Face/Eye=2 + ConstantAF=0 + passive AfMgr+0x222C==2 -> AF-S (caf=0), promotes 1->3!
        h.set_scene(is_cine=1, focus_mode=0, pre_af=0, face_det=2, afmgr_cmode=2, stock_afmf=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4)
        self.assertEqual(h.r_state(S_LAST_IS_CAF), 0)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 3)

        # 3. CINE + Face/Eye=0 + ConstantAF=1 + AfMgr+0x222C==0 -> AF-C (caf=1), promotes 1->2!
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, face_det=0, afmgr_cmode=0, stock_afmf=0)
        h.w32(h.rec_ctrl_addr + 0x30, 1)
        h.call(h.stub_addr('APPLY_ST'), (h.rec_ctrl_addr, 1), sp_mod8=4)
        self.assertEqual(h.r_state(S_LAST_IS_CAF), 1)
        self.assertEqual(h.r32(h.rec_ctrl_addr + 0x30), 2)

    def test_20_afmgr_continuous_stop_on_takeover_and_restart_on_return(self):
        """v0.1.4 Bugs #1/#2/#5: F_STOP_AF on takeover, F_PREPARE_AF+F_START_AF on return."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFC_RING, 1)

        # Case A: stock AF+MF=Off, AfMgrContinuous active ([+0x14]==2), in THR (rec_st=1) and REC (rec_st=5)
        for rec_st, rec_flag in ((1, 0), (5, 1)):
            h.calls.clear()
            h.set_scene(is_cine=1, focus_mode=0, pre_af=1, stock_afmf=0, afmgr_cmode=2, rec=rec_flag)
            h.w32(h.rec_ctrl_addr + 0x30, 2)  # RingDetect
            h.w32(h.rec_ctrl_addr + 0x14, 2)  # AfMgrContinuous running
            h.w8(0xC30338D1, 0)
            h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)

            owned_at_stop = []
            h.on_stop_af = lambda env, _r0, _r1, _r2: owned_at_stop.append(env.r_state(S_AFC_OWNED))
            rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, rec_st, 0, h.mf_info_addr), sp_mod8=4)
            self.assertEqual(rc, 0)
            self.assertEqual(owned_at_stop, [1])
            self.assertEqual([c for c in h.calls if c[0] == 'RING_EVT'], [])
            self.assertIn(('STOP_AF', h.rec_ctrl_addr, 0, 0), h.calls)
            self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 1), h.calls)
            self.assertEqual(h.r32(h.rec_ctrl_addr + 0x14), 0)
            self.assertEqual(h.r_state(S_AFC_WAS_ACT), 1)
            self.assertEqual(h.r_state(S_AFC_OWNED), 1)

            # 1.5s return: FSM(0) -> PREPARE_AF(2,0) -> START_AF(2,0,0) restores [+0x14]==2!
            h.calls.clear()
            h.w_state(S_REL_PENDING, 2)
            h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
            h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, rec_st, h.mf_info_addr), sp_mod8=4)
            self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
            self.assertIn(('PREPARE_AF', h.rec_ctrl_addr, 2, 0), h.calls)
            self.assertIn(('START_AF', h.rec_ctrl_addr, 2, 0, 0), h.calls)
            idx_fsm = h.calls.index(('MF_STATE_FSM', h.rec_ctrl_addr, 0))
            idx_prep = h.calls.index(('PREPARE_AF', h.rec_ctrl_addr, 2, 0))
            idx_start = h.calls.index(('START_AF', h.rec_ctrl_addr, 2, 0, 0))
            self.assertLess(idx_fsm, idx_prep)
            self.assertLess(idx_prep, idx_start)
            self.assertEqual(h.r32(h.rec_ctrl_addr + 0x14), 2)
            self.assertEqual(h.r_state(S_AFC_WAS_ACT), 0)
            self.assertEqual(h.r_state(S_AFC_OWNED), 0)

        # Case B: [rec_ctrl+0x14]==0 at takeover (STILL AF-C with Pre-AF Off) -> no STOP/PREPARE/START!
        h.calls.clear()
        h.on_stop_af = None
        h.set_scene(is_cine=0, focus_mode=1, pre_af=0, stock_afmf=0, afmgr_cmode=0, rec=0)
        h.w32(h.rec_ctrl_addr + 0x30, 2)
        h.w32(h.rec_ctrl_addr + 0x14, 0)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
        self.assertEqual(rc, 0)
        self.assertNotIn(('STOP_AF', h.rec_ctrl_addr, 0, 0), h.calls)
        self.assertEqual(h.r_state(S_AFC_WAS_ACT), 0)
        h.calls.clear()
        h.w_state(S_REL_PENDING, 2)
        h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
        h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
        self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
        self.assertNotIn(('PREPARE_AF', h.rec_ctrl_addr, 2, 0), h.calls)
        self.assertNotIn(('START_AF', h.rec_ctrl_addr, 2, 0, 0), h.calls)

    def test_21_rec_st_gating_mf_lever_passthrough_and_sync_busy_defer(self):
        """v0.1.4 Bug #4: only rec_st in {1=THR,5=REC}; lever flips stock; sync defers on busy."""
        h = Harness()
        self.assertEqual(h.run_entry(), 0)
        h.w_state(S_AFS_RING, 1)
        h.w_state(S_AFC_RING, 1)
        h.set_scene(is_cine=1, focus_mode=0, pre_af=1, stock_afmf=1)
        h.w32(h.rec_ctrl_addr + 0x30, 2)
        h.set_mf_info(attached=1, sw=0, busy=1, old_busy=0)
        h.ring_evt_ret = 1

        # 1. rec_st in {0=OFF, 2=WAITAF, 3=HOLD, 7=RECHOLD} -> 100% passthrough to stock F_RING_EVT!
        for bad_st in (0, 2, 3, 7):
            h.calls.clear()
            rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, bad_st, 0, h.mf_info_addr), sp_mod8=4)
            self.assertEqual(rc, 1)  # stock return value preserved!
            self.assertEqual(h.calls, [('RING_EVT', h.rec_ctrl_addr, bad_st, 0, h.mf_info_addr)])
            self.assertEqual(h.r_state(S_AFC_OWNED), 0)

            # ip_do_return also skips FSM(0) outside {1, 5}
            h.calls.clear()
            h.w_state(S_AFC_OWNED, 1)
            h.w_state(S_AFC_WAS_ACT, 1)
            h.w_state(S_REL_PENDING, 2)
            h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
            h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, bad_st, h.mf_info_addr), sp_mod8=4)
            self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
            self.assertEqual(h.r_state(S_AFC_OWNED), 0)
            self.assertEqual(h.r_state(S_AFC_WAS_ACT), 0)

            # ip_sync defers back to S_NEED_SYNC = 1 outside {1, 5}
            h.calls.clear()
            h.w_state(S_NEED_SYNC, 2)
            h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, bad_st, h.mf_info_addr), sp_mod8=4)
            self.assertEqual(h.r_state(S_NEED_SYNC), 1)
            self.assertNotIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)

        # 2. Physical AF/MF lever flips (0->1 and 1->0) pass 100% through to stock F_RING_EVT
        for old_sw, new_sw in ((0, 1), (1, 0)):
            h.calls.clear()
            h.w8(h.rec_ctrl_addr + 0x37, old_sw)
            h.set_mf_info(attached=1, sw=new_sw, busy=1, old_busy=0)
            rc = h.call(h.stub_addr('RING_EVT'), (h.rec_ctrl_addr, 1, 0, h.mf_info_addr), sp_mod8=4)
            self.assertEqual(rc, 1)
            self.assertEqual(h.calls, [('RING_EVT', h.rec_ctrl_addr, 1, 0, h.mf_info_addr)])
        h.w8(h.rec_ctrl_addr + 0x37, 0)

        # 3. ip_sync motor-busy deferral ([rec_ctrl+0x48] == 2 or 3) re-arms S_NEED_SYNC = 1 without bumping S_CNT_SYNC
        for deferred_st in (2, 3):
            h.calls.clear()
            h.w_state(S_NEED_SYNC, 2)
            h.w_state(S_CNT_SYNC, 0)
            h.set_mf_info(attached=1, sw=0, busy=0, old_busy=0)
            h.on_mf_state_fsm = lambda env, r0, _r1, ds=deferred_st: env.w32(r0 + 0x48, ds)
            h.call(h.stub_addr('INFO_POST'), (h.rec_ctrl_addr, 1, h.mf_info_addr), sp_mod8=4)
            self.assertIn(('MF_STATE_FSM', h.rec_ctrl_addr, 0), h.calls)
            self.assertEqual(h.r_state(S_NEED_SYNC), 1)
            self.assertEqual(h.r_state(S_CNT_SYNC), 0)


def _sloader4_row_offsets() -> dict[str, int]:
    import re
    text = (B.V4 / 'sloader4.h').read_text()
    m = re.search(r'struct\s+sl_row\s*\{(.*?)\};', text, re.S)
    assert m is not None
    body = re.sub(r'/\*.*?\*/', '', m.group(1), flags=re.S)
    body = re.sub(r'//[^\n]*', '', body)
    offs = {}
    pos = 0
    for stmt in body.split(';'):
        stmt = stmt.strip()
        if not stmt:
            continue
        if stmt.startswith('uint16_t'):
            pos = (pos + 1) & ~1
            nm = re.search(r'(\w+)\s*$', stmt).group(1)
            offs[nm] = pos
            pos += 2
            continue
        pos = (pos + 3) & ~3
        mf = re.search(r'\(\*\s*(\w+)\s*\)', stmt)
        if mf:
            offs[mf.group(1)] = pos
            pos += 4
        else:
            mp = re.search(r'(\w+)\s*$', stmt)
            if mp:
                offs[mp.group(1)] = pos
                pos += 4
    assert offs['kind'] == 0 and offs['n_choices'] == 2 and offs['title'] == 4
    assert offs['set'] == 16 and offs['open'] == 24 and offs['arg'] == 28
    return offs


if __name__ == '__main__':
    unittest.main()
