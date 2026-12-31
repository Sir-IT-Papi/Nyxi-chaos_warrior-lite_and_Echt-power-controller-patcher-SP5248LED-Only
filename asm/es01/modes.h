/* ECHTPower ES01, firmware 1.17: shared by es01.c, modes.c and ps4.c. Only this version is supported, so its
 * addresses are fixed here; functions of the firmware are symbols the app fills in (nyxitool/es01.py, FUNCS). */
#ifndef MODES_H
#define MODES_H
#include <stdint.h>
#define R8(a)   (*(volatile uint8_t *)(uintptr_t)(a))
#define R16(a)  (*(volatile uint16_t *)(uintptr_t)(a))
#define S16(a)  (*(volatile int16_t *)(uintptr_t)(a))
#define R32(a)  (*(volatile uint32_t *)(uintptr_t)(a))

#define MODE      0x115A0u      /* 1 Generic, 2 Xbox, 6 Switch, 7 phone touch */
#define VARIANT   0x115A1u      /* ours: Generic mode is the PS4 controller. An unused byte between two variables */
#define LATCH     0x115A2u      /* ours, unused byte: slot + 1 of a mode button seen while Home is down */
#define BUTTONS   0x115A4u      /* A 1, B 2, X 8, Y 0x10 */
#define LINK      0x11719u      /* 1 reconnecting, 2 pairing, 3 connected */
#define MS        0x118D4u      /* millisecond counter */

/* PS4 state: in the report buffer (0x11388, 363 bytes), behind the 79 bytes a PS4 report uses. Only Switch mode
 * uses more of it, and never at the same time. */
#define V_BASE    0x11424u
#define V_RGB(i)  R8(V_BASE + (i))
#define V_ACTIVE  R8(V_BASE + 3)        /* a game has set the light bar */
#define V_COUNT   R8(V_BASE + 4)
#define V_FULL    R8(V_BASE + 5)        /* 1 = full report 0x11 (a driver asked for it), 0 = basic report 0x01 */
#define V_ZERO    (V_BASE + 8)          /* gyro zeroing state, 48 bytes */
#define V_LAST    R32(V_BASE + 56)      /* time of the last PS4 report or question */

#define IS_PS4    (R8(MODE) == 1 && R8(VARIANT))

struct modes {                  /* filled in by the app */
    int8_t with[4];             /* slot that sync + A, B, X, Y starts: 0 Generic, 1 Xbox, 2 Switch, 3 PS4; -1 none */
    int8_t alone;               /* slot for sync held alone, -1 none */
    uint8_t flags;              /* M_ below */
    uint8_t pad[2];
};
enum { M_HOME = 1, M_PS4 = 2, M_OURS = 0x80 };
extern const struct modes MODES;
extern const char NAMES[4][32];                         /* Generic, Xbox, Switch, PS4; Generic empty = stock */
#define PS4 (MODES.flags & M_PS4)
int slot_now(void);

struct back {                   /* back buttons, filled in by the app */
    uint8_t on;                 /* bit k: back button k is set */
    uint8_t keys[2][3];         /* what each presses: bytes 0x11630-0x11632 */
    uint8_t pad;
};
extern const struct back BACK;
#endif
