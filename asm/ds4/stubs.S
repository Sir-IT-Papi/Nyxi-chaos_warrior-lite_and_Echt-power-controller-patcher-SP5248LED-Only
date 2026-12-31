# Glue between the stock firmware and ds4.c. Flash code (runs in place).
    .option norvc

# Jumped to (no link) from the GET_REPORT branch at 0x1000A0F8, where s0 = HID slot and
# s1 = request; the stock function has saved ra, so calling C here is safe.
    .section .text.stub_get_hook, "ax"
    .balign 4
    .globl get_hook
get_hook:
    mv    a0, s0
    mv    a1, s1
    call  ds4_get_report
    bnez  a0, 1f
    li    s2, 10                # the two stock instructions this replaces
    mv    a2, s2
    j     GET_CONT              # = 0x1000A0FC
1:  j     GET_SEND              # = 0x1000A0A8: reply is ready, request sending it

# Jumped to (no link) from 0x14B00 in the RAM output-report handler: a5 = mode.
    .section .text.stub_out_hook, "ax"
    .balign 4
    .globl out_hook
out_hook:
    li    t0, 1
    bne   a5, t0, 2f
    call  ds4_output
    lui   t1, %hi(0x14B7C)      # normal return of that function
    jalr  zero, %lo(0x14B7C)(t1)
2:  li    a4, 2                 # stock: c.li a4,2 ; bne a5,a4,0x14B7C
    beq   a5, a4, 3f
    lui   t1, %hi(0x14B7C)
    jalr  zero, %lo(0x14B7C)(t1)
3:  lui   t1, %hi(0x14B06)
    jalr  zero, %lo(0x14B06)(t1)

# Called (ra = 0x54DAC) in place of the ring LED output 0x50164 (takes no arguments).
    .section .text.stub_led_hook, "ax"
    .balign 4
    .globl led_hook
led_hook:
    addi  sp, sp, -16
    sw    ra, 12(sp)
    call  ds4_led               # a0 = 1 if it changed the ring
    sw    a0, 8(sp)
    lui   t1, %hi(0x50164)
    jalr  ra, %lo(0x50164)(t1)  # send the ring colours
    lw    a0, 8(sp)
    beqz  a0, 1f
    call  ds4_led_restore       # put the firmware's own colours back
1:  lw    ra, 12(sp)
    addi  sp, sp, 16
    ret

# Switch mode, SPI flash read reply (RAM 0x55560, in place of "li a3,61"): a5 = address low byte,
# s2 = request (0x11244), s0 = reply (0x11084). The stock code answers only by the low byte and
# knows 0x603D and 0x8010 as whole blocks; drivers that read the parts (Linux hid-nintendo:
# 0x8012, 0x801D, 0x6046) got zeros. Serve those parts here; everything else goes on as before.
    .section .text.stub_spi_hook, "ax"
    .balign 4
    .globl spi_hook
spi_hook:
    lbu   a4, 15(s2)            # length
    lbu   t0, 12(s2)            # address high byte
    li    t1, 0x46
    bne   a5, t1, 1f
    li    t1, 0x60
    bne   t0, t1, 9f
    li    a1, 0x1004F209        # factory calibration, right stick
    j     5f
1:  li    t1, 0x80
    bne   t0, t1, 9f
    li    t1, 0x12
    bne   a5, t1, 2f
    li    a1, 0x1004F22E        # user calibration data, left stick (after its 0xB2A1 marker)
    j     5f
2:  li    t1, 0x1D
    bne   a5, t1, 9f
    li    a1, 0x1004F239        # user calibration data, right stick
5:  mv    a2, a4
    li    t1, 9
    bleu  a2, t1, 6f
    mv    a2, t1
6:  addi  a0, s0, 21            # reply data (0x11099)
    lui   t1, %hi(0x55594)
    jalr  zero, %lo(0x55594)(t1)   # stock tail: restore registers, copy a2 bytes a1 -> a0
9:  li    a3, 61                # the instruction we replaced
    lui   t1, %hi(0x55564)
    jalr  zero, %lo(0x55564)(t1)

# Switch modes without pairing again (modes.c). Three small patches in the stock mode change
# (0x1001642A-0x10016461, pairing state 5 just set, a2 = s0 = 0x11000):
#   0x1001644E  jal 0x1003B426  -> jal swap_hook: keep/restore the hosts, then the stock call
#   0x1001645A  (li a4,-1 / lui a5,0x12 / sb a4,212(a5))  -> j cap_changed ; j cap_same
#   0x10016446  beq a4,a5,0x10016462 (mode unchanged)    -> beq a4,a5,0x1001645E (j cap_same)
    .section .text.stub_swap_hook, "ax"
    .balign 4
    .globl swap_hook
swap_hook:                      # called (ra = 0x10016452) in place of 0x1003B426
    addi  sp, sp, -16
    sw    ra, 12(sp)
    call  swap_now
    lw    ra, 12(sp)
    addi  sp, sp, 16
    lui   t1, %hi(0x1003B426)
    jalr  zero, %lo(0x1003B426)(t1)    # the stock call, returning to 0x10016452

# 0x1003BF6A: jal 0x10040EE4 (the stock check of the pairing records at Bluetooth start) -> here
    .section .text.stub_start_hook, "ax"
    .balign 4
    .globl start_hook
start_hook:
    addi  sp, sp, -16
    sw    ra, 12(sp)
    call  restore
    lw    ra, 12(sp)
    addi  sp, sp, 16
    lui   t1, %hi(0x10040EE4)
    jalr  zero, %lo(0x10040EE4)(t1)    # the stock check, returning to 0x1003BF6E

    .section .text.stub_cap, "ax"
    .balign 4
    .globl cap_changed
    .globl cap_same
cap_changed:                    # the mode changed: the instructions we replaced, then the check
    li    a4, -1
    lui   a5, 0x12
    sb    a4, 212(a5)           # 0x120D4 = 0xFF
cap_same:                       # route() (modes.c): 3 = reconnect, else pair as the firmware does
    call  route
    li    t1, 3
    bne   a0, t1, 1f
    lui   t0, 0x11
    sb    a0, 0x239(t0)         # pairing state 3: reconnect (5 = pair)
    lbu   t1, 0x2b4(t0)         # the mode just chosen; the firmware saves it to settings 0x400
    sb    t1, 0x200(t0)         # once the connection opens (0x1000A000: 0x10FCF 1 -> 2), so a
    li    t1, 1                 # reconnect that never connects leaves the old mode in place
    sb    t1, -0x31(t0)
1:  lui   t1, %hi(0x10016462)
    jalr  zero, %lo(0x10016462)(t1)

# Home + a mode button (modes.c, home_pick). Three places in the power-key handler 0x1001638E, which keeps only s0
# (= 0x11000) and has saved ra; 0x1001643A = "a mode was chosen", 0x100165AC = clear the counters and go on.
#   0x10016494  sh a5,0x1f4(a3)       Home is down, a5 = how long       -> j latch_hook
#   0x1001656C  bne a0,a1,0x100165AC  key up; a0 = state, a1 = 2        -> j release_hook
#   0x100165DA  beqz a4 ; li a4,3     Home let go in state 2, a4 = how long it was down (0: it was not) -> j home_hook
    .option rvc
    .section .text.stub_latch_hook, "ax"
    .balign 4
    .globl latch_hook
latch_hook:
    sh    a5, 0x1f4(a3)
    mv    a0, a5
    call  latch
    lui   t1, %hi(0x10016498)
    jalr  zero, %lo(0x10016498)(t1)

    .section .text.stub_home_hook, "ax"
    .balign 4
    .globl release_hook
    .globl home_hook
release_hook:
    beq   a0, a1, 3f
    li    t0, 4                 # not started by Home alone, but only reconnecting, and Home was down?
    bne   a0, t0, 2f
    lbu   t0, 0x35d(a3)
    li    t1, 1
    bne   t0, t1, 2f
    lhu   a4, 0x1f4(a3)
    beqz  a4, 2f
    call  home_pick
    beqz  a0, 2f
1:  lui   s0, 0x11
    lui   t1, %hi(0x1001643A)
    jalr  zero, %lo(0x1001643A)(t1)
home_hook:
    beqz  a4, 2f
    call  home_pick
    bnez  a0, 1b
    lui   a5, 0x11
    lui   a2, 0x11
    lui   a3, 0x11
    li    a4, 3
    lui   t1, %hi(0x100165DE)
    jalr  zero, %lo(0x100165DE)(t1)
2:  lui   a5, 0x11
    lui   a2, 0x11
    lui   a3, 0x11
    lui   t1, %hi(0x100165AC)
    jalr  zero, %lo(0x100165AC)(t1)
3:  lui   t1, %hi(0x10016570)
    jalr  zero, %lo(0x10016570)(t1)
