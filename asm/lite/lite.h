/* Shared by lite.c and ps4.c. Variables have the same addresses in every known version; functions do not, so
 * they are called through VEC, a table the app fills in (nyxitool/lite.py). The app also places each function
 * in free space of the version at hand (nyxitool/link.py), so nothing here has a fixed address. */
#include <stdint.h>
#define R8(a)   (*(volatile uint8_t *)(uintptr_t)(a))
#define R16(a)  (*(volatile uint16_t *)(uintptr_t)(a))
#define S16(a)  (*(volatile int16_t *)(uintptr_t)(a))
#define R32(a)  (*(volatile uint32_t *)(uintptr_t)(a))

#define MODE      0x115F2u      /* 1 Generic, 2 Xbox, 6 Switch, 7 phone touch */
#define VARIANT   0x11572u      /* Xbox mode: 1 = second profile; with PS4 on, Generic mode: 1 = PS4 */
#define LATCH     0x115F3u      /* ours, unused byte: slot + 1 of a mode button seen while Home is down */
#define LINK      0x1176Bu      /* 1 reconnecting, 2 pairing, 3 connected */
#define CAPTURE   (R8(0x115F6u) & 0x20)
#define ADDR2     0x10C91u      /* byte 2 of the base Bluetooth address */

#define REC   62
#define PAGE1 0x100u            /* the stock host record */
#define TAG   0x60Eu            /* 0xA0 | slot whose record is in page 1 */
/* slots 0-2: page 6 after the stock's last key 0x60D; slot 3: page 7 between 0x702 and 0x7C8 */
#define SLOT(i) ((i) < 3 ? 0x610u + REC * (i) : 0x710u)

typedef void (*rw_fn)(void *buf, uint32_t key, uint32_t len);
/* addresses of the installed firmware version; order known to stubs.S and lite.py */
struct vec {
    rw_fn read, save;               /* settings */
    void (*flush)(void);
    void (*own_addr)(uint8_t *);    /* Bluetooth address of the mode in use */
    void (*macros)(void);           /* macro engine, every 5 ms */
    uint32_t bt_restart, host_check, cap_back, cap_var, palette_back;    /* stubs.S */
};
extern const struct vec VEC;
#define READ   (VEC.read)
#define SAVE   (VEC.save)
#define FLUSH  (VEC.flush)
#define OWN_ADDR (VEC.own_addr)
#define ROM_CRC  ((uint32_t (*)(void *, uint32_t, uint32_t))0x86298u)

/* ---- filled in by the app */
struct cfg {
    uint32_t idle;              /* idle power-off in 5 ms ticks */
    uint8_t dead, full;         /* stick dead zone / full-tilt margin, 0xFF = leave */
    uint8_t back_on;            /* bit 0 M1, bit 1 M2: set by the app */
    uint8_t bright;             /* light: 0-128 of 256 */
    uint8_t back[2][3];         /* buttons each presses (bytes 0x1167C-0x1167E) */
};
extern const struct cfg CFG;
struct fx {
    uint8_t type;               /* effect, see lite.c */
    uint8_t n;                  /* cycle: number of colours */
    uint16_t step;              /* 65536 / length of one round in 5 ms ticks */
    uint8_t c[4][3];
};
extern const struct fx FX[4];                           /* Generic, Xbox, fourth mode, Switch */
struct cfg2 {
    uint8_t btn[4][2];          /* mode button per slot: byte 0-2, bit (0 = none) */
    uint8_t alone;              /* slot for sync held alone, 0xFF = none */
    uint8_t flags;              /* F_ below */
    uint8_t dead, full;         /* round sticks: in 1/256 of the travel */
    uint8_t *battery;           /* u16 variable: battery voltage in mV */
};
extern const struct cfg2 CFG2;
extern const char NAMES[3][32];                         /* Generic, Xbox, fourth mode; empty = stock */
extern const char NAME_SW[32];                          /* Switch */
enum { F_CAPTURE = 1, F_HOME = 2, F_PS4 = 4, F_BAR = 8, F_ROUND = 16, F_GATE = 32, F_LOWBAT = 64 };
int slot_now(void);
#define PS4 (CFG2.flags & F_PS4)

/* PS4 state: in the report buffer (0x113B8, 363 bytes), behind the 79 bytes a PS4 report uses. Only Switch mode
 * uses more of it, and never at the same time. */
#define V_BASE    0x11454u
#define V_RGB(i)  R8(V_BASE + (i))
#define V_ACTIVE  R8(V_BASE + 3)        /* a game has set the light bar */
#define V_COUNT   R8(V_BASE + 4)
#define V_FULL    R8(V_BASE + 5)        /* 1 = full report 0x11 (a driver asked for it), 0 = basic report 0x01 */
#define V_ZERO    (V_BASE + 8)          /* gyro zeroing state, 48 bytes */
