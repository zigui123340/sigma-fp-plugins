/* dialguard_abi.h -- Single source of truth for DialGuard v0.1.1 ABI.
 *
 * Shared by:
 *   - dialguard.S            (ARM32 resident Rear Dial S1 gate & loader entry)
 *   - dialguard_ui.c         (Thumb -fropi Home UI, DIALGRD.TXT dump, persistence)
 *   - build_dialguard_sup.py / test_dialguard_sup.py
 *
 * Memory layout inside the Loader v4 sup block (base = block):
 *   +0x00 .. +0x2F : FSB4 header (SL4_HDR_LEN = 48 B)
 *   +0x30          : dg_entry (`b dg_entry_body`, 4 B)
 *   +0x34          : 4-byte alignment pad (.word 0)
 *   +0x38 .. +0x57 : dg_cfg (32 B persistent config, fixed file offset 0x38)
 *   +0x58 ..       : ARM32 code, Thumb C blob (.incbin), c_thunk,
 *                    dg_state (0x80 = 128 B), dg_name ("DialGuard\0"),
 *                    c_workspace (DG_SCRATCH_SIZE = 0x1000 = 4096 B, 64B aligned)
 *
 * Every field offset in dg_state fits inside ARM32 12-bit ldr/str immediate.
 */
#ifndef DIALGUARD_ABI_H
#define DIALGUARD_ABI_H

/* ---- Loader v4 & file/block fixed offsets -------------------------------- */
#define DG_SL4_HDR_LEN      0x30u
#define DG_CFG_CODE_OFF     0x08u   /* offset from dg_entry                   */
#define DG_CFG_FILE_OFF     0x38u   /* offset in DialGuard_v0.1.1.BIN         */
#define DG_CFG_SIZE         0x20u   /* 32 bytes                               */
#define DG_SCRATCH_SIZE     0x1000u /* 4096 B: ctx(1K)+fobj(1K)+dump(512)+sp  */
#define DG_DUMP_SIZE        0x200u  /* fixed 512 B DIALGRD.TXT (no truncate)  */

/* ---- Persistent config (dg_cfg) constants & defaults --------------------- */
#define DG_CFG_MAGIC        0x46434744u /* 'DGCF' little-endian               */
#define DG_CFG_VER          1u
#define DG_CFG_CSUM_SEED    0x44475244u /* 'DGRD'                             */
#define DG_CFG_DEF_CSUM     0xB378F303u /* enabled=1, scope=0, reserved=0     */

#define DG_DEF_ENABLED      1u      /* ON by default: rear dial S1 hold live  */
#define DG_DEF_SCOPE        0u      /* 0=STILL only, 1=ALL (STILL+CINE stby)  */

#define DG_SCOPE_STILL      0u
#define DG_SCOPE_ALL        1u
#define DG_SCOPE_COUNT      2u

/* Gate failure codes recorded in S_LAST_GATE_FAIL */
#define DG_GFAIL_NONE       0u
#define DG_GFAIL_LOCK       1u      /* F_IS_LOCKED(1) != 0                    */
#define DG_GFAIL_BUSY_SHOT  2u      /* F_IS_BUSY_SHOT() != 0 (S2/cont/bulb)   */
#define DG_GFAIL_SYS7C      3u      /* SysStatus[+0x7C] != 0 (expose/save)    */
#define DG_GFAIL_TIMER_BUSY 4u      /* F_IS_TIMER_BUSY() != 0 (timer/intvl)   */

/* ---- dg_state field offsets (total S_STATE_N = 0x80 = 128 bytes) --------- */
#define S_ENABLED           0x00u   /* live mirror of cfg.enabled (0/1)       */
#define S_SCOPE             0x04u   /* live mirror of cfg.scope (0/1)         */
#define S_IN_REAR_S1        0x08u   /* 1 only while inside F_REAR_DIAL w/ S1  */
#define S_N_TOTAL           0x0Cu   /* total rear dial LV calls observed      */
#define S_N_ALLOW           0x10u   /* rear dial calls allowed past gate      */
#define S_N_BLOCK_NOS1      0x14u   /* blocked because S1 not held            */
#define S_N_BLOCK_GATE      0x18u   /* S1 held but blocked by safety gate     */
#define S_N_OFF_PASS        0x1Cu   /* pass-through when enabled == 0         */
#define S_N_CINE_SKIP       0x20u   /* pass-through in CINE when scope==STILL */
#define S_N_REC_SKIP        0x24u   /* pass-through during movie recording    */
#define S_N_SAFE_SKIP       0x28u   /* fail-open when Settings guard !ready   */
#define S_RESERVED_2C       0x2Cu   /* reserved (unused since v0.1.1)         */
#define S_LAST_DELTA        0x30u   /* last rear dial signed delta            */
#define S_LAST_GPIO         0x34u   /* last F_KEY_GPIO_GET(1) return value    */
#define S_LAST_SYS220       0x38u   /* last F_IS_S1_STATE() return value      */
#define S_LAST_GATE_FAIL    0x3Cu   /* 0=ok, 1=lock, 2=busy, 3=7c, 4=timer    */
#define S_LAST_CINE         0x40u   /* last is_cine value                     */
#define S_DUMPS             0x44u   /* DIALGRD.TXT successful dumps           */
#define S_DUMP_FAILS        0x48u   /* DIALGRD.TXT failed/refused dumps       */
#define S_RES0              0x4Cu
#define S_RES1              0x50u
#define S_RES2              0x54u
#define S_RES3              0x58u
#define S_RES4              0x5Cu
#define S_RES5              0x60u
#define S_RES6              0x64u
#define S_RES7              0x68u
#define S_RES8              0x6Cu
#define S_RES9              0x70u
#define S_RES10             0x74u
#define S_RES11             0x78u
#define S_RES12             0x7Cu
#define S_STATE_N           0x80u

/* ---- Firmware hook sites & stock instruction words (Sigma fp Ver.5.02) --- */
#define DG_SITE_REAR        0xC0480B7Cu
#define DG_ORIG_REAR        0xEB00947Fu /* bl #0xc04a5d80                     */
#define DG_SITE_GATE        0xC04A5E08u
#define DG_ORIG_GATE        0xEBFFFDC2u /* bl #0xc04a5518                     */

#ifndef __ASSEMBLER__
#include <stdint.h>

struct dg_cfg {
    uint32_t magic;         /* +0x00: DG_CFG_MAGIC ('DGCF')                   */
    uint32_t cfg_ver;       /* +0x04: DG_CFG_VER (1)                          */
    uint8_t  enabled;       /* +0x08: 0=OFF, 1=ON (default 1)                 */
    uint8_t  scope;         /* +0x09: 0=STILL, 1=ALL (default 0)              */
    uint8_t  reserved0;     /* +0x0A                                          */
    uint8_t  reserved1;     /* +0x0B                                          */
    uint32_t reserved2;     /* +0x0C                                          */
    uint32_t reserved3;     /* +0x10                                          */
    uint32_t reserved4;     /* +0x14                                          */
    uint32_t reserved5;     /* +0x18                                          */
    uint32_t checksum;      /* +0x1C: rotate-left-1 XOR over words [0..6]     */
};

struct dg_state {
    uint32_t enabled;       /* +0x00 */
    uint32_t scope;         /* +0x04 */
    uint32_t in_rear_s1;    /* +0x08 */
    uint32_t n_total;       /* +0x0C */
    uint32_t n_allow;       /* +0x10 */
    uint32_t n_block_nos1;  /* +0x14 */
    uint32_t n_block_gate;  /* +0x18 */
    uint32_t n_off_pass;    /* +0x1C */
    uint32_t n_cine_skip;   /* +0x20 */
    uint32_t n_rec_skip;    /* +0x24 */
    uint32_t n_safe_skip;   /* +0x28 */
    uint32_t reserved_2c;   /* +0x2C */
    int32_t  last_delta;    /* +0x30 */
    uint32_t last_gpio;     /* +0x34 */
    uint32_t last_sys220;   /* +0x38 */
    uint32_t last_gfail;    /* +0x3C */
    uint32_t last_cine;     /* +0x40 */
    uint32_t dumps;         /* +0x44 */
    uint32_t dump_fails;    /* +0x48 */
    uint32_t reserved[13];  /* +0x4C..+0x7F */
};

typedef char dg_cfg_size_chk[(sizeof(struct dg_cfg) == DG_CFG_SIZE) ? 1 : -1];
typedef char dg_state_size_chk[(sizeof(struct dg_state) == S_STATE_N) ? 1 : -1];

static inline uint32_t dg_cfg_checksum(const struct dg_cfg *c)
{
    const uint32_t *w = (const uint32_t *)c;
    uint32_t acc = DG_CFG_CSUM_SEED;
    for (uint32_t i = 0u; i < 7u; ++i)
        acc = ((acc << 1) | (acc >> 31)) ^ w[i];
    return acc;
}
#endif /* __ASSEMBLER__ */

#endif /* DIALGUARD_ABI_H */
