# Status

## Stages

| # | Stage | State |
|---|---|---|
| 1 | Project skeleton: `pyproject.toml`, strict tooling, `scripts/check.sh`, one trivial test, README, `.gitignore` | done |
| 2 | Engine and profile (pure logic, test-first): design.md sections 5–10, 18–20 | done |
| 3 | Hardware probe of both dongles (design.md section 15); device and virtual pad adapters; integration tests with a uinput test source pad | done |
| 4 | TUI, chord wiring, notifications, main loop, profile file, command line (stages 4 and 5 of the first plan) | done |
| 5 | merged into stage 4 | — |
| 6 | Test in SnowRunner (Proton) with both dongles; double input check; README usage and udev section | not started |

## Done

- design.md written from idea.md.
- Environment checked: Python 3.14.10, uv 0.13.10, `evdev` 2.0.0 installs and ships `py.typed`; `notify-send`
  present; `/dev/uinput` and joystick event nodes have `uaccess` ACLs for the session user.

- Plan approved.
- Stage 1: uv project (`uv_build`), `evdev` runtime dependency, mypy strict, ruff, pytest; `scripts/check.sh`
  passes. uv selects Python 3.12 for the project environment.

- Stage 2: `normalize.py`, `controls.py`, `events.py`, `profile.py` (model and parser), `engine.py`.
  82 unit tests; `scripts/check.sh` passes; no type escapes.

- Remote `origin` is `ssh://git@192.168.1.133:30009/EvenMoreH/controller-layout-swapper.git`. `idea.md` is
  not tracked by git.
- Hardware probe of both dongles recorded in design.md section 15.
- Stick swap includes L3 ↔ R3. 84 unit tests pass.

- Stage 3: `evdev_codes.py`, `device.py` (`is_candidate`, `find_pads`, `find_pad`, `PhysicalPad`),
  `virtual_pad.py` (`create_uinput`, `VirtualPad`). 135 unit and 8 integration tests pass. One type
  suppression: `virtual_pad.py`, `UInput` events argument (design.md section 21). `find_pads()` on this
  machine lists `/dev/input/event26` (BIGBIG WON) and `/dev/input/event28` (8BitDo).

- Stage 4: `config.py`, `notify.py`, `app.py` (`Session`), `tui.py`, `__main__.py`. 204 tests pass (unit,
  integration, one end-to-end test in a pseudo-terminal with a uinput test source pad). The stage 1 placeholder
  test `test_entry_point.py` is removed; `tests/devices.py` holds the test source pad and read helpers.

## Next

- Review of stages 4 and 5 with the user; next steps decided then.
- Stage 6: run with both dongles; SnowRunner test; double input check; README game setup section.

## Later

- `SYN_DROPPED` from the physical pad is not handled: events lost in the kernel buffer are not resynced.
- State of the physical pad at open (held buttons, trigger values) is not read; the engine starts at rest.

## Resolved questions

| # | Question | Answer |
|---|---|---|
| Q1 | Turning on a swap that shares a control with an enabled swap | the other swap is turned off |
| Q2 | Rumble pulse on master switch change | none; feedback is notification and TUI |
| Q3 | Physical controls held across a state change | muted until they reach rest |

## Needs hardware

- Stage 6: game test in SnowRunner with each dongle.
