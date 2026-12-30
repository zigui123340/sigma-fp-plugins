/* dmf_abi.h -- Shared ABI between dmf.S (ARM32 hooks) and dmf_ui.c (Thumb UI).
 *
 * AlwaysDMF v0.1.0 -- SIGMA fp Ver. 5.02 Always-On Manual Focus Ring
 * (Loader v4 fpSup pure-RAM plugin, 5 ROM-verified zero-collision hooks).
 *
 * Single source of truth for:
 *   - 32-byte persistent configuration block embedded at fixed file offset 0x38
 *     (code offset 0x08 after SL4_HDR_LEN = 0x30);
 *   - 128-byte (0x80) live runtime state & telemetry struct shared between
 *     RecMgr hooks, CamSch 60 Hz heartbeat hook, and Thumb UI/log dumper;
 *   - Verified Ver. 5.02 ROM hook & helper addresses.
 *
 * Pure integer, zero .rodata, zero VFP/NEON.
 */
#ifndef ALWAYS_DMF_ABI_H
#define ALWAYS_DMF_ABI_H

#include <stdint.h>

#define DMF_VERSION_STR       "0.1.4"

/* ---- Loader v4 block layout ---------------------------------------------- */
#define DMF_SL4_HDR_LEN       0x30u
#define DMF_CFG_CODE_OFF      0x08u
#define DMF_CFG_FILE_OFF      (DMF_SL4_HDR_LEN + DMF_CFG_CODE_OFF) /* 0x38 */
#define DMF_CFG_SIZE          0x20u
#define DMF_STATE_N           0x80u
#define DMF_SCRATCH_SIZE      0x1000u
#define DMF_DUMP_SIZE         0x0800u   /* 2048 B fixed ALWAYSDMF.LOG */

/* ---- Persistent config identity & defaults ------------------------------- */
#define DMF_CFG_MAGIC         0x464D4441u /* "ADMF" LE */
#define DMF_CFG_VER           1u
#define DMF_CFG_CSUM_SEED     0x444D4631u /* "DMF1" */
/* Rotate-left-1 XOR checksum of shipped defaults (afs=0, afc=0, ret=1). */
#define DMF_CFG_DEF_CSUM      0xB5E208D3u

/* Toggle enums */
#define DMF_OFF               0u
#define DMF_ON                1u
#define DMF_TOGGLE_COUNT      2u

/* AF-C stop-turning return delay (60 Hz system tick @ 0xC02083B0) */
#define DMF_RET_10S           0u
#define DMF_RET_15S           1u
#define DMF_RET_20S           2u
#define DMF_RET_COUNT         3u

#define DMF_RET_TICKS_0       60u       /* 1.0s @ 60 Hz */
#define DMF_RET_TICKS_1       90u       /* 1.5s @ 60 Hz */
#define DMF_RET_TICKS_2       120u      /* 2.0s @ 60 Hz */

/* Shipped defaults: 100% native passthrough until user enables a switch. */
#define DMF_DEF_AFS_RING      DMF_OFF
#define DMF_DEF_AFC_RING      DMF_OFF
#define DMF_DEF_AFC_RETURN    DMF_RET_15S

/* Release state machine (dmf_state.release_pending) */
#define DMF_REL_IDLE          0u
#define DMF_REL_ARMED         1u
#define DMF_REL_POSTED        2u

#define DMF_SYNC_IDLE         0u
#define DMF_SYNC_REQ          1u
#define DMF_SYNC_POSTED       2u

/* ---- Verified Sigma fp Ver. 5.02 ROM addresses --------------------------- */
#define DMF_SITE_RING_EVT     0xC039B070u /* bl 0xC039B5D8 (sole caller) */
#define DMF_ORIG_RING_EVT     0xEB000158u
#define DMF_SITE_INFO_POST    0xC039B0C4u /* bl 0xC039B220 (sole caller) */
#define DMF_ORIG_INFO_POST    0xEB000055u
#define DMF_SITE_FSM_CFG      0xC039B7C4u /* bl 0xC03AB240 (inside 0xC039B7B0) */
#define DMF_ORIG_FSM_CFG      0xEB003E9Du
#define DMF_SITE_APPLY_ST     0xC039BA58u /* bl 0xC039BAC0 (modern L-mount path) */
#define DMF_ORIG_APPLY_ST     0xEB000018u
#define DMF_SITE_HEARTBEAT    0xC0219D2Cu /* bl 0xC0219C58 (60Hz CamSch LV tick) */
#define DMF_ORIG_HEARTBEAT    0xEBFFFFC9u
#define DMF_SITE_AF_OBS_FSM   0xC038A394u /* bl 0xC039B7B0 (AfContinuous obs ev=5) */
#define DMF_ORIG_AF_OBS_FSM   0xEB004505u
#define DMF_SITE_AF_RES_FSM   0xC0390178u /* bl 0xC039B7B0 (cmd=0x2F AF res ev=5) */
#define DMF_ORIG_AF_RES_FSM   0xEB002D8Cu

/* Guarded RAM addresses */
#define DMF_GUARD_CINE_MODE   0xC31AE3A8u /* u32 == 1 when initialized */
#define DMF_ADDR_CINE_MODE    0xC31C01B0u /* u32: 0=STILL, !=0=CINE */
#define DMF_GUARD_AFMGR       0xC32067E8u /* u8 bit 0: AfMgr guard */
#define DMF_ADDR_AFMGR_CMODE  0xC3206704u /* u32: 2 == CINE Constant AF active */
#define DMF_GUARD_SYS_STATUS  0xC3033FFCu /* u8 bit 0: SysStatus guard */
#define DMF_ADDR_REC_FLAGS    0xC30338C8u /* u32: StillExp/StillSave/MovSave/Proc */
#define DMF_ADDR_MOVIE_REC    0xC30338D0u /* u8: 0=idle, 1=MovieRecording */
#define DMF_ADDR_AFMF_ACTIVE  0xC30338D1u /* u8: [0xC303384C+0x85] AF+MF active */
#define DMF_ADDR_S1_BUSY      0xC30338EAu /* u8: [0xC303384C+0x9E] S1/lock flag */
#define DMF_ADDR_REC_CTRL     0xC358E1E8u /* RecMgrLensCtrl singleton */
#define DMF_GUARD_REC_CTRL    0xC358E250u /* u8 bit 0: RecMgrLensCtrl guard */

/* ---- 32-byte persistent configuration block (file offset 0x38) ----------- */
struct dmf_cfg {
    uint32_t magic;          /* +0x00 */
    uint32_t cfg_ver;        /* +0x04 */
    uint8_t  afs_ring;       /* +0x08: 0=Off, 1=On */
    uint8_t  afc_ring;       /* +0x09: 0=Off, 1=On */
    uint8_t  afc_return;     /* +0x0A: 0=1.0s, 1=1.5s, 2=2.0s */
    uint8_t  reserved0;      /* +0x0B */
    uint32_t reserved1;      /* +0x0C */
    uint32_t reserved2;      /* +0x10 */
    uint32_t reserved3;      /* +0x14 */
    uint32_t reserved4;      /* +0x18 */
    uint32_t checksum;       /* +0x1C */
};

typedef char dmf_cfg_size_chk[(sizeof(struct dmf_cfg) == DMF_CFG_SIZE) ? 1 : -1];

/* ---- 128-byte resident runtime state & telemetry (dmf_state) ------------- */
struct dmf_state {
    uint32_t init_done;          /* +0x00 */
    uint32_t afs_ring;           /* +0x04: mirrored 0/1 */
    uint32_t afc_ring;           /* +0x08: mirrored 0/1 */
    uint32_t afc_return_ticks;   /* +0x0C: 60 / 90 / 120 ticks */
    uint32_t afc_owned;          /* +0x10: 1 while AF-C takeover owned by AlwaysDMF */
    uint32_t release_pending;    /* +0x14: 0=idle, 1=armed, 2=cmd=0x31 posted */
    uint32_t release_deadline;   /* +0x18: 60Hz tick target */
    uint32_t last_is_caf;        /* +0x1C: last scene (0=AF-S, 1=AF-C) */
    uint32_t last_mf_state;      /* +0x20: last observed mf_state */
    uint32_t last_rec;           /* +0x24: last observed MovieRecording */
    uint32_t cnt_ring_evt;       /* +0x28: Hook 1 invocations in-scope */
    uint32_t cnt_afc_takeover;   /* +0x2C: AF-C 1->3 takeovers */
    uint32_t cnt_afs_promote;    /* +0x30: AF-S 1->3 standby promotions */
    uint32_t cnt_afs_assist;     /* +0x34: AF-S busy=1 MF assist triggers */
    uint32_t cnt_arm;            /* +0x38: AF-C stop-turn countdowns armed */
    uint32_t cnt_re_turn;        /* +0x3C: countdowns cancelled by resumed turn */
    uint32_t cnt_hb_fire;        /* +0x40: heartbeat cmd=0x31 wakeups posted */
    uint32_t cnt_afc_return;     /* +0x44: AF-C returns executed */
    uint32_t cnt_ext_cancel;     /* +0x48: cancellations by S1/mode/MF/detach */
    uint32_t cnt_fsm_cfg_ovr;    /* +0x4C: Hook 3 synthetic AF+MF=1 reads */
    uint32_t cnt_old_lens_skip;  /* +0x50: old-lens passthrough skips */
    uint32_t cnt_rec_takeover;   /* +0x54: AF-C takeovers during MovieRecording */
    uint32_t cnt_rec_return;     /* +0x58: AF-C returns during MovieRecording */
    uint32_t dumps;              /* +0x5C: ALWAYSDMF.LOG successful dumps */
    uint32_t dump_fails;         /* +0x60: ALWAYSDMF.LOG busy/failed dumps */
    uint32_t need_sync;          /* +0x64: 0=idle, 1=sync_req, 2=sync_posted */
    uint32_t cnt_sync;           /* +0x68: RecMgr state syncs executed */
    uint32_t cnt_af_supp;        /* +0x6C: suppressed AfContinuous ev=5 kicks */
    uint32_t last_cxl_info;      /* +0x70: (r7_evt << 4) | target on last cxl */
    uint32_t afc_was_active;     /* +0x74: 1 iff [rec_ctrl+0x14]==2 before AF-C takeover */
    uint32_t reserved[2];        /* +0x78..+0x7C */
};

typedef char dmf_state_size_chk[(sizeof(struct dmf_state) == DMF_STATE_N) ? 1 : -1];

/* ---- Inline helpers (pure integer, zero .rodata) ------------------------- */
static inline uint32_t dmf_cfg_checksum(const struct dmf_cfg *c)
{
    const uint32_t *w = (const uint32_t *)c;
    uint32_t h = DMF_CFG_CSUM_SEED;
    for (uint32_t i = 0u; i < 7u; ++i) {
        h = ((h << 1) | (h >> 31)) ^ w[i];
    }
    return h;
}

static inline uint32_t dmf_return_to_ticks(uint8_t idx)
{
    if (idx == DMF_RET_10S) return DMF_RET_TICKS_0;
    if (idx == DMF_RET_20S) return DMF_RET_TICKS_2;
    return DMF_RET_TICKS_1;
}

static inline void dmf_reset_runtime(struct dmf_state *st)
{
    st->release_pending = DMF_REL_IDLE;
    st->release_deadline = 0u;
    st->afc_owned = 0u;
    st->afc_was_active = 0u;
    st->need_sync = DMF_SYNC_REQ;
    __asm__ volatile("dmb sy" ::: "memory");
}

#endif /* ALWAYS_DMF_ABI_H */
