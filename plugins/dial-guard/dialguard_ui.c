/* dialguard_ui.c -- DialGuard v0.1.1 Loader v4 Home UI, DIALGRD.TXT dump & persistence.
 *
 * Compiled as one strict -fropi Thumb translation unit (no linker, no .rodata,
 * no writable globals, no string literals, no compiler libcalls) via
 * build_v4.compile_unit(), and .incbin'd into dialguard.S.
 *
 * Single-file zero-dependency UI on the fpSup Home page (min_svc = 5):
 *   1. "DialGuard"   (SL_ROW_TOGGLE: Off / On, default On)
 *   2. "DG Scope"    (SL_ROW_LIST:   STILL / ALL, default STILL)
 *   3. "DG DumpLog"  (SL_ROW_ACTION: writes fixed 512 B \fpSup\DIALGRD.TXT;
 *                     right-hand value shows compact "A:XX B:XX" / OK / ERR)
 *
 * Safe self-writeback persistence:
 *   - Persists 32-byte checksummed dg_cfg in place at DG_CFG_FILE_OFF (0x38).
 *   - Always verifies svc->file_is(svc, path, block, 48) == SL_OK before
 *     opening mode 7, checks busy/still-saving/recording flags before I/O
 *     and re-checks before CTOR & WRITE, uses uncached alias + dcache()
 *     + read-back verification.
 */
#include <stdint.h>
#include "sloader4.h"
#include "dialguard_abi.h"

typedef uint32_t u32;
typedef uint8_t  u8;

/* Firmware file I/O & busy-state addresses (Sigma fp Ver.5.02). */
#define DG_F_CTOR         0xC0365E90u
#define DG_F_OPEN         0xC0365FB0u
#define DG_F_READ         0xC0366060u
#define DG_F_WRITE        0xC03660E8u
#define DG_F_SEEK         0xC03661E0u
#define DG_F_CLOSE        0xC0366020u
#define DG_F_DTOR         0xC0365ED0u
#define DG_F_DCACHE       0xC000E91Cu

#define DG_MOV_SELECTOR    0xC347D1D4u
#define DG_MOVREC_DEFAULT  0xC347E08Fu
#define DG_MOVREC_SEL21    0xC3476609u
#define DG_XMP_FOBJ_PTR    0xC358E140u
#define DG_MOV_ACTIVE      0xC35A952Cu
#define DG_GUARD_SYSSTATUS 0xC3033FFCu
#define DG_ADDR_REC_FLAGS  0xC30338C8u /* SysStatus[+0x7C..+0x7F]: StillExp/Save/MovSave/Proc */
#define DG_ADDR_MOVIE_REC  0xC30338D0u /* SysStatus[+0x84]: MovieRecording (MOV + CinemaDNG) */

#define DG_W(a)           (*(volatile u32 *)(uintptr_t)(a))
#define DG_B8(a)          (*(volatile u8 *)(uintptr_t)(a))

typedef u32 (*dg_fw1)(u32);
typedef u32 (*dg_fw2)(u32, u32);
typedef u32 (*dg_fw3)(u32, u32, u32);
typedef u32 (*dg_fw4)(u32, u32, u32, u32);

/* Resident UI context in scratch + 0x000..0x3FF (1024 B).
 * scratch + 0x400..0x7FF (1024 B) = XC_File + cfg readback scratch.
 * scratch + 0x800..0x9FF (512 B)  = fixed-size DIALGRD.TXT DMA write buffer. */
struct dg_ui_ctx {
    const struct sl_svc *svc;
    void *block;
    struct dg_state *state;
    struct dg_cfg *cfg;
    u32 fobj_cached;             /* scratch + 0x400 */
    u32 dump_cached;             /* scratch + 0x800 */
    int row_idx[3];
    u32 saves;
    u32 save_fails;
    u32 refused;

    struct sl_row rows[3];
    const char *scope_choices[2];

    char path[64];               /* own .BIN path from svc->self_path */
    char log_path[64];           /* \fpSup\DIALGRD.TXT                */
    char dump_val[24];           /* right-hand status for DG DumpLog  */

    /* Resident ASCII strings populated from immediates (zero .rodata) */
    u32 s_t_main[3];             /* "DialGuard"   */
    u32 s_t_scope[3];            /* "DG Scope"    */
    u32 s_t_dump[3];             /* "DG DumpLog"  */
    u32 s_still[2];              /* "STILL"       */
    u32 s_all[1];                /* "ALL"         */
};

typedef char dg_ui_ctx_fit_chk[(sizeof(struct dg_ui_ctx) <= 0x400u) ? 1 : -1];

/* Align SP to 8 bytes before calling firmware file I/O from UI thread. */
static u32 dg_aligned_call(u32 (*fn)(uintptr_t), uintptr_t arg)
{
    register u32 _r0 __asm__("r0") = (u32)arg;
    register u32 (*_fn)(uintptr_t) __asm__("r3") = fn;
    __asm__ volatile(
        "mov r4, sp\n\t"
        "bic r5, r4, #7\n\t"
        "mov sp, r5\n\t"
        "blx %1\n\t"
        "mov sp, r4"
        : "+r"(_r0), "+r"(_fn)
        :
        : "r1", "r2", "r4", "r5", "r12", "lr", "cc", "memory");
    return _r0;
}

static u32 dg_aligned_call2(u32 (*fn)(uintptr_t, int), uintptr_t arg, int v)
{
    register u32 _r0 __asm__("r0") = (u32)arg;
    register int _r1 __asm__("r1") = v;
    register u32 (*_fn)(uintptr_t, int) __asm__("r3") = fn;
    __asm__ volatile(
        "mov r4, sp\n\t"
        "bic r5, r4, #7\n\t"
        "mov sp, r5\n\t"
        "blx %2\n\t"
        "mov sp, r4"
        : "+r"(_r0), "+r"(_r1), "+r"(_fn)
        :
        : "r2", "r4", "r5", "r12", "lr", "cc", "memory");
    return _r0;
}

static void dg_zero(void *dst, u32 n)
{
    volatile u8 *p = (volatile u8 *)dst;
    while (n--) *p++ = 0u;
}

static void dg_strcpy(char *dst, const char *src, u32 cap)
{
    u32 i = 0u;
    if (!cap) return;
    if (src) {
        while (src[i] && i + 1u < cap) {
            dst[i] = src[i];
            ++i;
        }
    }
    dst[i] = 0;
}

static u32 dg_uca(const struct sl_svc *svc, u32 a)
{
    if (svc && svc->version >= 5u && svc->uncached)
        return (u32)(uintptr_t)svc->uncached(svc, (const void *)(uintptr_t)a);
    return a >= 0xC0000000u ? (a - SL_ALIAS) : a;
}

static char dg_hex(u32 nibble)
{
    nibble &= 0xFu;
    return (char)(nibble < 10u ? ('0' + nibble) : ('A' + (nibble - 10u)));
}

static void dg_put_hex2(char *p, u32 v)
{
    p[0] = dg_hex(v >> 4);
    p[1] = dg_hex(v);
}

static void dg_put_hex4(char *p, u32 v)
{
    p[0] = dg_hex(v >> 12);
    p[1] = dg_hex(v >> 8);
    p[2] = dg_hex(v >> 4);
    p[3] = dg_hex(v);
}

static void dg_put_hex8(char *p, u32 v)
{
    dg_put_hex4(p, v >> 16);
    dg_put_hex4(p + 4, v);
}

static void dg_validate_cfg(struct dg_cfg *c)
{
    int valid = (c->magic == DG_CFG_MAGIC && c->cfg_ver == DG_CFG_VER
                 && c->checksum == dg_cfg_checksum(c));
    if (!valid) {
        c->magic = DG_CFG_MAGIC;
        c->cfg_ver = DG_CFG_VER;
        c->enabled = DG_DEF_ENABLED;
        c->scope = DG_DEF_SCOPE;
        c->reserved0 = 0u;
        c->reserved1 = 0u;
        c->reserved2 = 0u;
        c->reserved3 = 0u;
        c->reserved4 = 0u;
        c->reserved5 = 0u;
    }
}

static void dg_mirror_cfg(struct dg_cfg *c, struct dg_state *st)
{
    c->magic = DG_CFG_MAGIC;
    c->cfg_ver = DG_CFG_VER;
    c->enabled = c->enabled ? 1u : 0u;
    if (c->scope >= DG_SCOPE_COUNT) c->scope = DG_DEF_SCOPE;
    c->checksum = dg_cfg_checksum(c);

    st->enabled = c->enabled;
    st->scope = c->scope;
}

static int dg_busy(void)
{
    u32 sel = DG_W(DG_MOV_SELECTOR) == 0x21u ? DG_MOVREC_SEL21 : DG_MOVREC_DEFAULT;
    if (DG_B8(sel) || DG_W(DG_XMP_FOBJ_PTR) || DG_B8(DG_MOV_ACTIVE)) return 1;
    if ((DG_B8(DG_GUARD_SYSSTATUS) & 1u)
        && (DG_W(DG_ADDR_REC_FLAGS) || DG_B8(DG_ADDR_MOVIE_REC)))
        return 1;
    return 0;
}

static void dg_build_log_path(char *out, const char *self)
{
    u32 cut = 0u, o = 0u;
    if (self) {
        for (u32 i = 0u; self[i] && i < 48u; ++i) {
            if (self[i] == '\\' || self[i] == '/') cut = i;
        }
    }
    if (cut) {
        for (u32 i = 0u; i <= cut; ++i) out[o++] = self[i];
    } else {
        out[o++] = '\\'; out[o++] = 'f'; out[o++] = 'p';
        out[o++] = 'S';  out[o++] = 'u'; out[o++] = 'p'; out[o++] = '\\';
    }
    out[o++] = 'D'; out[o++] = 'I'; out[o++] = 'A'; out[o++] = 'L';
    out[o++] = 'G'; out[o++] = 'R'; out[o++] = 'D'; out[o++] = '.';
    out[o++] = 'T'; out[o++] = 'X'; out[o++] = 'T'; out[o] = 0;
}

static void dg_format_dump_val(struct dg_ui_ctx *u, u32 status)
{
    /* status: 0=idle("A:XX B:XX"), 1=OK("OK A:XX B:XX"), 2=ERR("ERR") */
    char *p = u->dump_val;
    u32 i = 0u;
    if (status == 2u) {
        p[0] = 'E'; p[1] = 'R'; p[2] = 'R'; p[3] = 0;
        return;
    }
    if (status == 1u) {
        p[i++] = 'O'; p[i++] = 'K'; p[i++] = ' ';
    }
    p[i++] = 'A'; p[i++] = ':';
    dg_put_hex2(p + i, u->state->n_allow);
    i += 2u;
    p[i++] = ' '; p[i++] = 'B'; p[i++] = ':';
    dg_put_hex2(p + i, u->state->n_block_nos1);
    i += 2u;
    p[i] = 0;
}

static void dg_refresh_dump_row(struct dg_ui_ctx *u)
{
    const struct sl_svc *svc = u->svc;
    if (!svc || !svc->page_refresh) return;

    if (svc->page_count && svc->page_row) {
        u32 n = svc->page_count(svc);
        if (n > SL_PAGE_MAX) n = SL_PAGE_MAX;
        for (u32 i = 0u; i < n; ++i) {
            if (svc->page_row(svc, i) == &u->rows[2]) {
                svc->page_refresh(svc, (int)i);
                return;
            }
        }
        return;
    }

    if (u->row_idx[2] >= 0)
        svc->page_refresh(svc, u->row_idx[2]);
}

/* Safe in-place 32-byte dg_cfg writeback into DialGuard's own .BIN at 0x38. */
static u32 dg_save_cfg(struct dg_ui_ctx *u)
{
    if (dg_busy()) { u->refused++; return 0u; }
    if (!u->path[0] || !u->svc || u->svc->version < 5u || !u->svc->file_is) {
        u->save_fails++;
        return 0u;
    }
    if (u->svc->file_is(u->svc, u->path, u->block, DG_SL4_HDR_LEN) != SL_OK) {
        u->save_fails++;
        return 0u;
    }

    u->cfg->checksum = dg_cfg_checksum(u->cfg);
    u32 fo = dg_uca(u->svc, u->fobj_cached);
    u32 back_c = u->fobj_cached + 0x300u;
    u32 back_u = dg_uca(u->svc, back_c);
    const u32 *src = (const u32 *)u->cfg;
    for (u32 i = 0u; i < 0x300u / 4u; ++i)
        DG_W(u->fobj_cached + 4u * i) = 0u;
    for (u32 i = 0u; i < DG_CFG_SIZE / 4u; ++i)
        DG_W(back_c + 0x40u + 4u * i) = src[i];
    ((void (*)(void))DG_F_DCACHE)();

    if (dg_busy()) { u->refused++; return 0u; }

    u32 ok = 0u, busy_abort = 0u;
    ((dg_fw2)DG_F_CTOR)(fo, 1u);
    if (((dg_fw3)DG_F_OPEN)(fo, (u32)(uintptr_t)u->path, 7u)) {
        if (dg_busy()) {
            busy_abort = 1u;
        } else if (((dg_fw3)DG_F_SEEK)(fo, DG_CFG_FILE_OFF, 0u)) {
            if (dg_busy()) {
                busy_abort = 1u;
            } else if (((dg_fw3)DG_F_WRITE)(fo, back_u + 0x40u, DG_CFG_SIZE)
                && ((dg_fw3)DG_F_SEEK)(fo, DG_CFG_FILE_OFF, 0u)) {
                DG_W(back_c + 0x20u) = 0u;
                ((void (*)(void))DG_F_DCACHE)();
                ((dg_fw4)DG_F_READ)(fo, back_u, DG_CFG_SIZE, back_u + 0x20u);
                ((void (*)(void))DG_F_DCACHE)();
                ok = (DG_W(back_c + 0x20u) == DG_CFG_SIZE) ? 1u : 0u;
                for (u32 i = 0u; ok && i < DG_CFG_SIZE / 4u; ++i) {
                    if (DG_W(back_c + 4u * i) != src[i]) ok = 0u;
                }
            }
        }
        ((dg_fw1)DG_F_CLOSE)(fo);
    }
    ((dg_fw2)DG_F_DTOR)(fo, 2u);

    if (busy_abort) { u->refused++; return 0u; }
    if (ok) u->saves++;
    else u->save_fails++;
    return ok;
}

static void dg_write_kv32(char *line, u32 tag4, u32 val)
{
    /* Format: "TAG_=0xVVVVVVVV                \n" (32 B fixed) */
    line[0] = (char)(tag4 & 0xFFu);
    line[1] = (char)((tag4 >> 8) & 0xFFu);
    line[2] = (char)((tag4 >> 16) & 0xFFu);
    line[3] = (char)((tag4 >> 24) & 0xFFu);
    line[4] = '=';
    line[5] = '0';
    line[6] = 'x';
    dg_put_hex8(line + 7, val);
    line[31] = '\n';
}

/* Format fixed 512-byte DIALGRD.TXT (16 lines * 32 B = 512 B)
 * so mode-7 overwrite never leaves stale trailing bytes on SD card. */
static u32 dg_dump_log_body(uintptr_t arg)
{
    struct dg_ui_ctx *u = (struct dg_ui_ctx *)arg;
    struct dg_state *st = u->state;
    if (dg_busy()) {
        u->refused++;
        st->dump_fails++;
        dg_format_dump_val(u, 2u);
        dg_refresh_dump_row(u);
        return 1u;
    }

    char *buf = (char *)(uintptr_t)u->dump_cached;
    for (u32 i = 0u; i < DG_DUMP_SIZE; ++i)
        buf[i] = ((i & 31u) == 31u) ? '\n' : ' ';

    /* Line 0: "DGRD v0.1.1 EN=X SC=X          \n" */
    buf[0] = 'D'; buf[1] = 'G'; buf[2] = 'R'; buf[3] = 'D';
    buf[4] = ' '; buf[5] = 'v'; buf[6] = '0'; buf[7] = '.';
    buf[8] = '1'; buf[9] = '.'; buf[10] = '1';
    buf[11] = ' '; buf[12] = 'E'; buf[13] = 'N'; buf[14] = '=';
    buf[15] = dg_hex(st->enabled);
    buf[16] = ' '; buf[17] = 'S'; buf[18] = 'C'; buf[19] = '=';
    buf[20] = dg_hex(st->scope);

    /* Lines 1..15: telemetry fields (tags built from u32 immediates) */
    dg_write_kv32(buf + 32 * 1,  0x4C544F54u, st->n_total);        /* "TOTL" */
    dg_write_kv32(buf + 32 * 2,  0x574C4C41u, st->n_allow);        /* "ALLW" */
    dg_write_kv32(buf + 32 * 3,  0x31534F4Eu, st->n_block_nos1);   /* "NOS1" */
    dg_write_kv32(buf + 32 * 4,  0x45544147u, st->n_block_gate);   /* "GATE" */
    dg_write_kv32(buf + 32 * 5,  0x5046464Fu, st->n_off_pass);     /* "OFFP" */
    dg_write_kv32(buf + 32 * 6,  0x454E4943u, st->n_cine_skip);    /* "CINE" */
    dg_write_kv32(buf + 32 * 7,  0x53434552u, st->n_rec_skip);     /* "RECS" */
    dg_write_kv32(buf + 32 * 8,  0x45464153u, st->n_safe_skip);    /* "SAFE" */
    dg_write_kv32(buf + 32 * 9,  0x44534652u, u->refused);         /* "RFSD" */
    dg_write_kv32(buf + 32 * 10, 0x544C4544u, (u32)st->last_delta);/* "DELT" */
    dg_write_kv32(buf + 32 * 11, 0x4F495047u, st->last_gpio);      /* "GPIO" */
    dg_write_kv32(buf + 32 * 12, 0x30323253u, st->last_sys220);    /* "S220" */
    dg_write_kv32(buf + 32 * 13, 0x4C494146u, st->last_gfail);     /* "FAIL" */
    dg_write_kv32(buf + 32 * 14, 0x4354534Cu, st->last_cine);      /* "LSTC" */
    dg_write_kv32(buf + 32 * 15, 0x56415343u, u->saves);           /* "CSAV" */

    for (u32 i = 0u; i < 0x300u / 4u; ++i)
        DG_W(u->fobj_cached + 4u * i) = 0u;
    ((void (*)(void))DG_F_DCACHE)();

    if (dg_busy()) {
        u->refused++;
        st->dump_fails++;
        dg_format_dump_val(u, 2u);
        dg_refresh_dump_row(u);
        return 1u;
    }

    u32 fo = dg_uca(u->svc, u->fobj_cached);
    u32 du = dg_uca(u->svc, u->dump_cached);
    u32 ok = 0u, busy_abort = 0u;
    ((dg_fw2)DG_F_CTOR)(fo, 1u);
    if (((dg_fw3)DG_F_OPEN)(fo, (u32)(uintptr_t)u->log_path, 7u)) {
        if (dg_busy()) {
            busy_abort = 1u;
        } else if (((dg_fw3)DG_F_SEEK)(fo, 0u, 0u)) {
            if (dg_busy()) {
                busy_abort = 1u;
            } else if (((dg_fw3)DG_F_WRITE)(fo, du, DG_DUMP_SIZE)) {
                ok = 1u;
            }
        }
        ((dg_fw1)DG_F_CLOSE)(fo);
    }
    ((dg_fw2)DG_F_DTOR)(fo, 2u);

    if (busy_abort) {
        u->refused++;
        st->dump_fails++;
        dg_format_dump_val(u, 2u);
        dg_refresh_dump_row(u);
        return 1u;
    }
    if (ok) {
        st->dumps++;
        dg_format_dump_val(u, 1u);
    } else {
        st->dump_fails++;
        dg_format_dump_val(u, 2u);
    }
    dg_refresh_dump_row(u);
    return ok ? 0u : 1u;
}

/* ---- Home page row callbacks --------------------------------------------- */
static int dg_on_get(void *arg)    { return ((struct dg_ui_ctx *)arg)->cfg->enabled ? 1 : 0; }
static int dg_scope_get(void *arg) { return (int)((struct dg_ui_ctx *)arg)->cfg->scope; }

static u32 dg_on_set_body(uintptr_t arg, int v)
{
    struct dg_ui_ctx *u = (struct dg_ui_ctx *)arg;
    if (v != 0 && v != 1) return 1u;
    if (u->cfg->enabled != (u8)v) {
        u->cfg->enabled = (u8)v;
        dg_mirror_cfg(u->cfg, u->state);
        dg_save_cfg(u);
    }
    return 0u;
}

static u32 dg_scope_set_body(uintptr_t arg, int v)
{
    struct dg_ui_ctx *u = (struct dg_ui_ctx *)arg;
    if (v < 0 || v >= (int)DG_SCOPE_COUNT) return 1u;
    if (u->cfg->scope != (u8)v) {
        u->cfg->scope = (u8)v;
        dg_mirror_cfg(u->cfg, u->state);
        dg_save_cfg(u);
    }
    return 0u;
}

static int dg_on_set(void *a, int v)    { return (int)dg_aligned_call2(dg_on_set_body, (uintptr_t)a, v); }
static int dg_scope_set(void *a, int v) { return (int)dg_aligned_call2(dg_scope_set_body, (uintptr_t)a, v); }
static int dg_dump_open(void *a)        { return (int)dg_aligned_call(dg_dump_log_body, (uintptr_t)a); }

/* ---- Main Thumb C entry called by dialguard.S ---------------------------- */
int dialguard_c_init(void *block, const void *svc_ptr,
                     struct dg_state *state, struct dg_cfg *cfg,
                     void *scratch)
{
    const struct sl_svc *svc = (const struct sl_svc *)svc_ptr;
    if (!block || !svc || !state || !cfg || !scratch) return SL_BADARG;

    struct dg_ui_ctx *u = (struct dg_ui_ctx *)scratch;
    dg_zero(u, sizeof(*u));
    u->svc = svc;
    u->block = block;
    u->state = state;
    u->cfg = cfg;
    u->fobj_cached = (u32)(uintptr_t)scratch + 0x400u;
    u->dump_cached = (u32)(uintptr_t)scratch + 0x800u;
    u->row_idx[0] = -1;
    u->row_idx[1] = -1;
    u->row_idx[2] = -1;

    dg_validate_cfg(cfg);
    dg_mirror_cfg(cfg, state);

    if (svc->version >= 5u && svc->self_path) {
        const char *p = svc->self_path(svc, block);
        if (p) dg_strcpy(u->path, p, sizeof(u->path));
    }
    dg_build_log_path(u->log_path, u->path);
    dg_format_dump_val(u, 0u);

    /* Titles & choice labels from immediates (zero .rodata) */
    u->s_t_main[0]  = 0x6C616944u; u->s_t_main[1]  = 0x72617547u; u->s_t_main[2]  = 0x00000064u; /* "DialGuard"  */
    u->s_t_scope[0] = 0x53204744u; u->s_t_scope[1] = 0x65706F63u; u->s_t_scope[2] = 0x00000000u; /* "DG Scope"   */
    u->s_t_dump[0]  = 0x44204744u; u->s_t_dump[1]  = 0x4C706D75u; u->s_t_dump[2]  = 0x0000676Fu; /* "DG DumpLog" */

    u->s_still[0] = 0x4C495453u; u->s_still[1] = 0x0000004Cu; /* "STILL" */
    u->s_all[0]   = 0x004C4C41u;                              /* "ALL"   */

    u->scope_choices[0] = (const char *)u->s_still;
    u->scope_choices[1] = (const char *)u->s_all;

    if (svc->version >= 5u && svc->page_add) {
        u->rows[0].kind = SL_ROW_TOGGLE;
        u->rows[0].n_choices = 0u;
        u->rows[0].title = (const char *)u->s_t_main;
        u->rows[0].value = 0;
        u->rows[0].get = dg_on_get;
        u->rows[0].set = dg_on_set;
        u->rows[0].choices = 0;
        u->rows[0].open = 0;
        u->rows[0].arg = u;

        u->rows[1].kind = SL_ROW_LIST;
        u->rows[1].n_choices = 2u;
        u->rows[1].title = (const char *)u->s_t_scope;
        u->rows[1].value = 0;
        u->rows[1].get = dg_scope_get;
        u->rows[1].set = dg_scope_set;
        u->rows[1].choices = u->scope_choices;
        u->rows[1].open = 0;
        u->rows[1].arg = u;

        u->rows[2].kind = SL_ROW_ACTION;
        u->rows[2].n_choices = 0u;
        u->rows[2].title = (const char *)u->s_t_dump;
        u->rows[2].value = u->dump_val;
        u->rows[2].get = 0;
        u->rows[2].set = 0;
        u->rows[2].choices = 0;
        u->rows[2].open = dg_dump_open;
        u->rows[2].arg = u;

        u->row_idx[0] = svc->page_add(svc, &u->rows[0]);
        u->row_idx[1] = svc->page_add(svc, &u->rows[1]);
        u->row_idx[2] = svc->page_add(svc, &u->rows[2]);
    }
    return SL_OK;
}
