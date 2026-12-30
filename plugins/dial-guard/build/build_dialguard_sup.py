#!/usr/bin/env python3
"""build_dialguard_sup.py -- build DialGuard v0.1.1 as a Loader v4 sup.

    python3 -B build_dialguard_sup.py --out ../release [--write-build-json]

Produces DIR/DialGuard_v0.1.1.BIN (single-file zero-dependency Loader v4 sup).

Build-time checks before writing:
  - Reference ROM SHA-256 matches Sigma fp Ver. 5.02 (first 49245696 B);
  - Both hook sites (0xC0480B7C, 0xC04A5E08) hold exact stock words;
  - ZERO hook collisions against all 17 official Loader v4 sups AND peer .BINs
    (cine-af, precapture, fpmeter, still-qol, always-dmf, card backup, releases);
  - Unique sup_id ("DGRD");
  - dialguard_abi.h and dialguard.S state layouts match with zero overlaps;
  - Every ARM external call in dialguard.S is on the verified firmware allow-list
    and every direct `bl` stays inside ARM code or c_thunk;
  - OFFS_CODE (+0x30), OFFS_CFG (0x38), OFFS_STATE, and OFFS_WORKSPACE (64-byte
    aligned in block space) match exact symbol addresses with zero overlap;
  - Embedded default dg_cfg passes magic, version, enabled=1, scope=0, and checksum.
"""
import argparse
import hashlib
import json
import pathlib
import re
import struct
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJ = HERE.parent
REPO_ROOT = HERE.parents[2]  # sigma-fp-plugins/
sys.path.insert(0, str(REPO_ROOT / 'tools'))
sys.path.insert(0, str(HERE))
from fpsup_env import find_fpsup_root, find_peer_bin_dirs, find_rom  # noqa: E402

FPSUP_ROOT = find_fpsup_root(REPO_ROOT)
SHELL = FPSUP_ROOT / 'fpSup' / 'fp_usb_shell'
V4 = FPSUP_ROOT / 'fpSup' / 'loader-v4'
sys.path.insert(0, str(SHELL))
sys.path.insert(0, str(V4))

from armasm import assemble, symbols  # noqa: E402
import build_v4 as B4  # noqa: E402

ROM = find_rom(REPO_ROOT, FPSUP_ROOT)
ROM_BASE = 0xC0000000
ROM_VERIFY_LEN = 49245696
ROM_EXPECTED_SHA256 = 'aaa5208a028d9c4aebb9cc8614add723d456e96b2a95914f433079954320e622'

SUP_ID = 'DGRD'
VERSION_STR = '0.1.1'
BIN_NAME = f'DialGuard_v{VERSION_STR}.BIN'
HEADER_VERSION = 1
MIN_SVC = 5                 # svc >= 5: claim, cave_alloc, publish, uncached, self_path, file_is, page_add

ABI_H = PROJ / 'dialguard_abi.h'
UI_SRC = PROJ / 'dialguard_ui.c'
SRC = PROJ / 'dialguard.S'

# Fixed ABI constants (cross-checked against dialguard_abi.h & dialguard.S).
DG_CFG_CODE_OFF = 0x08
DG_CFG_FILE_OFF = 0x38
DG_CFG_SIZE = 0x20
DG_CFG_MAGIC = 0x46434744
DG_CFG_VER = 1
DG_CFG_CSUM_SEED = 0x44475244
DG_STATE_BYTES = 0x80
DG_SCRATCH_BYTES = 0x1000

SITES = {
    'REAR': (0xC0480B7C, 0xEB00947F, 'bl'),  # bl #0xc04a5d80 (Rear Dial LV handler)
    'GATE': (0xC04A5E08, 0xEBFFFDC2, 'bl'),  # bl #0xc04a5518 (LV dial exposure gate)
}

# Every firmware hook range claimed by all 17 official Loader v4 sups.
OFFICIAL_SUP_CLAIMS = (
    ('LOADER', 0xC056461C, 4), ('LOADER', 0xC05E5B58, 4),
    ('LOADER', 0xC05E61C8, 4), ('LOADER', 0xC05E61E0, 4),
    ('EarlyFlush', 0xC063F824, 4),
    ('Stop-FX', 0xC0377118, 4),
    ('UnlockWriter', 0xC063F140, 8), ('UnlockWriter', 0xC063F220, 8),
    ('UnlockWriter', 0xC03A549C, 4),
    ('Gyro2', 0xC050D4C8, 4), ('Gyro2', 0xC0125480, 4),
    ('DialFix', 0xC0B4E788, 12),
    ('ScreenFlip', 0x30190044, 4), ('ScreenFlip', 0xC3760E44, 4),
    ('USB-Shell', 0xC072F000, 96), ('USB-Shell', 0xC0CF3740, 4),
    ('USB-Shell', 0xC0CF3748, 4), ('USB-Shell', 0xC0CF3750, 4),
    ('USB-Shell', 0xC0033B3C, 4), ('USB-Shell', 0xC01E7704, 4),
    ('Lossless', 0xC037DEF8, 4), ('Lossless', 0xC038BD08, 4),
    ('Lossless', 0xC038BFF0, 4), ('Lossless', 0xC0398D88, 4),
    ('Lossless', 0xC03A33C8, 4), ('Lossless', 0xC03A5490, 4),
    ('Lossless', 0xC05BDDAC, 4), ('Lossless', 0xC05C0EA4, 4),
    ('Lossless', 0xC05C2D10, 4), ('Lossless', 0xC05C2E90, 4),
    ('Lossless', 0x300D0000, 4),
    ('Desqueeze', 0xC02E828C, 4), ('Desqueeze', 0xC2EF6294, 4),
    ('Desqueeze', 0xC0303FBC, 4), ('Desqueeze', 0xC02FE4E8, 4),
    ('Desqueeze', 0xC02FE50C, 4), ('Desqueeze', 0xC02FE52C, 4),
    ('Desqueeze', 0xC02FE570, 4), ('Desqueeze', 0xC02FE5C8, 4),
    ('Desqueeze', 0xC0304D40, 4), ('Desqueeze', 0xC0304DA0, 4),
    ('Desqueeze', 0xC1E206FC, 0xC1FCE5A0 - 0xC1E206FC),
    ('TapToZoom', 0xC02E828C, 4), ('TapToZoom', 0xC0CFCCDC, 4),
    ('TapToZoom', 0xC0CFD55C, 4),
    ('QS-Share', 0xC37B7728, 4), ('QS-Share', 0xC0088C60, 4),
    ('QS-Share', 0xC053DBF8, 4), ('QS-Share', 0xC0582AE8, 4),
    ('QS-Share', 0xC0582DB4, 4), ('QS-Share', 0xC05D90F0, 4),
    ('QS-Share', 0xC05E6400, 4), ('QS-Share', 0xC05E5BEC, 4),
    ('COL-Share', 0xC0075CF4, 4), ('COL-Share', 0xC0568950, 4),
    ('COL-Share', 0xC05689A8, 4), ('COL-Share', 0xC0568A3C, 4),
    ('COL-Share', 0xC056D028, 4), ('COL-Share', 0xC05818B8, 4),
    ('COL-Share', 0xC0595734, 4), ('COL-Share', 0xC05957B0, 4),
    ('COL-Share', 0xC0595908, 4), ('COL-Share', 0xC059DA1C, 4),
    ('COL-Share', 0xC06C07CC, 4), ('COL-Share', 0xC06C07D0, 4),
    ('COL-Share', 0xC06C07D8, 4), ('COL-Share', 0xC0D119FC, 4),
    ('COL-Share', 0xC0D11A00, 4), ('COL-Share', 0xC1D6ED48, 4),
    ('COL-Share', 0xC05E5BEC, 4), ('COL-Share', 0xC05E2200, 4),
    ('RAW-View', 0xC0088C60, 4), ('RAW-View', 0xC02B8E64, 4),
    ('RAW-View', 0xC02C4BE4, 4), ('RAW-View', 0xC02C4BE8, 4),
    ('RAW-View', 0xC02C4C98, 4), ('RAW-View', 0xC02C4C9C, 4),
    ('RAW-View', 0xC0313244, 4), ('RAW-View', 0xC032F728, 4),
    ('LUT', 0xC010A160, 4), ('LUT', 0xC02C5450, 4),
    ('LUT', 0xC02C55B4, 4), ('LUT', 0xC02C5E18, 4),
    ('LUT', 0xC02CC1A0, 4), ('LUT', 0xC096FCE4, 0x100),
    ('RES-Custom', 0xC005BE58, 4), ('RES-Custom', 0xC02DAFA0, 4),
    ('RES-Custom', 0xC0306EA0, 4), ('RES-Custom', 0xC043A19C, 4),
    ('SensorLab', 0xC0189440, 4), ('SensorLab', 0xC043CCF8, 4),
)

PEER_BIN_DIRS = find_peer_bin_dirs(REPO_ROOT, FPSUP_ROOT)

FIRMWARE = {
    0xC00178D8,   # F_SYS_STATUS_MGR
    0xC0017AC8,   # F_SYS_STATUS_SNAP
    0xC0057AE8,   # F_SETTINGS
    0xC0058340,   # F_IS_CINE
    0xC02DCFD0,   # F_KEY_GPIO_GET
    0xC04A4EB8,   # F_IS_TIMER_BUSY
    0xC04A4F28,   # F_IS_S1_STATE
    0xC04A4F48,   # F_IS_BUSY_SHOT
    0xC04A5518,   # F_DIAL_GATE
    0xC04A5D80,   # F_REAR_DIAL
    0xC04A7618,   # F_IS_LOCKED
}


class BuildError(RuntimeError):
    pass


def dg_cfg_checksum(cfg_bytes: bytes) -> int:
    if len(cfg_bytes) < DG_CFG_SIZE:
        raise BuildError(f'dg_cfg too short ({len(cfg_bytes)} B)')
    words = struct.unpack_from('<7I', cfg_bytes, 0)
    acc = DG_CFG_CSUM_SEED
    for w in words:
        acc = (((acc << 1) | (acc >> 31)) & 0xFFFFFFFF) ^ w
    return acc


def c_unit():
    """Compile dialguard_ui.c strictly -fropi with zero relocations."""
    with tempfile.TemporaryDirectory(prefix='dgsup-') as t:
        text = B4.compile_unit(pathlib.Path(t), UI_SRC, 'dialguard_c_init',
                               extra=('-I', str(PROJ)))
    return text.code, text.functions


def check_sites():
    if not ROM.exists():
        raise BuildError(f'reference firmware image not found: {ROM}')
    data = ROM.read_bytes()
    if len(data) < ROM_VERIFY_LEN:
        raise BuildError(f'ROM image too short: {len(data)} < {ROM_VERIFY_LEN}')
    digest = hashlib.sha256(data[:ROM_VERIFY_LEN]).hexdigest()
    if digest != ROM_EXPECTED_SHA256:
        raise BuildError(f'ROM SHA-256 mismatch: {digest} != {ROM_EXPECTED_SHA256}')
    for name, (address, want, _kind) in SITES.items():
        got = struct.unpack_from('<I', data, address - ROM_BASE)[0]
        if got != want:
            raise BuildError(
                f'site {name} 0x{address:08X} holds 0x{got:08X}, expected 0x{want:08X}'
            )


def check_hook_collisions() -> int:
    for name, (addr, _want, _kind) in SITES.items():
        a0, a1 = addr, addr + 4
        for sup_name, b0, blen in OFFICIAL_SUP_CLAIMS:
            b1 = b0 + blen
            if a0 < b1 and b0 < a1:
                raise BuildError(
                    f'hook collision: site {name} 0x{addr:08X} overlaps {sup_name} '
                    f'[0x{b0:08X}..0x{b1:08X})'
                )

    site_set = {addr for addr, _w, _k in SITES.values()}
    site_by_addr = {addr: name for name, (addr, _w, _k) in SITES.items()}
    sup_id_u32 = struct.unpack('<I', SUP_ID.encode())[0]
    scanned = 0
    seen_files = set()
    for d in PEER_BIN_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob('*.BIN')):
            if p.name.upper().startswith('DIALGUARD') or p in seen_files:
                continue
            seen_files.add(p)
            blob = p.read_bytes()
            scanned += 1
            if len(blob) >= 48 and blob[:4] == b'FSB4':
                sid = struct.unpack_from('<I', blob, 20)[0]
                if sid == sup_id_u32:
                    raise BuildError(f'duplicate sup_id {SUP_ID!r} in {p}')
            for off in range(0, len(blob) - 3, 4):
                w = struct.unpack_from('<I', blob, off)[0]
                if w in site_set:
                    raise BuildError(
                        f'literal collision: {p} references {site_by_addr[w]} '
                        f'0x{w:08X} at {off:#x}'
                    )
            for off in range(0, len(blob) - 7, 4):
                w1, w2 = struct.unpack_from('<II', blob, off)
                if (w1 & 0x0FF00000) == 0x03000000 and (w2 & 0x0FF00000) == 0x03400000:
                    if ((w1 >> 12) & 0xF) == ((w2 >> 12) & 0xF):
                        val = ((((w2 >> 4) & 0xF000) | (w2 & 0xFFF)) << 16) | (
                            ((w1 >> 4) & 0xF000) | (w1 & 0xFFF)
                        )
                        if val in site_set:
                            raise BuildError(
                                f'movw/movt collision: {p} references {site_by_addr[val]} '
                                f'0x{val:08X} at {off:#x}'
                            )
    return scanned


def _parse_equs(text: str, prefix: str) -> dict[str, int]:
    return {
        n: int(v, 0)
        for n, v in re.findall(
            rf'^\.equ\s+({prefix}\w+),\s*(0x[0-9A-Fa-f]+|\d+)\b', text, re.M
        )
    }


def _parse_defines(text: str, prefix: str) -> dict[str, int]:
    return {
        n: int(v, 0)
        for n, v in re.findall(
            rf'^#define\s+({prefix}\w+)\s+(0x[0-9A-Fa-f]+|\d+)u?\b', text, re.M
        )
    }


def check_state_layout():
    asm_text = SRC.read_text()
    abi_text = ABI_H.read_text()

    asm_s = _parse_equs(asm_text, 'S_')
    abi_s = _parse_defines(abi_text, 'S_')
    if 'S_STATE_N' not in asm_s or 'S_STATE_N' not in abi_s:
        raise BuildError('S_STATE_N missing from dialguard.S or dialguard_abi.h')
    if asm_s['S_STATE_N'] != abi_s['S_STATE_N'] or asm_s['S_STATE_N'] != DG_STATE_BYTES:
        raise BuildError(
            f'S_STATE_N mismatch: asm={asm_s["S_STATE_N"]:#x} '
            f'abi={abi_s["S_STATE_N"]:#x} expected={DG_STATE_BYTES:#x}'
        )

    for name, off in asm_s.items():
        if name not in abi_s or abi_s[name] != off:
            raise BuildError(f'ABI mismatch for {name}: asm={off:#x} abi={abi_s.get(name)}')
    for name, off in abi_s.items():
        if name not in asm_s:
            raise BuildError(f'dialguard_abi.h field {name} ({off:#x}) missing from dialguard.S')

    seen: dict[int, str] = {}
    limit = asm_s['S_STATE_N']
    for name, off in asm_s.items():
        if name == 'S_STATE_N':
            continue
        if off % 4 != 0:
            raise BuildError(f'state field {name} misaligned at {off:#x}')
        if off + 4 > limit:
            raise BuildError(f'state field {name} ({off:#x}+4) exceeds S_STATE_N ({limit:#x})')
        if off in seen:
            raise BuildError(f'state overlap: {name} and {seen[off]} both cover {off:#x}')
        seen[off] = name

    if not re.search(r'^\.equ\s+OFFS_STATE,\s*\(OFFS_CODE\s*\+\s*\(dg_state\s*-\s*dg_entry\)\)',
                     asm_text, re.M):
        raise BuildError('OFFS_STATE in dialguard.S must include OFFS_CODE (+0x30)')
    if not re.search(r'^\.equ\s+OFFS_CFG,\s*\(OFFS_CODE\s*\+\s*\(dg_cfg_blob\s*-\s*dg_entry\)\)',
                     asm_text, re.M):
        raise BuildError('OFFS_CFG in dialguard.S must include OFFS_CODE (+0x30)')
    if not re.search(r'^\.equ\s+OFFS_WORKSPACE,\s*\(OFFS_CODE\s*\+\s*\(c_workspace\s*-\s*dg_entry\)\)',
                     asm_text, re.M):
        raise BuildError('OFFS_WORKSPACE in dialguard.S must include OFFS_CODE (+0x30)')


def call_targets(code: bytes, base_addr: int = 0):
    import capstone
    dis = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    low = high = 0
    imm = None
    targets, direct = [], []
    for insn in dis.disasm(code, base_addr):
        if insn.mnemonic == 'movw' and insn.op_str.startswith('ip,'):
            low = int(insn.op_str.split('#')[1], 0)
            imm = None
        elif insn.mnemonic == 'movt' and insn.op_str.startswith('ip,'):
            high = int(insn.op_str.split('#')[1], 0)
            imm = (high << 16) | low
        elif insn.mnemonic == 'ldr' and insn.op_str.startswith('ip,'):
            imm = None
        elif insn.mnemonic in ('blx', 'bx') and insn.op_str == 'ip':
            if imm is not None:
                targets.append(imm)
            imm = None
        elif insn.mnemonic == 'bl':
            direct.append((insn.address, insn.op_str))
    return targets, direct


def _bl_target(body: bytes, addr: int) -> int:
    w = struct.unpack_from('<I', body, addr)[0]
    disp = (w & 0x00FFFFFF) << 2
    if disp & 0x02000000:
        disp -= 0x04000000
    return addr + 8 + disp


def _check_memory_map(sup: bytes, syms: dict[str, int], c_len: int, block: int):
    hdr = B4.SL4_HEADER_LEN
    if hdr != 0x30:
        raise BuildError(f'SL4_HEADER_LEN {hdr:#x} != 0x30')
    if syms['dg_entry'] != 0:
        raise BuildError('dg_entry is not at code offset 0')
    if syms['dg_cfg_blob'] != DG_CFG_CODE_OFF:
        raise BuildError(f'dg_cfg_blob at {syms["dg_cfg_blob"]:#x}, expected {DG_CFG_CODE_OFF:#x}')
    if hdr + syms['dg_cfg_blob'] != DG_CFG_FILE_OFF:
        raise BuildError('dg_cfg_blob file offset is not 0x38')
    if (hdr + syms['c_workspace']) % 64 != 0:
        raise BuildError(
            f'c_workspace block offset {hdr + syms["c_workspace"]:#x} is not 64-byte aligned'
        )

    cfg = sup[DG_CFG_FILE_OFF:DG_CFG_FILE_OFF + DG_CFG_SIZE]
    magic, ver = struct.unpack_from('<II', cfg, 0)
    enabled, scope = cfg[8], cfg[9]
    stored_csum = struct.unpack_from('<I', cfg, 28)[0]
    calc_csum = dg_cfg_checksum(cfg)
    if magic != DG_CFG_MAGIC or ver != DG_CFG_VER:
        raise BuildError(f'bad embedded dg_cfg magic/ver: {magic:#x}/{ver}')
    if enabled != 1 or scope != 0:
        raise BuildError(f'default dg_cfg must ship enabled=1 scope=0 (got {enabled}/{scope})')
    if stored_csum != calc_csum:
        raise BuildError(f'dg_cfg checksum mismatch: stored={stored_csum:#x} calc={calc_csum:#x}')

    regions = [
        ('fsb4_hdr',     0,                              hdr),
        ('entry_branch', hdr + 0,                        hdr + 4),
        ('dg_cfg_blob',  hdr + syms['dg_cfg_blob'],      hdr + syms['dg_cfg_blob'] + DG_CFG_SIZE),
        ('arm_code',     hdr + syms['dg_entry_body'],    hdr + syms['c_unit']),
        ('c_unit',       hdr + syms['c_unit'],           hdr + syms['c_unit'] + c_len),
        ('c_thunk',      hdr + syms['c_thunk'],          hdr + syms['c_target_rel'] + 4),
        ('dg_state',     hdr + syms['dg_state'],         hdr + syms['dg_state'] + DG_STATE_BYTES),
        ('dg_name',      hdr + syms['dg_name'],          hdr + syms['dg_name'] + 10),
        ('c_workspace',  hdr + syms['c_workspace'],      hdr + syms['c_workspace'] + DG_SCRATCH_BYTES),
    ]
    for name, lo, hi in regions:
        if lo < 0 or hi <= lo or hi > block:
            raise BuildError(f'region {name} [{lo:#x}..{hi:#x}) out of block bounds [0..{block:#x})')
    regions_sorted = sorted(regions, key=lambda r: r[1])
    for (n1, _lo1, hi1), (n2, lo2, _hi2) in zip(regions_sorted, regions_sorted[1:]):
        if hi1 > lo2:
            raise BuildError(f'memory overlap: {n1} ends at {hi1:#x} > {n2} starts at {lo2:#x}')


def build():
    check_sites()
    peers_scanned = check_hook_collisions()
    check_state_layout()

    c_code, c_funcs = c_unit()
    c_init_off = c_funcs['dialguard_c_init']
    if len(c_code) % 4:
        c_code += b'\0' * (-len(c_code) % 4)

    with tempfile.TemporaryDirectory(prefix='dgsrc-') as t:
        inc = pathlib.Path(t) / 'dialguard_c.bin'
        inc.write_bytes(c_code)
        defines = [f'C_BIN="{inc}"']
        syms0 = symbols(SRC, defines + ['C_DELTA=0'])
        delta = (syms0['c_unit'] + (c_init_off | 1) - (syms0['c_thunk_here'] + 8)) & 0xFFFFFFFF
        defines.append(f'C_DELTA={delta}')
        body = assemble(SRC, defines)
        syms = symbols(SRC, defines)
        if syms['c_unit'] != syms0['c_unit'] or syms['c_thunk_here'] != syms0['c_thunk_here']:
            raise BuildError('c_unit / c_thunk moved between pass 1 and pass 2')

    required_syms = (
        'dg_entry', 'dg_cfg_blob', 'dg_entry_body',
        'rear_stub', 'gate_stub',
        'c_unit', 'c_thunk', 'c_thunk_here',
        'c_target_rel', 'dg_state', 'dg_name', 'c_workspace',
    )
    for name in required_syms:
        if name not in syms:
            raise BuildError(f'{name} missing from dialguard.S')

    arm_ranges = (
        (0x00, 0x04),
        (syms['dg_entry_body'], syms['c_unit']),
        (syms['c_thunk'], syms['c_target_rel']),
    )
    for lo, hi in arm_ranges:
        targets, direct = call_targets(body[lo:hi], base_addr=lo)
        bad = [t for t in targets if t not in FIRMWARE]
        if bad:
            raise BuildError(f'unexpected firmware call 0x{bad[0]:08X} in ARM range [{lo:#x}..{hi:#x})')
        for addr, op in direct:
            target = _bl_target(body, addr)
            if not (0 <= target < syms['c_unit'] or target == syms['c_thunk']):
                raise BuildError(f'bl at {addr:#x} leaves ARM code ({op} -> {target:#x})')

    file_len = B4.SL4_HEADER_LEN + len(body)
    file_len_aligned = file_len + (-file_len % 4)
    block = file_len_aligned + (-file_len_aligned % 8)
    sup = B4.make_sup(
        body, B4.SL4_HEADER_LEN, SUP_ID,
        version=HEADER_VERSION, min_svc=MIN_SVC,
        flags=B4.SL_F_CACHED_OK, block_size=block,
    )
    if len(sup) != file_len_aligned:
        raise BuildError(f'file {len(sup)} != aligned code {file_len_aligned}')

    name_off = B4.SL4_HEADER_LEN + syms['dg_name']
    sup = sup[:44] + struct.pack('<I', name_off) + sup[48:]
    if sup[name_off:name_off + 10] != b'DialGuard\0':
        raise BuildError('display name is not at dg_name')

    _check_memory_map(sup, syms, len(c_code), block)

    hdr = B4.SL4_HEADER_LEN
    info = dict(
        version=VERSION_STR,
        peers_scanned=peers_scanned,
        code=len(body),
        c_code=len(c_code),
        entry=hdr,
        file=len(sup),
        block=block,
        cfg_file_off=DG_CFG_FILE_OFF,
        state_code_off=syms['dg_state'],
        state_block_off=hdr + syms['dg_state'],
        c_unit_block_off=hdr + syms['c_unit'],
        workspace_block_off=hdr + syms['c_workspace'],
        workspace_size=DG_SCRATCH_BYTES,
        c_funcs=dict(c_funcs),
        sha256=hashlib.sha256(sup).hexdigest(),
        stubs={
            'REAR': syms['rear_stub'],
            'GATE': syms['gate_stub'],
        },
        syms={k: syms[k] for k in required_syms},
    )
    return sup, info


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True, help='output directory for DialGuard_v0.1.1.BIN')
    ap.add_argument('--write-build-json', action='store_true',
                    help='write <out>/build.json with hashes, offsets and sizes')
    a = ap.parse_args()

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sup, info = build()
    bin_path = out / BIN_NAME
    bin_path.write_bytes(sup)
    print(f'{bin_path}  {len(sup)} B  sha256 {info["sha256"]}')
    print(f'  peers_scanned={info["peers_scanned"]} collisions=0 '
          f'block={info["block"]} code={info["code"]} c_code={info["c_code"]} '
          f'cfg={info["cfg_file_off"]:#x} state={info["state_block_off"]:#x} '
          f'workspace={info["workspace_block_off"]:#x}+{info["workspace_size"]:#x}')

    if a.write_build_json:
        sources = {}
        for rel in (
            'plugins/dial-guard/dialguard_abi.h',
            'plugins/dial-guard/dialguard.S',
            'plugins/dial-guard/dialguard_ui.c',
            'plugins/dial-guard/build/build_dialguard_sup.py',
            'plugins/dial-guard/build/test_dialguard_sup.py',
        ):
            p = REPO_ROOT / rel
            if p.exists():
                sources[rel] = _sha256_file(p)
        meta = {
            'product': 'DialGuard — Loader v4 plugin for SIGMA fp (Ver. 5.02)',
            'file': BIN_NAME,
            'sup_id': SUP_ID,
            'version': VERSION_STR,
            'sha256': info['sha256'],
            'peers_scanned': info['peers_scanned'],
            'sites': {k: f'0x{v[0]:08X}' for k, v in SITES.items()},
            'state_block_off': info['state_block_off'],
            'cfg_file_off': info['cfg_file_off'],
            'workspace_block_off': info['workspace_block_off'],
            'sources': sources,
            'sizes': {
                'bin': info['file'],
                'block': info['block'],
                'code': info['code'],
                'c_code': info['c_code'],
                'workspace': info['workspace_size'],
            },
        }
        (out / 'build.json').write_text(json.dumps(meta, indent=1) + '\n')
        print(f'  wrote {out / "build.json"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
