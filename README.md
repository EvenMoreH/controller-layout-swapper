# Controller Layout Swapper

A Linux tool that reads a physical gamepad, applies input swaps (for example left stick ↔ right stick, or a
trigger ↔ a bumper), and sends the result to a virtual Xbox 360 pad that games use. The swaps are turned on and
off while the game runs, so one controller can be shared between a player using a swapped layout and a player
using the default layout.

## Requirements

- Linux with evdev and uinput
- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- Read access to the controller's `/dev/input/event*` node and read/write access to `/dev/uinput`

## Development

Install the environment:

```sh
uv sync
```

Run the format check, lint, strict type check and tests:

```sh
scripts/check.sh
```

The integration tests in `tests/integration` create uinput devices: a test source pad and a virtual Xbox 360
pad. They need read/write access to `/dev/uinput`. While they run, both devices are visible to other programs.
