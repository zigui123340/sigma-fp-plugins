/* dmf_ui.c -- AlwaysDMF v0.1.0 Loader v4 UI, ALWAYSDMF.LOG dump & persistence.
 *
 * Compiled as one strict -fropi Thumb translation unit (zero .rodata, zero
 * writable globals, zero string literals, zero compiler libcalls) via
 * build_v4.compile_unit(), and .incbin'd into dmf.S.
 *
 * Flagship UI (when \fpSup\UI\ALWAYSDMF.BIN is present and svc->version >= 6):
 *   - Home page row 0: SL_ROW_JUMP "AlwaysDMF" with live right-hand summary
 *     ("OFF", "AFS", "AFC 1.5s", "AFS+AFC 1.5s").
 *   - Home page row 1: SL_ROW_ACTION "AlwaysDMF Log" showing compact telemetry
 *     ("T<take> R<ret> P<promo>"); pressing OK writes fixed 2048 B
 *     \fpSup\ALWAYSDMF.LOG (refused safely if busy/recording).
 *   - Single-page 3-row Y5_1 settings UI (FT_ADMF):
 *       0. AF-S Ring   (Off / On)
 *       1. AF-C Ring   (Off / On)
 *       2. AF-C Return (1.0s / 1.5s / 2.0s)
 *
 * Graceful single-file fallback (without ALWAYSDMF.BIN, or svc v5):
 *   - Registers 4 compact rows on the fpSup Home page:
 *       "DMF AF-S"  (SL_ROW_TOGGLE: Off / On)
 *       "DMF AF-C"  (SL_ROW_TOGGLE: Off / On)
 *       "DMF Ret"   (SL_ROW_LIST:   1.0s / 1.5s / 2.0s)
 *       "DMF Log"   (SL_ROW_ACTION: dump \fpSup\ALWAYSDMF.LOG)
 *
 * Safe self-writeback persistence:
 *   - Persists 32-byte checksummed struct dmf_cfg in place at DMF_CFG_FILE_OFF
 *     (0x38) inside AlwaysDMF_v0.1.0.BIN after verifying svc->file_is() == SL_OK
 *     and checking busy/recording flags.
 */
#include <stdint.h>
#include "sloader4.h"
#include "fpsup_ui.c"
#include "dmf_abi.h"

typedef uint32_t u32;
typedef uint8_t  u8;

/* Firmware file I/O & busy-state addresses (Sigma fp Ver. 5.02). */
#define DMF_F_CTOR         0xC0365E90u
#define DMF_F_OPEN         0xC0365FB0u
#define DMF_F_READ         0xC0366060u
#define DMF_F_WRITE        0xC03660E8u
#define DMF_F_SEEK         0xC03661E0u
#define DMF_F_CLOSE        0xC0366020u
#define DMF_F_DTOR         0xC0365ED0u
#define DMF_F_DCACHE       0xC000E91Cu

#define DMF_MOV_SELECTOR   0xC347D1D4u
#define DMF_MOVREC_DEFAULT 0xC347E08Fu
#define DMF_MOVREC_SEL21   0xC3476609u
#define DMF_XMP_FOBJ_PTR   0xC358E140u
#define DMF_MOV_ACTIVE     0xC35A952Cu
#define DMF_ADDR_REC_FLAGS 0xC30338C8u

#define DMF_W(a)           (*(volatile u32 *)(uintptr_t)(a))
#define DMF_B8(a)          (*(volatile u8 *)(uintptr_t)(a))

typedef u32 (*dmf_fw1)(u32);
typedef u32 (*dmf_fw2)(u32, u32);
typedef u32 (*dmf_fw3)(u32, u32, u32);
typedef u32 (*dmf_fw4)(u32, u32, u32, u32);

/* Must match build_dmf_ui.py variables() order exactly! */
enum dmf_var_id {
    DV_KEY = 0,
    DV_FOCUS,
    DV_BACK,
    DV_ROW0_P1,
    DV_AFS_V,
    DV_AFC_V,
    DV_RET_V,
    DV_AFS_T,
    DV_AFC_T,
    DV_RET_T,
    DV_COUNT
};

/* Must match build_dmf_ui.py TEXTS order exactly! */
enum dmf_text_id {
    DT_BLANK = 0,
    DT_PAGE1,
    DT_BACK,
    DT_RETURN,
    DT_AFS_0,
    DT_AFS_1,
    DT_AFC_0,
    DT_AFC_1,
    DT_RET_0,
    DT_RET_1,
    DT_RET_2,
    DT_COUNT
};

#define DMF_KEY_MENU       70u
#define DMF_VIEW_HOME      0u
#define DMF_VIEW_PAGE1     1u

/* Resident UI context (scratch + 0x000..0x3FF).
 * scratch + 0x400..0x7FF (1024 B) = XC_File + cfg readback scratch.
 * scratch + 0x800..0xFFF (2048 B) = fixed-size ALWAYSDMF.LOG DMA write buffer. */
struct dmf_ui_ctx {
    const struct sl_svc *svc;
    void *block;
    struct dmf_state *state;
    struct dmf_cfg *cfg;
    const void *ui;              /* installed FT4S ALWAYSDMF.BIN, or 0 */
    u32 fobj_cached;             /* scratch + 0x400 */
    u32 dump_cached;             /* scratch + 0x800 */
    int home_row;
    int log_row;
    u32 view;
    u32 goseq;
    u32 saves;
    u32 save_fails;
    u32 refused;
    u32 fallback_mode;

    struct sl_row rows[4];
    const char *fb_ret_choices[3];

    char path[64];
    char log_path[64];
    char summary[24];
    char log_val[24];

    u32 s_title[3];              /* "AlwaysDMF"    */
    u32 s_t_log[4];              /* "AlwaysDMF Log" */
    u32 s_fb_afs[3];             /* "DMF AF-S"     */
    u32 s_fb_afc[3];             /* "DMF AF-C"     */
    u32 s_fb_ret[3];             /* "DMF Ret"      */
    u32 s_fb_log[3];             /* "DMF Log"      */
    u32 s_lbl[6];                /* "1.0s", "1.5s", "2.0s" */
};

typedef char dmf_ui_ctx_fit_chk[(sizeof(struct dmf_ui_ctx) <= 0x400u) ? 1 : -1];

__attribute__((noinline)) static u32 dmf_ctx_at(void)
{
    u32 at;
    __asm__ volatile("adr %0, 1f\n\tb 2f\n\t.balign 4\n1:\t.word 0\n2:" : "=r"(at));
    return at;
}

static struct dmf_ui_ctx *dmf_ctx(void)
{
    return (struct dmf_ui_ctx *)(uintptr_t)(*(volatile u32 *)(uintptr_t)dmf_ctx_at());
}

static u32 dmf_aligned_call(u32 (*fn)(uintptr_t), uintptr_t arg)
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

static u32 dmf_aligned_call2(u32 (*fn)(uintptr_t, int), uintptr_t arg, int v)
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

static void dmf_zero(void *dst, u32 n)
{
    volatile u8 *p = (volatile u8 *)dst;
    while (n--) *p++ = 0u;
}

static void dmf_strcpy(char *dst, const char *src, u32 cap)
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

static u32 dmf_uca(const struct sl_svc *svc, u32 a)
{
    if (svc && svc->version >= 5u && svc->uncached)
        return (u32)(uintptr_t)svc->uncached(svc, (const void *)(uintptr_t)a);
    return a >= 0xC0000000u ? (a - SL_ALIAS) : a;
}

__attribute__((noinline)) static u32 dmf_div10(u32 n, u32 *rem)
{
    u32 q = 0u, r = 0u;
    for (int i = 31; i >= 0; --i) {
        r = (r << 1) | ((n >> (u32)i) & 1u);
        if (r >= 10u) {
            r -= 10u;
            q |= (1u << (u32)i);
        }
    }
    if (rem) *rem = r;
    return q;
}

__attribute__((noinline)) static u32 dmf_append_dec(char *dst, u32 pos, u32 cap, u32 v)
{
    char tmp[12];
    u32 n = 0u;
    if (v == 0u) {
        tmp[n++] = '0';
    } else {
        while (v && n < 10u) {
            u32 r = 0u;
            v = dmf_div10(v, &r);
            tmp[n++] = (char)('0' + r);
        }
    }
    while (n && pos + 1u < cap) {
        dst[pos++] = tmp[--n];
    }
    return pos;
}

__attribute__((noinline)) static u32 dmf_append_dec_cap(char *dst, u32 pos, u32 cap, u32 v)
{
    if (v > 999u) {
        if (pos + 4u < cap) {
            dst[pos++] = '9'; dst[pos++] = '9'; dst[pos++] = '9'; dst[pos++] = '+';
        }
        return pos;
    }
    return dmf_append_dec(dst, pos, cap, v);
}

static u32 dmf_append_ch(char *dst, u32 pos, u32 cap, char c)
{
    if (pos + 1u < cap) dst[pos++] = c;
    return pos;
}

__attribute__((noinline)) static u32 dmf_put_u32_tag(char *buf, u32 pos, u32 cap, u32 tag)
{
    for (u32 k = 0u; k < 4u && pos + 1u < cap; ++k) {
        char ch = (char)((tag >> (k * 8u)) & 0xFFu);
        if (!ch) break;
        buf[pos++] = ch;
    }
    return pos;
}

static void dmf_validate_cfg(struct dmf_cfg *c)
{
    int valid = (c->magic == DMF_CFG_MAGIC && c->cfg_ver == DMF_CFG_VER
                 && c->checksum == dmf_cfg_checksum(c));
    if (!valid) {
        c->magic = DMF_CFG_MAGIC;
        c->cfg_ver = DMF_CFG_VER;
        c->afs_ring = DMF_DEF_AFS_RING;
        c->afc_ring = DMF_DEF_AFC_RING;
        c->afc_return = DMF_DEF_AFC_RETURN;
        c->reserved0 = 0u;
        c->reserved1 = 0u;
        c->reserved2 = 0u;
        c->reserved3 = 0u;
        c->reserved4 = 0u;
    }
}

static void dmf_mirror_cfg(struct dmf_cfg *c, struct dmf_state *st)
{
    c->magic = DMF_CFG_MAGIC;
    c->cfg_ver = DMF_CFG_VER;
    if (c->afs_ring >= DMF_TOGGLE_COUNT) c->afs_ring = DMF_DEF_AFS_RING;
    if (c->afc_ring >= DMF_TOGGLE_COUNT) c->afc_ring = DMF_DEF_AFC_RING;
    if (c->afc_return >= DMF_RET_COUNT)  c->afc_return = DMF_DEF_AFC_RETURN;
    c->checksum = dmf_cfg_checksum(c);

    st->afc_return_ticks = dmf_return_to_ticks(c->afc_return);
    __asm__ volatile("dmb sy" ::: "memory");
    st->afs_ring = c->afs_ring;
    st->afc_ring = c->afc_ring;
    __asm__ volatile("dmb sy" ::: "memory");
}

static int dmf_busy(void)
{
    u32 sel = DMF_W(DMF_MOV_SELECTOR) == 0x21u ? DMF_MOVREC_SEL21 : DMF_MOVREC_DEFAULT;
    if (DMF_B8(sel) || DMF_W(DMF_XMP_FOBJ_PTR) || DMF_B8(DMF_MOV_ACTIVE)) return 1;
    if ((DMF_B8(DMF_GUARD_SYS_STATUS) & 1u)
        && (DMF_W(DMF_ADDR_REC_FLAGS) || DMF_B8(DMF_ADDR_MOVIE_REC)))
        return 1;
    return 0;
}

static void dmf_build_ui_path(char *out, const char *self)
{
    u32 n = 0u, cut = 0u, o = 0u;
    if (self) {
        while (self[n] && n < 40u) {
            if (self[n] == '\\' || self[n] == '/') cut = n;
            ++n;
        }
    }
    if (cut) {
        for (u32 i = 0u; i <= cut; ++i) out[o++] = self[i];
    } else {
        out[o++] = '\\'; out[o++] = 'f'; out[o++] = 'p';
        out[o++] = 'S';  out[o++] = 'u'; out[o++] = 'p'; out[o++] = '\\';
    }
    out[o++] = 'U'; out[o++] = 'I'; out[o++] = '\\';
    out[o++] = 'A'; out[o++] = 'L'; out[o++] = 'W'; out[o++] = 'A';
    out[o++] = 'Y'; out[o++] = 'S'; out[o++] = 'D'; out[o++] = 'M';
    out[o++] = 'F'; out[o++] = '.'; out[o++] = 'B'; out[o++] = 'I';
    out[o++] = 'N'; out[o] = 0;
}

static void dmf_build_log_path(char *out, const char *self)
{
    u32 cut = 0u, o = 0u;
    if (self) {
        for (u32 i = 0u; self[i] && i < 42u; ++i) {
            if (self[i] == '\\' || self[i] == '/') cut = i;
        }
    }
    if (cut) {
        for (u32 i = 0u; i <= cut; ++i) out[o++] = self[i];
    } else {
        out[o++] = '\\'; out[o++] = 'f'; out[o++] = 'p';
        out[o++] = 'S';  out[o++] = 'u'; out[o++] = 'p'; out[o++] = '\\';
    }
    out[o++] = 'A'; out[o++] = 'L'; out[o++] = 'W'; out[o++] = 'A';
    out[o++] = 'Y'; out[o++] = 'S'; out[o++] = 'D'; out[o++] = 'M';
    out[o++] = 'F'; out[o++] = '.'; out[o++] = 'L'; out[o++] = 'O';
    out[o++] = 'G'; out[o] = 0;
}

static u32 dmf_append_ret_label(char *p, u32 i, u32 cap, u8 ret_idx)
{
    if (ret_idx == DMF_RET_10S) {
        i = dmf_append_ch(p, i, cap, '1'); i = dmf_append_ch(p, i, cap, '.');
        i = dmf_append_ch(p, i, cap, '0'); i = dmf_append_ch(p, i, cap, 's');
    } else if (ret_idx == DMF_RET_20S) {
        i = dmf_append_ch(p, i, cap, '2'); i = dmf_append_ch(p, i, cap, '.');
        i = dmf_append_ch(p, i, cap, '0'); i = dmf_append_ch(p, i, cap, 's');
    } else {
        i = dmf_append_ch(p, i, cap, '1'); i = dmf_append_ch(p, i, cap, '.');
        i = dmf_append_ch(p, i, cap, '5'); i = dmf_append_ch(p, i, cap, 's');
    }
    return i;
}

/* Format dynamic Home row summary: "OFF" / "AFS" / "AFC 1.5s" / "AFS+AFC 1.5s" */
static void dmf_format_summary(struct dmf_ui_ctx *u)
{
    char *p = u->summary;
    const struct dmf_cfg *c = u->cfg;
    u32 i = 0u, cap = sizeof(u->summary);

    if (!c->afs_ring && !c->afc_ring) {
        p[0] = 'O'; p[1] = 'F'; p[2] = 'F'; p[3] = 0;
        return;
    }
    if (c->afs_ring) {
        i = dmf_append_ch(p, i, cap, 'A');
        i = dmf_append_ch(p, i, cap, 'F');
        i = dmf_append_ch(p, i, cap, 'S');
    }
    if (c->afc_ring) {
        if (i) i = dmf_append_ch(p, i, cap, '+');
        i = dmf_append_ch(p, i, cap, 'A');
        i = dmf_append_ch(p, i, cap, 'F');
        i = dmf_append_ch(p, i, cap, 'C');
        i = dmf_append_ch(p, i, cap, ' ');
        i = dmf_append_ret_label(p, i, cap, c->afc_return);
    }
    p[i] = 0;
}

/* Format right-hand status for "AlwaysDMF Log":
 *   status 0 (idle): "T<take> R<ret> P<promo>"
 *   status 1 (OK):   "OK T<take> R<ret>"
 *   status 2 (ERR):  "ERR"
 *   status 3 (BUSY): "BUSY" */
static void dmf_format_log_val(struct dmf_ui_ctx *u, u32 status)
{
    char *p = u->log_val;
    const struct dmf_state *st = u->state;
    u32 i = 0u, cap = sizeof(u->log_val);

    if (status == 2u) {
        p[0] = 'E'; p[1] = 'R'; p[2] = 'R'; p[3] = 0;
        return;
    }
    if (status == 3u) {
        p[0] = 'B'; p[1] = 'U'; p[2] = 'S'; p[3] = 'Y'; p[4] = 0;
        return;
    }
    if (status == 1u) {
        i = dmf_append_ch(p, i, cap, 'O');
        i = dmf_append_ch(p, i, cap, 'K');
        i = dmf_append_ch(p, i, cap, ' ');
    }
    i = dmf_append_ch(p, i, cap, 'T');
    i = dmf_append_dec_cap(p, i, cap, st->cnt_afc_takeover);
    i = dmf_append_ch(p, i, cap, ' ');
    i = dmf_append_ch(p, i, cap, 'R');
    i = dmf_append_dec_cap(p, i, cap, st->cnt_afc_return);
    if (status == 0u) {
        i = dmf_append_ch(p, i, cap, ' ');
        i = dmf_append_ch(p, i, cap, 'P');
        i = dmf_append_dec_cap(p, i, cap, st->cnt_afs_promote);
    }
    p[i] = 0;
}

static void dmf_refresh_home_rows(struct dmf_ui_ctx *u, u32 log_status)
{
    dmf_format_summary(u);
    dmf_format_log_val(u, log_status);
    const struct sl_svc *svc = u->svc;
    if (!svc || !svc->page_refresh) return;

    if (svc->page_count && svc->page_row) {
        u32 n = svc->page_count(svc);
        if (n > SL_PAGE_MAX) n = SL_PAGE_MAX;
        u32 n_rows = u->fallback_mode ? 4u : 2u;
        for (u32 i = 0u; i < n; ++i) {
            const struct sl_row *r = svc->page_row(svc, i);
            for (u32 k = 0u; k < n_rows; ++k) {
                if (r == &u->rows[k]) {
                    svc->page_refresh(svc, (int)i);
                    break;
                }
            }
        }
        return;
    }

    if (u->home_row >= 0) svc->page_refresh(svc, u->home_row);
    if (u->log_row >= 0)  svc->page_refresh(svc, u->log_row);
}

/* Safe in-place 32-byte dmf_cfg writeback at DMF_CFG_FILE_OFF (0x38). */
static u32 dmf_save_cfg(struct dmf_ui_ctx *u)
{
    if (dmf_busy()) { u->refused++; return 0u; }
    if (!u->path[0] || !u->svc || u->svc->version < 5u || !u->svc->file_is) {
        u->save_fails++;
        return 0u;
    }
    if (u->svc->file_is(u->svc, u->path, u->block, DMF_SL4_HDR_LEN) != SL_OK) {
        u->save_fails++;
        return 0u;
    }

    u->cfg->checksum = dmf_cfg_checksum(u->cfg);
    u32 fo = dmf_uca(u->svc, u->fobj_cached);
    u32 back_c = u->fobj_cached + 0x300u;
    u32 back_u = dmf_uca(u->svc, back_c);
    const u32 *src = (const u32 *)u->cfg;
    for (u32 i = 0u; i < 0x300u / 4u; ++i)
        DMF_W(u->fobj_cached + 4u * i) = 0u;
    for (u32 i = 0u; i < DMF_CFG_SIZE / 4u; ++i)
        DMF_W(back_c + 0x40u + 4u * i) = src[i];
    ((void (*)(void))DMF_F_DCACHE)();

    if (dmf_busy()) { u->refused++; return 0u; }
    u32 ok = 0u, busy_abort = 0u;
    ((dmf_fw2)DMF_F_CTOR)(fo, 1u);
    if (((dmf_fw3)DMF_F_OPEN)(fo, (u32)(uintptr_t)u->path, 7u)) {
        if (dmf_busy()) {
            busy_abort = 1u;
        } else if (((dmf_fw3)DMF_F_SEEK)(fo, DMF_CFG_FILE_OFF, 0u)
            && ((dmf_fw3)DMF_F_WRITE)(fo, back_u + 0x40u, DMF_CFG_SIZE)
            && ((dmf_fw3)DMF_F_SEEK)(fo, DMF_CFG_FILE_OFF, 0u)) {
            DMF_W(back_c + 0x20u) = 0u;
            ((void (*)(void))DMF_F_DCACHE)();
            ((dmf_fw4)DMF_F_READ)(fo, back_u, DMF_CFG_SIZE, back_u + 0x20u);
            ((void (*)(void))DMF_F_DCACHE)();
            ok = (DMF_W(back_c + 0x20u) == DMF_CFG_SIZE) ? 1u : 0u;
            for (u32 i = 0u; ok && i < DMF_CFG_SIZE / 4u; ++i) {
                if (DMF_W(back_c + 4u * i) != src[i]) ok = 0u;
            }
        }
        ((dmf_fw1)DMF_F_CLOSE)(fo);
    }
    ((dmf_fw2)DMF_F_DTOR)(fo, 2u);

    if (busy_abort) { u->refused++; return 0u; }
    if (ok) u->saves++;
    else u->save_fails++;
    return ok;
}

static void dmf_apply_and_save(struct dmf_ui_ctx *u)
{
    dmf_mirror_cfg(u->cfg, u->state);
    dmf_save_cfg(u);
    dmf_refresh_home_rows(u, 0u);
}

/* Format fixed 2048-byte \fpSup\ALWAYSDMF.LOG (zero .rodata). */
static u32 dmf_dump_log_body(uintptr_t arg)
{
    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)arg;
    struct dmf_state *st = u->state;
    const struct dmf_cfg *c = u->cfg;

    if (dmf_busy()) {
        st->dump_fails++;
        dmf_refresh_home_rows(u, 3u);
        return 1u;
    }

    char *buf = (char *)(uintptr_t)u->dump_cached;
    for (u32 i = 0u; i < DMF_DUMP_SIZE; ++i) buf[i] = ' ';

    /* Line 0 (0..63): "# ALWAYSDMF v0.1.0 afs=X afc=X ret=X" */
    u32 o = 0u;
    o = dmf_put_u32_tag(buf, o, 63u, 0x4C412023u); /* "# AL" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x53594157u); /* "WAYS" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x20464D44u); /* "DMF " */
    o = dmf_put_u32_tag(buf, o, 63u, 0x312E3076u); /* "v0.1" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x6120342Eu); /* ".4 a" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x003D7366u); /* "fs="  */
    o = dmf_append_dec(buf, o, 63u, c->afs_ring);
    o = dmf_put_u32_tag(buf, o, 63u, 0x63666120u); /* " afc" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 63u, c->afc_ring);
    o = dmf_put_u32_tag(buf, o, 63u, 0x74657220u); /* " ret" */
    o = dmf_put_u32_tag(buf, o, 63u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 63u, st->afc_return_ticks);
    buf[63] = '\n';

    /* Line 1 (64..127): "AFC  take=N arm=N ret=N re=N hb=N" */
    o = 64u;
    o = dmf_put_u32_tag(buf, o, 127u, 0x20434641u); /* "AFC " */
    o = dmf_put_u32_tag(buf, o, 127u, 0x6B617420u); /* " tak" */
    o = dmf_put_u32_tag(buf, o, 127u, 0x00003D65u); /* "e="   */
    o = dmf_append_dec(buf, o, 127u, st->cnt_afc_takeover);
    o = dmf_put_u32_tag(buf, o, 127u, 0x6D726120u); /* " arm" */
    o = dmf_put_u32_tag(buf, o, 127u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 127u, st->cnt_arm);
    o = dmf_put_u32_tag(buf, o, 127u, 0x74657220u); /* " ret" */
    o = dmf_put_u32_tag(buf, o, 127u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 127u, st->cnt_afc_return);
    o = dmf_put_u32_tag(buf, o, 127u, 0x3D657220u); /* " re=" */
    o = dmf_append_dec(buf, o, 127u, st->cnt_re_turn);
    o = dmf_put_u32_tag(buf, o, 127u, 0x3D626820u); /* " hb=" */
    o = dmf_append_dec(buf, o, 127u, st->cnt_hb_fire);
    buf[127] = '\n';

    /* Line 2 (128..191): "AFS  promo=N ast=N evt=N ovr=N" */
    o = 128u;
    o = dmf_put_u32_tag(buf, o, 191u, 0x20534641u); /* "AFS " */
    o = dmf_put_u32_tag(buf, o, 191u, 0x6F727020u); /* " pro" */
    o = dmf_put_u32_tag(buf, o, 191u, 0x003D6F6Du); /* "mo="  */
    o = dmf_append_dec(buf, o, 191u, st->cnt_afs_promote);
    o = dmf_put_u32_tag(buf, o, 191u, 0x74736120u); /* " ast" */
    o = dmf_put_u32_tag(buf, o, 191u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 191u, st->cnt_afs_assist);
    o = dmf_put_u32_tag(buf, o, 191u, 0x74766520u); /* " evt" */
    o = dmf_put_u32_tag(buf, o, 191u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 191u, st->cnt_ring_evt);
    o = dmf_put_u32_tag(buf, o, 191u, 0x72766F20u); /* " ovr" */
    o = dmf_put_u32_tag(buf, o, 191u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 191u, st->cnt_fsm_cfg_ovr);
    buf[191] = '\n';

    /* Line 3 (192..255): "SAFE cxl=N old=N rtk=N rrt=N" */
    o = 192u;
    o = dmf_put_u32_tag(buf, o, 255u, 0x45464153u); /* "SAFE" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x6C786320u); /* " cxl" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 255u, st->cnt_ext_cancel);
    o = dmf_put_u32_tag(buf, o, 255u, 0x646C6F20u); /* " old" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 255u, st->cnt_old_lens_skip);
    o = dmf_put_u32_tag(buf, o, 255u, 0x6B747220u); /* " rtk" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 255u, st->cnt_rec_takeover);
    o = dmf_put_u32_tag(buf, o, 255u, 0x74727220u); /* " rrt" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 255u, st->cnt_rec_return);
    o = dmf_put_u32_tag(buf, o, 255u, 0x70757320u); /* " sup" */
    o = dmf_put_u32_tag(buf, o, 255u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 255u, st->cnt_af_supp);
    buf[255] = '\n';

    /* Line 4 (256..319): "LAST caf=N st=N own=N pnd=N rec=N" */
    o = 256u;
    o = dmf_put_u32_tag(buf, o, 319u, 0x5453414Cu); /* "LAST" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x66616320u); /* " caf" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->last_is_caf);
    o = dmf_put_u32_tag(buf, o, 319u, 0x3D747320u); /* " st=" */
    o = dmf_append_dec(buf, o, 319u, st->last_mf_state);
    o = dmf_put_u32_tag(buf, o, 319u, 0x6E776F20u); /* " own" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->afc_owned);
    o = dmf_put_u32_tag(buf, o, 319u, 0x646E7020u); /* " pnd" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->release_pending);
    o = dmf_put_u32_tag(buf, o, 319u, 0x63657220u); /* " rec" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->last_rec);
    o = dmf_put_u32_tag(buf, o, 319u, 0x6E797320u); /* " syn" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->cnt_sync);
    o = dmf_put_u32_tag(buf, o, 319u, 0x69786320u); /* " cxi" */
    o = dmf_put_u32_tag(buf, o, 319u, 0x0000003Du); /* "="    */
    o = dmf_append_dec(buf, o, 319u, st->last_cxl_info);
    buf[319] = '\n';

    /* End each remaining 64-byte padding line with '\n' for clean text viewing. */
    for (u32 off = 383u; off < DMF_DUMP_SIZE; off += 64u) {
        buf[off] = '\n';
    }

    u32 fo = dmf_uca(u->svc, u->fobj_cached);
    u32 du = dmf_uca(u->svc, u->dump_cached);
    for (u32 i = 0u; i < 0x300u / 4u; ++i)
        DMF_W(u->fobj_cached + 4u * i) = 0u;
    ((void (*)(void))DMF_F_DCACHE)();

    if (dmf_busy()) {
        st->dump_fails++;
        dmf_refresh_home_rows(u, 3u);
        return 1u;
    }

    u32 ok = 0u, busy_abort = 0u;
    ((dmf_fw2)DMF_F_CTOR)(fo, 1u);
    if (((dmf_fw3)DMF_F_OPEN)(fo, (u32)(uintptr_t)u->log_path, 7u)) {
        if (dmf_busy()) {
            busy_abort = 1u;
        } else if (((dmf_fw3)DMF_F_SEEK)(fo, 0u, 0u)
            && ((dmf_fw3)DMF_F_WRITE)(fo, du, DMF_DUMP_SIZE)) {
            ok = 1u;
        }
        ((dmf_fw1)DMF_F_CLOSE)(fo);
    }
    ((dmf_fw2)DMF_F_DTOR)(fo, 2u);

    if (busy_abort) {
        st->dump_fails++;
        dmf_refresh_home_rows(u, 3u);
        return 1u;
    }
    if (ok) {
        st->dumps++;
        dmf_refresh_home_rows(u, 1u);
        return 0u;
    }
    st->dump_fails++;
    dmf_refresh_home_rows(u, 2u);
    return 1u;
}

static int dmf_dump_open(void *arg)
{
    return (int)dmf_aligned_call(dmf_dump_log_body, (uintptr_t)arg);
}

/* ---- Flagship FT4S UI (ALWAYSDMF.BIN) callbacks -------------------------- */
static void dmf_set_req_text(struct dmf_ui_ctx *u, u32 tid, const char *s)
{
    char *dst = (char *)fpui_text(u->ui, tid);
    if (!dst) return;
    dmf_strcpy(dst, s, 32u);
}

static void dmf_refresh_page(struct dmf_ui_ctx *u)
{
    if (!u->ui) return;
    const struct dmf_cfg *c = u->cfg;
    fpui_set(u->ui, DV_AFS_V, c->afs_ring);
    fpui_set(u->ui, DV_AFC_V, c->afc_ring);
    fpui_set(u->ui, DV_RET_V, c->afc_return);
    fpui_set_text(u->ui, DV_AFS_T, fpui_text(u->ui, DT_AFS_0 + c->afs_ring));
    fpui_set_text(u->ui, DV_AFC_T, fpui_text(u->ui, DT_AFC_0 + c->afc_ring));
    fpui_set_text(u->ui, DV_RET_T, fpui_text(u->ui, DT_RET_0 + c->afc_return));
}

static u32 dmf_jump_open_body(uintptr_t arg)
{
    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)arg;
    if (!u || !u->ui) return (u32)SL_BADARG;
    u->view = DMF_VIEW_PAGE1;
    dmf_refresh_home_rows(u, 0u);
    dmf_refresh_page(u);
    dmf_set_req_text(u, DT_BACK, 0);
    fpui_set(u->ui, DV_FOCUS, fpui_first(u->ui, DV_ROW0_P1));
    return (u32)fpui_open(u->svc, fpui_text(u->ui, DT_PAGE1));
}

static int dmf_jump_open(void *arg)
{
    return (int)dmf_aligned_call(dmf_jump_open_body, (uintptr_t)arg);
}

static u32 dmf_ui_key_body(uintptr_t desc)
{
    struct dmf_ui_ctx *u = dmf_ctx();
    if (!u || !u->ui) return 0u;
    u32 k = fpui_value(desc);
    if (!k) return 0u;
    if (k == DMF_KEY_MENU && u->view == DMF_VIEW_PAGE1) {
        u->view = DMF_VIEW_HOME;
        dmf_refresh_home_rows(u, 0u);
        dmf_set_req_text(u, DT_BACK, fpui_text(u->ui, DT_RETURN));
        fpui_set(u->ui, DV_BACK, ++u->goseq);
    }
    fpui_set(u->ui, DV_KEY, 0u);
    return 0u;
}

static u32 dmf_ui_key(uintptr_t d)
{
    return dmf_aligned_call(dmf_ui_key_body, d);
}

static u32 dmf_ui_var_changed(uintptr_t desc, int which)
{
    struct dmf_ui_ctx *u = dmf_ctx();
    if (!u || !u->ui || !u->cfg) return 0u;
    u32 v = fpui_value(desc);
    struct dmf_cfg *c = u->cfg;
    int changed = 0;

    if (which == 0 && v < DMF_TOGGLE_COUNT && c->afs_ring != (u8)v) {
        c->afs_ring = (u8)v;
        dmf_reset_runtime(u->state);
        changed = 1;
    } else if (which == 1 && v < DMF_TOGGLE_COUNT && c->afc_ring != (u8)v) {
        c->afc_ring = (u8)v;
        dmf_reset_runtime(u->state);
        changed = 1;
    } else if (which == 2 && v < DMF_RET_COUNT && c->afc_return != (u8)v) {
        c->afc_return = (u8)v;
        changed = 1;
    }

    if (changed) {
        dmf_apply_and_save(u);
        dmf_refresh_page(u);
    }
    return 0u;
}

static u32 dmf_w_afs(uintptr_t d) { return dmf_aligned_call2(dmf_ui_var_changed, d, 0); }
static u32 dmf_w_afc(uintptr_t d) { return dmf_aligned_call2(dmf_ui_var_changed, d, 1); }
static u32 dmf_w_ret(uintptr_t d) { return dmf_aligned_call2(dmf_ui_var_changed, d, 2); }

/* ---- Fallback Home-page callbacks (when UI/ALWAYSDMF.BIN is absent) ------ */
static int dmf_fb_afs_get(void *a) { return (int)((struct dmf_ui_ctx *)a)->cfg->afs_ring; }
static int dmf_fb_afc_get(void *a) { return (int)((struct dmf_ui_ctx *)a)->cfg->afc_ring; }
static int dmf_fb_ret_get(void *a) { return (int)((struct dmf_ui_ctx *)a)->cfg->afc_return; }

static u32 dmf_fb_afs_set_body(uintptr_t arg, int v)
{
    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)arg;
    if (v != 0 && v != 1) return 1u;
    if (u->cfg->afs_ring != (u8)v) {
        u->cfg->afs_ring = (u8)v;
        dmf_reset_runtime(u->state);
        dmf_apply_and_save(u);
    }
    return 0u;
}

static u32 dmf_fb_afc_set_body(uintptr_t arg, int v)
{
    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)arg;
    if (v != 0 && v != 1) return 1u;
    if (u->cfg->afc_ring != (u8)v) {
        u->cfg->afc_ring = (u8)v;
        dmf_reset_runtime(u->state);
        dmf_apply_and_save(u);
    }
    return 0u;
}

static u32 dmf_fb_ret_set_body(uintptr_t arg, int v)
{
    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)arg;
    if (v < 0 || v >= (int)DMF_RET_COUNT) return 1u;
    if (u->cfg->afc_return != (u8)v) {
        u->cfg->afc_return = (u8)v;
        dmf_apply_and_save(u);
    }
    return 0u;
}

static int dmf_fb_afs_set(void *a, int v) { return (int)dmf_aligned_call2(dmf_fb_afs_set_body, (uintptr_t)a, v); }
static int dmf_fb_afc_set(void *a, int v) { return (int)dmf_aligned_call2(dmf_fb_afc_set_body, (uintptr_t)a, v); }
static int dmf_fb_ret_set(void *a, int v) { return (int)dmf_aligned_call2(dmf_fb_ret_set_body, (uintptr_t)a, v); }

static int dmf_install_fallback(struct dmf_ui_ctx *u)
{
    const struct sl_svc *svc = u->svc;
    u->fallback_mode = 1u;

    /* "DMF AF-S" */
    u->s_fb_afs[0] = 0x20464D44u; u->s_fb_afs[1] = 0x532D4641u; u->s_fb_afs[2] = 0u;
    /* "DMF AF-C" */
    u->s_fb_afc[0] = 0x20464D44u; u->s_fb_afc[1] = 0x432D4641u; u->s_fb_afc[2] = 0u;
    /* "DMF Ret" */
    u->s_fb_ret[0] = 0x20464D44u; u->s_fb_ret[1] = 0x00746552u; u->s_fb_ret[2] = 0u;
    /* "DMF Log" */
    u->s_fb_log[0] = 0x20464D44u; u->s_fb_log[1] = 0x00676F4Cu; u->s_fb_log[2] = 0u;

    /* Choice labels: "1.0s", "1.5s", "2.0s" */
    u->s_lbl[0] = 0x73302E31u; u->s_lbl[1] = 0u;
    u->s_lbl[2] = 0x73352E31u; u->s_lbl[3] = 0u;
    u->s_lbl[4] = 0x73302E32u; u->s_lbl[5] = 0u;

    u->fb_ret_choices[0] = (const char *)&u->s_lbl[0];
    u->fb_ret_choices[1] = (const char *)&u->s_lbl[2];
    u->fb_ret_choices[2] = (const char *)&u->s_lbl[4];

    u->rows[0].kind = SL_ROW_TOGGLE;
    u->rows[0].title = (const char *)u->s_fb_afs;
    u->rows[0].get = dmf_fb_afs_get;
    u->rows[0].set = dmf_fb_afs_set;
    u->rows[0].arg = u;

    u->rows[1].kind = SL_ROW_TOGGLE;
    u->rows[1].title = (const char *)u->s_fb_afc;
    u->rows[1].get = dmf_fb_afc_get;
    u->rows[1].set = dmf_fb_afc_set;
    u->rows[1].arg = u;

    u->rows[2].kind = SL_ROW_LIST;
    u->rows[2].n_choices = DMF_RET_COUNT;
    u->rows[2].title = (const char *)u->s_fb_ret;
    u->rows[2].get = dmf_fb_ret_get;
    u->rows[2].set = dmf_fb_ret_set;
    u->rows[2].choices = u->fb_ret_choices;
    u->rows[2].arg = u;

    u->rows[3].kind = SL_ROW_ACTION;
    u->rows[3].title = (const char *)u->s_fb_log;
    u->rows[3].value = u->log_val;
    u->rows[3].open = dmf_dump_open;
    u->rows[3].arg = u;

    u->home_row = svc->page_add(svc, &u->rows[0]);
    (void)svc->page_add(svc, &u->rows[1]);
    (void)svc->page_add(svc, &u->rows[2]);
    u->log_row = svc->page_add(svc, &u->rows[3]);
    return u->home_row;
}

/* ---- Main C entry called by dmf.S (Thumb) -------------------------------- */
int dmf_c_init(void *block, const void *svc_ptr,
               struct dmf_state *state, struct dmf_cfg *cfg,
               void *scratch)
{
    const struct sl_svc *svc = (const struct sl_svc *)svc_ptr;
    if (!block || !svc || !state || !cfg || !scratch) return SL_BADARG;

    struct dmf_ui_ctx *u = (struct dmf_ui_ctx *)scratch;
    dmf_zero(u, sizeof(*u));
    u->svc = svc;
    u->block = block;
    u->state = state;
    u->cfg = cfg;
    u->fobj_cached = (u32)(uintptr_t)scratch + 0x400u;
    u->dump_cached = (u32)(uintptr_t)scratch + 0x800u;
    u->home_row = -1;
    u->log_row = -1;
    u->view = DMF_VIEW_HOME;

    dmf_validate_cfg(cfg);
    dmf_mirror_cfg(cfg, state);

    if (svc->version >= 5u && svc->self_path) {
        const char *p = svc->self_path(svc, block);
        if (p) dmf_strcpy(u->path, p, sizeof(u->path));
    }
    dmf_build_log_path(u->log_path, u->path);

    /* "AlwaysDMF" & "AlwaysDMF Log" via immediates (zero .rodata) */
    u->s_title[0] = 0x61776C41u;              /* "Alwa" */
    u->s_title[1] = 0x4D447379u;              /* "ysDM" */
    u->s_title[2] = 0x00000046u;              /* "F"    */
    u->s_t_log[0] = 0x61776C41u;              /* "Alwa" */
    u->s_t_log[1] = 0x4D447379u;              /* "ysDM" */
    u->s_t_log[2] = 0x6F4C2046u;              /* "F Lo" */
    u->s_t_log[3] = 0x00000067u;              /* "g"    */
    dmf_format_summary(u);
    dmf_format_log_val(u, 0u);

    int ui_rc = SL_BADARG;
    if (svc->version >= 5u && svc->page_add) {
        const void *ui = 0;
        if (svc->version >= 6u && svc->file_read && svc->borrow) {
            char ui_path[64];
            dmf_build_ui_path(ui_path, u->path);
            ui = fpui_read(svc, ui_path);
            if (ui) {
                const struct fpui_file *f = (const struct fpui_file *)ui;
                if (f->n_vars != DV_COUNT || f->n_texts != DT_COUNT
                    || fpui_install(svc, ui) != 0u)
                    ui = 0;
            }
        }

        if (ui) {
            u->ui = ui;
            *(volatile u32 *)(uintptr_t)dmf_ctx_at() = (u32)(uintptr_t)u;
            if (svc->publish) svc->publish(svc);

            dmf_set_req_text(u, DT_BACK, 0);
            fpui_watch(ui, DV_KEY,   &dmf_ui_key);
            fpui_watch(ui, DV_AFS_V, &dmf_w_afs);
            fpui_watch(ui, DV_AFC_V, &dmf_w_afc);
            fpui_watch(ui, DV_RET_V, &dmf_w_ret);
            dmf_refresh_page(u);

            u->rows[0].kind = SL_ROW_JUMP;
            u->rows[0].title = (const char *)u->s_title;
            u->rows[0].value = u->summary;
            u->rows[0].open = &dmf_jump_open;
            u->rows[0].arg = u;

            u->rows[1].kind = SL_ROW_ACTION;
            u->rows[1].title = (const char *)u->s_t_log;
            u->rows[1].value = u->log_val;
            u->rows[1].open = &dmf_dump_open;
            u->rows[1].arg = u;

            u->home_row = svc->page_add(svc, &u->rows[0]);
            u->log_row  = svc->page_add(svc, &u->rows[1]);
            ui_rc = u->home_row >= 0 ? SL_OK : u->home_row;
        } else {
            ui_rc = dmf_install_fallback(u);
            if (ui_rc >= 0) ui_rc = SL_OK;
        }
    }

    return ui_rc;
}
