#!/usr/bin/env python3
"""build_dmf_ui.py -- build AlwaysDMF v0.1.4 Loader v4 FT4S settings UI (UI/ALWAYSDMF.BIN).

    python3 -B build_dmf_ui.py [--out DIR]

Produces DIR/ALWAYSDMF.BIN (default: ../release/UI/ALWAYSDMF.BIN), a 3-row
single-page Y5_1 FT4S settings pack loaded at runtime by dmf_ui.c via fpsup-ui:
  - Page `FT_ADMF` (title "AlwaysDMF", state machine `TransADMF`):
      0. AF-S Ring   (Off / On)
      1. AF-C Ring   (Off / On)
      2. AF-C Return (1.0s / 1.5s / 2.0s)
  - Transitions:
      FT_Y6    --[FT_ADMF]--> FT_ADMF   (from fpSup Home JUMP row)
      FT_ADMF  --[Return]---> FT_Y6     (MENU)
"""
from __future__ import annotations

import argparse
import hashlib
import pathlib
import re
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJ = HERE.parent
REPO_ROOT = HERE.parents[2]                  # sigma-fp-plugins/
sys.path.insert(0, str(REPO_ROOT / 'tools'))
from fpsup_env import find_fpsup_root, find_rom  # noqa: E402

FPSUP_ROOT = find_fpsup_root(REPO_ROOT)

sys.path[:0] = [
    str(FPSUP_ROOT / 'projects' / 'open-gate' / 'build'),
    str(FPSUP_ROOT / 'fpSup' / 'uishare' / 'tab'),
    str(FPSUP_ROOT / 'research' / 'ui' / 'tools' / 'nbu_probe'),
    str(FPSUP_ROOT / 'research' / 'ui' / 'tools'),
]

import nbu_format as N                       # noqa: E402
import nbr as NBR                            # noqa: E402
import sl_pages as SL                        # noqa: E402
import ft6_page as FP                        # noqa: E402
import manage_page as M                      # noqa: E402

u32, put, check = FP.u32, FP.put, FP.check

ROM_CANDIDATES = (find_rom(REPO_ROOT, FPSUP_ROOT),)
SETS_JSON = FPSUP_ROOT / 'research' / 'ui' / 'nbu_sets.json'
ABI_H = PROJ / 'dmf_abi.h'
UI_C = PROJ / 'dmf_ui.c'

FT4_MAGIC = 0x53345446                       # "FT4S"
HEADER_WORDS = 17
VAR_INT, VAR_TEXT = 0, 2

HOME_PAGE = 'FT_Y6'
HOME_GO_VAR = 'FT_Go'
PAGE1 = 'FT_ADMF'
MACHINE = 'TransADMF'                        # 9 chars <= 11-byte FT4S field
INDEX_NAME = 'dmf_pages'

BASE = 'Y5_1'
ROOT_OBJ, MENU_OBJ, HEADER_TITLE = 1, 83, 61
ROW_OBJ = 85
SELECT_OBJ, LIST_OBJ, ITEM_OBJ, NAME_OBJ = 211, 215, 216, 222
SUMMARY_OBJS = (675, 223)
SUMMARY_BOX, SUMMARY_TEXT = 675, 720
MODEL_CLIP = 17
DROP_MENU = (84, 4315, 4313, 86)
DROP_ROOT = (4306, 4232, 4579)
STOCK_VAR = 'CM_DateFormat'
STOCK_MODEL = 'Y5_1_DateFormat'
STOCK_FOCUS = 'MENU_Level2'
ROW_PITCH = 81.0

KEY_MENU = 70

VAR_KEY = 'DM_Key'
VAR_FOCUS = 'DM_Focus'
VAR_BACK = 'DM_Back'
BACK_TEXT = 'DM_BACK' + '_' * 24             # 31 chars, mutable in-place by C

P1_ROWS = (
    dict(title='AF-S Ring',   model='DM_TOG', abi_count='DMF_TOGGLE_COUNT',
         abi_def='DMF_DEF_AFS_RING',
         labels=('Off', 'On'),
         value='DM_AfsV',     text='DM_AfsT'),
    dict(title='AF-C Ring',   model='DM_TOG', abi_count='DMF_TOGGLE_COUNT',
         abi_def='DMF_DEF_AFC_RING',
         labels=('Off', 'On'),
         value='DM_AfcV',     text='DM_AfcT'),
    dict(title='AF-C Return', model='DM_RET', abi_count='DMF_RET_COUNT',
         abi_def='DMF_DEF_AFC_RETURN',
         labels=('1.0s', '1.5s', '2.0s'),
         value='DM_RetV',     text='DM_RetT'),
)

TEXTS = (
    ' ',                # 0:  DT_BLANK
    PAGE1,              # 1:  DT_PAGE1 ("FT_ADMF")
    BACK_TEXT,          # 2:  DT_BACK
    'Return',           # 3:  DT_RETURN
    'Off',              # 4:  DT_AFS_0
    'On',               # 5:  DT_AFS_1
    'Off',              # 6:  DT_AFC_0
    'On',               # 7:  DT_AFC_1
    '1.0s',             # 8:  DT_RET_0
    '1.5s',             # 9:  DT_RET_1
    '2.0s',             # 10: DT_RET_2
)

TRANSITIONS = (
    (HOME_PAGE, PAGE1, PAGE1),
    (PAGE1, HOME_PAGE, 'Return'),
)


def _parse_abi_defines(path: pathlib.Path) -> dict[str, int]:
    raw = {}
    for name, val in re.findall(r'^#define\s+(DMF_\w+)\s+([^\s/]+)', path.read_text(), re.M):
        raw[name] = val
    resolved: dict[str, int] = {}

    def resolve(sym: str, depth: int = 0) -> int | None:
        if sym in resolved:
            return resolved[sym]
        if depth > 8 or sym not in raw:
            return None
        v = raw[sym].rstrip('uU')
        if re.fullmatch(r'0x[0-9A-Fa-f]+|\d+', v):
            resolved[sym] = int(v, 0)
            return resolved[sym]
        out = resolve(v, depth + 1)
        if out is not None:
            resolved[sym] = out
        return out

    for k in raw:
        resolve(k)
    return resolved


def _parse_c_enum(path: pathlib.Path, enum_name: str) -> list[str]:
    text = path.read_text()
    m = re.search(rf'enum\s+{enum_name}\s*\{{(.*?)\}};', text, re.S)
    check(m is not None, f'enum {enum_name} not found in {path.name}')
    items = []
    for line in m.group(1).splitlines():
        line = re.sub(r'/\*.*?\*/', '', line).split('//')[0].strip()
        if not line:
            continue
        for tok in line.split(','):
            tok = tok.strip()
            if tok:
                items.append(tok.split('=')[0].strip())
    return items


def check_schema(vars_list: list[tuple[int, str, int | str]]) -> None:
    check(1 <= len(P1_ROWS) <= 6, f'Y5_1 supports 1..6 rows, got {len(P1_ROWS)}')
    check(len(MACHINE) < 12, f'state machine name {MACHINE!r} exceeds 11-byte limit')
    check(len(BACK_TEXT) == 31, f'BACK_TEXT len {len(BACK_TEXT)} != 31')

    expected_texts = [' ', PAGE1, BACK_TEXT, 'Return']
    for spec in P1_ROWS:
        expected_texts.extend(spec['labels'])
    check(list(TEXTS) == expected_texts, 'TEXTS tuple out of sync with P1_ROWS labels')

    check(ABI_H.exists(), f'missing {ABI_H}')
    abi = _parse_abi_defines(ABI_H)
    var_by_name = {name: first for _ty, name, first in vars_list}
    for spec in P1_ROWS:
        cnt_sym = spec['abi_count']
        def_sym = spec['abi_def']
        check(cnt_sym in abi, f'{cnt_sym} missing from dmf_abi.h')
        check(def_sym in abi, f'{def_sym} missing from dmf_abi.h')
        check(len(spec['labels']) == abi[cnt_sym],
              f'row {spec["title"]}: {len(spec["labels"])} labels != {cnt_sym} ({abi[cnt_sym]})')
        check(var_by_name[spec['value']] == abi[def_sym],
              f'row {spec["title"]}: var default {var_by_name[spec["value"]]} != {def_sym} ({abi[def_sym]})')

    if UI_C.exists():
        c_vars = _parse_c_enum(UI_C, 'dmf_var_id')
        check(c_vars[-1] == 'DV_COUNT', f'dmf_var_id must end with DV_COUNT, got {c_vars[-1]}')
        check(len(c_vars) - 1 == len(vars_list),
              f'dmf_ui.c DV_COUNT ({len(c_vars) - 1}) != variables() ({len(vars_list)})')
        c_texts = _parse_c_enum(UI_C, 'dmf_text_id')
        check(c_texts[-1] == 'DT_COUNT', f'dmf_text_id must end with DT_COUNT, got {c_texts[-1]}')
        check(len(c_texts) - 1 == len(TEXTS),
              f'dmf_ui.c DT_COUNT ({len(c_texts) - 1}) != TEXTS ({len(TEXTS)})')


def _find_rom() -> pathlib.Path:
    for p in ROM_CANDIDATES:
        if p.exists():
            return p
    raise FileNotFoundError(f'Sigma fp v5.02 firmware image not found in {ROM_CANDIDATES}')


def _bind_rom():
    import nbu_probe as NP
    rom = _find_rom()
    N._paths = lambda: (SETS_JSON, rom)
    orig_load = NP.load_firmware

    def _load_fw(path):
        p = pathlib.Path(path)
        return orig_load(p if p.exists() else rom)

    NP.load_firmware = _load_fw
    return rom


def rows_csv(texts: tuple[str, ...]) -> bytes:
    for t in texts:
        check(t.isascii() and not (set(t) & set(',<>')), f'invalid CSV label {t!r}')
    lines = ['NO,TEXT,Popup,IMAGE,Enabled,Enabled2']
    lines += [f'{i},{t},Popup,blank,1,3' for i, t in enumerate(texts, 1)]
    return b'\xef\xbb\xbf' + ('\r\n'.join(lines) + '\r\n').encode()


def csv_pack(items: list[tuple[str, bytes]]) -> bytes:
    pool, offs = bytearray(4), {}

    def intern(v: str) -> int:
        if v not in offs:
            offs[v] = len(pool)
            pool.extend(v.encode() + b'\0')
            pool.extend(bytes(-len(pool) % 4))
        return offs[v]

    for name, _ in items:
        intern('modelCSV')
        intern(name)
        intern(f'{name}.cvm')

    out = bytearray(NBR.MAGIC)
    out += struct.pack('>II', 1, 8 + len(pool)) + pool
    table = len(out)
    out += bytes(12 + 16 * len(items))
    files = []
    for name, data in items:
        fn = f'{name}.cvm'
        files.append((NBR.fnv1a(fn), intern(fn), len(out), len(data)))
        out += data + bytes(-len(data) % 4)
    struct.pack_into('>III', out, table, 2, len(out) - table, len(items))
    for i, e in enumerate(sorted(files)):
        struct.pack_into('>4I', out, table + 12 + 16 * i, *e)
    out += struct.pack('>4I', 0x20001, 16 + 36 * len(items), len(items), len(items))
    defs = len(out)
    out += bytes(36 * len(items))
    out += struct.pack('>II', 0xFFFFFFFF, 8)
    for i, (name, _) in enumerate(items):
        prop = len(out)
        struct.pack_into('>9I', out, defs + 36 * i, intern(name), intern('modelCSV'), 0,
                         0xFFFFFFFF, 0, 1, 0xFFFFFFFF, 0xFFFFFFFF, prop)
        out += struct.pack('>5I', 0x20002, 20, 1, 1, intern(f'{name}.cvm'))
    out += struct.pack('>II', 0xFFFFFFFF, 8)
    return bytes(out)


def template_ids(rec: bytes | bytearray) -> tuple[int, ...]:
    n = u32(rec, 69)
    check(len(rec) == 77 + 20 * n + 12, f'unexpected 0x10008 form ({len(rec)} B, {n} entries)')
    return (20, 65) + tuple(77 + 20 * i for i in range(n))


class Y51Page(M.Management):
    def __init__(self, img: bytes, pool):
        self.img, self.pool = img, pool
        self.schemas = FP.P.load_schemas(img)
        self.recs = N.split(SL.set_bytes(BASE))
        self.objs = FP.SZ.objects(self.recs, pool)
        self.raw = [bytearray(r.to_bytes()) for r in self.recs]
        self.src = FP.by_object(self.raw)
        check(
            self.objs[MENU_OBJ]['name'] == 'Menu'
            and self.objs[ROW_OBJ]['name'] == 'DateFormat'
            and self.objs[SELECT_OBJ]['name'] == 'MenuItem_Select'
            and self.objs[LIST_OBJ]['name'] == 'List'
            and self.objs[ITEM_OBJ]['name'] == 'ListItem'
            and self.objs[NAME_OBJ]['parent'] == SELECT_OBJ,
            'Y5_1 stock structure mismatch',
        )
        self.next_id = max(self.objs) + 1
        self.removed, self.added, self.groups, self.refs = [], [], [], []
        header = FP.A.parse_header(FP.A.Record(0, self.recs[0].to_bytes()), pool.text)
        gi = [i for i, r in enumerate(self.recs) if r.tag == 0x1000B]
        self.group_budget = {id(self.raw[i]): header['groups'][n] for n, i in enumerate(gi)}
        self.gone = set()
        for root in DROP_MENU + DROP_ROOT:
            self.gone |= FP.SZ.subtree(self.objs, root)
        self.drop_subtrees(DROP_MENU + DROP_ROOT)
        ob = self.ob()
        put(self.seq[ob[MENU_OBJ][0]], 16, self.objs[MENU_OBJ]['n'] - len(DROP_MENU))
        put(self.seq[ob[ROOT_OBJ][0]], 16, self.objs[ROOT_OBJ]['n'] - len(DROP_ROOT))

    def template(self, kind: str, length: int, test=lambda r: True):
        return next(r for r in self.raw if len(r) == length and FP.pool_name(self, r) == kind and test(r))

    def write(self, owner, event, order, name, value=None, source=None):
        check(source is None, 'Y51Page.write supports literal values only')
        r = bytearray(self.template('controlAppVariable', 46, lambda x: u32(x, 32) == 0x11))
        put(r, 32, 0x81)
        put(r, 20, owner)
        put(r, 24, event)
        put(r, 28, order)
        self.private(r, 36, name)
        v_s = str(value)
        if self.pool.find(v_s) is None:
            self.private(r, 41, v_s)
        else:
            put(r, 41, self.pool.find(v_s))
        return r

    def clone(self, root: int, preserve: bool = False):
        sub = FP.SZ.subtree(self.objs, root)
        a, b = FP.SZ.span(self.recs, self.objs, sub, root)
        mapping = {old: self.take_id() for old in sorted(sub)}
        out = []
        for src in self.raw[a:b]:
            r = bytearray(src)
            for off, kind in FP.P.typed_fields(bytes(r), self.pool, self.schemas):
                if kind == 'obj' and u32(r, off) in mapping:
                    put(r, off, mapping[u32(r, off)])
            if u32(r, 0) == 0x10008:
                for off in template_ids(r):
                    if u32(r, off) in mapping:
                        put(r, off, mapping[u32(r, off)])
            if u32(r, 0) == 0x1000B:
                self.group_budget[id(r)] = self.group_budget[id(src)]
            out.append(r)
        return self._without_gone(out), mapping

    def _without_gone(self, recs):
        def names_gone(r):
            return any(
                kind == 'obj' and u32(r, off) in self.gone and u32(r, off) > 64
                for off, kind in FP.P.typed_fields(bytes(r), self.pool, self.schemas)
            )
        out, k = [], 0
        while k < len(recs):
            r = recs[k]
            if u32(r, 0) != 0x10006:
                out.append(r)
                k += 1
                continue
            n = u32(r, 16)
            acts = recs[k + 1:k + 1 + n]
            keep = [a for a in acts if not names_gone(a)]
            if keep or not n:
                put(r, 16, len(keep))
                out += [r] + keep
            else:
                head = next(j for j in range(len(out) - 1, -1, -1) if u32(out[j], 0) == 0x10003)
                put(out[head], 8, u32(out[head], 8) - 1)
            k += 1 + n
        check(not any(names_gone(r) for r in out), 'cloned record still references dropped object')
        return out


def _rename_strings(pg: Y51Page, recs, old: str, new: str) -> int:
    o = pg.pool.find(old)
    check(o is not None, f'{old} not found in stock string pool')
    n = 0
    for r in recs:
        for off, kind in FP.P.typed_fields(bytes(r), pg.pool, pg.schemas):
            if kind in ('str', 'text') and u32(r, off) == o:
                pg.private(r, off, new)
                n += 1
    return n


def _set_model_clip(pg: Y51Page, recs, by, lst: int, model_name: str):
    at = next(i for i in by[lst] if u32(recs[i], 0) == 0x1000A and u32(recs[i], 24) == MODEL_CLIP)
    c = recs[at]
    check(
        len(c) == 58 and u32(c, 12) == 1
        and struct.unpack_from('>5I', c, 28) == (1, 2, 1, pg.pool.find('model'), 0)
        and u32(c, 50) == 0 and u32(c, 54) == pg.pool.find(STOCK_MODEL),
        'Y5_1 model clip form mismatch',
    )
    new = bytearray(c)
    pg.private(new, 54, model_name)
    recs[at] = new


def _add_value_field(pg: Y51Page, out, by, sel: int, name: int, var_name: str):
    oid = pg.take_id()
    head = bytearray(out[by[name][0]])
    put(head, 20, oid)
    put(head, 8, 2)
    put(head, 16, 0)
    box = FP.owned(pg.raw[FP.comp(pg.raw, pg.src[SUMMARY_BOX], 'objectBase', pg.pool)], oid)
    text = FP.owned(pg.raw[FP.comp(pg.raw, pg.src[SUMMARY_TEXT], 'drawText', pg.pool)], oid)
    check(
        u32(box, 28) == 3 and u32(text, 28) == 0x40000011
        and len(text) == 57 and text[36] == 1 and u32(text, 37) == 3,
        'Y5_1 summary text form mismatch',
    )
    pg.literal(text, ' ')
    at = by[name][-1] + 1
    out[at:at] = [head, box, text]
    pg.bind(out, oid, var_name, u32(text, 24), 'text')
    s = out[FP.by_object(out)[sel][0]]
    put(s, 16, u32(s, 16) + 1)


def _configure_row(pg: Y51Page, out, m: dict[int, int], k: int, spec: dict):
    by = FP.by_object(out)
    sel, lst, _item, name = (m[o] for o in (SELECT_OBJ, LIST_OBJ, ITEM_OBJ, NAME_OBJ))
    n_choices = len(spec['labels'])
    check(1 <= n_choices <= 8, f'row {spec["title"]} choice count {n_choices} out of 1..8')
    check(_rename_strings(pg, out, STOCK_VAR, spec['value']) >= 5, f'{STOCK_VAR} rename')

    rcv = out[FP.comp(out, by[m[ROW_OBJ]], 'controlValue', pg.pool)]
    check(u32(rcv, 28) == 2 and struct.unpack_from('>f', rcv, 32)[0] == 2.0, 'DateFormat value form')
    struct.pack_into('>f', rcv, 32, float(n_choices - 1))

    base = out[FP.comp(out, by[m[ROW_OBJ]], 'objectBase', pg.pool)]
    check(u32(base, 28) == 3 and struct.unpack_from('>f', base, 36)[0] == 4 * ROW_PITCH, 'DateFormat y')
    struct.pack_into('>f', base, 36, k * ROW_PITCH)

    lb = out[FP.comp(out, by[lst], 'objectBase', pg.pool)]
    check(u32(lb, 28) == 0xD3 and len(lb) == 68, 'Y5_1 List objectBase form')
    struct.pack_into('>f', lb, 36, -ROW_PITCH * k)

    _set_model_clip(pg, out, by, lst, spec['model'])
    cv = out[FP.comp(out, by[lst], 'controlValue', pg.pool)]
    check(u32(cv, 28) == 0xA and struct.unpack_from('>f', cv, 32)[0] == 2.0, 'Y5_1 List cap form')
    struct.pack_into('>f', cv, 32, float(n_choices - 1))

    by = FP.by_object(out)
    pg.literal(out[FP.comp(out, by[name], 'drawText', pg.pool)], spec['title'])
    for old in SUMMARY_OBJS:
        M.move_hidden(out[FP.comp(out, by[m[old]], 'objectBase', pg.pool)])
    _add_value_field(pg, out, FP.by_object(out), sel, name, spec['text'])


def _wire_menu_notice(pg: Y51Page, select_ids: set[int]) -> bytes:
    stock = None
    i = 0
    while i < len(pg.seq):
        r = pg.seq[i]
        if (len(r) >= 24 and u32(r, 0) == 0x10006
                and FP.pool_name(pg, r) == 'keyEvent'
                and pg.pool.text(u32(r, 20)) == 'Menu'
                and u32(r, 24) in select_ids):
            count = u32(r, 16)
            j = next(j for j in range(i + 1, i + 1 + count)
                     if FP.pool_name(pg, pg.seq[j]) == 'controlAppState')
            a = pg.seq[j]
            check(len(a) == 45 and u32(a, 32) == 5 and pg.pool.text(u32(a, 36)) == 'Return',
                  'DateFormat MENU Return form')
            stock = stock or bytes(a)
            pg.seq[j] = pg.write(u32(a, 20), u32(a, 24), u32(a, 28), VAR_KEY, KEY_MENU)
            pg.removed.append(bytes(a))
            pg.added.append(pg.seq[j])
        i += 1
    check(stock is not None, 'no row MENU Return found')
    return stock


def _add_var_request(pg: Y51Page, stock_req: bytes, var_name: str, req_text: str):
    ob = pg.ob()
    root = ob[ROOT_OBJ]
    tmpl = next(r for r in pg.raw if len(r) == 41
                and FP.pool_name(pg, r) == 'appVariableChangeEvent'
                and u32(r, 32) == 1 and u32(r, 16) == 1)
    local = max(FP.P.local_ids(pg.seq, root) | {0}) + 1
    ev = bytearray(tmpl)
    put(ev, 24, ROOT_OBJ)
    put(ev, 28, local)
    put(ev, 16, 1)
    pg.private(ev, 36, var_name)
    act = bytearray(stock_req)
    put(act, 20, ROOT_OBJ)
    put(act, 24, local)
    put(act, 28, 1)
    pg.private(act, 36, req_text)
    at = root[-1] + 1
    pg.seq[at:at] = [ev, act]
    pg.added += [ev, act]
    head = pg.seq[root[0]]
    put(head, 8, u32(head, 8) + 1)


def _wire_enter_focus(pg: Y51Page):
    ob = pg.ob()
    at = next(i for i in ob[ROOT_OBJ] if FP.pool_name(pg, pg.seq[i]) == 'screenEvent')
    ev = pg.seq[at]
    src = next(r for r in pg.raw if len(r) == 45
               and FP.pool_name(pg, r) == 'controlFocus'
               and u32(r, 20) == 4579 and u32(r, 32) == 0x11
               and pg.pool.text(u32(r, 40)) == STOCK_FOCUS)
    f = bytearray(src)
    put(f, 20, ROOT_OBJ)
    put(f, 24, u32(ev, 28))
    pg.private(f, 40, VAR_FOCUS)
    acts = pg.seq[at + 1:at + 1 + u32(ev, 16)]
    put(f, 28, max((u32(a, 28) for a in acts), default=0) + 1)
    pg.seq.insert(at + 1 + u32(ev, 16), f)
    pg.added.append(f)
    put(ev, 16, u32(ev, 16) + 1)


def _enter_write(pg: Y51Page, var_name: str, value: int):
    ob = pg.ob()
    at = next(i for i in ob[ROOT_OBJ] if FP.pool_name(pg, pg.seq[i]) == 'screenEvent')
    ev = pg.seq[at]
    acts = pg.seq[at + 1:at + 1 + u32(ev, 16)]
    order = max((u32(a, 28) for a in acts), default=0) + 1
    w = pg.write(ROOT_OBJ, u32(ev, 28), order, var_name, value)
    pg.seq.insert(at + 1 + u32(ev, 16), w)
    pg.added.append(w)
    put(ev, 16, u32(ev, 16) + 1)


def _build_y51_page(img: bytes, pool, title_text: str, row_specs: tuple[dict, ...],
                    clear_home_go: bool):
    check(1 <= len(row_specs) <= 6, f'Y5_1 supports 1..6 rows, got {len(row_specs)}')
    pg = Y51Page(img, pool)

    clones = [pg.clone(ROW_OBJ) for _ in row_specs[1:]]

    ob = pg.ob()
    a = ob[ROW_OBJ][0]
    b = max(i for o in FP.SZ.subtree(pg.objs, ROW_OBJ) for i in ob[o]) + 1
    out0 = pg.seq[a:b]
    before0 = list(out0)
    m0 = {o: o for o in FP.SZ.subtree(pg.objs, ROW_OBJ)}
    _configure_row(pg, out0, m0, 0, row_specs[0])
    pg.seq[a:b] = out0
    old_ids, new_ids = {id(r) for r in before0}, {id(r) for r in out0}
    pg.added += [r for r in out0 if id(r) not in old_ids]
    pg.removed += [bytes(r) for r in before0 if id(r) not in new_ids]

    select_ids = [m0[SELECT_OBJ]]
    extra_recs = []
    for k, ((cout, cm), spec) in enumerate(zip(clones, row_specs[1:]), start=1):
        _configure_row(pg, cout, cm, k, spec)
        extra_recs += cout
        select_ids.append(cm[SELECT_OBJ])
    if extra_recs:
        pg.seq[a + len(out0):a + len(out0)] = extra_recs
        pg.added += extra_recs
        pg.groups += [pg.group_budget[id(r)] for r in extra_recs if u32(r, 0) == 0x1000B]
        put(pg.seq[pg.ob()[MENU_OBJ][0]], 16, u32(pg.seq[pg.ob()[MENU_OBJ][0]], 16) + len(clones))

    t = pg.seq[FP.comp(pg.seq, pg.ob()[HEADER_TITLE], 'drawText', pool)]
    pg.literal(t, title_text)

    _rename_strings(pg, pg.seq, STOCK_FOCUS, VAR_FOCUS)
    _wire_enter_focus(pg)
    if clear_home_go:
        _enter_write(pg, HOME_GO_VAR, 0)

    stock_ret = _wire_menu_notice(pg, set(select_ids))
    _add_var_request(pg, stock_ret, VAR_BACK, BACK_TEXT)

    page, refs = pg.finish(BASE)
    return page, refs, select_ids


def _build_nbr_page_pack(pages: list[tuple[str, bytes]], machine: str, trans: tuple) -> bytes:
    pool, offs = bytearray(4), {}

    def intern(s: str) -> int:
        if s not in offs:
            offs[s] = len(pool)
            pool.extend(s.encode() + b'\0')
            pool.extend(bytes(-len(pool) % 4))
        return offs[s]

    intern(INDEX_NAME)
    for n, _ in pages:
        intern(n)
    states = []
    for a, b, _ in trans:
        for s in (a, b):
            if s not in states:
                states.append(s)
    for t in [machine] + states + [e for *_, e in trans]:
        intern(t)

    sm = struct.pack('>III', 0x50001, 12, 1)
    sm += struct.pack('>II9I', 0x50002, 44, len(states), 0, 0, 0, 0, 0, 0, len(trans), offs[machine])
    for st in states:
        sm += struct.pack('>II3I', 0x50003, 20, offs[st], 0, 0)
    for a, b, e in trans:
        sm += struct.pack('>II4I', 0x50004, 24, offs[a], offs[b], offs[e], 0)

    head = b'NBR\0' + struct.pack('>II', SL.VERSION, 0)
    pool_rec = struct.pack('>II', 1, 8 + len(pool)) + pool
    index_len = 8 + 8 + 32 * len(pages)
    at = len(head) + len(pool_rec) + index_len + len(sm) + len(SL.END)
    rows, body = [], b''
    for name, page in pages:
        check(page.endswith(SL.END), f'page {name} missing NBU end record')
        rows.append((NBR.fnv1a(name), offs[name], 1, at + len(body)) + SL.ROW_TAIL)
        body += page
    rows.sort()
    index = struct.pack('>IIII', 0x10001, index_len, offs[INDEX_NAME], len(rows))
    index += b''.join(struct.pack('>8I', *r) for r in rows)
    return head + pool_rec + index + sm + SL.END + body


def _ft4_file(pages, trans, machine, variables, texts, extra_nbr: bytes) -> tuple[bytes, dict]:
    pack = _build_nbr_page_pack([(n, p[0]) for n, p in pages], machine=machine, trans=trans)
    rows = {n: o for n, o, _h in SL.native_rows(pack)}
    refs = [(rows[n] + o, t) for n, (_p, rs) in pages for o, t in rs]
    strings = list(dict.fromkeys(t for _o, t in refs))

    out = bytearray(4 * HEADER_WORDS)
    out += b'\0' * (-len(out) % 8)

    def place(data: bytes, align: int = 4) -> int:
        nonlocal out
        out += b'\0' * (-len(out) % align)
        at = len(out)
        out += data
        return at

    pooled: dict[str, int] = {}

    def text_at(s: str) -> int:
        if s not in pooled:
            pooled[s] = place(s.encode() + b'\0', 1)
        return pooled[s]

    strs_off = place(b''.join(struct.pack('<I', text_at(t)) for t in strings))
    txt_offs = [text_at(t) for t in texts]
    texts_off = place(b''.join(struct.pack('<I', t) for t in txt_offs))
    var_rows = []
    for ty, name, first in variables:
        n_off = place(name.encode() + b'\0', 1)
        var_rows.append((ty, n_off, text_at(first) if ty == VAR_TEXT else first))
    refs_off = place(b''.join(struct.pack('<II', o, strings.index(t)) for o, t in refs))
    vars_off = place(b''.join(struct.pack('<3I', *v) for v in var_rows))
    logo_off = place(extra_nbr, 8) if extra_nbr else 0
    pack_off = place(pack, 8)

    hdr = struct.pack(
        '<13I', FT4_MAGIC, pack_off, len(pack), strs_off, len(strings),
        len(refs), refs_off, len(variables), vars_off, logo_off, len(extra_nbr),
        texts_off, len(texts),
    )
    hdr += machine.encode().ljust(12, b'\0')[:12]
    hdr += struct.pack('<I', len(out))
    assert len(hdr) == 4 * HEADER_WORDS
    out[:len(hdr)] = hdr
    return bytes(out), {
        'file_bytes': len(out),
        'pack_bytes': len(pack),
        'csv_pack_bytes': len(extra_nbr),
        'n_strings': len(strings),
        'n_refs': len(refs),
        'n_vars': len(variables),
        'n_texts': len(texts),
        'pages': {n: len(p[0]) for n, p in pages},
    }


def variables(row0_p1: int = 0):
    """Exact variable table order (must match dmf_ui.c enum dmf_var_id!)."""
    return [
        (VAR_INT,  VAR_KEY,      0),        # 0: DV_KEY
        (VAR_INT,  VAR_FOCUS,    row0_p1),  # 1: DV_FOCUS
        (VAR_INT,  VAR_BACK,     0),        # 2: DV_BACK
        (VAR_INT,  'DM_Row0_P1', row0_p1),  # 3: DV_ROW0_P1
        (VAR_INT,  'DM_AfsV',    0),        # 4: DV_AFS_V (DMF_DEF_AFS_RING = 0)
        (VAR_INT,  'DM_AfcV',    0),        # 5: DV_AFC_V (DMF_DEF_AFC_RING = 0)
        (VAR_INT,  'DM_RetV',    1),        # 6: DV_RET_V (DMF_DEF_AFC_RETURN = 1)
        (VAR_TEXT, 'DM_AfsT',    ' '),      # 7: DV_AFS_T
        (VAR_TEXT, 'DM_AfcT',    ' '),      # 8: DV_AFC_T
        (VAR_TEXT, 'DM_RetT',    ' '),      # 9: DV_RET_T
    ]


def _check_page(page: bytes, img: bytes, pool):
    shape = FP.check_page(page, img, pool, base=BASE)
    for r in N.split(page):
        if r.tag == 0x10008:
            d = r.to_bytes()
            for off in template_ids(d):
                v = u32(d, off)
                check(v in (0, 0xFFFFFFFF) or v in shape['objects'],
                      f'0x10008 list template references missing object {v}')
    return shape


def _check_ft4_header(data: bytes) -> None:
    check(len(data) >= 4 * HEADER_WORDS, 'FT4S file truncated')
    vals = struct.unpack_from('<13I', data, 0)
    (magic, pack_off, pack_len, strs_off, n_str,
     n_refs, refs_off, n_vars, vars_off, logo_off, logo_len,
     texts_off, n_texts) = vals
    machine = data[52:64].split(b'\0', 1)[0].decode('ascii')
    file_len = struct.unpack_from('<I', data, 64)[0]
    check(magic == FT4_MAGIC, f'bad FT4S magic 0x{magic:08X}')
    check(file_len == len(data), f'FT4S file_len {file_len} != actual {len(data)}')
    check(machine == MACHINE, f'FT4S machine {machine!r} != {MACHINE!r}')
    check(pack_off + pack_len <= file_len, 'pack out of bounds')
    check(strs_off + 4 * n_str <= file_len, 'strs out of bounds')
    check(refs_off + 8 * n_refs <= file_len, 'refs out of bounds')
    check(vars_off + 12 * n_vars <= file_len, 'vars out of bounds')
    check(texts_off + 4 * n_texts <= file_len, 'texts out of bounds')
    check(logo_off + logo_len <= file_len, 'logo/csv pack out of bounds')


def build() -> tuple[bytes, dict]:
    check_schema(variables(row0_p1=0))
    _bind_rom()
    img, pool = FP.stock_pool()

    p1, refs1, sel1 = _build_y51_page(
        img, pool, 'AlwaysDMF', P1_ROWS, clear_home_go=True,
    )
    _check_page(p1, img, pool)

    seen_models: dict[str, bytes] = {}
    for spec in P1_ROWS:
        if spec['model'] not in seen_models:
            seen_models[spec['model']] = rows_csv(spec['labels'])
    model_items = list(seen_models.items())
    extra_nbr = csv_pack(model_items)

    vars_list = variables(row0_p1=sel1[0])
    declared = {n for _ty, n, _v in vars_list}
    non_vars = {BACK_TEXT, HOME_GO_VAR, *(n for n, _ in model_items)}
    for _o, t in refs1:
        if t.startswith('DM_') and t not in non_vars and t not in declared:
            raise ValueError(f'undeclared DM_ symbol in page pack: {t!r}')

    data, info = _ft4_file(
        [(PAGE1, (p1, refs1))],
        TRANSITIONS, MACHINE, vars_list, TEXTS, extra_nbr,
    )
    _check_ft4_header(data)
    info['row0_p1'] = sel1[0]
    info['sha256'] = hashlib.sha256(data).hexdigest()
    return data, info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', type=pathlib.Path, default=PROJ / 'release' / 'UI',
                    help='output directory (writes ALWAYSDMF.BIN)')
    a = ap.parse_args()
    data, info = build()
    a.out.mkdir(parents=True, exist_ok=True)
    dst = a.out / 'ALWAYSDMF.BIN'
    dst.write_bytes(data)
    print(f'{dst}  {len(data)} B  sha256 {info["sha256"][:16]}')
    print(f'  vars={info["n_vars"]} texts={info["n_texts"]} refs={info["n_refs"]} '
          f'pages={info["pages"]} row0_p1={info["row0_p1"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
