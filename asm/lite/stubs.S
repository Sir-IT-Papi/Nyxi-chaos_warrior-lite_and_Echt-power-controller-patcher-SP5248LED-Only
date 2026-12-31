# Hooks for lite.c and ps4.c. Patched places are listed in nyxitool/lite.py. The firmware's own functions and
# the places to go back to depend on the version: they are read from VEC and VEC2 (written by the app).
    .equ V_RESTART, 20
    .equ V_CHECK, 24
    .equ V_CAPBACK, 28
    .equ V_CAPVAR, 32
    .equ V_PALETTE, 36
    .equ W_CHOSEN, 0            # VEC2, order in lite.py
    .equ W_NOT_CHOSEN, 4
    .equ W_ALONE, 8
    .equ W_HOME_ZERO, 12
    .equ W_HOME_STOCK, 16
    .equ W_HOME_SWITCH, 20
    .equ W_NAME, 24
    .equ W_CURVE, 28
    .equ W_REGISTER, 32
    .equ W_SEND, 36
    .equ W_REPORT, 40
    .equ W_OUT_DONE, 44
    .equ W_OUT, 48
    .equ W_GET, 52
    .equ W_REPLY, 56
    .equ W_DEVID, 60
    .equ W_RECORD, 64
    .equ W_LATCHED, 68
    .equ W_RELEASE, 72
    .equ W_SKIP, 76
    .macro leave table, off
    la   t1, \table
    lw   t1, \off(t1)
    jr   t1
    .endm
    .macro sect name
    .section .text.\name, "ax"
    .globl \name
    .balign 4
    .endm
# in place of the Bluetooth restart after a mode change
    sect swap_hook
swap_hook:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call sync_slot
    lw   ra, 12(sp)
    addi sp, sp, 16
    leave VEC, V_RESTART
# in place of the stock check of the host record at Bluetooth start
    sect start_hook
start_hook:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call sync_slot
    lw   ra, 12(sp)
    addi sp, sp, 16
    leave VEC, V_CHECK
# in place of 8 bytes that store -1 in a variable (li a4,-1 / lui a5 / sb a4) and the "mode unchanged" branch
    sect cap_changed
    .globl cap_same
cap_changed:
    la   t1, VEC
    lw   t1, V_CAPVAR(t1)
    li   a4, -1
    sb   a4, 0(t1)
cap_same:
    call route
    leave VEC, V_CAPBACK
# palette lookup (a0 = dst, a1 = colour number). Numbers 0xF8-0xFB are the lights set in the app.
    sect color_hook
color_hook:
    addi t1, a1, -0xF8
    li   t2, 4
    bgeu t1, t2, 1f
    mv   a1, t1
    tail light
1:  slli a4, a2, 0x18
    leave VEC, V_PALETTE

# Power key, sync: the stock test of A, X and Y 25 ms after the press / the choice after 3 s of sync alone.
# The stock function has saved ra and keeps its pointers in s0-s2.
    sect choose_hook
    .globl alone_hook
choose_hook:
    li   a0, 0
    call choose
    beqz a0, 1f
    leave VEC2, W_CHOSEN
1:  leave VEC2, W_NOT_CHOSEN
alone_hook:
    li   a0, 1
    call choose
    beqz a0, 1b
    li   a2, 5                  # the pairing state the stock code stores next
    leave VEC2, W_ALONE
# Power key, Home let go (a4 = how long it was held, 0 = it was not Home): "beqz a4 / li a4,3 (reconnect)"
    sect home_hook
home_hook:
    beqz a4, 2f
    call home_pick
    lui  a5, 0x11
    mv   a2, a5
    li   a4, 3
    beqz a0, 1f
    mv   s0, a5
    mv   s1, a5
    mv   s2, a5
    leave VEC2, W_HOME_SWITCH
1:  leave VEC2, W_HOME_STOCK
2:  leave VEC2, W_HOME_ZERO
# Power key, Home is down: "sh a5, 1344(a3)" (how long, in 5 ms). a4 is still needed there.
    sect latch_hook
latch_hook:
    sh   a5, 1344(a3)
    addi sp, sp, -16
    sw   a4, 4(sp)
    mv   a0, a5
    call latch
    lw   a4, 4(sp)
    addi sp, sp, 16
    leave VEC2, W_LATCHED
# Power key up: "bne a0, a1, skip" (a0 = state, a1 = 2: Home switched the controller on). Also for state 4 while it is
# only reconnecting, if Home was down (count at 0x11540).
    sect release_hook
release_hook:
    beq  a0, a1, 1f
    lhu  t0, 0x540(a3)
    beqz t0, 2f
    li   t0, 4
    bne  a0, t0, 2f
    lbu  t0, 0x76B(a3)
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
    leave VEC2, W_HOME_SWITCH
1:  leave VEC2, W_RELEASE
2:  leave VEC2, W_SKIP
# Bluetooth name: in place of the first two instructions of the stock function
    sect name_hook
name_hook:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call mode_name
    lw   ra, 12(sp)
    addi sp, sp, 16
    beqz a0, 1f
    ret
1:  lui  a5, 0x11
    lbu  a5, 0x5F2(a5)
    leave VEC2, W_NAME
# 5 ms tick: before the stock stick curve
    sect round_hook
round_hook:
    addi sp, sp, -16
    sw   ra, 12(sp)
    call round_sticks
    lw   ra, 12(sp)
    addi sp, sp, 16
    leave VEC2, W_CURVE

# ------------------------------------------------------------ PS4 mode
# Service records: the device ID record and the HID record of Generic mode are registered here
    sect rec_dev
    .globl rec_hid
rec_dev:
    li   t0, W_DEVID
    j    3f
rec_hid:
    li   t0, W_RECORD
3:  addi sp, sp, -16
    sw   ra, 12(sp)
    sw   a0, 8(sp)
    sw   t0, 4(sp)
    call slot_now
    li   t1, 3
    lw   t0, 4(sp)
    la   t2, VEC2
    add  t0, t0, t2
    lw   t0, 0(t0)
    beq  a0, t1, 4f
    lw   t0, 8(sp)
4:  mv   a0, t0
    lw   ra, 12(sp)
    addi sp, sp, 16
    leave VEC2, W_REGISTER
# Generic report builder (8 bytes: lui s0 / addi a5,s0 / li a3,7)
    sect report_hook
report_hook:
    call ps4_report
    beqz a0, 1f
    leave VEC2, W_SEND
1:  lui  s0, 0x11
    addi a5, s0, 0x3B8
    li   a3, 7
    la   t0, VEC2
    lw   t0, W_REPORT(t0)
    lui  a4, 0x11
    addi t1, a4, 0x67C
    jr   t0
# Output report handler (8 bytes: li a3,2 / bne a4,a3,done / li a4,9), a4 = mode
    sect out_hook
out_hook:
    li   a3, 2
    beq  a4, a3, 1f
    call ps4_output
    leave VEC2, W_OUT_DONE
1:  lui  a5, 0x11
    addi a5, a5, 0x578
    li   a4, 9
    leave VEC2, W_OUT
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
    leave VEC2, W_GET
1:  leave VEC2, W_REPLY
