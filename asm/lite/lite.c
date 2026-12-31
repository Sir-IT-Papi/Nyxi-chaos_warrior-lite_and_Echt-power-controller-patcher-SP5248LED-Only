/* Additions for the NYXI Warrior Lite (SP04-LV, firmware 1.69 and 1.71). Own code, no vendor code.
 * Addresses are the Lite's; it shares the chip and Bluetooth stack with the Chaos, not the layout.
 * The variables sit at the same addresses in both versions. Functions do not, so they are called through
 * VEC, a table the app fills in for the version at hand (nyxitool/lite.py); the code itself never changes.
 *
 * Paired devices. The stock firmware keeps ONE paired host (settings 0x100, 62 bytes) for all modes. It
 * only works in the mode it was paired in (each mode has its own Bluetooth address and the record's CRC
 * covers it), and pairing in another mode overwrites it. Here every mode keeps its own: Generic, Xbox, the
 * second Xbox profile (sync + Y in stock, which until now only changed the light) and Switch. page 1 always holds the record of the slot in use;
 * TAG says which slot that is. */
#include "lite.h"

/* slot of the mode in use: 0 Generic, 1 Xbox, 2 Switch, 3 the fourth mode (PS4, or the second Xbox profile) */
__attribute__((noinline)) int slot_now(void)
{
    uint32_t m = R8(MODE), v = R8(VARIANT);
    if (m == 6) return 2;
    if (m == 1) return v && PS4 ? 3 : 0;
    if (m == 2) return v && !PS4 ? 3 : 1;
    return -1;
}

/* Low 3 bits of address byte 2 per slot: what makes each mode a device of its own for the host. */
__attribute__((noinline)) uint32_t slot_addr(int s)
{
    uint32_t own = R8(ADDR2) & 7u;
    return s == 2 ? own : s == 0 ? 0 : s == 3 && PS4 ? (own == 5 ? 6 : 5) : 2;
}

/* In place of the stock function that gives the Bluetooth address of the mode in use. */
uint8_t *own_addr(uint8_t *d)
{
    for (int i = 0; i < 6; i++) d[i] = R8(ADDR2 - 2 + i);
    int s = slot_now();
    if (!R8(0x112E3u)) {                            /* not in factory test */
        if (s >= 0) d[2] = (d[2] & 0xF8) | slot_addr(s);
        else if (R8(MODE) == 7) d[2] = (d[2] & 0xF8) | 4;
        else if (R8(MODE) != 6) d[2] &= 0xF8;
    }
    return d;
}

/* Was this record made with the address of the mode in use? (its CRC covers both addresses) */
__attribute__((noinline)) int fits_mode(const uint8_t *rec)
{
    uint8_t ids[12];
    for (int i = 0; i < 6; i++) ids[i] = rec[i];
    OWN_ADDR(ids + 6);
    return (ROM_CRC(ids, 12, 0xFFFF) & 0xFFFF) == (rec[0x3C] | rec[0x3D] << 8);
}

/* PS4 records are marked differently: the fourth slot may still hold a host of the second Xbox profile. */
static uint32_t mark(int s) { return s == 3 && PS4 ? 0x5B : 0x5A; }

/* Put the record of the mode in use into page 1, keeping the one that was there. Harmless to repeat. */
__attribute__((noinline)) void sync_slot(void)
{
    uint8_t rec[REC], tag;
    int cur = slot_now();
    if (cur < 0) return;
    READ(&tag, TAG, 1);
    int t = (tag & 0xFC) == 0xA0 ? tag & 3 : -1;    /* -1: first run, page 1 is the saved mode's */
    if (t == cur) return;
    READ(rec, PAGE1, REC);
    if (t >= 0 && slot_addr(t) != slot_addr(cur) && rec[6] == 0 && fits_mode(rec)) {
        if (t == 3 && PS4) rec[6] = 0xFF;           /* a host of the second Xbox profile: PS4 has taken its place */
        else t = -1;                                /* paired while a stock build was installed */
    }
    if (t >= 0) {
        if (rec[6] == 0) {
            rec[7] = mark(t);
            SAVE(rec, SLOT(t), REC);
        }
        READ(rec, SLOT(cur), REC);
        if (rec[7] == mark(cur) && rec[6] == 0) rec[7] = 0;
        else for (int i = 0; i < REC; i++) rec[i] = 0xFF;
        SAVE(rec, PAGE1, REC);
    }
    tag = 0xA0 | cur;
    SAVE(&tag, TAG, 1);
    FLUSH();
}

/* slot whose button is held, or -1 (CFG2.btn: byte of 0x115F4.., bit; 0 = no button for this mode) */
__attribute__((noinline)) int held_slot(void)
{
    for (int i = 0; i < 4; i++)
        if (R8(0x115F4u + CFG2.btn[i][0]) & CFG2.btn[i][1]) return i;
    return -1;
}

/* Select a slot's mode. Two slots can share a mode number (Generic and PS4): forget the previous mode then,
 * so that the stock code restarts Bluetooth with the other identity. */
__attribute__((noinline)) void set_slot(uint32_t s)
{
    int old = slot_now();
    uint32_t m = s == 0 ? 1 : s == 1 ? 2 : s == 2 ? 6 : PS4 ? 1 : 2;
    if (PS4 && old != (int)s && R8(MODE) == m) R8(0x10F6Du) = 0;
    R8(MODE) = m;
    R8(VARIANT) = s == 3;
}

/* sync held for 25 ms: the button held with it chooses the mode. sync alone for 3 s: CFG2.alone.
 * Returns 0 if that means no mode. */
int choose(int alone)
{
    int s = alone ? (int8_t)CFG2.alone : held_slot();
    if (s < 0) return 0;
    set_slot(s);
    return 1;
}

/* can this slot be reached (a mode button, or sync alone)? */
__attribute__((noinline)) int slot_on(int s) { return CFG2.btn[s][1] || (int8_t)CFG2.alone == s; }

/* does this slot have a device to reconnect to? */
__attribute__((noinline)) int has_host(int s)
{
    uint8_t rec[8], tag;
    READ(&tag, TAG, 1);
    int here = (tag & 0xFC) == 0xA0 && (tag & 3) == s;
    READ(rec, here ? PAGE1 : SLOT(s), 8);
    return rec[6] == 0 && (here || rec[7] == mark(s));
}

/* Every 5 ms while Home is down (n = how long): remember a mode button, so that it need not be held any more when
 * Home is let go. */
void latch(uint32_t n)
{
    int s = held_slot();
    if (n == 1) R8(LATCH) = 0;
    if (s >= 0) R8(LATCH) = s + 1;
}

/* Home let go at power-on. With a mode button held: go to that mode and reconnect to its device. Without
 * one, or if that mode has no device, 0: the stock reconnect to the last device. If the last mode is turned off
 * in the app, the first mode that is on and has a device takes its place. Minus is left to the stock
 * calibration combination. */
int home_pick(void)
{
    if (R8(0x115F5u) & 4) return 0;
    int s = CFG2.flags & F_HOME ? held_slot() : -1, now = slot_now(), busy = R8(LINK) == 1;
    if (s < 0 && CFG2.flags & F_HOME) s = R8(LATCH) - 1;
    R8(LATCH) = 0;
    if (busy && (s < 0 || s == now)) return 0;      /* reconnecting already: any button does that when it wakes the Lite */
    if (s < 0) {
        if (now < 0 || slot_on(now)) return 0;
        for (s = 0; s < 4 && !(slot_on(s) && has_host(s)); s++) { }
        if (s == 4) return 0;
    } else if (!has_host(s)) return 0;
    set_slot(s);
    R8(0x1156Du) = 4;
    if (busy) R8(LINK) = 0;
    R16(0x11540u) = 0;
    return 1;
}

/* A mode was just chosen: by sync (pairing state 5) or by Home (4). Capture held with sync: reconnect to that
 * mode's device, or pair if it has none. The mode is saved once a connection opens, as in pairing. */
void route(void)
{
    sync_slot();                                    /* Xbox profile 1 <-> 2: no restart, so do it here */
    if (R8(0x1156Du) != 4) {
        if (!CAPTURE || !(CFG2.flags & F_CAPTURE)) return;
        if (!has_host(slot_now())) return;          /* sync_slot has put its record in page 1 */
    }
    R8(0x10F71u) = 1;
    R8(0x1156Du) = 4;
}

/* Name of the mode in use, or 0 for the stock one */
const char *mode_name(void)
{
    int s = slot_now();
    if (s < 0) return 0;
    const char *n = s == 2 ? NAME_SW : NAMES[s == 3 ? 2 : s];
    return *n ? n : 0;
}

/* In place of the stock save of the mode (settings 0x400) when a connection opens: the Xbox profile
 * number goes with it. The stock code saved that at the key press, before anything had connected. */
void save_mode(void *buf, uint32_t key, uint32_t len)
{
    SAVE(buf, key, len);
    SAVE((void *)VARIANT, 0x60A, 1);
}

/* ------------------------------------------------------------------ options (written by the app) */
/* in place of the start-up read of settings 0x444 */
void idle_set(void *dst, uint32_t key, uint32_t len) { R32((uintptr_t)dst) = CFG.idle; }

/* in place of the start-up read of the stick settings 0x494 (15 bytes: flags, then per stick dead zone,
 * outer margin, curve...) */
void sticks_set(uint8_t *p, uint32_t key, uint32_t len)
{
    READ(p, key, len);
    if (CFG2.flags & F_ROUND) { p[1] = p[2] = p[8] = p[9] = 0; return; }   /* round_sticks does it */
    if (CFG.dead != 0xFF) p[1] = p[8] = CFG.dead;
    if (CFG.full != 0xFF) p[2] = p[9] = CFG.full;
}

__attribute__((noinline)) uint32_t isqrt(uint32_t v)
{
    uint32_t r = 0;
    for (uint32_t b = 1u << 30; b; b >>= 2) {
        if (v >= r + b) { v -= r + b; r = (r >> 1) + b; }
        else r >>= 1;
    }
    return r;
}

/* Round sticks: dead zone and full tilt by the distance from the centre, never outside the circle. The stock
 * firmware works per axis (1.69: corners stick out) or stretches the circle to a square (1.71). Before the
 * stock curve in the 5 ms tick; sticks_set has turned the stock dead zone and margin off. */
void round_sticks(void)
{
    if (R8(0x10F68u)) return;                       /* calibration */
    for (int i = 0; i < 4; i += 2) {
        int32_t x = R16(0x11300u + 2 * i) - 0x8000, y = R16(0x11302u + 2 * i) - 0x8000;
        uint32_t r = isqrt((uint32_t)(x * x) + (uint32_t)(y * y)), dead = CFG2.dead * 128u, t = 0, m = r;
        if (CFG2.flags & F_GATE) {
            /* GameCube gate, an octagon with notches at 0, 45, 90... degrees: this length is the same on its whole
             * edge (106/256 = tan 22.5), so the edge counts as full tilt between the notches too */
            uint32_t a = x < 0 ? -x : x, b = y < 0 ? -y : y;
            m = a > b ? a + (b * 106 >> 8) : b + (a * 106 >> 8);
        }
        if (m > dead) {
            t = (m - dead) * 256 / (256 - CFG2.dead - CFG2.full);
            if (t > 32767) t = 32767;
            x = x * (int32_t)t / (int32_t)r;
            y = y * (int32_t)t / (int32_t)r;
        } else
            x = y = 0;
        R16(0x11300u + 2 * i) = x + 0x8000;
        R16(0x11302u + 2 * i) = y + 0x8000;
    }
    for (int i = 0; i < 4; i++) R8(0x11680u + i) = R16(0x11300u + 2 * i) >> 8;
}

/* in place of the macro engine call in the 5 ms input tick (after remap and turbo) */
void back_hook(void)
{
    uint32_t on = CFG.back_on, b = R8(0x116A9u) & on;
    R8(0x116A9u) &= ~on;                            /* recorder and player never see it */
    for (int k = 0; k < 2; k++) {
        if (!(b >> k & 1)) continue;
        for (int j = 0; j < 3; j++) R8(0x1167Cu + j) |= CFG.back[k][j];
        if (CFG.back[k][1] & 1) R8(0x11684u) = 0xFF;    /* ZL / ZR also as a full trigger pull */
        if (CFG.back[k][1] & 2) R8(0x11685u) = 0xFF;
        R8(0x10F6Eu) = 6;                           /* send reports now and just after release */
        R8(0x1186Eu) = 1;                           /* counts as use (idle power-off) */
    }
    VEC.macros();
}

/* ------------------------------------------------------------------ light effects */
enum { STATIC, BREATHE, CYCLE, FADE, RAINBOW, STROBE, HEARTBEAT, CANDLE };
#define FRAME R16(0x112D4u)     /* free: state of a stock breathing effect that is never started */
#define LAST  R8(0x112D6u)
#define TICK  R8(0x112CCu)      /* the stock 5 ms counter */

__attribute__((noinline)) uint32_t noise(uint32_t k) { k = k * 40503u + 12345u; k ^= k >> 7; return k * 2654435u >> 11 & 0xFF; }

__attribute__((noinline)) void rainbow(uint8_t *dst, uint32_t x, uint32_t level)
{
    for (int b = 0; b < 3; b++) {
        uint32_t v, h = ((x * 6 >> 8) + 512 * (2 - b)) % 1536;          /* steps round the colour circle */
        v = h < 256 ? h : h < 768 ? 255 : h < 1024 ? 1023 - h : 0;
        dst[b] = (v * level + 65279) >> 16;
    }
}

/* brightness of the effects that keep one colour, 0-255; p = rounds since the start, 16.16 */
__attribute__((noinline)) uint32_t wave(uint32_t type, uint32_t p)
{
    uint32_t x = p & 0xFFFF, l;
    if (type == BREATHE) {
        l = x < 0x8000 ? x >> 7 : (0xFFFF - x) >> 7;
        return 6 + (l * l * 249 >> 16);
    }
    if (type == STROBE) return x < 0x4000 ? 255 : 0;
    if (type == HEARTBEAT) {
        if (x >= 0x3000) x -= 0x3000;
        l = x < 0x3000 ? 255 - x / 50 : 10;
        return l < 10 ? 10 : l;
    }
    if (type == CANDLE) {
        uint32_t k = p >> 16, m = x >> 8;
        return 90 + ((noise(k) * (256 - m) + noise(k + 1) * m) * 165 >> 16);
    }
    return 255;
}

/* below about 10 % and not on USB: a red pulse, 1.5 s in every 10 s. Returns 1 if it set the colour. */
__attribute__((noinline)) int low_battery(uint8_t *dst)
{
    uint32_t mv = *(volatile uint16_t *)CFG2.battery, k = FRAME & 2047;
    if (mv - 2000 >= 1500 || k >= 304 || R32(0x6C) >> 20 & 1) return 0;
    if (k >= 152) k -= 152;
    if (k >= 76) k = 151 - k;
    dst[0] = (k * 3 * CFG.bright >> 8) + 1;
    dst[1] = dst[2] = 0;
    return 1;
}

/* from colour a to b (mix 0-256), level 0-65535 */
__attribute__((noinline)) void blend(uint8_t *dst, const uint8_t *a, const uint8_t *b, uint32_t mix, uint32_t level)
{
    for (int k = 0; k < 3; k++)
        dst[k] = (((a[k] * (256 - mix) + b[k] * mix) >> 8) * level + 65279) >> 16;
}

/* The main light's colour: dst = 3 bytes, slot = FX entry. Called for each LED of the light every 5 ms. While
 * pairing or reconnecting the stock blinking uses colour 1, so its meaning stays clear. */
__attribute__((noinline)) void light(uint8_t *dst, uint32_t slot)
{
    if (slot == 0 && slot_now() == 3) slot = 2;     /* Generic and PS4 share the stock light number */
    const struct fx *f = &FX[slot];
    uint32_t t = TICK, i = 0, j = 0, mix = 0, type = f->type;
    FRAME += (uint8_t)(t - LAST);
    LAST = t;
    if (CFG2.flags & F_LOWBAT && low_battery(dst)) return;
    if (R8(0x1176Bu) != 3 && R8(0x11042u) != 4 && !R8(0x10F82u)) {
        type = STATIC;
        if (PS4) V_ACTIVE = V_FULL = 0;             /* the next connection starts with basic reports again */
    } else if (slot == 2 && PS4 && V_ACTIVE && CFG2.flags & F_BAR) {
        for (int k = 0; k < 3; k++) dst[k] = (V_RGB(k) * CFG.bright + 255) >> 8;
        return;
    }
    uint32_t p = (uint32_t)FRAME * f->step, x = p & 0xFFFF, level = wave(type, p) * CFG.bright;
    if (type == RAINBOW) { rainbow(dst, x, level); return; }
    if (type == CYCLE || type == FADE) {
        x *= f->n;
        i = x >> 16;
        j = i + 1 == f->n ? 0 : i + 1;
        if (type == FADE) mix = x >> 8 & 0xFF;
    }
    blend(dst, f->c[i], f->c[j], mix, level);
}
