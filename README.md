# NYXI Chaos Tool

Unofficial tool for the **NYXI Chaos** (SP5248LED), **ECHTPower Wireless Pro**, **ECHTPower ES01** and
**NYXI Warrior Lite** (SP04-LV) controllers. It builds a customised firmware update from the official updater that you download
yourself, then flashes it. **No vendor firmware is included in this repository.**

> Status: every firmware change is tested in an emulator of the chip, and the packages pass every integrity check.
> **Used on real controllers:** backup, flashing and recovery on a Chaos (from Linux), most options on a Warrior Lite, and
> backup, flashing, one device per mode, PS4 mode and "Stay connected on USB" on an ES01. **Only run in the emulator so far**
> (new in 2.7): Home with a mode button on the Chaos, the Warrior Lite's low-battery warning, and the ES01's back buttons and
> "rapid-fire off"; also the GameCube gate shape, and the Chaos's round sticks and Switch/PS4 names. The Windows steps are
> tested against a simulated controller only.

### What is in the files

- **A saved build** (`.exe` if you opened an updater, `.bin` if you opened a backup) holds the vendor's firmware, your chosen
  settings, any Bluetooth names you typed, and the time of the build. It does not hold the controller's Bluetooth address, its
  paired devices, or your user, computer or folder names. The tests check this.
- **A backup** holds everything in the controller, including its Bluetooth address and the keys of paired devices. Keep it, and do
  not share it. Anyone with the same controller can make their own with this app. Before it restores a backup from another controller, the app stops and asks.
- **A saved log** shows only the last two bytes of a Bluetooth address, and your own folder as `~`.
- Builds and backups contain the vendor's firmware, so do not upload them to this project.

The NYXI NP01 is not supported. It exists with two different chips.

## What you can change

| Area | Options |
| --- | --- |
| Modes | Which mode you get when pairing with the sync button alone (held 3 s), or with sync plus any of A, B, X, Y, L, R, the D-pad or Minus (several buttons can share a mode) |
| Switch modes without pairing again | Each mode keeps its own paired devices (the mode in use up to 4, the others their last one); sync + Capture + a mode button switches to that mode and reconnects to its last device. See [Switching modes](#switching-modes-without-pairing-again) |
| Reconnect with Home | With the option above: from off, press Home together with a mode button, in any order: that mode and its last device. This also works while it is already reconnecting. Home alone still goes to the last device. Minus + Home + A or B stays the original motion calibration |
| D-pad device profiles | Advanced, on top of the option above: up to 6 saved pairings, each a D-pad direction plus a mode, for a controller shared between people or computers. See [D-pad device profiles](#d-pad-device-profiles) |
| Back buttons | Each of the 4 back buttons: stock (KeyLinker mappings and macros), off, or a fixed button (macros and recording are then off for it) |
| PS4 controller | On the Modes and names page: every button set to Generic (DInput) starts the controller as a DualShock 4 "Wireless Controller" instead, for PCs, Steam and Android: PlayStation icons, gyro, rumble, battery, and games can colour the ring like a light bar. See [PS4 controller mode](#ps4-controller-mode) |
| Names | A Bluetooth name for each mode (Generic or PS4, Xbox, Switch), each with its own tick box. Switch and PS4 keep the stock name unless ticked; a real Switch console may not accept another name (untested) |
| Sticks | Round output (the stock firmware cuts each direction off separately), dead zone of 12, 8, 4, 2 or 0 % and full tilt at 80, 90, 95 or 98 % of the travel. Or stock, with KeyLinker's settings |
| Ring lights | The 8 preset colours (Turbo + L3/R3 steps through them) and the 4-LED mixed preset |
| Custom presets and effects | Any of the 8 presets can have its own colours on each of the 4 LEDs and one of 13 effects. See [Ring effects](#ring-effects) |
| Profile colours | Ring colour per mode (per LED) while pairing or reconnecting; fast, slow or solid; optionally also while connected or on USB |
| Player lights | Battery level on the 4 player lights while connected, with adjustable thresholds for 4, 3 and 2 lights |
| Low-battery warning | Below about 10 % the ring pulses red for 1.5 s every 10 s, in every mode (not while charging) |
| Charging | NYXI's original charger setting for the Chaos battery |
| Motion | Run the motion sensor at 208 Hz instead of 52 Hz for smoother gyro aiming |
| PS4 light bar and report rate | How the ring shows a game's light bar colour; 200 Hz or 100 Hz reports for Bluetooth links that lag with full-size reports |
| Idle power-off | Change when a connected but unused controller turns off: 5 (stock), 10, 15, 30, 60 minutes or never |
| Fix: Xbox-mode rumble | On by default: the stock firmware ignored the standard motor bits of the Xbox rumble report, so rumble from the Linux driver never arrived |
| Stay connected on USB (off by default; confirmed on an ES01) | In wired Xbox mode the stock firmware restarts USB after about 90 ms if no program reads the controller. On Linux that looks like endless connecting and disconnecting. This stops the restart. The app finds the place by its shape in your firmware and runs that piece of code before and after the change; if the result is not right, the option is refused |
| Fix: rapid-fire off | Optionally turn off rapid-fire, so Turbo + a button does nothing (Turbo + L3/R3 light controls and Turbo recovery still work) |
| Switch mode (every build) | Nintendo's button positions (A right, B bottom; the stock firmware swapped them) and full-range stick calibration answered the way PC drivers read it (the stock firmware's made sticks hit full early, about 15 % "stick error" in testers) |
| Version | The version number KeyLinker shows |

Example: a purple-and-blue ring. Set presets 3 and 4 to purple and presets 6 and 1 to blue,
flash, then press Turbo + L3 until the mixed preset (9th press) appears.

## Quick start

Select your controller at the top left: each one shows its own pages (NYXI Chaos and ECHTPower Pro share
theirs; the Warrior Lite and the ES01 have their own). Opening a firmware selects its controller for you. The app
opens on **Get started** and walks through it:

1. **Recovery mode.** Turn the controller off, hold L3 and plug it in (update mode), then
   **Start recovery mode**. The controller restarts in recovery mode by itself.
2. **Back up.** **Back up and restart firmware** saves a full backup of your controller, makes
   it start normally again and opens the backup in the app, with the settings already in it.
3. **Settings, then build and flash.** Change what you like, put the controller in update mode
   again and **Build and flash**.

Each build is saved next to the app (same folder) and becomes the loaded firmware, so its settings
stay in the app. On start, the app offers to open the newest backup or build it finds there.
The version number can stay the same between builds: every build carries its own build stamp,
so the controller always accepts it. Every step works on Linux and Windows.

## Back up your own firmware (no download)

**Recovery and backup** in the app (Linux and Windows):

1. Turn the controller off, hold L3 and plug it in (update mode). **Start recovery mode** sends a
   9 KB update generated by the app. The controller writes a small recovery routine in place of
   its 4 KB startup area and restarts in the chip's built-in recovery mode. The firmware and
   settings are not touched; the controller keeps its own Bluetooth address.
2. **Back up and restart firmware** reads the whole flash twice, saves it only if both reads
   match, then writes a new startup area built from your own firmware (firmware table, model,
   version, settings block), with this project's startup routine. The controller starts as
   before, and holding Turbo while plugging in reaches recovery mode from then on.

This works from a factory controller without any firmware file: it was tested end to end on a
NYXI Chaos set up exactly like a factory unit (original NYXI 1.00 firmware, vendor startup code,
no second firmware). The vendor's original 4 KB startup area is the only thing replaced.
Command-line version: `recovery-mode.py enter --complete`, then `dump FILE --rebuild`.

After the backup, the app uses it as the firmware to build from: set your options, **Build and
flash** (controller in update mode). **Open firmware…** also opens a backup later. Every block of
the firmware in the backup is checked first. A damaged or cut-off backup can't be repaired from
itself (what is missing exists only on the controller), so the app asks for a new one instead.
A backup of firmware built by this tool is turned back into stock 1.05 before the new build, and
the settings in it (preset colours and LEDs, profile colours, power-on buttons, names, battery
meter, Turbo recovery) are loaded into the app, with the version set one higher.

Supported to build from, without downloading anything:

* **NYXI Chaos with its original firmware (1.00).** It differs from ECHTPower 1.05 in one charger setting, the
  product and version numbers, and addresses that moved by 2-4 bytes. `nyxitool/convert.py` recalculates those on
  your computer; the result must be byte for byte ECHTPower 1.05 (SHA-256) or it is not used. NYXI's charger
  setting is kept. A later NYXI version that differs in nothing else is converted the same way.
* **ECHTPower 1.05** and anything built from it with this tool.
* **Warrior Lite 1.69 and 1.71**, and builds made from them.

### Untested versions (experimental)

Off by default: **Get started > Allow patching untested versions**. It works only from a backup of your own
controller. The app searches the firmware for every place it would change and offers only what it is sure of:

* **Chaos / ECHTPower** (`nyxitool/trial.py`): an option is offered if every block it changes, and every firmware
  function its code calls, is identical to 1.05 after conversion.
* **Warrior Lite** (`nyxitool/lite.py`, `find_build`): each place, function and variable is found by a fingerprint
  that ignores addresses, and must match exactly one spot.

The first build then only adds recovery mode. Flash it, check that the controller starts and that recovery mode
opens with the button held, tick the box on **Build and flash**, and build again with your options. The search
can tell that a place is right, not that an option works well on that version. If something is wrong, restore your
backup from recovery mode.

> NYXI Chaos and ECHTPower changes are built on ECHTPower firmware 1.05. Warrior Lite changes are built and tested
> on NYXI firmware 1.69 and 1.71. Patching any other version is experimental: some options may be missing or may
> not work. Always make a backup first. Use at your own risk.

### Turbo recovery mode (optional)

"Turbo recovery mode" under Modes and names > Other replaces the vendor's startup code in the
built update with this project's own (`asm/recovery_startup.c`). It starts the firmware the same
way (checked side by side with the vendor's in an emulator of the chip's ROM, and run on a real
NYXI Chaos), but holding Turbo while plugging in the controller starts recovery mode instead. It
stays through every update built with the option on.

## PS4 controller mode

Tick "PS4 controller in place of Generic (DInput)" on the Modes and names page. Generic mode then stops
being a generic gamepad and speaks the DualShock 4 Bluetooth protocol
instead (Sony vendor 054C, product 05C4, report 0x11 with a CRC-32 check, calibration feature reports 0x02,
0x05 and 0xA3). Switch and Xbox modes do not change.

* **Buttons:** the Switch face layout maps by position: bottom = Cross, right = Circle, left = Square,
  top = Triangle. Minus = Share, Plus = Options, Home = PS, Capture = touchpad click. ZL/ZR are reported
  as fully pressed or released, because the triggers are digital.
* **Gyro:** the controller's motion sensor is reported in DualShock 4 units and axes, at 200 Hz.
  Every gyro reads slightly off zero at rest, and the error changes as it warms up; a Switch removes
  it with the controller's factory data, but PC drivers do not, which shows up as slow drift. So the
  firmware zeroes the gyro itself: whenever the controller lies still for about a second it measures
  and removes the offset. Held still in the hand it corrects only in small steps, so a slow, steady
  turn is never mistaken for drift. If you see drift, put the controller down for a second.
  (The three limits it uses are bytes 9-11 of the PS4 settings in `asm/ds4/ds4.c`; byte 9 = 0
  turns it off.)
* **Light bar:** when a game or Steam sets the light bar colour, the ring shows it: at your ring
  brightness, at a fixed full/half/quarter brightness, or not at all ("PS4 light bar from games" on
  the New features / fixes page). Rumble works too.
* **Basic and full reports:** like a real DualShock 4, the controller starts each connection with
  the basic report (sticks, buttons, triggers) that Windows, browsers and simple games read, and
  switches to the full report (gyro, battery, light bar) as soon as a DS4 driver such as Steam,
  DS4Windows or the Linux driver asks for it. Browser testers therefore stop seeing it once Steam
  has taken it over, which is also true of a real DS4.
* **Where it works:** Windows (Steam, DS4Windows, games with PlayStation support), Linux (the `hid-playstation`
  driver), Android and macOS. **Not PlayStation consoles:** a PS4 or PS5 checks every controller with Sony's
  own cryptographic authentication, which this tool does not and will not imitate.
* **After flashing**, remove the old Generic-mode pairing on the PC and pair again, because the device now
  has a different identity. A custom Generic-mode name is replaced by "Wireless Controller", which some
  drivers look for.

The source is in `asm/ds4/` (C plus small assembly hooks). `asm/verify_sources.py` rebuilds it and checks
that the bytes match what the app writes.

## Switching modes without pairing again

Every mode has its own Bluetooth address, so a PC sees Xbox, Switch and Generic/PS4 mode as three
different controllers, each with its own driver. The stock firmware ties its paired devices to the
address they were paired with, and when the mode changes it finds they no longer match and forgets
all of them: every mode change means pairing again.

With "Switch modes without pairing again" (New features / fixes), a mode change puts the outgoing mode's
most recent device aside (settings page 6, unused by the stock firmware) and brings back the
incoming mode's, which is still valid because it was paired with that mode's address. The mode in
use keeps up to 4 devices, as before.

* **Sync + a mode button**: pair in that mode (as stock), without forgetting the other modes.
* **Sync + Capture + a mode button**: switch to that mode and reconnect to the last device it was
  paired with. If that mode has no device yet, it pairs instead. The new mode is only saved once a
  device connects, so a reconnect that fails (device off or out of range) leaves the controller in its
  old mode: the next press of Home reconnects as before. (In 1.9 the new mode was saved at once, so
  pressing many buttons with sync could leave the controller trying to reach the wrong device.)

Changed in 2.1: if a switch to another mode never connected and the controller was then turned off, 2.0
left the old mode's saved device aside, and the next switch could overwrite it with an empty entry. Now the
device is brought back when Bluetooth starts, and an empty entry is never stored. Rebuild and flash to get it.

The code is `asm/ds4/modes.c` plus four small patches in the stock mode change; the tests run
NYXI's own pairing-record check in an emulator after every switch.

## Ring effects

On the Lights page, tick "Custom" for a preset to give each of its 4 LEDs its own colour, then pick an
effect (Edit… opens a window with every setting and a large live preview):

| Effect | What it does | Colours it uses |
| --- | --- | --- |
| Static | each LED its own colour | colour 1 |
| Colour cycle | each LED steps through its own 1-4 colours, all in step (for example LEDs 1-2 purple/blue, LEDs 3-4 red/green); optional smooth fade | colours 1-4 |
| Rainbow puke | every LED wanders through the whole spectrum at its own speed and direction | none |
| Rainbow | the whole ring through the spectrum | none |
| Rainbow spin | a rainbow turning round the ring | none |
| Breathe, Strobe, Heartbeat | colour 1 fading in and out, flashing, or beating twice then resting | colour 1 |
| Spin | the four colours move round the ring; optional smooth fade | colour 1 |
| Twinkle | white sparkles over colour 1 | colour 1 |
| Fire | colour 1 flickering like a candle | colour 1 |
| Comet | a bright head with a fading tail running round the ring | colour 1 |
| Confetti | a new random colour on every LED each step; optional smooth fade | none |

Every effect has five speeds and follows the ring's brightness (Turbo + L3/R3) and breathing. The
firmware animates only while the ring shows that preset: pairing blinks, mode colours, the battery
display, a game's PS4 light bar and the low-battery warning all still show as before and take
priority. All 8 presets can be custom at once: their settings take a fixed 320 bytes, and only the
preset on show is animated.

The effects are in `asm/ds4/fx.c`. `nyxitool/ringfx.py` is an exact Python copy, used for the app's
previews; the tests run the real firmware code in an emulator and check every byte against it.

## D-pad device profiles

For a controller shared between people or computers. It needs "Switch modes without pairing again" and
adds to it: up to **6 saved pairings**, each one a D-pad direction (up, down, left, right) together with
a mode. Holding the sync button works as before; the D-pad is added to the combination, and the
mode button still chooses the mode.

* **Pair and save** (from off): sync + D-pad direction + mode button. For example, your PC in Xbox mode
  as Up, your brother's PC in Generic mode as Down, his PC in Switch mode as Down too.
* **Reconnect** (from off): hold Capture + D-pad direction + mode button, then press sync. The saved
  device becomes the controller's most recent one and the controller reconnects to it.
* A direction with nothing saved for that mode pairs and saves instead.
* When all 6 are used, saving a new one replaces the oldest.
* Without the D-pad, everything works as with "Switch modes without pairing again".
* If you pair the same device again later without the D-pad, its newest key is used.
* With profiles on, the D-pad cannot also be a mode button on Modes and names (the build refuses).

Saved pairings live in settings that the stock firmware does not use (page 5 after `0x52C` and page 7
after `0x704`); the code is in `asm/ds4/modes.c` (`route`, `prof_tick`).

## Back buttons

New features / fixes > Back buttons. For each of the 4 back buttons:

* **Stock**: whatever KeyLinker or on-controller recording set (a mapping or a macro).
* **Off**: the back button does nothing.
* **A button** (A, B, X, Y, L, R, ZL, ZR, Minus, Plus, stick clicks, D-pad, Home, Capture): the back
  button presses it, in every mode. Macros and recording are then off for that back button. Your
  KeyLinker setup is not erased: choose Stock again and it comes back.

The firmware numbers the back buttons 1 to 4; to find out which is which, set each one to a
different button and press them in a controller tester.

## NYXI Warrior Lite

The GameCube-style NYXI Warrior Lite (KeyLinker shows SP04-LV). Every option works on **1.69 and 1.71**: build from
a backup of your controller, or open NYXI's `NYXI_Warrior` SP-04 V1.71 updater. 1.71 is recommended, because it
brings NYXI's own changes, such as reworked Bluetooth timing.
Other versions: see [Untested versions](#untested-versions-experimental). The Turbo button is the one with the
gear icon. Select **NYXI Warrior Lite** at the top left to see its tabs: Modes and
names, Fixes and shortcuts, Sticks and buttons, Light and power.

| Option | What it does |
| --- | --- |
| Fix Xbox-mode rumble (on) | The same stock bug as on the Chaos: standard rumble commands were ignored |
| Stay connected on USB (off by default; confirmed on an ES01) | In wired Xbox mode the stock firmware restarts USB after about 90 ms if no program reads the controller. On Linux that looks like endless connecting and disconnecting. This stops the restart. The app finds the place by its shape in your firmware and runs that piece of code before and after the change; if the result is not right, the option is refused |
| One device per mode (on) | Stock remembers one device in total. Now Generic, Xbox, the second Xbox profile (or PS4) and Switch each keep their own. A mode is saved only once something connects |
| Mode buttons | Which button + sync pairs each mode (default A, X, Y and B for Switch), or off. Sync alone for 3 s can be Switch (default), another mode or off |
| Reconnect | From off, press Home together with a mode button, in any order: the controller reconnects to that mode's device (default). This also works while it is already reconnecting to the last device, which any button starts when it wakes the controller. Or sync + Capture + the mode button as in 2.2, both, or off. Home alone still returns to the last device, and holding it 5 s still turns the controller off |
| Bluetooth names | One per mode, each with its own tick box: "NYXI Warrior Lite (Generic)", "(Xbox)" and "(Xbox 2)", or your own (up to 31 characters). Switch ("Pro Controller") and PS4 ("Wireless Controller") keep the stock name unless ticked, because a real Switch console may look for it (untested). PCs and phones recognised a renamed controller as before. Remove the controller from the device and pair again to see a new name |
| Build version | The number the controller reports in update mode (default 1.90; NYXI's own are 1.69 and 1.71). KeyLinker may still show NYXI's number |
| PS4 mode (off by default) | A DualShock 4 in place of the second Xbox profile: PlayStation icons, gyro, analog triggers, rumble, battery level, and games can colour the main light. For PCs, Steam and Android; PlayStation consoles do not accept it. Pair it as a new device |
| Stick shape: GameCube gate | For the octagonal ring with 8 notches: between the notches the stick stops at 92 % of its travel. This counts the whole edge as 100 % and leaves the notches where they are |
| Stick shape: round (on) | Stock 1.71 stretches the circle to a square, which stick testers show as about 15 % error; stock 1.69 cuts each direction off separately. Round keeps the direction and stops at the circle. On Linux, Xbox and Generic mode still show about 7 % in a tester: the kernel adds a dead zone of 1/16 of the range to such controllers, and 7.0 % is exactly what that gives for a perfect circle |
| Stick dead zone | Stock ignores the first 17-21 % of the travel; choose 8, 4, 2 or 0 % |
| Stick full tilt | Stock reports 100 % at about 80 % of the travel (1.71) or 60 % (1.69); choose 90, 95 or 98 % |
| M1 / M2 | Stock (KeyLinker, macros), off, or a fixed button |
| Switch buttons by position | Off by default: stock already sends the letter printed on the button |
| Rapid-fire off | Turbo + a button does nothing |
| Main light | Per mode: one colour, breathe, colour cycle in steps or fading (2-4 colours), rainbow, strobe, heartbeat or candle, at five speeds and 5, 15, 30 or 50 % brightness (stock: green, blue, magenta, white at 5 %). Pairing and reconnecting still blink, in colour 1 |
| Low-battery warning (off) | Below about 10 % (3.50 V) the main light pulses red for 1.5 s every 10 s, in every mode, not while plugged in. The stock firmware shows nothing |
| Idle power-off | 5 (stock), 10, 15, 30, 60 minutes or never |
| Recovery button (on) | From off, hold the gear button while plugging in to reach recovery mode. Confirmed on a real Lite. In 2.2.1 and 2.3.0, holding a mode button while switching on with sync could start recovery mode by mistake; fixed in 2.4.0 |

**First flash of a Lite.** Make a backup. Build with the recovery button on and PS4 mode off, and flash it. Check that the
controller starts, and that holding the gear button while plugging in reaches recovery mode. Then add options.

The Lite's Turbo button is on another pin than the Chaos's, and the Chaos pin is the Lite's charging signal. The
app therefore has separate startup code for it and refuses to mix them (`asm/recovery_startup.c`, `-DLITE`). The
Lite's first backup writes startup code without a button check; Turbo recovery comes with the first build.

## ECHTPower ES01

Works on firmware **1.17**, from a backup of your own controller; ECHTPower offers no updater to download for it.
Select **ECHTPower ES01** at the top left.

| Option | What it does |
| --- | --- |
| One device per mode (on) | The stock firmware remembers one device in total. With this, Generic, Xbox, Switch and PS4 each keep their own |
| Reconnect with Home (on) | With the controller off, press Home together with a mode button, in any order: that mode and its last device. This also works while it is already reconnecting to the last device, which any button starts when it wakes the controller (original behaviour). Home alone still goes to the last device used |
| Mode buttons | Which mode sync + X, Y, A or B, and sync alone (2 seconds), start. A and B need "one device per mode". Choosing a mode that is in use swaps the two. In the stock firmware, holding sync too long after choosing with a button ends in Switch mode; with this it does not |
| PS4 mode (off) | A DualShock 4 as a fourth mode: PlayStation icons, gyro, rumble, battery, and games can colour the stick lights. For PCs, Steam and Android; PlayStation consoles do not accept it. Pair it as a new device |
| Bluetooth names | One for each mode, with its own tick box |
| Round sticks (on) | The stock firmware stretches the circle by a quarter: about 12 % error in a tester. Round brings it to 0 % (Linux adds about 7 % of its own in Xbox and Generic mode) |
| Fit to each stick (on) | The stock firmware expects a fixed travel; a stick that gets less far on one side never reaches the edge there. This starts from a smaller range, so the real travel of each stick is learned once you turn it round the edge |
| Dead zone, full tilt | Dead zone 0, 2, 4, 8 % or stock; full tilt at 80, 90, 95 % of the travel or stock |
| Fix Xbox-mode rumble (on) | The same stock bug as on the Chaos |
| Stay connected on USB (off) | Stops the USB restart after about 90 ms without a reader |
| Smoother motion (off) | Motion sensor at 208 Hz instead of 52 Hz |
| Back buttons | Each of the 2: stock (KeyLinker mappings and macros), off, or a fixed button |
| Rapid-fire off | Turbo + a button does nothing, and saved rapid-fire buttons are not restored |
| Stick lights | The stock lights and their buttons stay. The 8 colour steps can have other colours, or your own colour on each of the 6 LEDs with one of 13 effects, at 5 speeds. Extra: a colour for each mode while pairing, and a low-battery pulse |
| Idle power-off | 5 (stock), 10, 15, 30, 60 minutes or never |
| Recovery button (on) | From off, hold Turbo (the light button works too) while plugging in to reach recovery mode, after the first build is flashed. |

Not available on the ES01: D-pad device profiles. PS4 mode, one device per mode, back buttons and custom light steps share the
free space of the firmware: all 8 steps fit with everything on, up to 7 of them as a colour cycle with four colours. The app says
so if a build does not fit.
If red shows as green, change **LED colour order** on the Stick lights page.

**Keep the first backup safe, in more than one place.** No official ES01 firmware can be downloaded, so your
backup is the only copy. It also holds your controller's Bluetooth keys: do not share it.

## Appearance

19 themes (14 dark, one of them with high contrast, and 5 light) under **Appearance**. "?" shows an explanation; the switch
on the same page shows all of them at once.

## Get the official updater

Download the ECHTPower Wireless Pro Controller firmware updater (version 1.05) from ECHTPower.
For the Warrior Lite, download NYXI's own Warrior SP-04 updater (version 1.71). The ES01 has none: use a backup.
The tool checks that it is exactly that build, unmodified, before it changes anything.

## Run it

Portable, nothing to install:

- Linux: download `NYXI_Chaos_Tool`, mark it executable (file properties, or
  `chmod +x NYXI_Chaos_Tool`), then double-click it.
- Windows: download `NYXI_Chaos_Tool.exe` and double-click it. Windows may warn that the
  program is from an unknown publisher (it is not code-signed): choose "More info" > "Run anyway".

What works where:

| | Linux | Windows |
| --- | --- | --- |
| Build firmware from the official updater .exe | yes | yes |
| Build firmware from your own backup | yes | yes |
| Flash | built in (asks for your password) | built in (the app runs as administrator) |
| Recovery mode, backup, repair, restore | yes | yes (new in 2.0) |

On Windows the program asks for administrator rights when it starts: sending the controller's
update commands needs them, as the official updater does. Started from source without them, the app
shows a **Restart as administrator** button.

From source: `python nyxi-tool.py` (Python 3.9 or later with Tk; nothing else to install).
`bash install-linux.sh` adds it to the app menu on any distribution with Python 3.9+ and Tk; it
tells you the install command for your package manager (pacman, apt, dnf, zypper, xbps, apk,
emerge) if something is missing. On image-based systems (Fedora Silverblue, SteamOS and the like)
use the portable program instead: it needs nothing installed apart from polkit (`pkexec`), which
desktops already have. The portable program runs its USB steps with its own Python, so the
system's Python does not matter.

1. **Open firmware…** (bottom left): pick the official updater .exe, or a backup.
2. Check the selected controller at the top left and set the options.
3. **Build and flash > Build firmware**. The log shows every change and every check.
4. Put the controller in update mode: turn it off, unplug it, hold L3, plug it in.
5. **Flash built firmware**.

The "No such device" message at the very end of flashing is normal: the controller restarts as
soon as it has the last block. The tool then watches USB and tells you whether the new firmware
started. **Confirm installed version** reads the version back (needs one replug holding L3).

Headless: `python -m nyxitool build UPDATER.exe OUT.exe --config settings.json`.

## If something goes wrong

If the controller cannot start its firmware (for example after an update was cut off), it appears
as a USB drive called "Generic Bootloader". That recovery loader is built into the chip and cannot
be erased, so the controller can always be repaired from it (Backup and recovery page, Linux and
Windows):

- **Repair from my latest backup** (or **Repair from a backup…**): writes the firmware and startup
  area from your backup, sector by sector with a check after each, and keeps the controller's
  current settings and pairings. A copy of the flash as it was is saved first. A backup taken in
  recovery mode is fine too: the app makes the startup area for its firmware. A backup from another
  controller is refused. On the command line:
  `sudo python3 recovery_mode.py repair --backup BACKUP.bin` (add `--everything` to also put the
  backup's settings back).
- **Restore a full backup** rewrites the whole flash exactly as in the backup, including the
  startup area it was taken with.

The app notices when a controller is plugged in in recovery mode and points to Repair.

## Building the app

- Portable Linux program: `bash build-linux-portable.sh` (PyInstaller).
- Portable Windows .exe: `build-windows.bat` (PyInstaller; asks for administrator rights at start).
- AppImage: `bash build-appimage.sh` (python-appimage).
- On GitHub: see below.
- Self-tests: `python -m unittest discover -s tests -t .`. Set `NYXI_UPDATER=/path/to/updater.exe`
  (ECHTPower 1.05), `NYXI_WARRIOR_UPDATER=...` (Warrior 1.71), `NYXI_WARRIOR_169=...` (a 1.69 backup or its
  extracted code), `NYXI_ES01=...` (a 1.17 backup) and `NYXI_CHAOS_100=...` (extracted code of NYXI's 1.00) to also run the tests that need firmware.

### Let GitHub build the Windows and Linux programs

`.github/workflows/build.yml` does this by itself once the source is in a GitHub repository.

1. Put the **contents** of this folder at the top of the repository, on the `main` (or `master`) branch. The hidden `.github`
   folder must be included; without it GitHub builds nothing.
2. Open the **Actions** tab. Each push starts a build. To start one by hand: *build*, *Run workflow*.
3. When it is green, open it and download `NYXI_Chaos_Tool-windows` under *Artifacts*.
4. For a public download page, push a tag: `git tag v2.7.0 && git push origin v2.7.0`. GitHub then makes a release
   with both programs.

Never add firmware, updaters or backups to the repository. `.gitignore` leaves out `.exe` and `.bin` files when you
use git, but not when you upload files in the browser. A backup also holds your controller's Bluetooth keys.

## Firmware map

`docs/FIRMWARE_MAP.md` explains what the controller firmware contains and how it works
(tasks, timing, input, modes, settings, back-button slots, Bluetooth), the problems found, and
what could be changed next. `docs/firmware-functions.csv` lists every function with its
subsystem, and `tools/firmware-map` re-creates the analysis in Ghidra from your own firmware
(`nyxi-tool extract-code SOURCE app.bin --split`).

## How the USB steps stay safe

- Every write to the chip in recovery mode is erase, write, read back; a sector that does not
  read back correctly is rewritten (up to 3 times). Reads and writes are retried after a USB
  hiccup, but never after the controller was unplugged.
- Backups are read until two reads agree, and saved in one step: an older backup with the same
  name is replaced only once the new one is complete.
- A restore writes the firmware first and the two startup slots last.
- While flashing, the update drive is opened exclusively; if the desktop mounted it, it is
  unmounted first. If the cable is pulled before the last block, the current firmware is
  untouched: the controller only switches over after the whole update checks out.
- The administrator-rights helpers run from a new private folder each time (Linux, from source);
  the portable program runs them itself; on Windows they run inside the app, sending the same
  commands through `IOCTL_SCSI_PASS_THROUGH_DIRECT` (`nyxitool/helpers/winstor.py`).
- Repair saves the flash as it was before writing, refuses a backup from another controller, and
  writes the startup slots last.

## Notes

- Unofficial and not affiliated with NYXI, ECHTPower or KeyLinker. Flashing can fail; you use
  this at your own risk.
- Interface theme: [Sun Valley ttk theme](https://github.com/rdbende/Sun-Valley-ttk-theme) (MIT).
- Recovery helper protocol and loader: [kagaimiq/bluetrum-tools](https://github.com/kagaimiq/bluetrum-tools)
  (MIT License, (c) 2024 Andrey Grigoryev), patched for the EPIC chip.
- Your own code is MIT licensed (see LICENSE).
