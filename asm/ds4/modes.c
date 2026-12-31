/* Switch modes without pairing again (NYXI Chaos tool). Built with ds4.c; see pack.py.
 *
 * Each mode has its own Bluetooth address (byte 2, low two bits: Generic 0, Xbox 2, Switch as
 * built; 0x1001193C), and every paired-host record (settings 0x100 + 62 * i, 4 records) carries a
 * CRC over the host's address and the controller's own address. When the mode changes, the stock
 * start-up check (0x10040EE4) finds the records do not match the new address and erases all four:
 * every mode change means pairing again.
 *
 * Here every mode change keeps the hosts: the outgoing mode's most recent host goes to settings
 * page 6 (unused by the firmware), the incoming mode's last host comes back to page 1, still valid
 * because it was made with that mode's address. The active mode keeps up to 4 hosts as before.
 * Page 6: four records of 62 bytes, one per address class (0-3); byte 7 = MARK when one is kept.
 *
 * swap_hook (stubs.S) runs this in the stock mode change at 0x1001644E, after the link was
 * stopped (0x1003B0F8) and before the Bluetooth stack restarts and checks the records. The
 * "Capture held: reconnect instead of pairing" part is cap_changed / cap_same in stubs.S. */
#include <stdint.h>

#define R8(a)  (*(volatile uint8_t *)(uintptr_t)(a))

#define MODE       0x112B4u     /* mode just chosen */
#define MODE_PREV  0x10FCBu     /* mode the Bluetooth identity was built for */
#define ONE_ADDR   0x11049u     /* nonzero: the same address in every mode */
#define BASE_ADDR2 0x10C55u     /* byte 2 of the base Bluetooth address */

#define REC   62
#define PAGE1 0x100u
#define PAGE6 0x600u
#define MARK  0x5A

typedef void (*rw_fn)(void *buf, uint32_t key, uint32_t len);
#define SETTINGS_READ  ((rw_fn)0x1001239Eu)
#define SETTINGS_SAVE  ((rw_fn)0x1001239Au)
#define CALL(a)        (((void (*)(void))(uintptr_t)(a))())

/* which address a mode uses: the same rule as 0x1001193C */
__attribute__((noinline))
static uint32_t addr_class(uint32_t m)
{
    if (R8(ONE_ADDR) || m == 6) return R8(BASE_ADDR2) & 3;
    return m == 2 ? 2 : 0;
}

__attribute__((noinline))
static void fill_ff(uint8_t *p)
{
    for (int i = 0; i < REC; i++) p[i] = 0xFF;
}

/* one settings read (save = 0) or write (save = 1) */
__attribute__((noinline))
static void cm(void *buf, uint32_t key, int save)
{
    (save ? SETTINGS_SAVE : SETTINGS_READ)(buf, key, REC);
}

/* page 1's most recent host into buf: its slot, or -1 */
__attribute__((noinline))
static int top(uint8_t *buf)
{
    for (int i = 0; i < 4; i++) {
        cm(buf, PAGE1 + REC * i, 0);
        if (buf[6] == 0) return i;
    }
    return -1;
}

/* Make page 1 fit the current mode's address: if its most recent host was made with another address
 * (the CRC at 0x3C covers the host's and our own), page 1 gets this mode's kept host, or nothing.
 * Runs at every start of the Bluetooth stack (start_hook, just before the stock check that erases
 * page 1), so a mode change that never connected is undone at the next power-on (2.1). */
void restore(void)
{
    uint8_t buf[REC], ids[12];
    if (top(buf) >= 0) {
        for (int i = 0; i < 6; i++) ids[i] = buf[i];
        ((void (*)(uint8_t *))0x1001193Cu)(ids + 6);
        uint32_t crc = ((uint32_t (*)(void *, uint32_t, uint32_t))0x86298u)(ids, 12, 0xFFFF);
        if ((crc & 0xFF) == buf[0x3C] && (crc >> 8 & 0xFF) == buf[0x3D]) return;
    }
    cm(buf, PAGE6 + REC * addr_class(R8(MODE)), 0);
    if (buf[7] != MARK || buf[6] != 0) fill_ff(buf);
    else buf[7] = 0;                                /* back in slot 0 of page 1, rank 0 */
    for (int i = 0; i < 4; i++) {
        cm(buf, PAGE1 + REC * i, 1);
        fill_ff(buf);
    }
    CALL(0x10019CAEu);                              /* write the settings to flash */
}

/* Called with the link stopped, before the stack restarts in the new mode: keep the outgoing
 * mode's most recent host, bring the incoming mode's back. */
void swap_now(void)
{
    uint32_t co = addr_class(R8(MODE_PREV));
    if (co == addr_class(R8(MODE))) return;         /* same address: the records stay valid */
    uint8_t buf[REC];
    if (top(buf) >= 0) {
        buf[7] = MARK;
        cm(buf, PAGE6 + REC * co, 1);
    }
    restore();
}

/* ------------------------------------------------------------------ D-pad device profiles (2.0)
 * A profile is a saved pairing: a copy of the host record made when that host paired, tagged with
 * the profile (D-pad up/down/left/right = 0-3) and the address class it was made in. Six slots of
 * 62 bytes: settings 0x530/0x56E/0x5AC (page 5, free after 0x52C) and 0x708/0x746/0x784 (page 7,
 * free after 0x704). In a slot, byte 6 = save counter, byte 7 = 0x40 | profile << 2 | class.
 *
 *   sync + D-pad + mode button             pair; the host that connects is saved to that profile
 *   Capture + D-pad + mode button + sync   put that profile's host first in page 1, reconnect;
 *                                          no saved host for it in this mode: pair (and save) instead
 *   Capture + mode button + sync           reconnect to this mode's last host; none: pair instead
 * route() runs from cap_same (stubs.S) when the mode was chosen; prof_tick() every 5 ms from
 * ds4_led(), and saves the new host once the pairing has connected. */
#define BTNS   0x112BAu         /* remapped buttons, byte 2: D-pad down 1 up 2 right 4 left 8, Capture 0x20 */
#define LINK   0x1135Du         /* 3 = connected */
#define PEND   0x56F7Cu         /* 0x80: refresh profiles after this pairing; 0x90 | p: also save to p */
#define PENDX  0x56F7Du         /* ~PEND: RAM is not cleared at power-on */
#define CFLAGS 0x100110A0u      /* CFG.flags (ds4.c): bit 2 = profiles on */
#define TAG    0x40
#define STATE  0x11239u         /* pairing state: 2 Home woke it, 3 reconnect, 4 reconnecting after waking up, 5 pair */

__attribute__((noinline))
static uint32_t pkey(int i)
{
    return i < 3 ? 0x530u + REC * i : 0x708u + REC * (i - 3);
}

__attribute__((noinline))
static int same_host(const uint8_t *a, const uint8_t *b)
{
    for (int i = 0; i < 6; i++)
        if (a[i] != b[i]) return 0;
    return 1;
}

__attribute__((noinline))
static void set_pend(uint32_t v)
{
    R8(PEND) = v;
    R8(PENDX) = ~v;
}

/* The profile slot for tag `want`: the one holding it, else a free one, else the oldest. Byte 6
 * of a used slot is a save counter; *next = the newest counter + 1. */
__attribute__((noinline))
static int pick(uint32_t want, uint32_t *next)
{
    uint8_t buf[REC];
    int sel = 0;
    uint32_t best = 0, top_n = 0;
    for (int i = 0; i < 6; i++) {
        cm(buf, pkey(i), 0);
        uint32_t t = buf[7], n = buf[6], s;
        if (t == want) s = 0x300;
        else if ((t & 0xF0) != TAG) s = 0x200;
        else { s = 0x100 - n; if (n >= top_n) top_n = n + 1; }
        if (s > best) { best = s; sel = i; }
    }
    *next = top_n;
    return sel;
}

/* rec (a host record made in this mode's class) becomes page 1's most recent host: it replaces the
 * same host if page 1 has it (keeping page 1's key, which a later pairing may have changed), else an
 * empty slot, else the oldest; every record that was newer than the one replaced ages by one. */
__attribute__((noinline))
static void make_first(uint8_t *rec)
{
    uint8_t buf[REC];
    int t = 0;
    uint32_t tr = 0;
    for (int i = 0; i < 4; i++) {
        cm(buf, PAGE1 + REC * i, 0);
        uint32_t r = buf[6] > 3 ? 4 : buf[6];
        if (same_host(buf, rec)) {
            t = i; tr = r;
            for (int j = 8; j < REC; j++) rec[j] = buf[j];
            break;
        }
        if (r >= tr) { tr = r; t = i; }
    }
    for (int i = 0; i < 4; i++) {
        cm(buf, PAGE1 + REC * i, 0);
        if (i != t && buf[6] < tr) { buf[6]++; cm(buf, PAGE1 + REC * i, 1); }
    }
    rec[6] = 0;
    rec[7] = t;
    cm(rec, PAGE1 + REC * t, 1);
}

__attribute__((noinline))
static uint32_t ptag(uint32_t p)
{
    return TAG | (p & 3) << 2 | addr_class(R8(MODE));
}

/* returns 3 = reconnect (stubs.S sets it up), anything else = pair as the firmware does */
int route(void)
{
    uint32_t b = R8(BTNS), d = b & 0x0F, n;
    int p = -1, r = R8(STATE);
    if (r == 3) goto out;                           /* chosen with Home: reconnect */
    if (R8(CFLAGS) & 4)
        for (int i = 0; i < 4; i++)
            if (d == (0x04080102u >> (8 * i) & 0xFF)) p = i;   /* up, down, left, right */
    uint8_t rec[REC];
    if (b & 0x20) {
        if (p < 0) {
            if (top(rec) >= 0) r = 3;
        } else {
            cm(rec, pkey(pick(ptag(p), &n)), 0);
            if (rec[7] == ptag(p)) { make_first(rec); CALL(0x10019CAEu); r = 3; }
        }
    }
out:
    set_pend(r == 5 && p >= 0 ? 0x90 | p : 0);
    return r;
}

/* ------------------------------------------------------------------ Home + a mode button (2.7)
 * With the controller off, or on but only reconnecting to its last host (any key wakes it and starts that): Home
 * pressed together with a mode button goes to that mode and reconnects to its last host. home_hook, latch_hook
 * and release_hook (stubs.S) call these from the power-key handler. The buttons are those of sync: the table the app
 * writes for asm/power_on_modes.S. */
#define MODE_TABLE 0x1000F1B4u  /* (byte, bit, mode) x n, bit 0 = end */
#define LATCH      0x56F7Eu     /* mode of a button seen while Home is down */

__attribute__((noinline))
static uint32_t held_mode(void)
{
    for (const volatile uint8_t *t = (const volatile uint8_t *)MODE_TABLE; t[1]; t += 3)
        if (R8(0x112B8u + t[0]) & t[1]) return t[2];
    return 0;
}

/* every 5 ms while Home is down, n = how long: the button need not be held any more when Home is let go */
void latch(uint32_t n)
{
    uint32_t m = held_mode();
    if (m || n == 1) R8(LATCH) = m;
}

/* Home let go: 1 = MODE is set to another mode that has a host, 0 = go on as the firmware does. Minus is left to the
 * firmware's calibration combination. */
int home_pick(void)
{
    uint8_t rec[REC];
    uint32_t m = held_mode(), c;
    int busy = R8(LINK) == 1;
    if (!m) m = R8(LATCH);
    R8(LATCH) = 0;
    if (!m || R8(0x112B9u) & 4 || (busy && m == R8(MODE))) return 0;
    c = addr_class(m);
    if (c == addr_class(R8(MODE))) {
        if (top(rec) < 0) return 0;
    } else {
        cm(rec, PAGE6 + REC * c, 0);
        if (rec[7] != MARK || rec[6]) return 0;
    }
    if (busy) R8(LINK) = 0;
    R8(MODE) = m;
    R8(STATE) = 3;
    return 1;
}

/* once a pairing for profile p has connected: save the host to p's slot for this mode */
void prof_tick(void)
{
    uint32_t v = R8(PEND), n;
    if ((v & 0xF0) != 0x90 || R8(PENDX) != (uint8_t)~v || R8(LINK) != 3) return;
    set_pend(0);
    uint8_t rec[REC];
    if (top(rec) < 0) return;
    int sel = pick(ptag(v), &n);
    rec[6] = n;
    rec[7] = ptag(v);
    cm(rec, pkey(sel), 1);
    CALL(0x10019CAEu);
}

/* ------------------------------------------------------------------ back buttons (2.0)
 * Called (in place of 0x100150D4, the macro recorder) from the 5 ms input tick at RAM 0x54C58,
 * after the button remap and before the macro player 0x10015662. A back button the app has set
 * is taken out of the back-button bits (so neither the recorder nor the player sees it, and the
 * generic report's extra-key bits drop it) and the buttons in its mask are pressed instead.
 * Mask bytes = the firmware's button bytes 0x112EC-0x112EE; all zero = the back button does nothing. */
struct back {
    uint8_t on;                 /* bit k: back button k set by the app */
    uint8_t keys;               /* their bits in KEYS */
    uint8_t dead, full;         /* round sticks: dead zone and outer margin, in 1/256 of the travel */
    uint8_t mask[4][3];
};
__attribute__((section(".cfg.back"), used)) const volatile struct back BACK = {0};

#define BACKBITS 0x1121Cu
#define KEYS     0x112F6u       /* extra-key bits of the generic report (back k -> 8, 0x10, 4, 2) */

void back_hook(void)
{
    uint32_t b = R8(BACKBITS), on = BACK.on;
    R8(BACKBITS) = b & ~on;
    R8(KEYS) &= ~BACK.keys;
    b &= on;
    if (b) R8(0x11432u) = 1;                    /* counts as use (idle power-off) */
    for (int k = 0; k < 4; k++)
        if (b >> k & 1)
            for (int j = 0; j < 3; j++) R8(0x112ECu + j) |= BACK.mask[k][j];
    CALL(0x100150D4u);
}


/* ------------------------------------------------------------------ round sticks (2.5)
 * Called (in place of 0x10016A2E, the stock round dead zone) from the button and stick scan at RAM 0x51116.
 * The stock firmware adds the outer margin per axis (0x50CC8) and cuts each axis off separately, so the
 * corners stick out of the circle. The app sets that margin to 0; here dead zone and full tilt go by the
 * distance from the centre, never outside the circle. 0x10016A04 is the firmware's integer square root. */
#define R16(a)   (*(volatile uint16_t *)(uintptr_t)(a))
#define AXIS     0x1106Cu       /* 4 x u16, centre 0x8000 */
#define AXIS8    0x112F0u       /* the same, high bytes */

void round_sticks(void)
{
    for (int i = 0; i < 4; i += 2) {
        int v[2], r = 0, t = 0;
        for (int k = 0; k < 2; k++) {
            v[k] = (R16(AXIS + 2 * (i + k)) - 0x8000) >> 1;
            r += v[k] * v[k];
        }
        r = ((int (*)(int))0x10016A04u)(r);
        if (r > BACK.dead * 64) {
            t = (r - BACK.dead * 64) * 256 / (256 - BACK.dead - BACK.full);
            if (t > 0x3FFF) t = 0x3FFF;
        }
        for (int k = 0; k < 2; k++) {
            uint32_t w = (r ? v[k] * t / r : 0) * 2 + 0x8000;
            R16(AXIS + 2 * (i + k)) = w;
            R8(AXIS8 + i + k) = w >> 8;
        }
    }
}

/* Bluetooth name in Switch mode, written by the app; the stock code at 0x10011928 is pointed here */
__attribute__((section(".rodata.switch_name"), used, aligned(1))) const volatile char SWITCH_NAME[32] = {0};
