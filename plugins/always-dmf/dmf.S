/* dmf.S -- AlwaysDMF v0.1.0 resident ARM32 hooks & Loader v4 entry.
 *
 * SIGMA fp Ver. 5.02 Always-On Manual Focus Ring (5 zero-collision BL hooks):
 *   1. SITE_DMF_RING_EVT  (0xC039B070 -> 0xC039B5D8, RecMgr): AF-C ring takeover
 *      (1->2->3 via 0xC039BAC0 + 0xC039B7B0(r4,1)) & AF-S assist trigger;
 *   2. SITE_DMF_INFO_POST (0xC039B0C4 -> 0xC039B220, RecMgr): AF-C stop-turn
 *      countdown arm/cancel, detach/MF cleanup & cmd=0x31 return execution
 *      (0xC039B7B0(r4,0) -> clears [+0x85]=0, resumes CAF via 0xC039FB88,
 *      and steps 3->2->1 via 0xC039BAC0);
 *   3. SITE_DMF_FSM_CFG   (0xC039B7C4 -> 0xC03AB240, RecMgr): non-mutating
 *      synthetic AF+MF=1 read for 0xC039B7B0 so S1Start(5)/S1Lock(6)/ReturnThr(2)
 *      cleanly manage state 3 even when stock AF+MF menu setting is Off;
 *   4. SITE_DMF_APPLY_ST  (0xC039BA58 -> 0xC039BAC0, RecMgr): AF-S zero-latency
 *      standby promotion (target 1 -> 3) & external-event countdown cancel;
 *   5. SITE_DMF_HEARTBEAT (0xC0219D2C -> 0xC0219C58, CamSch 60Hz LV tick):
 *      fast-path 3-insn check; posts 360B cmd=0x31 wakeup to RecMgr on expiry.
 *
 * Fixed block layout (base = block):
 *   +0x00 .. +0x2F : FSB4 header (SL4_HDR_LEN = 48 B)
 *   +0x30          : dmf_entry (`b dmf_entry_body`, 4 B)
 *   +0x34          : alignment pad (.word 0, 4 B)
 *   +0x38 .. +0x57 : dmf_cfg_blob (32 B persistent config, fixed file off 0x38)
 *   +0x58 ..       : ARM32 entry, 5 hook stubs, pure-integer helpers,
 *                    c_unit (.incbin C_BIN: dmf_ui.c, Thumb -fropi), c_thunk,
 *                    dmf_state (128 B = 0x80), dmf_fake_one_byte, dmf_name,
 *                    c_workspace (4096 B = 0x1000, 64B cache-line aligned).
 *
 * Strict ARMv7 safety:
 *   - 100% pure integer ARM32 (ZERO VFP/NEON, ZERO sdiv/udiv).
 *   - Dynamic 8-byte SP alignment (`mov r11, sp; bic sp, sp, #7`) in every stub.
 *   - Dual svc->publish(): after writing veneers, then after patching BL sites.
 */
.syntax unified
.arm
.text

/* ---- Loader v4 constants ------------------------------------------------- */
.equ SL4_HDR_LEN,       0x30
.equ SL_OK,             0
.equ SL_KEEP,           0
.equ SL_RELEASE,        1
.equ SL_EXCL,           2

.equ SVC_CLAIM,         8
.equ SVC_CAVE,          20
.equ SVC_PUBLISH,       24

/* ---- Verified Ver. 5.02 ROM routines & RAM addresses --------------------- */
.equ F_MEMSET,          0xC0015058
.equ F_AF_TICK,         0xC02083B0
.equ F_LV_METERING,     0xC0219C58
.equ F_IS_OLD_LENS,     0xC0362558
.equ F_RECMGR_INST,     0xC0388990
.equ F_PREPARE_AF,      0xC0399CC8
.equ F_START_AF,        0xC0399E88
.equ F_STOP_AF,         0xC039A050
.equ F_INFO_POST,       0xC039B220
.equ F_RING_EVT,        0xC039B5D8
.equ F_MF_STATE_FSM,    0xC039B7B0
.equ F_APPLY_MF_ST,     0xC039BAC0
.equ F_IS_MF,           0xC03A5D20
.equ F_RECMGR_POST,     0xC03A9558
.equ F_GET_SETTINGS,    0xC03AB240

.equ GUARD_SYS_STATUS,  0xC3033FFC  /* u8 bit 0: SysStatus __cxa_guard */
.equ ADDR_REC_FLAGS,    0xC30338C8  /* u32: StillExp/StillSave/MovSave/Proc */
.equ ADDR_MOVIE_REC,    0xC30338D0  /* u8: MovieRecording (0/1) */
.equ ADDR_AFMF_ACTIVE,  0xC30338D1  /* u8: [0xC303384C+0x85] AF+MF active */
.equ ADDR_S1_BUSY,      0xC30338EA  /* u8: [0xC303384C+0x9E] S1/lock flag */
.equ GUARD_CINE_MODE,   0xC31AE3A8  /* u32 == 1 when initialized */
.equ ADDR_CINE_MODE,    0xC31C01B0  /* u32: 0=STILL, !=0=CINE */
.equ GUARD_AFMGR,       0xC32067E8  /* u8 bit 0: AfMgr guard */
.equ ADDR_AFMGR_CMODE,  0xC3206704  /* u32: 2 == CINE Constant AF active */
.equ ADDR_REC_CTRL,     0xC358E1E8  /* RecMgrLensCtrl singleton */
.equ GUARD_REC_CTRL,    0xC358E250  /* u8 bit 0: RecMgrLensCtrl guard */

/* ---- The 5 ROM-verified BL hook sites (0 collisions across 1124 .BINs) --- */
.equ SITE_RING_EVT,     0xC039B070
.equ ORIG_RING_EVT,     0xEB000158  /* bl 0xC039B5D8 */
.equ SITE_INFO_POST,    0xC039B0C4
.equ ORIG_INFO_POST,    0xEB000055  /* bl 0xC039B220 */
.equ SITE_FSM_CFG,      0xC039B7C4
.equ ORIG_FSM_CFG,      0xEB003E9D  /* bl 0xC03AB240 */
.equ SITE_APPLY_ST,     0xC039BA58
.equ ORIG_APPLY_ST,     0xEB000018  /* bl 0xC039BAC0 */
.equ SITE_HEARTBEAT,    0xC0219D2C
.equ ORIG_HEARTBEAT,    0xEBFFFFC9  /* bl 0xC0219C58 */
.equ SITE_AF_OBS_FSM,   0xC038A394
.equ ORIG_AF_OBS_FSM,   0xEB004505  /* bl 0xC039B7B0 (AfContinuous obs ev=5) */
.equ SITE_AF_RES_FSM,   0xC0390178
.equ ORIG_AF_RES_FSM,   0xEB002D8C  /* bl 0xC039B7B0 (cmd=0x2F AF res ev=5) */

.equ VENEER_N,          7

/* ---- Config & ABI constants (must match dmf_abi.h) ----------------------- */
.equ DMF_CFG_MAGIC,     0x464D4441
.equ DMF_CFG_VER,       1
.equ DMF_CFG_CSUM_SEED, 0x444D4631
.equ DMF_CFG_DEF_CSUM,  0xB5E208D3

.equ DMF_RET_TICKS_0,   60
.equ DMF_RET_TICKS_1,   90
.equ DMF_RET_TICKS_2,   120

.equ DMF_REL_IDLE,      0
.equ DMF_REL_ARMED,     1
.equ DMF_REL_POSTED,    2

.equ DMF_SYNC_IDLE,     0
.equ DMF_SYNC_REQ,      1
.equ DMF_SYNC_POSTED,   2

/* ---- struct dmf_state offsets (must match dmf_abi.h!) -------------------- */
.equ S_INIT_DONE,       0x00
.equ S_AFS_RING,        0x04
.equ S_AFC_RING,        0x08
.equ S_AFC_RET_TICKS,   0x0C
.equ S_AFC_OWNED,       0x10
.equ S_REL_PENDING,     0x14
.equ S_REL_DEADLINE,    0x18
.equ S_LAST_IS_CAF,     0x1C
.equ S_LAST_MF_STATE,   0x20
.equ S_LAST_REC,        0x24
.equ S_CNT_RING_EVT,    0x28
.equ S_CNT_AFC_TAKE,    0x2C
.equ S_CNT_AFS_PROMO,   0x30
.equ S_CNT_AFS_ASSIST,  0x34
.equ S_CNT_ARM,         0x38
.equ S_CNT_RE_TURN,     0x3C
.equ S_CNT_HB_FIRE,     0x40
.equ S_CNT_AFC_RET,     0x44
.equ S_CNT_EXT_CANCEL,  0x48
.equ S_CNT_FSM_OVR,     0x4C
.equ S_CNT_OLD_SKIP,    0x50
.equ S_CNT_REC_TAKE,    0x54
.equ S_CNT_REC_RET,     0x58
.equ S_DUMPS,           0x5C
.equ S_DUMP_FAILS,      0x60
.equ S_NEED_SYNC,       0x64
.equ S_CNT_SYNC,        0x68
.equ S_CNT_AF_SUPP,     0x6C
.equ S_LAST_CXL_INFO,   0x70
.equ S_AFC_WAS_ACTIVE,  0x74
.equ DMF_STATE_N,       0x80
.equ DMF_SCRATCH_SIZE,  0x1000

.macro LDA reg, val
    movw    \reg, #:lower16:\val
    movt    \reg, #:upper16:\val
.endm

/* ---- Fixed entry & embedded 32-byte persistent config -------------------- */
.global dmf_entry
.global dmf_cfg_blob
.global dmf_state
.global dmf_fake_one_byte
.global c_workspace
.global c_unit
.global c_thunk
.global stub_ring_evt
.global stub_info_post
.global stub_fsm_cfg
.global stub_apply_st
.global stub_heartbeat
.global stub_af_suppress

dmf_entry:
    b       dmf_entry_body              @ code+0x00 (file+0x30)
    .word   0                           @ code+0x04 (file+0x34) pad

/* Embedded persistent struct dmf_cfg at fixed file offset 0x38 (32 B).
 * Shipped defaults: afs_ring=0 (Off), afc_ring=0 (Off), afc_return=1 (1.5s). */
dmf_cfg_blob:
    .word   DMF_CFG_MAGIC               @ +0x00 magic
    .word   DMF_CFG_VER                 @ +0x04 cfg_ver
    .byte   0                           @ +0x08 afs_ring = Off
    .byte   0                           @ +0x09 afc_ring = Off
    .byte   1                           @ +0x0A afc_return = 1.5s (90 ticks)
    .byte   0                           @ +0x0B reserved0
    .word   0                           @ +0x0C reserved1
    .word   0                           @ +0x10 reserved2
    .word   0                           @ +0x14 reserved3
    .word   0                           @ +0x18 reserved4
    .word   DMF_CFG_DEF_CSUM            @ +0x1C checksum

/* ---- Loader v4 Entry: int dmf_entry(void *block, const sl_svc *svc) ------ */
dmf_entry_body:
    push    {r4-r11, lr}                @ 36 B
    sub     sp, sp, #12                 @ total -48 B (8-byte aligned)
    mov     r8, r0                      @ r8 = block (FSB4 base)
    mov     r5, r1                      @ r5 = svc

    cmp     r5, #0
    beq     e_release
    ldr     r0, [r5, #0]                @ svc->version
    cmp     r0, #5
    blo     e_release

    /* Locate code base (r10 = &dmf_entry), state (r4), cfg (r11), name (r9) */
1:  mov     r10, pc
    LDA     r0, (1b - dmf_entry + 8)
    sub     r10, r10, r0
    LDA     r4, (dmf_state - dmf_entry)
    add     r4, r10, r4
    LDA     r11, (dmf_cfg_blob - dmf_entry)
    add     r11, r10, r11
    LDA     r9, (dmf_name - dmf_entry)
    add     r9, r10, r9

    /* Zero dmf_state (128 B) */
    mov     r0, #0
    mov     r1, #0
2:  str     r0, [r4, r1]
    add     r1, r1, #4
    cmp     r1, #DMF_STATE_N
    blo     2b

    /* Validate & mirror persistent config into dmf_state */
    mov     r0, r11
    mov     r1, r4
    bl      sync_cfg_to_state

    /* Claim all 5 BL hook sites exclusively (auto-restored by Loader v4) */
    LDA     r1, SITE_RING_EVT
    LDA     r2, ORIG_RING_EVT
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_INFO_POST
    LDA     r2, ORIG_INFO_POST
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_FSM_CFG
    LDA     r2, ORIG_FSM_CFG
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_APPLY_ST
    LDA     r2, ORIG_APPLY_ST
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_HEARTBEAT
    LDA     r2, ORIG_HEARTBEAT
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_AF_OBS_FSM
    LDA     r2, ORIG_AF_OBS_FSM
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_AF_RES_FSM
    LDA     r2, ORIG_AF_RES_FSM
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    /* Allocate 7 * 8 = 56 B code cave in ROM-reachable BL range */
    mov     r0, r5
    mov     r1, #(VENEER_N * 8)
    mov     r2, r9
    ldr     ip, [r5, #SVC_CAVE]
    blx     ip
    mov     r7, r0                      @ r7 = cave base
    cmp     r7, #0
    beq     e_release

    /* Populate all 5 cave veneers: `ldr pc, [pc, #-4]; .word stub_addr` */
    LDA     r6, 0xE51FF004

    LDA     r0, (stub_ring_evt - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #0]
    str     r0, [r7, #4]

    LDA     r0, (stub_info_post - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #8]
    str     r0, [r7, #12]

    LDA     r0, (stub_fsm_cfg - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #16]
    str     r0, [r7, #20]

    LDA     r0, (stub_apply_st - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #24]
    str     r0, [r7, #28]

    LDA     r0, (stub_heartbeat - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #32]
    str     r0, [r7, #36]

    LDA     r0, (stub_af_suppress - dmf_entry)
    add     r0, r10, r0
    str     r6, [r7, #40]
    str     r0, [r7, #44]
    str     r6, [r7, #48]
    str     r0, [r7, #52]

    /* Publish veneers BEFORE arming any ROM BL site (I/D cache coherency!) */
    dmb     sy
    mov     r0, r5
    ldr     ip, [r5, #SVC_PUBLISH]
    blx     ip

    /* Arm all 5 ROM BL hook sites */
    LDA     r1, SITE_RING_EVT
    add     r2, r7, #0
    bl      arm_site_bl

    LDA     r1, SITE_INFO_POST
    add     r2, r7, #8
    bl      arm_site_bl

    LDA     r1, SITE_FSM_CFG
    add     r2, r7, #16
    bl      arm_site_bl

    LDA     r1, SITE_APPLY_ST
    add     r2, r7, #24
    bl      arm_site_bl

    LDA     r1, SITE_HEARTBEAT
    add     r2, r7, #32
    bl      arm_site_bl

    LDA     r1, SITE_AF_OBS_FSM
    add     r2, r7, #40
    bl      arm_site_bl

    LDA     r1, SITE_AF_RES_FSM
    add     r2, r7, #48
    bl      arm_site_bl

    /* Mark initialized & publish all 7 patched ROM sites */
    dmb     sy
    mov     r0, #1
    str     r0, [r4, #S_INIT_DONE]
    dmb     sy

    mov     r0, r5
    ldr     ip, [r5, #SVC_PUBLISH]
    blx     ip

    /* Call Thumb C init: dmf_c_init(block, svc, state, cfg, workspace) */
    LDA     r6, (c_workspace - dmf_entry)
    add     r6, r10, r6
    str     r6, [sp, #0]                @ 5th arg: scratch (4096 B)
    mov     r0, r8
    mov     r1, r5
    mov     r2, r4
    mov     r3, r11
    bl      c_thunk

    mov     r0, #SL_KEEP
    add     sp, sp, #12
    pop     {r4-r11, pc}

e_release:
    mov     r0, #SL_RELEASE
    add     sp, sp, #12
    pop     {r4-r11, pc}

/* ---- Entry helpers ------------------------------------------------------- */
claim_one:
    push    {r6, lr}                    @ 8 B
    sub     sp, sp, #8                  @ [sp,#0]=SL_EXCL, [sp,#4]=orig
    str     r2, [sp, #4]
    mov     r3, #SL_EXCL
    str     r3, [sp, #0]
    add     r3, sp, #4
    mov     r0, r5
    mov     r2, #4
    ldr     ip, [r5, #SVC_CLAIM]
    blx     ip
    add     sp, sp, #8
    pop     {r6, pc}

arm_site_bl:
    sub     r2, r2, r1
    sub     r2, r2, #8
    asr     r2, r2, #2
    bic     r2, r2, #0xFF000000
    orr     r2, r2, #0xEB000000
    str     r2, [r1]
    bx      lr

/* sync_cfg_to_state(r0 = cfg, r1 = state) */
sync_cfg_to_state:
    push    {r4-r6, lr}
    mov     r4, r0
    mov     r5, r1

    ldr     r2, [r4, #0]
    LDA     r3, DMF_CFG_MAGIC
    cmp     r2, r3
    bne     cfg_reset
    ldr     r2, [r4, #4]
    cmp     r2, #DMF_CFG_VER
    bne     cfg_reset

    LDA     r0, DMF_CFG_CSUM_SEED
    mov     r2, #0
1:  ldr     r3, [r4, r2]
    eor     r0, r3, r0, ror #31
    add     r2, r2, #4
    cmp     r2, #28
    blo     1b
    ldr     r3, [r4, #28]
    cmp     r0, r3
    beq     cfg_apply

cfg_reset:
    LDA     r0, DMF_CFG_MAGIC
    str     r0, [r4, #0]
    mov     r0, #DMF_CFG_VER
    str     r0, [r4, #4]
    mov     r0, #0
    strb    r0, [r4, #8]                @ afs_ring = Off
    strb    r0, [r4, #9]                @ afc_ring = Off
    mov     r1, #1
    strb    r1, [r4, #10]               @ afc_return = 1.5s
    strb    r0, [r4, #11]
    str     r0, [r4, #12]
    str     r0, [r4, #16]
    str     r0, [r4, #20]
    str     r0, [r4, #24]
    LDA     r0, DMF_CFG_DEF_CSUM
    str     r0, [r4, #28]

cfg_apply:
    ldrb    r0, [r4, #8]
    cmp     r0, #1
    movhi   r0, #0
    str     r0, [r5, #S_AFS_RING]

    ldrb    r1, [r4, #9]
    cmp     r1, #1
    movhi   r1, #0
    str     r1, [r5, #S_AFC_RING]

    /* If either feature ships/persists enabled, arm one-shot boot LV sync */
    orrs    r0, r0, r1
    movne   r0, #DMF_SYNC_REQ
    str     r0, [r5, #S_NEED_SYNC]

    ldrb    r0, [r4, #10]
    mov     r1, #DMF_RET_TICKS_1        @ default 1.5s = 90 ticks
    cmp     r0, #0
    moveq   r1, #DMF_RET_TICKS_0        @ 1.0s = 60 ticks
    cmp     r0, #2
    moveq   r1, #DMF_RET_TICKS_2        @ 2.0s = 120 ticks
    str     r1, [r5, #S_AFC_RET_TICKS]

    pop     {r4-r6, pc}

/* ==== Pure-integer runtime helpers (8-byte SP aligned callers) ============ */

/* dmf_read_rec_flag() -> r0 = 1 if MovieRecording==1 else 0. Leaf-safe. */
dmf_read_rec_flag:
    LDA     r1, GUARD_SYS_STATUS
    ldrb    r0, [r1]
    tst     r0, #1
    beq     drf_zero
    LDA     r1, ADDR_MOVIE_REC
    ldrb    r0, [r1]
    cmp     r0, #0
    movne   r0, #1
    bx      lr
drf_zero:
    mov     r0, #0
    bx      lr

/* dmf_is_capture_busy() -> r0 = 1 if SysStatus not ready or [0xC30338C8] != 0.
 * Checks StillExposing/StillSaving/MovieSaving/StillImageProcessing (excludes
 * MovieRecording at 0xC30338D0 so CINE Constant AF return still works mid-rec). */
dmf_is_capture_busy:
    LDA     r1, GUARD_SYS_STATUS
    ldrb    r0, [r1]
    tst     r0, #1
    beq     dcb_yes
    LDA     r1, ADDR_REC_FLAGS
    ldr     r0, [r1]
    cmp     r0, #0
    movne   r0, #1
    bx      lr
dcb_yes:
    mov     r0, #1
    bx      lr

/* dmf_is_s1_busy() -> r0 = 1 if SysStatus not ready or [0xC30338EA] != 0. */
dmf_is_s1_busy:
    LDA     r1, GUARD_SYS_STATUS
    ldrb    r0, [r1]
    tst     r0, #1
    beq     ds1_yes
    LDA     r1, ADDR_S1_BUSY
    ldrb    r0, [r1]
    cmp     r0, #0
    movne   r0, #1
    bx      lr
ds1_yes:
    mov     r0, #1
    bx      lr

/* dmf_is_afmf_active() -> r0 = 1 if [0xC30338D1] != 0 else 0. */
dmf_is_afmf_active:
    LDA     r1, GUARD_SYS_STATUS
    ldrb    r0, [r1]
    tst     r0, #1
    beq     daf_no
    LDA     r1, ADDR_AFMF_ACTIVE
    ldrb    r0, [r1]
    cmp     r0, #0
    movne   r0, #1
    bx      lr
daf_no:
    mov     r0, #0
    bx      lr

/* dmf_is_caf_scene(r0 = settings_ptr) -> r0 = 1 (AF-C/CINE-CAF) | 0 (AF-S).
 * Caller must pass cfg_ptr = 0xC03AB240([rec_ctrl+8]) (may be NULL). */
dmf_is_caf_scene:
    push    {r5, lr}                    @ 8 B
    mov     r5, r0                      @ r5 = cfg_ptr

    /* Check CinemaMode via guarded O(1) RAM */
    LDA     r1, GUARD_CINE_MODE
    ldr     r0, [r1]
    cmp     r0, #1
    bne     dcaf_still
    LDA     r1, ADDR_CINE_MODE
    ldr     r0, [r1]
    cmp     r0, #0
    beq     dcaf_still

    /* CINE mode: CAF iff 1-byte Constant AF [cfg+0x1C0] != 0
     * (verified at 0xC022B870 / 0xC03737F4 / 0xC0399F34; +0xE8 is Face/Eye). */
    cmp     r5, #0
    beq     dcaf_no
    ldrb    r0, [r5, #0x1C0]
    cmp     r0, #0
    bne     dcaf_yes
    b       dcaf_no

dcaf_still:
    /* STILL mode: CAF iff focus_mode [cfg+0x1BC] == 1 (AF-C) OR Pre-AF [cfg+0x1C0] != 0 */
    cmp     r5, #0
    beq     dcaf_no
    ldr     r0, [r5, #0x1BC]
    cmp     r0, #1
    beq     dcaf_yes
    ldrb    r0, [r5, #0x1C0]
    cmp     r0, #0
    bne     dcaf_yes

dcaf_no:
    mov     r0, #0
    pop     {r5, pc}
dcaf_yes:
    mov     r0, #1
    pop     {r5, pc}

/* ==== Hook 1: SITE_RING_EVT (0xC039B070 -> 0xC039B5D8) ==================== */
/* Sole caller of RecMgr ring/switch event handler (RecMgr task, SP%8 == 4).
 * Entry: r0 = rec_ctrl, r1 = rec_st, r2 = arg2, r3 = new_mf_info.
 * True ROM RecMgr states ([r5+0x30] -> 0xC0B9D984 -> ChangeMfMode 0xC035C918):
 *   0 = OffMfDrive (cmd 1 = MfDrive), 1 = PowerOff (cmd 2 = PowerOff, masks busy=0!),
 *   2 = RingDetect (cmd 0 = RingDetect, reports busy=1 during CAF),
 *   3 = OnMfDrive  (cmd 1 = MfDrive, AF+MF active).
 * Runs stock 0xC039B5D8 first (capturing pre-call mf_state & afmf flag so we
 * also own 1.5s auto-return if stock AF+MF==On already stepped 2->3!), then:
 *   - AF-C Ring takeover (2->3 via 0xC039BAC0 + 0xC039B7B0(r4,1));
 *   - AF-S Ring first-touch promote (if 1/2) & MF assist trigger. */
stub_ring_evt:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ r5 = rec_ctrl
    mov     r6, r1                      @ r6 = rec_st
    mov     r7, r2                      @ r7 = arg2 (preserved until non-passthrough)
    mov     r9, r3                      @ r9 = new_mf_info
1:  mov     r4, pc
    LDA     r10, (1b - dmf_entry + 8)
    sub     r4, r4, r10
    LDA     r10, (dmf_state - dmf_entry)
    add     r4, r4, r10                 @ r4 = &dmf_state

    /* Gate pure non-S1 ring-turn eligibility BEFORE calling stock F_RING_EVT.
     * Any non-matching condition (including S1 HOLD/WAITAF/RECHOLD, menu/PB,
     * lens detach, physical AF/MF lever flip, busy==0) passes 100% through. */
    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     re_passthrough
    ldr     r0, [r4, #S_AFS_RING]
    ldr     r1, [r4, #S_AFC_RING]
    orrs    r0, r0, r1
    beq     re_passthrough

    cmp     r5, #0
    cmpne   r9, #0
    beq     re_passthrough

    /* Strict rec_st gate: THR (1 = LV Preview) or REC (5 = Movie Recording) only */
    cmp     r6, #1
    cmpne   r6, #5
    bne     re_passthrough

    /* Require attached lens ([+2]!=0), physical AF switch steady at 0, busy==1 ([+4]!=0) */
    ldrb    r0, [r9, #2]
    cmp     r0, #0
    beq     re_passthrough
    ldrb    r0, [r9, #3]
    cmp     r0, #0
    bne     re_passthrough
    ldrb    r0, [r5, #0x37]
    cmp     r0, #0
    bne     re_passthrough
    ldrb    r0, [r9, #4]
    cmp     r0, #0
    beq     re_passthrough

    ldr     r0, [r4, #S_CNT_RING_EVT]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_RING_EVT]

    /* Require non-MF, modern L-mount lens, and S1 not busy */
    ldr     r0, [r5, #4]
    cmp     r0, #0
    beq     re_passthrough
    LDA     ip, F_IS_MF
    blx     ip
    cmp     r0, #0
    bne     re_passthrough

    LDA     ip, F_IS_OLD_LENS
    blx     ip
    cmp     r0, #0
    beq     re_lens_ok
    ldr     r0, [r4, #S_CNT_OLD_SKIP]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_OLD_SKIP]
    b       re_passthrough

re_lens_ok:
    bl      dmf_is_s1_busy
    cmp     r0, #0
    bne     re_passthrough

    /* Determine scene (AF-C / CINE Constant AF vs AF-S) */
    ldr     r0, [r5, #8]
    cmp     r0, #0
    beq     re_passthrough
    LDA     ip, F_GET_SETTINGS
    blx     ip
    bl      dmf_is_caf_scene
    mov     r10, r0                     @ r10 = is_caf (0/1)
    str     r10, [r4, #S_LAST_IS_CAF]
    ldr     r8, [r5, #0x30]             @ r8 = cur mf_state
    str     r8, [r4, #S_LAST_MF_STATE]

    cmp     r10, #0
    beq     re_afs_branch

    /* ---- AF-C / CINE Constant AF branch ---- */
    ldr     r0, [r4, #S_AFC_RING]
    cmp     r0, #0
    beq     re_passthrough

    /* Already owned fast-path: cancel pending countdown & suppress cmd=0x14 */
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    beq     re_afc_takeover
    cmp     r8, #3
    bne     re_afc_takeover
    bl      dmf_is_afmf_active
    cmp     r0, #0
    beq     re_afc_takeover
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #0
    beq     re_ret_zero
    mov     r0, #DMF_REL_IDLE
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    ldr     r1, [r4, #S_CNT_RE_TURN]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_RE_TURN]
    b       re_ret_zero

re_afc_takeover:
    /* Require cur_mf_state in {1, 2, 3} before taking ownership (never touch arg2/r7 prior) */
    cmp     r8, #1
    cmpne   r8, #2
    cmpne   r8, #3
    bne     re_passthrough

    /* Snapshot af_type = [r5+0x14]; record S_AFC_WAS_ACTIVE iff not already owned */
    ldr     r7, [r5, #0x14]
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    bne     re_afc_claim
    cmp     r7, #2
    moveq   r0, #1
    movne   r0, #0
    str     r0, [r4, #S_AFC_WAS_ACTIVE]

re_afc_claim:
    /* Claim ownership BEFORE stopping AF or invoking FSM (eliminates Hook 6 race!) */
    mov     r0, #DMF_REL_IDLE
    str     r0, [r4, #S_REL_PENDING]
    mov     r0, #1
    str     r0, [r4, #S_AFC_OWNED]
    dmb     sy

    /* Synchronously stop AfMgrContinuous (regardless of stock AF+MF setting) */
    cmp     r7, #0
    beq     re_afc_after_stop
    ldrb    r0, [r5, #0x36]
    cmp     r0, #0
    beq     re_afc_after_stop
    ldrb    r0, [r5, #0x45]
    cmp     r0, #0
    bne     re_afc_after_stop
    mov     r0, r5
    mov     r1, #0
    mov     r2, #0
    LDA     ip, F_STOP_AF
    blx     ip

re_afc_after_stop:
    ldr     r8, [r5, #0x30]
    cmp     r8, #1
    bne     re_afc_chk_st23
    /* Fallback PowerOff(1) -> step to 3 first & verify not deferred by 0xC035FF28() */
    mov     r0, r5
    mov     r1, #3
    LDA     ip, F_APPLY_MF_ST
    blx     ip
    ldr     r0, [r5, #0x30]
    cmp     r0, #3
    bne     re_afc_rollback
    b       re_afc_call_fsm

re_afc_chk_st23:
    cmp     r8, #2
    cmpne   r8, #3
    bne     re_afc_rollback

re_afc_call_fsm:
    /* Call 0xC039B7B0(r5, 1): sets [+0x85]=1, pauses Face/Eye detection, steps 2->3 */
    mov     r0, r5
    mov     r1, #1
    LDA     ip, F_MF_STATE_FSM
    blx     ip

    ldr     r0, [r5, #0x30]
    str     r0, [r4, #S_LAST_MF_STATE]
    ldr     r0, [r4, #S_CNT_AFC_TAKE]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFC_TAKE]

    bl      dmf_read_rec_flag
    str     r0, [r4, #S_LAST_REC]
    cmp     r0, #0
    beq     re_ret_zero
    ldr     r0, [r4, #S_CNT_REC_TAKE]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_REC_TAKE]
    b       re_ret_zero

re_afc_rollback:
    mov     r0, #0
    str     r0, [r4, #S_AFC_OWNED]
    str     r0, [r4, #S_AFC_WAS_ACTIVE]
    dmb     sy
    b       re_ret_zero

    /* ---- AF-S Standby branch ---- */
re_afs_branch:
    ldr     r0, [r4, #S_AFS_RING]
    cmp     r0, #0
    beq     re_passthrough

    cmp     r8, #1
    cmpne   r8, #2
    beq     re_afs_promote_first
    cmp     r8, #3
    bne     re_passthrough
    bl      dmf_is_afmf_active
    cmp     r0, #0
    bne     re_ret_zero                 @ assist already active

    /* State is already 3 (MfDrive), set [+0x85]=1 for native MF OSD/assist */
    mov     r0, r5
    mov     r1, #1
    LDA     ip, F_MF_STATE_FSM
    blx     ip
    ldr     r0, [r4, #S_CNT_AFS_ASSIST]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFS_ASSIST]
    b       re_ret_zero

re_afs_promote_first:
    /* First ring turn right after enabling AF-S Ring in menu (before any S1 press) */
    mov     r0, r5
    mov     r1, #3
    LDA     ip, F_APPLY_MF_ST
    blx     ip
    ldr     r0, [r5, #0x30]
    cmp     r0, #3
    bne     re_ret_zero                 @ deferred by 0xC035FF28(); retry next msg
    mov     r0, r5
    mov     r1, #1
    LDA     ip, F_MF_STATE_FSM
    blx     ip
    ldr     r0, [r5, #0x30]
    str     r0, [r4, #S_LAST_MF_STATE]
    ldr     r0, [r4, #S_CNT_AFS_PROMO]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFS_PROMO]
    ldr     r0, [r4, #S_CNT_AFS_ASSIST]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFS_ASSIST]

re_ret_zero:
    /* NEVER return r0=1 on AlwaysDMF takeover! Returning 1 makes 0xC039B194
     * post cmd=0x14 -> THR::slot 12 (0xC0393BE0) -> ReturnThr in <1ms! */
    mov     r0, #0
    b       re_done

re_passthrough:
    mov     r0, r5
    mov     r1, r6
    mov     r2, r7
    mov     r3, r9
    LDA     ip, F_RING_EVT
    blx     ip

re_done:
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Hook 2: SITE_INFO_POST (0xC039B0C4 -> 0xC039B220) =================== */
/* Sole caller of RecMgr MfInfo post-processor (RecMgr task, SP%8 == 4).
 * Entry: r0 = rec_ctrl, r1 = rec_st, r2 = new_mf_info.
 * Note: [r0+0x38] still holds OLD busy before 0xC039B0D0 overwrites it! */
stub_info_post:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ r5 = rec_ctrl
    mov     r6, r1                      @ r6 = rec_st
    mov     r7, r2                      @ r7 = new_mf_info
1:  mov     r4, pc
    LDA     r10, (1b - dmf_entry + 8)
    sub     r4, r4, r10
    LDA     r10, (dmf_state - dmf_entry)
    add     r4, r4, r10                 @ r4 = &dmf_state

    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     ip_call_stock
    cmp     r5, #0
    cmpne   r7, #0
    beq     ip_call_stock

    /* Lens detached ([r7+2]==0) OR physical MF switch ON ([r7+3]!=0): cancel all */
    ldrb    r0, [r7, #2]
    cmp     r0, #0
    beq     ip_cancel
    ldrb    r0, [r7, #3]
    cmp     r0, #0
    bne     ip_cancel

    ldrb    r8, [r7, #4]                @ r8 = new_busy (0/1)
    ldrb    r9, [r5, #0x38]             @ r9 = old_busy (0/1)

    /* Handle one-shot boot / menu-toggle sync wakeup (S_NEED_SYNC == 2) */
    dmb     sy
    ldr     r0, [r4, #S_NEED_SYNC]
    cmp     r0, #DMF_SYNC_POSTED
    bne     ip_chk_owned
    cmp     r8, #0
    bne     ip_chk_owned                @ user actively turning ring -> skip sync

    /* Strict rec_st gate: THR (1 = LV Preview) or REC (5 = Movie Recording) only */
    cmp     r6, #1
    cmpne   r6, #5
    bne     ip_sync_defer
    bl      dmf_is_capture_busy
    cmp     r0, #0
    bne     ip_sync_defer
    bl      dmf_is_s1_busy
    cmp     r0, #0
    bne     ip_sync_defer

    /* LV idle: clear sync flag & invoke 0xC039B7B0(r5, 0) so Hook 4 commits
     * state 3 (AF-S On), state 2 (AF-C On -> RingDetect), or state 1 (all Off). */
    mov     r0, #DMF_SYNC_IDLE
    str     r0, [r4, #S_NEED_SYNC]
    str     r0, [r4, #S_REL_PENDING]
    str     r0, [r4, #S_AFC_OWNED]
    str     r0, [r4, #S_AFC_WAS_ACTIVE]
    dmb     sy

    ldr     r0, [r5, #4]
    cmp     r0, #0
    beq     ip_call_stock
    LDA     ip, F_IS_MF
    blx     ip
    cmp     r0, #0
    bne     ip_call_stock
    LDA     ip, F_IS_OLD_LENS
    blx     ip
    cmp     r0, #0
    bne     ip_call_stock

    mov     r0, r5
    mov     r1, #0
    LDA     ip, F_MF_STATE_FSM
    blx     ip
    /* If motor busy deferred target 2/3 into [r5+0x48], re-arm sync retry */
    ldr     r0, [r5, #0x48]
    cmp     r0, #2
    cmpne   r0, #3
    beq     ip_sync_defer
    ldr     r0, [r4, #S_CNT_SYNC]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_SYNC]
    b       ip_call_stock

ip_sync_defer:
    mov     r0, #DMF_SYNC_REQ
    str     r0, [r4, #S_NEED_SYNC]
    dmb     sy
    b       ip_call_stock

ip_chk_owned:
    /* Only manage AF-C return countdown when AlwaysDMF owns this takeover */
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    beq     ip_call_stock

    cmp     r8, #0
    beq     ip_stopped

    /* User resumed turning ring (new_busy == 1): cancel armed/posted countdown */
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #0
    beq     ip_call_stock
    mov     r0, #DMF_REL_IDLE
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    ldr     r1, [r4, #S_CNT_RE_TURN]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_RE_TURN]
    b       ip_call_stock

ip_stopped:
    /* new_busy == 0: either heartbeat wakeup arrived (pending==2) or falling edge */
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #DMF_REL_POSTED
    beq     ip_do_return

    /* Falling edge (old_busy == 1 -> new_busy == 0): arm 1.0/1.5/2.0s deadline */
    cmp     r9, #0
    beq     ip_call_stock
    LDA     ip, F_AF_TICK
    blx     ip
    ldr     r1, [r4, #S_AFC_RET_TICKS]
    add     r0, r0, r1
    str     r0, [r4, #S_REL_DEADLINE]
    dmb     sy
    mov     r0, #DMF_REL_ARMED
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    ldr     r1, [r4, #S_CNT_ARM]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_ARM]
    b       ip_call_stock

ip_do_return:
    /* Heartbeat cmd=0x31 wakeup arrived on RecMgr single thread! */
    ldr     r10, [r4, #S_AFC_WAS_ACTIVE]
    mov     r0, #DMF_REL_IDLE
    str     r0, [r4, #S_REL_PENDING]
    str     r0, [r4, #S_AFC_OWNED]
    str     r0, [r4, #S_AFC_WAS_ACTIVE]
    dmb     sy

    /* Re-verify safe to return: rec_st in {1=THR, 5=REC}, !capture_busy,
     * !is_mf, !is_old_lens, !s1_busy. */
    cmp     r6, #1
    cmpne   r6, #5
    bne     ip_call_stock
    bl      dmf_is_capture_busy
    cmp     r0, #0
    bne     ip_call_stock
    ldr     r0, [r5, #4]
    cmp     r0, #0
    beq     ip_call_stock
    LDA     ip, F_IS_MF
    blx     ip
    cmp     r0, #0
    bne     ip_call_stock
    LDA     ip, F_IS_OLD_LENS
    blx     ip
    cmp     r0, #0
    bne     ip_call_stock
    bl      dmf_is_s1_busy
    cmp     r0, #0
    bne     ip_call_stock

    /* Call stock 0xC039B7B0(r5, event=0 UserSetting):
     *   - clears [0xC30338D1] = 0;
     *   - restarts Face/Eye detection via 0xC039FB88;
     *   - steps 3->2 (RingDetect) via Hook 4 + 0xC039BAC0. */
    mov     r0, r5
    mov     r1, #0
    LDA     ip, F_MF_STATE_FSM
    blx     ip

    /* Restart real AfMgrContinuous (CINE Constant AF / STILL Pre-AF) if active before takeover */
    cmp     r10, #0
    beq     ip_ret_done
    ldr     r0, [r5, #0x14]
    cmp     r0, #0
    bne     ip_ret_done
    mov     r0, r5
    mov     r1, #2
    mov     r2, #0
    LDA     ip, F_PREPARE_AF
    blx     ip
    cmp     r0, #0
    beq     ip_ret_done
    mov     r0, r5
    mov     r1, #2
    mov     r2, #0
    mov     r3, #0
    LDA     ip, F_START_AF
    blx     ip

ip_ret_done:
    ldr     r0, [r4, #S_CNT_AFC_RET]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFC_RET]

    bl      dmf_read_rec_flag
    str     r0, [r4, #S_LAST_REC]
    cmp     r0, #0
    beq     ip_call_stock
    ldr     r0, [r4, #S_CNT_REC_RET]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_REC_RET]
    b       ip_call_stock

ip_cancel:
    ldr     r0, [r4, #S_AFC_OWNED]
    ldr     r1, [r4, #S_REL_PENDING]
    orrs    r0, r0, r1
    beq     ip_call_stock
    mov     r0, #0
    str     r0, [r4, #S_REL_PENDING]
    str     r0, [r4, #S_AFC_OWNED]
    str     r0, [r4, #S_AFC_WAS_ACTIVE]
    dmb     sy
    and     r0, r7, #0xF
    lsl     r0, r0, #4
    and     r1, r6, #0xF
    orr     r0, r0, r1
    str     r0, [r4, #S_LAST_CXL_INFO]
    ldr     r1, [r4, #S_CNT_EXT_CANCEL]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_EXT_CANCEL]

ip_call_stock:
    mov     r0, r5
    mov     r1, r6
    mov     r2, r7
    LDA     ip, F_INFO_POST
    blx     ip
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Hook 3: SITE_FSM_CFG (0xC039B7C4 -> 0xC03AB240) ===================== */
/* Inside 0xC039B7B0: result is read ONLY at 0xC039B7CC `ldrb r6, [r2, #0x1f4]`.
 * When stock AF+MF == 0, returns (&dmf_fake_one_byte - 0x1F4) iff AlwaysDMF is
 * active for the current scene (or mf_state == 3 / afc_owned == 1 so exit
 * transitions like S1Start(5) & ReturnThr(2) always step out of state 3!).
 * Zero mutation of camera settings RAM! */
stub_fsm_cfg:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ r5 = SettingsHolder*
1:  mov     r10, pc
    LDA     r0, (1b - dmf_entry + 8)
    sub     r10, r10, r0                @ r10 = &dmf_entry
    LDA     r4, (dmf_state - dmf_entry)
    add     r4, r10, r4                 @ r4 = &dmf_state

    mov     r0, r5
    LDA     ip, F_GET_SETTINGS
    blx     ip
    mov     r8, r0                      @ r8 = stock cfg_ptr

    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     fc_ret
    cmp     r8, #0
    beq     fc_ret
    ldrb    r0, [r8, #0x1F4]
    cmp     r0, #0
    bne     fc_ret                      @ stock AF+MF already On -> untouched

    /* Check if any feature or active takeover/state-3 needs AF+MF transitions */
    ldr     r0, [r4, #S_AFS_RING]
    ldr     r1, [r4, #S_AFC_RING]
    ldr     r2, [r4, #S_AFC_OWNED]
    orr     r0, r0, r1
    orrs    r0, r0, r2
    bne     fc_chk_lens

    /* Even if both switches just turned Off, check if lens is still in state 2/3 */
    LDA     r1, GUARD_REC_CTRL
    ldrb    r0, [r1]
    tst     r0, #1
    beq     fc_ret
    LDA     r1, ADDR_REC_CTRL
    ldr     r0, [r1, #0x30]
    cmp     r0, #3
    cmpne   r0, #2
    bne     fc_ret

fc_chk_lens:
    LDA     ip, F_IS_OLD_LENS
    blx     ip
    cmp     r0, #0
    bne     fc_ret                      @ old lens -> pure stock

    /* Always override if afc_owned == 1 or rec_ctrl->mf_state in {2, 3} */
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    bne     fc_override
    LDA     r1, GUARD_REC_CTRL
    ldrb    r0, [r1]
    tst     r0, #1
    beq     fc_chk_scene
    LDA     r1, ADDR_REC_CTRL
    ldr     r0, [r1, #0x30]
    cmp     r0, #3
    cmpne   r0, #2
    beq     fc_override

fc_chk_scene:
    /* Match active switch to current scene so AF-C Ring never affects AF-S S1Lock */
    mov     r0, r8
    bl      dmf_is_caf_scene
    cmp     r0, #0
    ldreq   r1, [r4, #S_AFS_RING]
    ldrne   r1, [r4, #S_AFC_RING]
    cmp     r1, #0
    beq     fc_ret

fc_override:
    ldr     r0, [r4, #S_CNT_FSM_OVR]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_FSM_OVR]
    LDA     r8, (dmf_fake_one_byte - dmf_entry)
    add     r8, r10, r8
    sub     r8, r8, #0x1F4              @ [r8 + 0x1F4] == dmf_fake_one_byte (1)

fc_ret:
    mov     r0, r8
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Hook 4: SITE_APPLY_ST (0xC039BA58 -> 0xC039BAC0) ==================== */
/* Modern L-mount normal commit point at end of 0xC039B7B0 (0xC0362558()==0).
 * Entry: r0 = rec_ctrl, r1 = target_state (0..5).
 *   1) Any transition away from state 3 (target != 3 && target != 5) cancels
 *      any pending AF-C countdown (S1Start=2, MfSwOn=0, UserSetting=1, Detach=4);
 *   2) In AF-S scene with afs_ring==1 & !is_mf, promotes target 1 -> 3 (MfDrive)
 *      for zero-latency standby manual focus ring! */
stub_apply_st:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ r5 = rec_ctrl
    mov     r6, r1                      @ r6 = target_state
1:  mov     r4, pc
    LDA     r10, (1b - dmf_entry + 8)
    sub     r4, r4, r10
    LDA     r10, (dmf_state - dmf_entry)
    add     r4, r4, r10                 @ r4 = &dmf_state

    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     as_call_stock
    cmp     r5, #0
    beq     as_call_stock

    /* Cancel AF-C countdown on any external transition away from MfDrive (3) */
    cmp     r6, #3
    cmpne   r6, #5
    beq     as_chk_promote
    ldr     r0, [r4, #S_AFC_OWNED]
    ldr     r1, [r4, #S_REL_PENDING]
    orrs    r0, r0, r1
    beq     as_chk_promote
    mov     r0, #0
    str     r0, [r4, #S_REL_PENDING]
    str     r0, [r4, #S_AFC_OWNED]
    str     r0, [r4, #S_AFC_WAS_ACTIVE]
    dmb     sy
    and     r0, r7, #0xF
    lsl     r0, r0, #4
    and     r1, r6, #0xF
    orr     r0, r0, r1
    str     r0, [r4, #S_LAST_CXL_INFO]
    ldr     r1, [r4, #S_CNT_EXT_CANCEL]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_EXT_CANCEL]

as_chk_promote:
    /* Promote target == 1 (PowerOff -> masks busy=0!) when AlwaysDMF is active:
     *   - AF-S scene + afs_ring==1 -> 3 (MfDrive, zero-latency standby ring);
     *   - AF-C / CINE CAF + afc_ring==1 -> 2 (RingDetect, lens_cmd=0, keeps CAF
     *     running while enabling ring busy=1 reporting!). */
    cmp     r6, #1
    bne     as_record
    ldr     r0, [r4, #S_AFS_RING]
    ldr     r1, [r4, #S_AFC_RING]
    orrs    r0, r0, r1
    beq     as_record

    ldr     r0, [r5, #4]
    cmp     r0, #0
    beq     as_record
    LDA     ip, F_IS_MF
    blx     ip
    cmp     r0, #0
    bne     as_record

    ldr     r0, [r5, #8]
    cmp     r0, #0
    beq     as_record
    LDA     ip, F_GET_SETTINGS
    blx     ip
    bl      dmf_is_caf_scene
    str     r0, [r4, #S_LAST_IS_CAF]
    cmp     r0, #0
    bne     as_chk_afc_promote

    ldr     r0, [r4, #S_AFS_RING]
    cmp     r0, #0
    beq     as_record
    mov     r6, #3                      @ AF-S: promote 1 (PowerOff) -> 3 (MfDrive)
    ldr     r0, [r4, #S_CNT_AFS_PROMO]
    add     r0, r0, #1
    str     r0, [r4, #S_CNT_AFS_PROMO]
    b       as_record

as_chk_afc_promote:
    ldr     r0, [r4, #S_AFC_RING]
    cmp     r0, #0
    beq     as_record
    mov     r6, #2                      @ AF-C / CAF: promote 1 (PowerOff) -> 2 (RingDetect)

as_record:
    str     r6, [r4, #S_LAST_MF_STATE]

as_call_stock:
    mov     r0, r5
    mov     r1, r6
    LDA     ip, F_APPLY_MF_ST
    blx     ip
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Hook 5: SITE_HEARTBEAT (0xC0219D2C -> 0xC0219C58) =================== */
/* 60 Hz CamSch LiveView tick (16 KB stack; runs in STILL, CINE, Standby, Rec,
 * M-mode, and while CAF is paused!).
 * Fast path: if release_pending != 1, immediately calls stock 0xC0219C58.
 * Slow path (only during active 1.0~2.0s AF-C countdown): when 60Hz tick
 * reaches deadline, posts a 360-byte cmd=0x31 wakeup message (busy=0) to
 * RecMgr via 0xC0388990() -> 0xC03A9558(rec_mgr, &msg). */
stub_heartbeat:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ save arg0 for F_LV_METERING
1:  mov     r4, pc
    LDA     r10, (1b - dmf_entry + 8)
    sub     r4, r4, r10
    LDA     r10, (dmf_state - dmf_entry)
    add     r4, r4, r10                 @ r4 = &dmf_state

    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     hb_stock
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #DMF_REL_ARMED
    beq     hb_rel_path                 @ active AF-C return countdown
    ldr     r0, [r4, #S_NEED_SYNC]
    cmp     r0, #DMF_SYNC_REQ
    bne     hb_stock                    @ fast path (~99.9% of frames)

    /* One-shot boot / menu-toggle sync path (throttled to ~4 Hz via tick & 0xF) */
    LDA     ip, F_AF_TICK
    blx     ip
    tst     r0, #0xF
    bne     hb_stock
    LDA     r1, GUARD_REC_CTRL
    ldrb    r0, [r1]
    tst     r0, #1
    beq     hb_stock
    bl      dmf_is_capture_busy
    cmp     r0, #0
    bne     hb_stock
    bl      dmf_is_s1_busy
    cmp     r0, #0
    bne     hb_stock
    dmb     sy
    ldr     r0, [r4, #S_NEED_SYNC]
    cmp     r0, #DMF_SYNC_REQ
    bne     hb_stock
    mov     r0, #DMF_SYNC_POSTED
    str     r0, [r4, #S_NEED_SYNC]
    dmb     sy
    mov     r8, #1                      @ r8 = 1 (sync wakeup mode)
    b       hb_post_msg

hb_rel_path:
    dmb     sy
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    bne     hb_chk_time
    mov     r0, #DMF_REL_IDLE
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    b       hb_stock

hb_chk_time:
    LDA     ip, F_AF_TICK
    blx     ip                          @ r0 = now (60 Hz tick)
    ldr     r1, [r4, #S_REL_DEADLINE]
    subs    r0, r0, r1                  @ signed (now - deadline) wrap-safe
    blt     hb_stock                    @ not yet expired

    /* Guard RecMgrLensCtrl before reading its 20B MfInfo snapshot */
    LDA     r1, GUARD_REC_CTRL
    ldrb    r0, [r1]
    tst     r0, #1
    beq     hb_stock

    /* Re-check pending==1 & owned==1 right before transitioning 1 -> 2 */
    dmb     sy
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #DMF_REL_ARMED
    bne     hb_stock
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    beq     hb_stock

    mov     r0, #DMF_REL_POSTED
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    mov     r8, #0                      @ r8 = 0 (AF-C return wakeup mode)

hb_post_msg:
    /* Build 0x168 (360 B, 8-byte aligned) cmd=0x31 message on CamSch stack */
    sub     sp, sp, #0x168
    mov     r0, sp
    mov     r1, #0
    mov     r2, #0x168
    LDA     ip, F_MEMSET
    blx     ip

    mov     r0, #0x31
    str     r0, [sp, #4]                @ msg.cmd = 0x31
    mov     r0, #1
    str     r0, [sp, #0xC]              @ msg.src = 1

    /* Copy 20B (5 words) MfInfo snapshot from [0xC358E1E8 + 0x34] -> [sp + 0xC8] */
    LDA     r6, ADDR_REC_CTRL
    add     r6, r6, #0x34
    add     r7, sp, #0xC8
    ldmia   r6!, {r0, r1, r2}
    stmia   r7!, {r0, r1, r2}
    ldmia   r6, {r0, r1}
    stmia   r7, {r0, r1}

    /* Force busy = 0 ([msg + 0xC8 + 4] = [sp + 0xCC]) so RecMgr routes to INFO_POST */
    mov     r0, #0
    strb    r0, [sp, #0xCC]

    /* Post asynchronously to RecMgr queue (0xC03A9558 returns 1 on enqueue,
     * 0 on queue full "lack RecFunc"). On failure, re-arm unless concurrently cleared. */
    LDA     ip, F_RECMGR_INST
    blx     ip
    cmp     r0, #0
    beq     hb_post_retry
    mov     r1, sp
    LDA     ip, F_RECMGR_POST
    blx     ip
    cmp     r0, #0
    beq     hb_post_retry

    cmp     r8, #0
    bne     hb_post_done                @ sync mode doesn't bump S_CNT_HB_FIRE
    ldr     r1, [r4, #S_CNT_HB_FIRE]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_HB_FIRE]
    b       hb_post_done

hb_post_retry:
    dmb     sy
    cmp     r8, #0
    bne     hb_sync_retry
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    beq     hb_post_done
    ldr     r0, [r4, #S_REL_PENDING]
    cmp     r0, #DMF_REL_POSTED
    bne     hb_post_done
    mov     r0, #DMF_REL_ARMED
    str     r0, [r4, #S_REL_PENDING]
    dmb     sy
    b       hb_post_done

hb_sync_retry:
    ldr     r0, [r4, #S_NEED_SYNC]
    cmp     r0, #DMF_SYNC_POSTED
    bne     hb_post_done
    mov     r0, #DMF_SYNC_REQ
    str     r0, [r4, #S_NEED_SYNC]
    dmb     sy

hb_post_done:
    add     sp, sp, #0x168

hb_stock:
    mov     r0, r5
    LDA     ip, F_LV_METERING
    blx     ip
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Hooks 6 & 7: SITE_AF_OBS_FSM (0xC038A394) & SITE_AF_RES_FSM (0xC0390178) === */
/* Both sites call 0xC039B7B0(rec_ctrl, event=5) when AfContinuous emits a
 * [notify+0x9F]==1 / [msg+0xBB]==1 completion/scan notification (including
 * right after 0xC039FE48(r5, 2) stops CAF on AF-C ring takeover!).
 * While S_AFC_OWNED != 0, suppress these stale AfContinuous event=5 kicks so
 * the lens stays in state 3 (MfDrive) until the 1.0~2.0s return timer expires
 * or a real user S1 press / mode change / detach cancels takeover. */
stub_af_suppress:
    push    {r4-r11, lr}
    mov     r11, sp
    bic     sp, sp, #7
    mov     r5, r0                      @ r5 = rec_ctrl
    mov     r6, r1                      @ r6 = event (5)
1:  mov     r4, pc
    LDA     r10, (1b - dmf_entry + 8)
    sub     r4, r4, r10
    LDA     r10, (dmf_state - dmf_entry)
    add     r4, r4, r10                 @ r4 = &dmf_state

    ldr     r0, [r4, #S_INIT_DONE]
    cmp     r0, #0
    beq     afs_call_stock
    dmb     sy
    ldr     r0, [r4, #S_AFC_OWNED]
    cmp     r0, #0
    beq     afs_call_stock

    ldr     r1, [r4, #S_CNT_AF_SUPP]
    add     r1, r1, #1
    str     r1, [r4, #S_CNT_AF_SUPP]
    mov     r0, #0
    mov     sp, r11
    pop     {r4-r11, pc}

afs_call_stock:
    mov     r0, r5
    mov     r1, r6
    LDA     ip, F_MF_STATE_FSM
    blx     ip
    mov     sp, r11
    pop     {r4-r11, pc}

/* ==== Embedded Thumb C unit (dmf_ui.c) ==================================== */
.align 2
c_unit:
    .incbin C_BIN
.align 2
c_thunk:
    ldr     ip, c_target_rel
c_thunk_here:
    add     ip, pc, ip
    bx      ip
c_target_rel:
    .word   C_DELTA

/* ==== Resident data (travels inside the sup block) ======================== */
.align 3
dmf_state:
    .space  DMF_STATE_N

.align 2
dmf_fake_one_byte:
    .byte   1
    .byte   0, 0, 0

.align 2
dmf_name:
    .asciz  "AlwaysDMF"

/* Align c_workspace to a 64-byte cache-line boundary in block space */
.balign 64
.space  (64 - SL4_HDR_LEN)
c_workspace:
    .space  DMF_SCRATCH_SIZE
