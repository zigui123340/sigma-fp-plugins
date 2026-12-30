#!/usr/bin/env python3
"""build_dmf_sup.py -- build AlwaysDMF v0.1.4 Loader v4 sup (+ optional UI/ALWAYSDMF.BIN).

    python3 -B build_dmf_sup.py --out ../release [--with-ui] [--write-build-json]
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

SUP_ID = 'ADMF'
VERSION_STR = '0.1.4'
BIN_NAME = f'AlwaysDMF_v{VERSION_STR}.BIN'
HEADER_VERSION = 1
MIN_SVC = 5

ABI_H = PROJ / 'dmf_abi.h'
UI_SRC = PROJ / 'dmf_ui.c'
SRC = PROJ / 'dmf.S'

DMF_CFG_CODE_OFF = 0x08
DMF_CFG_FILE_OFF = 0x38
DMF_CFG_SIZE = 0x20
DMF_CFG_MAGIC = 0x464D4441
DMF_CFG_VER = 1
DMF_CFG_CSUM_SEED = 0x444D4631
DMF_STATE_BYTES = 0x80
DMF_SCRATCH_BYTES = 0x1000

# The 7 ROM-verified BL hook sites (0 collisions across CineAF, PreCap, fpMeter & official suite).
SITES = {
    'RING_EVT':   (0xC039B070, 0xEB000158, 'bl'),  # bl 0xC039B5D8 (RecMgr ring/switch evt)
    'INFO_POST':  (0xC039B0C4, 0xEB000055, 'bl'),  # bl 0xC039B220 (RecMgr MfInfo post)
    'FSM_CFG':    (0xC039B7C4, 0xEB003E9D, 'bl'),  # bl 0xC03AB240 (0xC039B7B0 AF+MF cfg)
    'APPLY_ST':   (0xC039BA58, 0xEB000018, 'bl'),  # bl 0xC039BAC0 (0xC039B7B0 L-mount commit)
    'HEARTBEAT':  (0xC0219D2C, 0xEBFFFFC9, 'bl'),  # bl 0xC0219C58 (CamSch 60Hz LV tick)
    'AF_OBS_FSM': (0xC038A394, 0xEB004505, 'bl'),  # bl 0xC039B7B0 (AfContinuous obs ev=5)
    'AF_RES_FSM': (0xC0390178, 0xEB002D8C, 'bl'),  # bl 0xC039B7B0 (cmd=0x2F AF res ev=5)
}

PEER_BIN_DIRS = find_peer_bin_dirs(REPO_ROOT, FPSUP_ROOT)

FIRMWARE = {
    0xC0015058,   # F_MEMSET
    0xC02083B0,   # F_AF_TICK
    0xC0219C58,   # F_LV_METERING
    0xC0362558,   # F_IS_OLD_LENS
    0xC0388990,   # F_RECMGR_INST
    0xC0399CC8,   # F_PREPARE_AF
    0xC0399E88,   # F_START_AF
    0xC039A050,   # F_STOP_AF
    0xC039B220,   # F_INFO_POST
    0xC039B5D8,   # F_RING_EVT
    0xC039B7B0,   # F_MF_STATE_FSM
    0xC039BAC0,   # F_APPLY_MF_ST
    0xC03A5D20,   # F_IS_MF
    0xC03A9558,   # F_RECMGR_POST
    0xC03AB240,   # F_GET_SETTINGS
}


class BuildError(RuntimeError):
    pass


def dmf_cfg_checksum(cfg_bytes: bytes) -> int:
    if len(cfg_bytes) < DMF_CFG_SIZE:
        raise BuildError(f'dmf_cfg too short ({len(cfg_bytes)} B)')
    words = struct.unpack_from('<7I', cfg_bytes, 0)
    acc = DMF_CFG_CSUM_SEED
    for w in words:
        acc = (((acc << 1) | (acc >> 31)) & 0xFFFFFFFF) ^ w
    return acc


def c_unit():
    with tempfile.TemporaryDirectory(prefix='dmfsup-') as t:
        text = B4.compile_unit(pathlib.Path(t), UI_SRC, 'dmf_c_init',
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
    site_set = {addr for addr, _w, _k in SITES.values()}
    site_by_addr = {addr: name for name, (addr, _w, _k) in SITES.items()}
    scanned = 0
    seen_files = set()
    for d in PEER_BIN_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.rglob('*.BIN')):
            if p.name.upper().startswith('ALWAYSDMF') or p in seen_files:
                continue
            seen_files.add(p)
            blob = p.read_bytes()
            scanned += 1
            if len(blob) >= 48 and blob[:4] == b'FSB4':
                sid = struct.unpack_from('<I', blob, 20)[0]
                if sid == struct.unpack('<I', SUP_ID.encode())[0]:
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


def check_no_vfp_neon(code: bytes, *, thumb: bool, label: str, base_addr: int = 0):
    import capstone
    from capstone import arm as CS_ARM
    mode = capstone.CS_MODE_THUMB if thumb else capstone.CS_MODE_ARM
    dis = capstone.Cs(capstone.CS_ARCH_ARM, mode)
    dis.detail = True
    vfp_groups = {
        g for g in (
            getattr(CS_ARM, 'ARM_GRP_VFP2', None),
            getattr(CS_ARM, 'ARM_GRP_VFP3', None),
            getattr(CS_ARM, 'ARM_GRP_VFP4', None),
            getattr(CS_ARM, 'ARM_GRP_NEON', None),
            getattr(CS_ARM, 'ARM_GRP_FPARMV8', None),
        ) if g is not None
    }
    for insn in dis.disasm(code, base_addr):
        if (set(insn.groups) & vfp_groups) or insn.mnemonic.startswith(
            ('v', 'fld', 'fst', 'fcp', 'fad', 'fsu', 'fmu', 'fdi', 'fcm', 'fcv', 'fms', 'fmx')
        ):
            raise BuildError(
                f'forbidden VFP/NEON insn in {label} at {insn.address:#x}: '
                f'{insn.mnemonic} {insn.op_str}'
            )
        if insn.mnemonic in ('sdiv', 'udiv'):
            raise BuildError(
                f'forbidden div insn in {label} at {insn.address:#x}: {insn.mnemonic} {insn.op_str}'
            )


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
    if syms['dmf_entry'] != 0:
        raise BuildError('dmf_entry is not at code offset 0')
    if syms['dmf_cfg_blob'] != DMF_CFG_CODE_OFF or hdr + syms['dmf_cfg_blob'] != DMF_CFG_FILE_OFF:
        raise BuildError('dmf_cfg_blob file offset is not 0x38')
    if (hdr + syms['c_workspace']) % 64 != 0:
        raise BuildError(f'c_workspace block offset {hdr + syms["c_workspace"]:#x} not 64B aligned')

    cfg = sup[DMF_CFG_FILE_OFF:DMF_CFG_FILE_OFF + DMF_CFG_SIZE]
    magic, ver = struct.unpack_from('<II', cfg, 0)
    afs, afc, ret = cfg[8], cfg[9], cfg[10]
    stored_csum = struct.unpack_from('<I', cfg, 28)[0]
    calc_csum = dmf_cfg_checksum(cfg)
    if magic != DMF_CFG_MAGIC or ver != DMF_CFG_VER:
        raise BuildError(f'bad embedded dmf_cfg magic/ver: {magic:#x}/{ver}')
    if afs != 0 or afc != 0 or ret != 1:
        raise BuildError(f'default dmf_cfg must ship (0,0,1), got ({afs},{afc},{ret})')
    if stored_csum != calc_csum:
        raise BuildError(f'dmf_cfg checksum mismatch: stored={stored_csum:#x} calc={calc_csum:#x}')

    regions = [
        ('fsb4_hdr',          0,                                hdr),
        ('entry_branch',      hdr + 0,                          hdr + 4),
        ('dmf_cfg_blob',      hdr + syms['dmf_cfg_blob'],       hdr + syms['dmf_cfg_blob'] + DMF_CFG_SIZE),
        ('arm_code',          hdr + syms['dmf_entry_body'],     hdr + syms['c_unit']),
        ('c_unit',            hdr + syms['c_unit'],             hdr + syms['c_unit'] + c_len),
        ('c_thunk',           hdr + syms['c_thunk'],            hdr + syms['c_target_rel'] + 4),
        ('dmf_state',         hdr + syms['dmf_state'],          hdr + syms['dmf_state'] + DMF_STATE_BYTES),
        ('dmf_fake_one_byte', hdr + syms['dmf_fake_one_byte'],  hdr + syms['dmf_fake_one_byte'] + 4),
        ('dmf_name',          hdr + syms['dmf_name'],           hdr + syms['dmf_name'] + 10),
        ('c_workspace',       hdr + syms['c_workspace'],        hdr + syms['c_workspace'] + DMF_SCRATCH_BYTES),
    ]
    for name, lo, hi in regions:
        if lo < 0 or hi <= lo or hi > block:
            raise BuildError(f'region {name} [{lo:#x}..{hi:#x}) out of bounds [0..{block:#x})')
    regions_sorted = sorted(regions, key=lambda r: r[1])
    for (n1, _lo1, hi1), (n2, lo2, _hi2) in zip(regions_sorted, regions_sorted[1:]):
        if hi1 > lo2:
            raise BuildError(f'memory overlap: {n1} ends at {hi1:#x} > {n2} starts at {lo2:#x}')


def build():
    check_sites()
    scanned_bins = check_hook_collisions()

    c_code, c_funcs = c_unit()
    check_no_vfp_neon(c_code, thumb=True, label='c_unit')
    c_init_off = c_funcs['dmf_c_init']
    if len(c_code) % 4:
        c_code += b'\0' * (-len(c_code) % 4)

    with tempfile.TemporaryDirectory(prefix='dmfsrc-') as t:
        inc = pathlib.Path(t) / 'dmf_c.bin'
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
        'dmf_entry', 'dmf_cfg_blob', 'dmf_entry_body',
        'stub_ring_evt', 'stub_info_post', 'stub_fsm_cfg',
        'stub_apply_st', 'stub_heartbeat', 'stub_af_suppress',
        'c_unit', 'c_thunk', 'c_thunk_here', 'c_target_rel',
        'dmf_state', 'dmf_fake_one_byte', 'dmf_name', 'c_workspace',
    )
    for name in required_syms:
        if name not in syms:
            raise BuildError(f'{name} missing from dmf.S')

    arm_ranges = (
        (0x00, 0x04),
        (syms['dmf_entry_body'], syms['c_unit']),
        (syms['c_thunk'], syms['c_target_rel']),
    )
    for lo, hi in arm_ranges:
        chunk = body[lo:hi]
        check_no_vfp_neon(chunk, thumb=False, label=f'arm[{lo:#x}..{hi:#x})', base_addr=lo)
        targets, direct = call_targets(chunk, base_addr=lo)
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

    name_off = B4.SL4_HEADER_LEN + syms['dmf_name']
    sup = sup[:44] + struct.pack('<I', name_off) + sup[48:]
    if sup[name_off:name_off + 10] != b'AlwaysDMF\0':
        raise BuildError('display name is not at dmf_name')

    _check_memory_map(sup, syms, len(c_code), block)

    hdr = B4.SL4_HEADER_LEN
    info = dict(
        version=VERSION_STR,
        sup_id=SUP_ID,
        code=len(body),
        c_code=len(c_code),
        entry=hdr,
        file=len(sup),
        block=block,
        cfg_file_off=DMF_CFG_FILE_OFF,
        state_code_off=syms['dmf_state'],
        state_block_off=hdr + syms['dmf_state'],
        fake_one_block_off=hdr + syms['dmf_fake_one_byte'],
        c_unit_block_off=hdr + syms['c_unit'],
        workspace_block_off=hdr + syms['c_workspace'],
        workspace_size=DMF_SCRATCH_BYTES,
        scanned_peer_bins=scanned_bins,
        c_funcs=dict(c_funcs),
        sha256=hashlib.sha256(sup).hexdigest(),
        stubs={
            'RING_EVT':  syms['stub_ring_evt'],
            'INFO_POST': syms['stub_info_post'],
            'FSM_CFG':   syms['stub_fsm_cfg'],
            'APPLY_ST':   syms['stub_apply_st'],
            'HEARTBEAT':  syms['stub_heartbeat'],
            'AF_SUPP':    syms['stub_af_suppress'],
        },
        syms={k: syms[k] for k in required_syms},
    )
    return sup, info


def _sha256_file(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True, help=f'output directory for {BIN_NAME}')
    ap.add_argument('--with-ui', action='store_true',
                    help='also build UI/ALWAYSDMF.BIN into <out>/UI/ALWAYSDMF.BIN')
    ap.add_argument('--write-build-json', action='store_true',
                    help='write <out>/build.json with hashes, offsets and sizes')
    a = ap.parse_args()

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sup, info = build()
    bin_path = out / BIN_NAME
    bin_path.write_bytes(sup)
    print(f'{bin_path}  {len(sup)} B  sha256 {info["sha256"]}')
    print(f'  block={info["block"]} code={info["code"]} c_code={info["c_code"]} '
          f'cfg={info["cfg_file_off"]:#x} state={info["state_block_off"]:#x} '
          f'workspace={info["workspace_block_off"]:#x}+{info["workspace_size"]:#x} '
          f'peer_bins_audited={info["scanned_peer_bins"]}')

    ui_info = None
    ui_path = out / 'UI' / 'ALWAYSDMF.BIN'
    if a.with_ui:
        import build_dmf_ui as BUI
        ui_data, ui_info = BUI.build()
        ui_path.parent.mkdir(parents=True, exist_ok=True)
        ui_path.write_bytes(ui_data)
        print(f'{ui_path}  {len(ui_data)} B  sha256 {ui_info["sha256"]}')

    if a.write_build_json:
        if ui_info is None and ui_path.exists():
            ui_data = ui_path.read_bytes()
            ui_info = dict(file_bytes=len(ui_data), sha256=hashlib.sha256(ui_data).hexdigest())
        sources = {}
        for rel in (
            'plugins/always-dmf/dmf_abi.h',
            'plugins/always-dmf/dmf.S',
            'plugins/always-dmf/dmf_ui.c',
            'plugins/always-dmf/build/build_dmf_sup.py',
            'plugins/always-dmf/build/build_dmf_ui.py',
            'plugins/always-dmf/build/test_dmf_sup.py',
        ):
            p = REPO_ROOT / rel
            if p.exists():
                sources[rel] = _sha256_file(p)
        meta = {
            'product': 'AlwaysDMF — Loader v4 plugin for SIGMA fp (Ver. 5.02)',
            'file': BIN_NAME,
            'sup_id': SUP_ID,
            'version': VERSION_STR,
            'sha256': info['sha256'],
            'ui_file': 'UI/ALWAYSDMF.BIN',
            'ui_sha256': ui_info['sha256'] if ui_info else None,
            'cfg_file_off': info['cfg_file_off'],
            'state_block_off': info['state_block_off'],
            'workspace_block_off': info['workspace_block_off'],
            'peer_bins_audited': info['scanned_peer_bins'],
            'sources': sources,
            'sizes': {
                'bin': info['file'],
                'block': info['block'],
                'code': info['code'],
                'c_code': info['c_code'],
                'workspace': info['workspace_size'],
                'ui_bin': ui_info['file_bytes'] if ui_info else None,
            },
        }
        (out / 'build.json').write_text(json.dumps(meta, indent=1) + '\n')
        print(f'  wrote {out / "build.json"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
