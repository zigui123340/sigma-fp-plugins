/* dialguard.S -- DialGuard v0.1.1 resident ARM32 Rear Dial S1 gate & entry.
 *
 * Fixed block layout (base = block):
 *   +0x00 .. +0x2F : FSB4 header (48 B)
 *   +0x30          : dg_entry (`b dg_entry_body`, 4 B)
 *   +0x34          : alignment pad (4 B)
 *   +0x38 .. +0x57 : dg_cfg_blob (32 B persistent config, fixed file off 0x38)
 *   +0x58 ..       : ARM32 entry, 2 hook stubs, helpers
 *                    c_unit (.incbin C_BIN: dialguard_ui.c, Thumb)
 *                    c_thunk
 *                    dg_state (128 B = 0x80)
 *                    dg_name ("DialGuard\0")
 *                    c_workspace (4096 B = 0x1000, 64B cache-line aligned)
 *
 * Position-independent: PC-relative `mov rX, pc` + symbol delta only; no
 * absolute data relocations.  Both hook stubs dynamically align SP to 8 bytes
 * across every firmware call and restore the exact caller SP on exit.
 * Two-phase svc->publish(): publish veneers BEFORE patching ROM BL sites,
 * then publish patched ROM BL sites (I/D cache coherency).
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

/* ---- Firmware routines (Sigma fp Ver.5.02) ------------------------------- */
.equ F_SYS_STATUS_MGR,  0xC00178D8  /* returns 0xC3033834                     */
.equ F_SYS_STATUS_SNAP, 0xC0017AC8  /* returns 0xC303384C (+0x7C/+0x7E/+0x84/+0x220) */
.equ F_SETTINGS,        0xC0057AE8  /* Settings singleton                     */
.equ F_IS_CINE,         0xC0058340  /* is_cine(settings) -> 0/1               */
.equ F_KEY_GPIO_GET,    0xC02DCFD0  /* key_id=1 (S1 pin 4): 1=dn, 2=up, 0=err */
.equ F_IS_TIMER_BUSY,   0xC04A4EB8  /* self-timer / intervalometer busy       */
.equ F_IS_S1_STATE,     0xC04A4F28  /* SysStatus[+0x220] == 1                 */
.equ F_IS_BUSY_SHOT,    0xC04A4F48  /* S2 / continuous / bulb busy            */
.equ F_DIAL_GATE,       0xC04A5518  /* stock Live View dial gate              */
.equ F_REAR_DIAL,       0xC04A5D80  /* Rear Dial LV handler(ctx, delta)       */
.equ F_IS_LOCKED,       0xC04A7618  /* is_locked(1) -> Operation Lock active  */

/* ---- Firmware BSS globals & guards --------------------------------------- */
.equ GUARD_SYSSTATUS,   0xC3033FFC  /* __cxa_guard; bit 0 == 1 when ready     */
.equ GUARD_SETTINGS,    0xC31AC588  /* C0057AE8 final guard (0xC0057BE0); b0  */
.equ DG_MOV_ACTIVE,     0xC35A952C  /* u8 movie recording active flag (MOV)   */

/* ---- Hook sites & verified stock instruction words ----------------------- */
.equ SITE_REAR,         0xC0480B7C
.equ ORIG_REAR,         0xEB00947F  /* bl #0xc04a5d80                         */
.equ SITE_GATE,         0xC04A5E08
.equ ORIG_GATE,         0xEBFFFDC2  /* bl #0xc04a5518                         */
.equ VENEER_N,          2

/* ---- Config & ABI constants (must match dialguard_abi.h) ----------------- */
.equ OFFS_CODE,         SL4_HDR_LEN
.equ DG_CFG_MAGIC,      0x46434744
.equ DG_CFG_VER,        1
.equ DG_CFG_CSUM_SEED,  0x44475244
.equ DG_CFG_DEF_CSUM,   0xB378F303
.equ DG_SCRATCH_SIZE,   0x1000

.equ DG_GFAIL_NONE,     0
.equ DG_GFAIL_LOCK,     1
.equ DG_GFAIL_BUSY_SHOT, 2
.equ DG_GFAIL_SYS7C,    3
.equ DG_GFAIL_TIMER_BUSY, 4

/* ---- dg_state offsets (must match dialguard_abi.h exactly) --------------- */
.equ S_ENABLED,         0x00
.equ S_SCOPE,           0x04
.equ S_IN_REAR_S1,      0x08
.equ S_N_TOTAL,         0x0C
.equ S_N_ALLOW,         0x10
.equ S_N_BLOCK_NOS1,    0x14
.equ S_N_BLOCK_GATE,    0x18
.equ S_N_OFF_PASS,      0x1C
.equ S_N_CINE_SKIP,     0x20
.equ S_N_REC_SKIP,      0x24
.equ S_N_SAFE_SKIP,     0x28
.equ S_RESERVED_2C,     0x2C
.equ S_LAST_DELTA,      0x30
.equ S_LAST_GPIO,       0x34
.equ S_LAST_SYS220,     0x38
.equ S_LAST_GATE_FAIL,  0x3C
.equ S_LAST_CINE,       0x40
.equ S_DUMPS,           0x44
.equ S_DUMP_FAILS,      0x48
.equ S_RES0,            0x4C
.equ S_RES1,            0x50
.equ S_RES2,            0x54
.equ S_RES3,            0x58
.equ S_RES4,            0x5C
.equ S_RES5,            0x60
.equ S_RES6,            0x64
.equ S_RES7,            0x68
.equ S_RES8,            0x6C
.equ S_RES9,            0x70
.equ S_RES10,           0x74
.equ S_RES11,           0x78
.equ S_RES12,           0x7C
.equ S_STATE_N,         0x80

/* Block-relative offsets (include OFFS_CODE = 0x30) */
.equ OFFS_STATE,        (OFFS_CODE + (dg_state - dg_entry))
.equ OFFS_CFG,          (OFFS_CODE + (dg_cfg_blob - dg_entry))
.equ OFFS_WORKSPACE,    (OFFS_CODE + (c_workspace - dg_entry))

.macro LDA reg, value
    movw    \reg, #:lower16:(\value)
    movt    \reg, #:upper16:(\value)
.endm

/* ==== Entry & Fixed Embedded Persistent Config ============================ */
dg_entry:
    b       dg_entry_body               @ +0x00 (file 0x30)
    .word   0                           @ +0x04 (file 0x34) pad for 8-B align

dg_cfg_blob:                            @ +0x08 (file 0x38, 32 B = 0x20)
    .word   DG_CFG_MAGIC                @ +0x00 magic = 'DGCF'
    .word   DG_CFG_VER                  @ +0x04 cfg_ver = 1
    .byte   1                           @ +0x08 enabled = 1 (default ON)
    .byte   0                           @ +0x09 scope = 0 (STILL only)
    .byte   0                           @ +0x0A reserved0
    .byte   0                           @ +0x0B reserved1
    .word   0                           @ +0x0C reserved2
    .word   0                           @ +0x10 reserved3
    .word   0                           @ +0x14 reserved4
    .word   0                           @ +0x18 reserved5
    .word   DG_CFG_DEF_CSUM             @ +0x1C checksum

/* stage2: r0 = block, r1 = svc. */
dg_entry_body:
    push    {r4-r11, lr}                @ 9 regs = 36 B
    sub     sp, sp, #12                 @ +12 B = 48 B (8-byte aligned)

    mov     r8, r0                      @ r8  = block
    mov     r5, r1                      @ r5  = svc
    ldr     r9, [r5]                    @ svc->version
    cmp     r9, #5
    blo     e_release

    add     r10, r8, #OFFS_CODE         @ r10 = code start (dg_entry)
    LDA     r4, (dg_state - dg_entry)
    add     r4, r10, r4                 @ r4  = &dg_state
    LDA     r11, (dg_cfg_blob - dg_entry)
    add     r11, r10, r11               @ r11 = &dg_cfg_blob (block+0x38)

    /* Validate & mirror dg_cfg into dg_state */
    mov     r0, r11
    mov     r1, r4
    bl      sync_cfg_to_state

    /* Claim both hook sites SL_EXCL before allocating cave or patching ROM */
    LDA     r1, SITE_REAR
    LDA     r2, ORIG_REAR
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    LDA     r1, SITE_GATE
    LDA     r2, ORIG_GATE
    bl      claim_one
    cmp     r0, #SL_OK
    bne     e_release

    /* Allocate 2 * 8 = 16 bytes of cave veneers */
    mov     r0, r5
    mov     r1, #(VENEER_N * 8)
    ldr     ip, [r5, #SVC_CAVE]
    blx     ip
    cmp     r0, #0
    beq     e_release
    mov     r7, r0                      @ r7 = cave base

    LDA     r6, 0xE51FF004              @ ldr pc, [pc, #-4]

    /* Veneer 0: SITE_REAR -> rear_stub */
    str     r6, [r7, #0]
    LDA     r9, (rear_stub - dg_entry)
    add     r9, r10, r9
    str     r9, [r7, #4]

    /* Veneer 1: SITE_GATE -> gate_stub */
    str     r6, [r7, #8]
    LDA     r9, (gate_stub - dg_entry)
    add     r9, r10, r9
    str     r9, [r7, #12]

    /* Phase 1 publish: flush veneers to PoU BEFORE patching any ROM BL site */
    dmb     sy
    mov     r0, r5
    ldr     ip, [r5, #SVC_PUBLISH]
    blx     ip

    /* Patch both ROM bl sites */
    LDA     r1, SITE_REAR
    mov     r2, r7
    bl      arm_site_bl

    LDA     r1, SITE_GATE
    add     r2, r7, #8
    bl      arm_site_bl

    /* Phase 2 publish: flush patched ROM BL sites (dcache + icache) */
    dmb     sy
    mov     r0, r5
    ldr     ip, [r5, #SVC_PUBLISH]
    blx     ip

    /* Call Thumb C init: dialguard_c_init(block, svc, state, cfg, workspace) */
    LDA     r6, (c_workspace - dg_entry)
    add     r6, r10, r6
    str     r6, [sp, #0]                @ 5th arg: scratch (4096 B)
    mov     r0, r8                      @ 1st arg: block
    mov     r1, r5                      @ 2nd arg: svc
    mov     r2, r4                      @ 3rd arg: state
    mov     r3, r11                     @ 4th arg: cfg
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
    push    {r6, lr}
    sub     sp, sp, #8                  @ [sp,#0]=SL_EXCL, [sp,#4]=stock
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
    push    {r4-r7, lr}
    mov     r4, r0
    mov     r5, r1

    ldr     r2, [r4, #0]
    LDA     r3, DG_CFG_MAGIC
    cmp     r2, r3
    bne     cfg_reset
    ldr     r2, [r4, #4]
    cmp     r2, #DG_CFG_VER
    bne     cfg_reset

    LDA     r0, DG_CFG_CSUM_SEED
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
    LDA     r0, DG_CFG_MAGIC
    str     r0, [r4, #0]
    mov     r0, #DG_CFG_VER
    str     r0, [r4, #4]
    mov     r0, #0
    mov     r1, #1
    strb    r1, [r4, #8]                @ enabled = 1 (ON)
    strb    r0, [r4, #9]                @ scope = 0 (STILL)
    strb    r0, [r4, #10]               @ reserved0
    strb    r0, [r4, #11]               @ reserved1
    str     r0, [r4, #12]               @ reserved2
    str     r0, [r4, #16]               @ reserved3
    str     r0, [r4, #20]               @ reserved4
    str     r0, [r4, #24]               @ reserved5
    LDA     r0, DG_CFG_DEF_CSUM
    str     r0, [r4, #28]

cfg_apply:
    ldrb    r0, [r4, #8]
    cmp     r0, #0
    movne   r0, #1
    str     r0, [r5, #S_ENABLED]

    ldrb    r0, [r4, #9]
    cmp     r0, #1
    movhi   r0, #0
    str     r0, [r5, #S_SCOPE]

    mov     r0, #0
    str     r0, [r5, #S_IN_REAR_S1]
    pop     {r4-r7, pc}

/* ==== SITE_REAR (0xC0480B7C): Rear Dial Live View handler ================= */
/* Entry: r0 = standby_ctx, r1 = delta.  Preserves r4-r11 and exact SP. */
rear_stub:
    push    {r4-r11, lr}
    mov     r9, sp
    bic     sp, sp, #7

    mov     r4, r0                      @ r4 = standby_ctx
    mov     r5, r1                      @ r5 = delta
1:  mov     r6, pc
    LDA     r10, (1b - dg_entry + 8)
    sub     r6, r6, r10                 @ code start (dg_entry)
    LDA     r10, (dg_state - dg_entry)
    add     r6, r6, r10                 @ r6 = &dg_state

    /* Record total count & last signed delta */
    ldr     r0, [r6, #S_N_TOTAL]
    add     r0, r0, #1
    str     r0, [r6, #S_N_TOTAL]
    str     r5, [r6, #S_LAST_DELTA]

    /* 1. Master enable check */
    ldr     r0, [r6, #S_ENABLED]
    cmp     r0, #0
    bne     r_check_settings
    ldr     r0, [r6, #S_N_OFF_PASS]
    add     r0, r0, #1
    str     r0, [r6, #S_N_OFF_PASS]
    b       r_passthrough

    /* 2. Settings singleton final guard & STILL/CINE scope check */
r_check_settings:
    LDA     r0, GUARD_SETTINGS
    ldr     r0, [r0]
    tst     r0, #1
    beq     r_safe_skip
    LDA     ip, F_SETTINGS
    blx     ip
    cmp     r0, #0
    beq     r_safe_skip
    LDA     ip, F_IS_CINE
    blx     ip
    cmp     r0, #0
    movne   r7, #1
    moveq   r7, #0
    str     r7, [r6, #S_LAST_CINE]
    cmp     r7, #0
    beq     r_check_rec
    ldr     r0, [r6, #S_SCOPE]
    cmp     r0, #0
    bne     r_check_rec
    ldr     r0, [r6, #S_N_CINE_SKIP]
    add     r0, r0, #1
    str     r0, [r6, #S_N_CINE_SKIP]
    b       r_passthrough

r_safe_skip:
    ldr     r0, [r6, #S_N_SAFE_SKIP]
    add     r0, r0, #1
    str     r0, [r6, #S_N_SAFE_SKIP]
    b       r_passthrough

    /* 3. Never gate during active movie recording (MOV + CinemaDNG) or save tail */
r_check_rec:
    LDA     r0, DG_MOV_ACTIVE
    ldrb    r0, [r0]
    cmp     r0, #0
    bne     r_rec_skip
    LDA     r0, GUARD_SYSSTATUS
    ldr     r0, [r0]
    tst     r0, #1
    beq     r_check_s1
    LDA     ip, F_SYS_STATUS_MGR
    blx     ip
    cmp     r0, #0
    beq     r_check_s1
    LDA     ip, F_SYS_STATUS_SNAP
    blx     ip
    cmp     r0, #0
    beq     r_check_s1
    ldrb    r1, [r0, #0x84]             @ MovieRecording (MOV + CinemaDNG)
    ldrb    r0, [r0, #0x7E]             @ MovieSaving tail
    orrs    r0, r0, r1
    beq     r_check_s1

r_rec_skip:
    ldr     r0, [r6, #S_N_REC_SKIP]
    add     r0, r0, #1
    str     r0, [r6, #S_N_REC_SKIP]
    b       r_passthrough

    /* 4. Check S1 held: GPIO key_id=1 == 1 OR SysStatus[+0x220] == 1 */
r_check_s1:
    mov     r0, #1
    LDA     ip, F_KEY_GPIO_GET
    blx     ip
    mov     r7, r0
    str     r7, [r6, #S_LAST_GPIO]

    LDA     ip, F_IS_S1_STATE
    blx     ip
    mov     r8, r0
    str     r8, [r6, #S_LAST_SYS220]

    cmp     r7, #1
    beq     r_allow_s1
    cmp     r8, #0
    bne     r_allow_s1

    /* S1 not held: swallow Rear Dial turn cleanly */
    ldr     r0, [r6, #S_N_BLOCK_NOS1]
    add     r0, r0, #1
    str     r0, [r6, #S_N_BLOCK_NOS1]
    b       r_done

r_allow_s1:
    mov     r0, #1
    str     r0, [r6, #S_IN_REAR_S1]
    mov     r0, r4
    mov     r1, r5
    LDA     ip, F_REAR_DIAL
    blx     ip
    mov     r0, #0
    str     r0, [r6, #S_IN_REAR_S1]
    b       r_done

r_passthrough:
    mov     r0, r4
    mov     r1, r5
    LDA     ip, F_REAR_DIAL
    blx     ip

r_done:
    mov     sp, r9
    pop     {r4-r11, pc}

/* ==== SITE_GATE (0xC04A5E08): Live View dial exposure gate ================ */
/* 0 args -> returns r0 = 1 (allow) or 0 (block).  Preserves r4-r11 and SP. */
gate_stub:
    push    {r4-r11, lr}
    mov     r9, sp
    bic     sp, sp, #7

1:  mov     r6, pc
    LDA     r10, (1b - dg_entry + 8)
    sub     r6, r6, r10
    LDA     r10, (dg_state - dg_entry)
    add     r6, r6, r10                 @ r6 = &dg_state

    /* Outside Rear Dial S1 window (e.g. Front Dial): delegate verbatim */
    ldr     r0, [r6, #S_IN_REAR_S1]
    cmp     r0, #0
    bne     g_rear_s1
    LDA     ip, F_DIAL_GATE
    blx     ip
    b       g_done

    /* Inside Rear Dial S1 window: bypass S1 check, keep 4 safety gates */
g_rear_s1:
    mov     r0, #1
    LDA     ip, F_IS_LOCKED
    blx     ip
    cmp     r0, #0
    movne   r4, #DG_GFAIL_LOCK
    bne     g_fail

    LDA     ip, F_IS_BUSY_SHOT
    blx     ip
    cmp     r0, #0
    movne   r4, #DG_GFAIL_BUSY_SHOT
    bne     g_fail

    LDA     r0, GUARD_SYSSTATUS
    ldr     r0, [r0]
    tst     r0, #1
    beq     g_check_timer
    LDA     ip, F_SYS_STATUS_MGR
    blx     ip
    cmp     r0, #0
    beq     g_check_timer
    LDA     ip, F_SYS_STATUS_SNAP
    blx     ip
    cmp     r0, #0
    beq     g_check_timer
    ldrb    r0, [r0, #0x7C]
    cmp     r0, #0
    movne   r4, #DG_GFAIL_SYS7C
    bne     g_fail

g_check_timer:
    LDA     ip, F_IS_TIMER_BUSY
    blx     ip
    cmp     r0, #0
    movne   r4, #DG_GFAIL_TIMER_BUSY
    bne     g_fail

    /* All safety checks passed */
    mov     r0, #DG_GFAIL_NONE
    str     r0, [r6, #S_LAST_GATE_FAIL]
    ldr     r0, [r6, #S_N_ALLOW]
    add     r0, r0, #1
    str     r0, [r6, #S_N_ALLOW]
    mov     r0, #1
    b       g_done

g_fail:
    str     r4, [r6, #S_LAST_GATE_FAIL]
    ldr     r0, [r6, #S_N_BLOCK_GATE]
    add     r0, r0, #1
    str     r0, [r6, #S_N_BLOCK_GATE]
    mov     r0, #0

g_done:
    mov     sp, r9
    pop     {r4-r11, pc}

/* ==== Embedded Thumb C unit (dialguard_ui.c) ============================== */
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
dg_state:
    .space  S_STATE_N

.align 2
dg_name:
    .asciz  "DialGuard"

/* Align c_workspace to a 64-byte cache-line boundary in block space
 * (code begins at block + SL4_HDR_LEN = +0x30, so code_off % 64 == 0x10). */
.balign 64
.space  (64 - SL4_HDR_LEN)
c_workspace:
    .space  DG_SCRATCH_SIZE
