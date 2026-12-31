/* Stick lights of the ECHTPower ES01 (firmware 1.17). Own code, no vendor code.
 *
 * The firmware has two rings of three RGB LEDs. Every 5 ms it fills LED (18 bytes) from the colour step, breathing or
 * rainbow chosen on the controller, then handles "lights off" and low battery, and sends the bytes. light() runs in
 * between: it leaves the buffer alone (the original light) or replaces it. So every original light, menu and key
 * combination keeps working, and so does turning the lights off.
 *
 * No state is kept: each effect is a function of the time, so no RAM is needed and the app's preview is exact. */
#include "modes.h"
#define LED     0x1157Cu        /* 6 LEDs x 3 bytes, in the order they are sent: left ring, right ring */
#define USB     0x1100Du        /* 4 = running on USB */
#define TEST    0x112ABu        /* factory test */
#define MENU    0x10FE6u        /* bit 7 colour menu open, bit 6 rainbow, bit 5 breathing, bit 4 steady, bit 1 on */
#define COLOUR  0x10C04u        /* number of the colour shown (0-9) */
#define BREATH  0x11012u        /* breathing: brightness */
#define BATTERY 0x124E8u        /* mV */

enum { STATIC, CYCLE, PUKE, RAINBOW, SPIN_RAINBOW, BREATHE, STROBE, SPIN, TWINKLE, FIRE, HEARTBEAT, COMET, CONFETTI };
struct preset {
    uint8_t effect;
    uint8_t flags;              /* bits 0-1: colours per LED - 1; bit 2: fade between steps */
    uint16_t period;            /* ms: one step, or one whole round */
    uint8_t c[4][6][3];         /* colour, LED, bytes as sent */
};
enum { F_PROFILE = 1, F_CONNECTED = 2, F_USB = 4, F_LOWBAT = 8, F_RGB = 16, F_BAR = 32 };
struct lights {
    const struct preset *p[8];  /* 0 = original colour */
    uint8_t number[10];         /* colour number -> step 0-7, or 0xFF */
    uint8_t flags, bright;      /* bright: 0-255 */
    uint8_t blink[2];           /* reconnecting, pairing: 0 solid, n toggle every 2^n ms, 0x80 | n fade */
    uint8_t mode[4][6][3];      /* Generic, Xbox, Switch, PS4 */
    uint8_t pad[2];
};
extern const struct lights LIGHTS;

/* 0-255, the same for the same k: takes the place of random numbers */
__attribute__((noinline)) uint32_t noise(uint32_t k)
{
    k = k * 40503u + 12345u;
    k ^= k >> 7;
    return k * 2654435u >> 11 & 0xFF;
}

__attribute__((noinline)) void put(uint8_t *o, const uint8_t *a, const uint8_t *b, uint32_t f)
{
    for (int j = 0; j < 3; j++) o[j] = (a[j] * (256 - f) + b[j] * f) >> 8;
}

__attribute__((noinline)) void level(uint8_t *o, uint32_t l)
{
    for (int j = 0; j < 3; j++) o[j] = o[j] * l / 255;
}

/* full colour for hue 0-1535: red, yellow, green, cyan, blue, magenta */
__attribute__((noinline)) void hue(uint8_t *o, uint32_t h)
{
    uint8_t rgb[3];
    for (uint32_t j = 0; j < 3; j++) {
        uint32_t x = (h + 1536 * 2 - 512 * j) % 1536;
        rgb[j] = x < 256 || x >= 1280 ? 255 : x < 512 ? 511 - x : x < 1024 ? 0 : x - 1024;
    }
    int g = LIGHTS.flags & F_RGB ? 1 : 0;           /* the LEDs take green first; rgb is there in case some do not */
    o[g] = rgb[1];
    o[1 - g] = rgb[0];
    o[2] = rgb[2];
}

/* effects that make their own colours: two hues and how far between them, per LED */
__attribute__((noinline)) void hues(uint8_t *o, uint32_t e, uint32_t l, uint32_t t, uint32_t P, uint32_t fade)
{
    uint8_t a[3], b[3];
    uint32_t s = t / P, f = t % P * 256 / P, k = l * 977;
    if (e == PUKE) {                                /* wanders to the next hue without a stop, each LED on its own */
        uint32_t h = noise(s + k) * 6, g = noise(s + 1 + k) * 6;
        hue(o, (h * (256 - f) + g * f) >> 8);
        return;
    }
    hue(a, noise(s + k) * 6);                       /* confetti: jump, or hold and fade */
    hue(b, noise(s + 1 + k) * 6);
    put(o, a, b, fade && f >= 128 ? (f - 128) * 2 : 0);
}

/* brightness 0-255 of the effects that keep the LED's own colour */
__attribute__((noinline)) uint32_t wave(uint32_t e, uint32_t l, uint32_t t, uint32_t P)
{
    uint32_t ph = t % P, f = ph * 256 / P;
    if (e == BREATHE) {
        uint32_t x = f < 128 ? f * 2 : (255 - f) * 2;
        return x * x / 254;
    }
    if (e == STROBE) return ph < P / 5 ? 255 : 0;
    if (e == HEARTBEAT) {
        uint32_t d = f & 63, peak = f < 128 && d < 48 ? (d < 24 ? d : 48 - d) * 8 : 0;
        return 40 + (f < 64 ? peak : peak * 3 / 4);
    }
    if (e == COMET) {                               /* one bright head per ring, with a tail */
        uint32_t behind = (f * 3 + 768 - 256 * (l % 3)) % 768;
        return behind < 512 ? 255 - behind / 2 : behind - 512;
    }
    if (e == FIRE) {
        uint32_t s = ph * 8 / P + t / P * 8, g = ph * 8 % P * 256 / P, k = l * 977;
        return 70 + ((noise(s + k) * (256 - g) + noise(s + 1 + k) * g) * 185 >> 16);
    }
    return 255;
}

static const uint8_t white[3] = {255, 255, 255};

/* effects that go from one of the user's colours to another: colour cycle, spin, twinkle */
__attribute__((noinline)) void steps(uint8_t *o, const struct preset *p, uint32_t l, uint32_t t)
{
    uint32_t e = p->effect, P = p->period, n = (p->flags & 3) + 1u, s = t / P, f = t % P * 256 / P;
    const uint8_t *a = p->c[0][l], *b = a;
    f = p->flags & 4 && f >= 128 ? (f - 128) * 2 : 0;
    if (e == CYCLE) { a = p->c[s % n][l]; b = p->c[(s + 1) % n][l]; }
    if (e == SPIN) {                                /* the colours of each ring move round it */
        uint32_t r = l < 3 ? 0 : 3;
        a = p->c[0][r + (l + s) % 3];
        b = p->c[0][r + (l + s + 1) % 3];
    }
    if (e == TWINKLE) {                             /* a white flash per round, each LED at its own moment */
        uint32_t age = t % P - noise(s + l * 977) * (P - 120) / 256;
        b = white;
        f = age < 120 ? (120 - age) * 2 : 0;        /* before the flash, age is a huge number */
    }
    put(o, a, b, f);
}

__attribute__((noinline)) void draw(uint8_t *o, const struct preset *p, uint32_t t)
{
    uint32_t e = p->effect, P = p->period;
    for (uint32_t l = 0; l < 6; l++, o += 3) {
        if (e == PUKE || e == CONFETTI) hues(o, e, l, t, P, p->flags & 4);
        else if (e == RAINBOW || e == SPIN_RAINBOW) hue(o, t % P * 1536 / P + (e == SPIN_RAINBOW ? 512 * (l % 3) : 0));
        else {
            steps(o, p, l, t);
            level(o, wave(e, l, t, P));
        }
    }
}

__attribute__((noinline)) uint32_t blink(uint32_t style, uint32_t t)
{
    uint32_t n = style & 15;
    if (!style) return 255;
    if (!(style & 0x80)) return t >> n & 1 ? 0 : 255;
    t = (t >> n) & 511;
    return t < 256 ? t : 511 - t;
}

__attribute__((noinline)) void all_to(uint8_t *o, uint32_t l)
{
    for (int i = 0; i < 6; i++) level(o + 3 * i, l);
}

/* low battery warning, or the colours of the mode in use. Returns 1 if it filled the buffer. */
__attribute__((noinline)) int special(uint8_t *o, uint32_t t, int usb)
{
    uint32_t m = R8(MODE), link = R8(LINK), f = LIGHTS.flags, mv = R16(BATTERY), l = LIGHTS.bright;
    int slot = m == 1 ? (R8(VARIANT) ? 3 : 0) : m == 2 ? 1 : m == 6 ? 2 : -1;
    if (f & F_LOWBAT && mv > 2000 && mv < 3500 && !(R32(0x6C) >> 20 & 1) && t % 10240 < 1536) {
        for (int i = 0; i < 18; i++) o[i] = i % 3 == (f & F_RGB ? 0 : 1) ? blink(0x81, t) : 0;
        return 1;
    }
    if (!(f & F_PROFILE) || slot < 0) return 0;
    if (link == 3 || usb) {
        if (!(f & (usb ? F_USB : F_CONNECTED))) return 0;
    } else {
        if (link - 1u > 1) return 0;
        l = l * blink(LIGHTS.blink[link - 1], t) / 255;
    }
    for (int i = 0; i < 18; i++) o[i] = LIGHTS.mode[slot][0][i];
    all_to(o, l);
    return 1;
}

/* PS4 mode: the colour a game gives the light bar, on both rings. Returns 1 if it filled the buffer. */
__attribute__((noinline)) int bar(void)
{
    uint8_t *o = (uint8_t *)LED;
    if (R8(TEST) || R8(MENU) & 0x80 || !IS_PS4 || R8(LINK) != 3 || !(LIGHTS.flags & F_BAR) || !V_ACTIVE) return 0;
    int g = LIGHTS.flags & F_RGB ? 1 : 0;
    for (int i = 0; i < 6; i++, o += 3) {
        o[g] = V_RGB(1) * LIGHTS.bright / 255;
        o[1 - g] = V_RGB(0) * LIGHTS.bright / 255;
        o[2] = V_RGB(2) * LIGHTS.bright / 255;
    }
    return 1;
}

void light(void)
{
    uint8_t *o = (uint8_t *)LED;
    uint32_t t = R32(MS), menu = R8(MENU), c = R8(COLOUR);
    if (R8(TEST) || menu & 0x80 || bar() || special(o, t, R8(USB) == 4)) return;
    if (menu & 0x40 || c > 9) return;
    uint32_t k = LIGHTS.number[c];
    if (k > 7 || !LIGHTS.p[k]) return;
    draw(o, LIGHTS.p[k], t);
    all_to(o, menu & 0x20 ? LIGHTS.bright * R8(BREATH) / 255 : LIGHTS.bright);
}
