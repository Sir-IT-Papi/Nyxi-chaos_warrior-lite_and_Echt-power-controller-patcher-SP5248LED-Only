# Hooks for es01.c, modes.c and ps4.c. Patched places are in nyxitool/es01.py; at_... are places in the firmware to
# go on from and fw_... its functions (FUNCS there). Parts of the firmware run from RAM (0x14400, 0x54000): jumps to
# those use the whole address.
    .macro sect name
    .section .text.\name, "ax"
    .globl \name
    .balign 4
    .endm
    .macro far sym
    lui  t1, %hi(\sym)
    addi t1, t1, %lo(\sym)
    jr   t1
    .endm

# Called in place of two instructions of the light routine: do our part, then what they did.
    .macro lights name, fn
    sect \name
\name:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call \fn
    lw   ra, 12(sp)
    addi sp, sp, 16
    lui  a5, 0x11
    lbu  a4, 0x598(a5)
    ret
    .endm
    lights light_hook, light
    lights bar_hook, bar

# in place of the calls to the Bluetooth restart after a mode change, and to the stock check of the host record
    .macro synced name, fn
    sect \name
\name:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call sync_slot
    lw   ra, 12(sp)
    addi sp, sp, 16
    tail \fn
    .endm
    synced swap_hook, fw_restart
    synced start_hook, fw_check

# Power key, sync held: a5 = how long, a3 = 450. The stock function has saved ra and keeps pointers in s0-s2.
    sect choose_hook
choose_hook:
    sltu a0, a3, a5
    call choose
    bltz a0, 1f
    beqz a0, 2f
    tail at_chosen
1:  tail at_no_mode
2:  tail at_go_on
# Power key, Home let go: "beqz a4 / li a4,3 (reconnect)"; a4 = how long it was held, 0 = it was not Home
    sect home_hook
home_hook:
    beqz a4, 2f
    call home_pick
    lui  a5, 0x11
    mv   a2, a5
    mv   a3, a5
    li   a4, 3
    beqz a0, 1f
    mv   s0, a5
    mv   s1, a5
    mv   s2, a5
    tail at_switch
1:  tail at_home
2:  tail at_not_home
# Power key, Home is down: "sh a5, 1274(a2)" (how long, in 5 ms). a3 and a4 are still needed there.
    sect latch_hook
latch_hook:
    sh   a5, 1274(a2)
    addi sp, sp, -16
    sw   a3, 8(sp)
    sw   a4, 4(sp)
    mv   a0, a5
    call latch
    lw   a3, 8(sp)
    lw   a4, 4(sp)
    addi sp, sp, 16
    tail at_latched
# Power key up: "bne a0, a1, skip" (a0 = state, a1 = 2: Home switched the controller on). Also for state 4 while it is
# only reconnecting, if Home was down (count at 0x114FA).
    sect release_hook
release_hook:
    beq  a0, a1, 1f
    lhu  t0, 0x4FA(a3)
    beqz t0, 2f
    li   t0, 4
    bne  a0, t0, 2f
    lbu  t0, 0x719(a3)
    addi t0, t0, -1
    bnez t0, 2f
    call home_pick
    lui  a5, 0x11
    mv   a2, a5
    mv   a3, a5
    beqz a0, 2f
    mv   s0, a5
    mv   s1, a5
    mv   s2, a5
    tail at_switch
1:  tail at_release
2:  tail at_not_home
# Bluetooth name of Generic mode (a5 = mode): also PS4
    sect name_hook
name_hook:
    lui  t0, 0x11
    lbu  t0, 0x5A1(t0)
    la   a0, NAMES
    li   t1, 1
    bne  a5, t1, 1f
    beqz t0, 1f
    addi a0, a0, 96
    ret
1:  lbu  t0, 0(a0)
    beqz t0, 2f
    ret
2:  addi sp, sp, -12            # what we replaced
    sw   s1, 0(sp)
    sw   ra, 8(sp)
    sw   s0, 4(sp)
    li   a4, 7
    tail at_name

# ------------------------------------------------------------ PS4 mode
# Service records: the device ID record and the HID record of Generic mode are registered here
    sect rec_dev
    .globl rec_hid
rec_dev:
    la   t0, our_devid
    j    3f
rec_hid:
    la   t0, our_record
3:  addi sp, sp, -16
    sw   ra, 12(sp)
    sw   a0, 8(sp)
    sw   t0, 4(sp)
    call slot_now
    li   t1, 3
    lw   t0, 4(sp)
    beq  a0, t1, 4f
    lw   t0, 8(sp)
4:  mv   a0, t0
    lw   ra, 12(sp)
    addi sp, sp, 16
    tail fw_register
# Generic report builder (8 bytes: lui s0 / addi a5,s0 / li a3,7)
    sect report_hook
report_hook:
    call ps4_report
    beqz a0, 1f
    far  at_send
1:  lui  s0, 0x11
    addi a5, s0, 0x388
    li   a3, 7
    mv   a4, s0
    addi a7, s0, 0x630
    far  at_report
# Output report handler (8 bytes: li a4,2 / bne a3,a4,done / li a4,9), a3 = mode
    sect out_hook
out_hook:
    li   a4, 2
    beq  a3, a4, 1f
    call ps4_output
    far  at_out_done
1:  li   a4, 9
    far  at_out
# HID GET_REPORT (li s2,10 / mv a2,s2), s0 = slot, s1 = request
    sect get_hook
get_hook:
    mv   a0, s0
    mv   a1, s1
    call ps4_get
    mv   a1, a0
    mv   a0, s0
    bnez a1, 1f
    li   s2, 10
    mv   a2, s2
    tail at_get
1:  tail at_reply
