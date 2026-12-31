/* Every mode keeps its own paired device on the ECHTPower ES01, and Home + a mode button goes back to it. Own
 * code, no vendor code. The same idea as asm/lite/lite.c, which explains it in full.
 *
 * The stock firmware keeps ONE paired host (settings 0x100, 62 bytes); pairing in another mode overwrites it. Here
 * page 1 always holds the record of the mode in use, the others wait in SLOT, and TAG says whose record page 1 is. */
#include "modes.h"

#define REC   62
#define PAGE1 0x100u
#define TAG   0x60Eu            /* 0xA0 | slot whose record is in page 1 */
#define SAVED 0x60Au            /* VARIANT, saved with the mode */
#define SLOT(i) ((i) < 3 ? 0x610u + REC * (i) : 0x710u)
#define ADDR  0x10CB3u          /* the controller's own Bluetooth address */
#define STATE 0x1150Bu          /* what the power key asks for: 4 reconnect, 5 pair */
#define ROM_CRC ((uint32_t (*)(void *, uint32_t, uint32_t))0x86298u)

extern void fw_read(void *buf, uint32_t key, uint32_t len);
extern void fw_save(void *buf, uint32_t key, uint32_t len);
extern void fw_flush(void);

/* slot of the mode in use */
__attribute__((noinline)) int slot_now(void)
{
    uint32_t m = R8(MODE);
    return m == 1 ? (R8(VARIANT) ? 3 : 0) : m == 2 ? 1 : m == 6 ? 2 : -1;
}

/* Low 3 bits of address byte 2 per slot: what makes each mode a device of its own for the host. */
__attribute__((noinline)) uint32_t slot_addr(int s)
{
    uint32_t own = R8(ADDR + 2) & 7u;
    return s == 2 ? own : s == 0 ? 0 : s == 1 ? 2 : own == 5 ? 6 : 5;
}

/* In place of the stock function that gives the Bluetooth address of the mode in use. */
uint8_t *own_addr(uint8_t *d)
{
    for (int i = 0; i < 6; i++) d[i] = R8(ADDR + i);
    if (!R8(0x112ABu)) {                            /* not in factory test */
        int s = slot_now();
        d[2] = (d[2] & 0xF8) | (s >= 0 ? slot_addr(s) : R8(MODE) == 7 ? 4 : 0);
    }
    return d;
}

/* Was this record made with the address of the mode in use? (its CRC covers both addresses) */
__attribute__((noinline)) int fits_mode(const uint8_t *rec)
{
    uint8_t ids[12];
    for (int i = 0; i < 6; i++) ids[i] = rec[i];
    own_addr(ids + 6);
    return (ROM_CRC(ids, 12, 0xFFFF) & 0xFFFF) == (rec[0x3C] | rec[0x3D] << 8);
}

/* slot whose record is in page 1, or -1: first run, or not known */
__attribute__((noinline)) int tag_slot(void)
{
    uint8_t tag;
    fw_read(&tag, TAG, 1);
    return (tag & 0xFC) == 0xA0 ? tag & 3 : -1;
}

/* Put the record of the mode in use into page 1, keeping the one that was there. Harmless to repeat. */
__attribute__((noinline)) void sync_slot(void)
{
    uint8_t rec[REC], tag;
    int cur = slot_now(), t = tag_slot();
    if (cur < 0 || t == cur) return;
    fw_read(rec, PAGE1, REC);
    /* paired while a stock build was installed: the record in page 1 is this mode's already */
    if (t >= 0 && !(rec[6] == 0 && slot_addr(t) != slot_addr(cur) && fits_mode(rec))) {
        if (rec[6] == 0) {
            rec[7] = 0x5A;
            fw_save(rec, SLOT(t), REC);
        }
        fw_read(rec, SLOT(cur), REC);
        if (rec[7] == 0x5A && rec[6] == 0) rec[7] = 0;
        else for (int i = 0; i < REC; i++) rec[i] = 0xFF;
        fw_save(rec, PAGE1, REC);
    }
    tag = 0xA0 | cur;
    fw_save(&tag, TAG, 1);
    fw_flush();
}

/* slot of the mode button that is held, or -1 */
__attribute__((noinline)) int held_slot(void)
{
    static const uint8_t bit[4] = {1, 2, 8, 0x10};
    for (int i = 0; i < 4; i++)
        if (R8(BUTTONS) & bit[i] && MODES.with[i] >= 0) return MODES.with[i];
    return -1;
}

/* Select a slot's mode. Generic and PS4 share a mode number: forget the previous mode then, so that the stock code
 * restarts Bluetooth with the other identity. */
__attribute__((noinline)) void set_slot(int s)
{
    static const uint8_t mode[4] = {1, 2, 6, 1};
    if (slot_now() != s) R8(0x10FA5u) = 0;
    R8(MODE) = mode[s];
    R8(VARIANT) = s == 3;
}

/* Sync is held: 1 = a mode was chosen now, 0 = leave everything as it is, -1 = no mode (yet). `alone`: long enough
 * for sync alone to count. In stock, holding sync on after choosing with a button ended in the mode for sync alone. */
int choose(int alone)
{
    int s = held_slot();
    if (s < 0) {
        if (R8(0x117D8u)) return 0;
        s = alone ? MODES.alone : -1;
        if (s < 0) return -1;
    }
    set_slot(s);
    return 1;
}

/* Every 5 ms while Home is down (n = how long): remember a mode button, so that it need not be held any more when
 * Home is let go. */
void latch(uint32_t n)
{
    int s = held_slot();
    if (n == 1) R8(LATCH) = 0;
    if (s >= 0) R8(LATCH) = s + 1;
}

/* Home let go with a mode button: go to that mode and reconnect to its device. Otherwise, or if that mode has no
 * device, 0: the stock behaviour. The controller may already be reconnecting to the last device: any button does
 * that when it wakes the controller, and it often comes just before Home. */
int home_pick(void)
{
    uint8_t rec[8];
    int s = MODES.flags & M_HOME ? R8(LATCH) - 1 : -1;
    R8(LATCH) = 0;
    if (s < 0 || R8(BUTTONS + 1) & 4) return 0;     /* with Minus: a stock combination */
    if (R8(LINK) == 1 && s == slot_now()) return 0; /* on its way there already */
    int here = tag_slot() == s;
    fw_read(rec, here ? PAGE1 : SLOT(s), 8);
    if (rec[6] || !(here || rec[7] == 0x5A)) return 0;
    set_slot(s);
    R8(0x10FABu) = 1;                               /* save the mode once connected, as after pairing */
    R8(STATE) = 4;
    R8(LINK) = 0;
    R16(0x11732u) = R16(0x114FAu) = 0;
    return 1;
}

/* In place of the start-up read of the mode (settings 0x400) */
void mode_read(void *buf, uint32_t key, uint32_t len)
{
    uint8_t v;
    fw_read(buf, key, len);
    fw_read(&v, SAVED, 1);
    R8(VARIANT) = PS4 && v == 1;
}

/* In place of the stock save of the mode once a connection is open */
void mode_save(void *buf, uint32_t key, uint32_t len)
{
    fw_save(buf, key, len);
    fw_save((void *)VARIANT, SAVED, 1);
}

/* ------------------------------------------------------------------ back buttons (2.7)
 * In place of the call of the macro player in the 5 ms input tick, after remap and rapid-fire. A back button that is set in
 * the app never reaches the recorder and the player; its button is pressed instead. */
void fw_macros(void);
void back_hook(void)
{
    uint32_t on = BACK.on, b = R8(0x1165Du) & on;
    R8(0x1165Du) &= ~on;
    for (int k = 0; k < 2; k++) {
        if (!(b >> k & 1)) continue;
        for (int j = 0; j < 3; j++) R8(0x11630u + j) |= BACK.keys[k][j];
        if (BACK.keys[k][1] & 1) R8(0x11638u) = 0xFF;   /* ZL / ZR also as a full trigger pull */
        if (BACK.keys[k][1] & 2) R8(0x11639u) = 0xFF;
        R8(0x10FA6u) = 6;                               /* send reports now and just after release */
        R8(0x117E2u) = 1;                               /* counts as use (idle power-off) */
    }
    fw_macros();
}
