/* PS4 (DualShock 4) mode for the NYXI Warrior Lite: the fourth mode, next to Generic, Xbox and Switch. Same
 * protocol as asm/ds4/ds4.c on the Chaos: basic report 0x01, full report 0x11 with motion and CRC-32 once a
 * driver asks, calibration replies, rumble and light bar. For PCs, Steam and Android; PlayStation consoles need
 * Sony's authentication, which this does not have. Own code, no vendor code. */
#ifdef ES01                     /* ECHTPower ES01 1.17 */
#include "../es01/modes.h"
#define SENDBUF   0x11388u      /* A1 + report */
#define SENDLEN   0x10FC0u
#define SENDNOW   0x10FE3u
#define BTN0      0x11630u
#define BTN1      0x11631u
#define BTN2      0x11632u
#define TRIG_L    0x11638u
#define TRIG_R    0x11639u
#define HAT       0x11014u
#define STICKS    0x112D0u
#define IMU       0x117F0u
#define CHARGE    0x11718u
#define RXBUF     0x11518u
#define RUMBLE_S  0x11710u
#define KEYREPORT 0x1171Eu
#define VOLTAGE   R16(0x124E8u)
#define STAMP     (R32(MS) * 375u / 2)      /* 5.33 us units */
/* A pause means a new connection: basic reports again until a driver asks */
static void alive(void)
{
    uint32_t t = R32(MS);
    if (t - V_LAST > 300) V_ACTIVE = V_FULL = 0;
    V_LAST = t;
}
#else
#include "lite.h"

#define SENDBUF   0x113B8u      /* A1 + report */
#define SENDLEN   0x10F84u
#define SENDNOW   0x11010u
#define BTN0      0x1167Cu      /* A B . X Y . L R */
#define BTN1      0x1167Du      /* ZL ZR Minus Plus . L3 R3 */
#define BTN2      0x1167Eu      /* D-pad, Home, Capture */
#define TRIG_L    0x11684u
#define TRIG_R    0x11685u
#define HAT       0x11048u      /* 0..7 = N..NW, else centred */
#define STICKS    0x11300u
#define IMU       0x1187Cu      /* newest sample: accel x y z, gyro x y z (Switch axes) */
#define TICKS     0x11934u      /* 5 ms counter */
#define CHARGE    0x1176Au      /* 2 charging, 4 charged */
#define RXBUF     0x11578u      /* output report, after the A2 byte */
#define RUMBLE_S  0x11760u
#define KEYREPORT 0x11770u      /* extra Generic-mode key report */
#define VOLTAGE   (*(volatile uint16_t *)CFG2.battery)      /* mV */
#define STAMP     (R32(TICKS) * 1875u / 2)                  /* 5.33 us units */
#define alive()
#endif
#define ZMAGIC    0x5A44534Cu

struct zero {                   /* gyro zeroing, as on the Chaos */
    uint32_t magic;
    int16_t bias[3], mn[6], mx[6];
    uint16_t n;
    int32_t sum[3];
};
#define Z ((struct zero *)V_ZERO)

__attribute__((noinline)) void put32(volatile uint8_t *p, uint32_t n)       /* CRC-32 of n bytes, stored at p + n */
{
    uint32_t c = 0xFFFFFFFFu;
    for (; n; n--) {
        c ^= *p++;
        for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & -(c & 1));
    }
    c = ~c;
    for (int i = 0; i < 4; i++, c >>= 8) *p++ = c;
}

static const uint8_t AXES[6] = {0x84, 0x05, 0x83, 0x81, 0x02, 0x80};        /* PS4 axis <- Switch axis, 0x80 = negate */

__attribute__((noinline)) int32_t clip(int32_t v) { return v > 32767 ? 32767 : v < -32768 ? -32768 : v; }

__attribute__((noinline)) void still_check(struct zero *z)
{
    int gs = 0, as = 0;
    z->n = 0;
    for (int i = 0; i < 3; i++) {
        int d = z->mx[i] - z->mn[i], e = z->mx[i + 3] - z->mn[i + 3];
        if (d > gs) gs = d;
        if (e > as) as = e;
    }
    if (gs > 20 || as > 240) return;
    for (int i = 0; i < 3; i++) {
        int32_t avg = z->sum[i] / 128, d = avg - z->bias[i];
        if (avg > 200 || avg < -200) continue;
        if (gs > 10) d = d > 2 ? 2 : d < -2 ? -2 : d;       /* in the hand: small steps only */
        z->bias[i] += d;
    }
}

__attribute__((noinline)) void imu_fill(volatile uint8_t *c)
{
    struct zero *z = Z;
    for (int i = 0; i < 6; i++) {
        int32_t v = S16(IMU + 2 * (AXES[i] & 7));
        if (AXES[i] & 0x80) v = -v;
        if (i >= 3) v *= 2;                                 /* 4096 -> 8192 counts per g */
        v = clip(v);
        if (!z->n || v < z->mn[i]) z->mn[i] = v;
        if (!z->n || v > z->mx[i]) z->mx[i] = v;
        if (i < 3) {
            z->sum[i] = (z->n ? z->sum[i] : 0) + v;
            v = clip(v - z->bias[i]);
        }
        c[12 + 2 * i] = v; c[13 + 2 * i] = v >> 8;
    }
    if (++z->n == 128) still_check(z);
}

/* battery level, and the form of the report */
__attribute__((noinline)) void finish(volatile uint8_t *b)
{
    volatile uint8_t *c = b + 4;
    int32_t lvl = ((int32_t)VOLTAGE - 3400) / 75;    /* 3.40 V .. 4.15 V -> 0..10 */
    lvl = lvl < 0 ? 0 : lvl > 10 ? 10 : lvl;
    if (R32(0x6C) & 1u << 20) lvl = (R8(CHARGE) == 4 ? 11 : lvl) | 0x10;
    c[29] = lvl;
    if (V_FULL) {
        b[36] = 1; b[38] = b[42] = 0x80;                    /* one touch report, no finger down */
        put32(b, 75);
        R16(SENDLEN) = 79;
    } else {
        b[1] = 0x01;
        for (int i = 0; i < 9; i++) b[2 + i] = c[i];
        R16(SENDLEN) = 11;
    }
}

/* In place of the Generic report builder while PS4 mode is in use. Returns 0 if it is not. */
int ps4_report(void)
{
    if (slot_now() != 3) return 0;                          /* only Generic (0) or PS4 (3) get here */
    volatile uint8_t *b = (volatile uint8_t *)SENDBUF, *c = b + 4;
    if (Z->magic != ZMAGIC) {
        for (uint32_t i = 0; i < 8 + sizeof(struct zero); i++) R8(V_BASE + i) = 0;
        Z->magic = ZMAGIC;
    }
    alive();
    for (int i = 0; i < 79; i++) b[i] = 0;
    b[0] = 0xA1; b[1] = 0x11; b[2] = 0xC0;
    for (int i = 0; i < 4; i++) c[i] = R16(STICKS + 2 * i) >> 8;
    uint32_t b0 = R8(BTN0), b1 = R8(BTN1), b2 = R8(BTN2), hat = R8(HAT), l = R8(TRIG_L), r = R8(TRIG_R);
    c[4] = (hat > 7 ? 8 : hat) | (b0 << 1 & 0x10) | (b0 << 5 & 0x60) | (b0 << 3 & 0x80);    /* X: square, A: cross,
                                                                                               B: circle, Y: triangle */
    c[5] = (b0 >> 6 & 3) | (l > 30) << 2 | (r > 30) << 3 | (b1 << 2 & 0x30) | (b1 << 1 & 0xC0);
    c[6] = (b2 >> 4 & 3) | ++V_COUNT << 2;                  /* PS = Home, touchpad = Capture */
    c[7] = l; c[8] = r;
    uint32_t ts = STAMP;
    c[9] = ts; c[10] = ts >> 8;
    imu_fill(c);
    finish(b);
    R8(KEYREPORT) = 0;                                      /* no extra Generic-mode key report */
    R8(SENDNOW) = 1;
    return 1;
}

static const int16_t CAL[7] = {16384, -16384, 1000, 8192, -8192, 0, 0};
static const uint8_t CAL_AT[18] = {5, 5, 5, 0, 0, 0, 1, 1, 1, 2, 2, 3, 4, 3, 4, 3, 4, 5};

/* HID GET_REPORT. slot + 0x0F = reply, + 0x0D = its length. Returns 1 if answered here. */
int ps4_get(volatile uint8_t *slot, volatile uint8_t *req)
{
    uint32_t id = req[1], len;
    volatile uint8_t *o = slot + 0x0F;
    if (slot_now() != 3 || (id != 2 && id != 5 && id != 0xA3)) return 0;
    alive();
    for (int i = 0; i < 50; i++) o[i] = 0;
    o[0] = 0xA3; o[1] = id;
    if (id == 0xA3) {                                       /* firmware info */
        o[37] = o[42] = 1;
        len = 50;
    } else {                                                /* calibration: a driver is there */
        V_FULL = 1;
        for (int i = 0; i < 17; i++) {
            int32_t v = CAL[CAL_AT[i]];
            o[2 + 2 * i] = v; o[3 + 2 * i] = v >> 8;
        }
        len = 38;
        if (id == 5) { put32(o, 38); len = 42; }
    }
    slot[0x0D] = len;
    return 1;
}

/* Output report 0x11: rumble and light bar. Returns 1 if PS4 mode is in use. */
int ps4_output(void)
{
    if (slot_now() != 3) return 0;
    if (R8(RXBUF) != 0x11) return 1;
    V_FULL = 1;
    uint32_t f = R8(RXBUF + 3);
    if (f & 1)
        for (int i = 0; i < 2; i++) {
            uint32_t v = R8(RXBUF + 7 - i);                 /* strong, weak */
#ifdef ES01
            if (v && !R8(0x10FD8u + i)) R8(0x10FD8u + i) = 15;  /* the stock start-up kick */
#else
            if (v && v < 0x32 && !R8(0x1186Au)) {           /* same minimum and start-up kick as stock Xbox mode */
                v = 0x32;
                R8(0x10FECu + i) = 10;
            }
#endif
            R8(RUMBLE_S + i) = v;
        }
    if (f & 2) {
        for (int i = 0; i < 3; i++) V_RGB(i) = R8(RXBUF + 8 + i);
        V_ACTIVE = 1;
    }
    return 1;
}
