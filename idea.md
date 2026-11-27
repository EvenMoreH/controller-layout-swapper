# Controller Swap Tool: Design Notes (Draft)

## Problem
Some games (e.g., SnowRunner) lack adequate controller remapping. A player who needs a one-handed layout must share the same controller and game session with players who use the default layout. Switching between the two needs to be instant and simple enough for anyone to do.

## Goals
- Simple **input → output swaps** only (no macros, no complex remapping).
- **Per-swap toggles** (e.g., swap sticks, swap bumpers, RT↔RB).
- **Profile master switch**: one action turns the whole profile on or off, falling back to the default controller.
- Switching must work **mid-game** without restarting the game or reconnecting the controller.
- The switch must be usable by a second person with no setup knowledge.

## Non-goals
- Macros, turbo, combos, or sequences
- Keyboard/mouse emulation
- Gyro, per-game auto-switching, cloud sync (possible later)

## Example use case
- **Profile "One-hand (right)":** sticks swapped, LT→RB, LB→RT, with everything needed to drive reachable from the right side.
- **Profile off:** controller behaves normally for the buddy.
- Toggled by a controller chord (e.g., Guide + Back) or a key or button in the UI.

## Existing alternatives (evaluated)
| Tool | Covers | Gap |
|---|---|---|
| Steam Input | All swaps; per-game layouts; *Action Sets* plus a "Change Action Set" binding can act as a profile on/off toggle | Setup is buried in menus; not obvious to a second person; Steam games only (or ones added to Steam) |
| input-remapper | Button swaps with a GUI, system-wide | Weak for stick and analog trigger swaps; no quick in-game toggle |
| InputPlumber | Full routing daemon | YAML/DBus configuration; aimed at handhelds; overkill |

**Note:** Steam Input Action Sets may already meet the core need. Validate before building.

## Proposed architecture
```
Physical pad (evdev, grabbed) → Swap engine → Virtual Xbox pad (uinput) → Game
                                      ↑
                         Profile state (on/off + toggles)
                                      ↑
                     TUI/GUI  ·  controller hotkey chord
```
- **Language:** Python + `python-evdev` for the MVP; Rust (`evdev` crate) if it becomes a daemon.
- **Virtual device:** advertises an Xbox 360 VID/PID (045e:028e) so SDL and Proton map it correctly.
- **Swap engine:** a lookup table rebuilt whenever a toggle changes. Each swap is a pair of event codes, plus conversion rules for analog↔digital.
- **State:** profiles stored as small TOML files; the master switch bypasses the table entirely.

## Swap types to support
| Swap | Kind | Notes |
|---|---|---|
| L stick ↔ R stick | axis ↔ axis | ABS_X/Y ↔ ABS_RX/RY |
| LB ↔ RB | button ↔ button | BTN_TL ↔ BTN_TR |
| LT ↔ RT | axis ↔ axis | ABS_Z ↔ ABS_RZ |
| RT ↔ RB (and similar) | axis ↔ button | Threshold for analog→digital; full/zero for digital→analog. Lossy by nature |
| Face / D-pad swaps | button ↔ button | Optional for the MVP |

## Toggle behavior
- **On toggle:** release all held buttons and center all axes on the virtual pad first. This prevents stuck inputs, such as a throttle held while the switch is flipped.
- **Feedback:** a short rumble pulse (1 = on, 2 = off) and/or a desktop notification, so players know the current state without looking at a screen.
- **Hotkey chord** is consumed by the tool and not forwarded to the game.

## Known risks
- **Double input:** Steam or SDL may read the real pad via hidraw, bypassing the grab. Mitigations: disable Steam Input for the game, `SDL_GAMECONTROLLER_IGNORE_DEVICES=<VID/PID>`, or a udev rule hiding the hidraw node.
- **Permissions:** needs access to `/dev/uinput` and the input devices; requires a udev rule or group membership, not root.
- **Controller modes:** 8BitDo controllers must be in X-input mode so event codes match.
- **Force feedback:** rumble passthrough to the real pad needs extra work.
- **Hotplug:** controller disconnects and reconnects must re-attach automatically.

## MVP scope
1. Detect one controller, grab it, create the virtual pad.
2. Three toggles: sticks, bumpers, RT↔RB.
3. Master on/off via TUI key and controller chord.
4. One saved profile, loaded on start.
5. Input release on every toggle.

## Later
- Multiple profiles and a profile picker
- GUI or tray icon
- Multiple controllers
- systemd user service