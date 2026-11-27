# Status

## Stages

| # | Stage | State |
|---|---|---|
| 1 | Project skeleton: `pyproject.toml`, strict tooling, `scripts/check.sh`, one trivial test, README, `.gitignore` | waiting for plan approval |
| 2 | Engine and profile (pure logic, test-first): design.md sections 5–10, 18–20 | not started |
| 3 | Hardware probe of both dongles (design.md section 15); device and virtual pad adapters; integration tests with a uinput test source pad | not started |
| 4 | TUI, chord wiring, notifications, main loop | not started |
| 5 | Profile file location, default profile creation, `--profile`, `--device` | not started |
| 6 | Test in SnowRunner (Proton) with both dongles; double input check; README usage and udev section | not started |

## Done

- design.md written from idea.md.
- Environment checked: Python 3.14.10, uv 0.13.10, `evdev` 2.0.0 installs and ships `py.typed`; `notify-send`
  present; `/dev/uinput` and joystick event nodes have `uaccess` ACLs for the session user.

## Next

- Plan approval (design.md sections 18–21).
- Stage 1.

## Open questions

| # | Question | State |
|---|---|---|
| Q1 | Turning on a swap that shares a control with an active swap: (a) refused, the TUI shows a message; (b) the other swap is turned off; (c) the profile parser rejects any shared control between swaps | open |
| Q2 | "No rumble" also covers the rumble pulse on master switch change (feedback = notification + TUI only) | open |
| Q3 | Physical controls held across a state change stay muted until they reach rest (design.md section 7) | open |

## Needs hardware

- Stage 3 probe: both dongles connected one at a time, pad in X-input mode.
