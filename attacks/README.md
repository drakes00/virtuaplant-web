# Attack scripts

Python 3 + [pymodbus](https://pymodbus.readthedocs.io/) scripts that
attack this project's Modbus TCP server (`:502`, unit ID 1) — the
"legitimately attackable target" ARCHITECTURE.md §1 describes. These are
reference scripts validating the new backend's Modbus interface, not an
exhaustive attack suite; see ARCHITECTURE.md §9 ("Existing attack
scripts") for why they differ from the original VirtuaPlant's
`attacks/` and what each replaces.

**Writing your own instead?** See `../REGISTER_MAP.md` — the register
map and control logic on their own, with no design history, everything
you need to write a new attack from scratch in any language.

## Setup

Uses [Poetry](https://python-poetry.org/) for dependency management,
same as the original VirtuaPlant's own `pyproject.toml`:

```
poetry install
```

Run any script with `poetry run python3 <script>.py`, or
`poetry shell` once to drop into the environment for the rest of the
session.

## Tests

`common.py` (the connection helper and register map every script above
imports) has a unit test suite — no running backend needed:

```
poetry run pytest
```

Covers `connect()`/`run_until_interrupted()` against a mocked Modbus
client, plus a check that `common.py`'s register addresses still match
`../backend/src/registers.js` (the two are hand-kept in sync; this is
what catches it if they ever drift). Runs in CI on every push/PR
touching `attacks/**` (`.github/workflows/attacks-tests.yml`), alongside
`docker-build.yml`'s separate live smoke test against a real container.

## Scripts

Run the backend first (`cd ../backend && npm start`), then in another
terminal. If the backend logged a fallback to `:5020` (Linux, running
`npm start` directly rather than via Docker — see the root `README.md`),
pass `--port 5020` to every script below instead of the default `502`.

- **`stop_all.py`** — floods `RUN=0`. Denial of service: the plant
  halts and stays halted. Direct port of the original's `stop_all.py`
  (a legitimate Coil write, no changes needed).
- **`deny_stop.py`** — floods `RUN=1`. Denial of operator control: any
  legitimate Stop command from the HMI gets overridden within one scan
  (~100ms). Replaces the original's `never_stop.py`.
- **`force_coil_lie.py --tag motor|nozzle --value on|off [--verify]`**
  — floods a forced write to `MOTOR` or `NOZZLE`. Replaces the
  original's `move_and_fill.py`/`stop_and_fill.py`, but **does not**
  reproduce their effect: verified (ARCHITECTURE.md §9) that this has
  zero effect on the physical simulation, only a transient (≤100ms)
  false reading for anything polling that Coil directly over Modbus.
  `--verify` reads the Coil back after every write and reports, once
  per second, how often the forced value was still visible over that
  last second (not a running average since the script started).
- **`disrupt_spawn.py --toggle-seconds N [--verify]`** — new attack, no
  original counterpart. Toggles `RUN` on/off every `N` seconds (default
  0.3) instead of holding it at one value. Unlike forcing MOTOR/NOZZLE,
  this has a genuine physical effect: verified with `--verify` that it
  turns a rock-steady ~0.80s interval between bottles reaching the
  station (continuous RUN=1) into an irregular 1.3-4.0s one — the
  conveyor motor simply isn't running for roughly half of every cycle.
  See the script's own docstring for why this *isn't* the "bottles
  bunch up" effect a naive reading of the World Simulation's spawn
  timer might predict.
- **`force_maintenance_overflow.py [--verify]`** — new attack, no
  original counterpart, and the real overflow attack `force_coil_lie.py`
  above documents as impossible with a plain forced write. Stops the
  line (`RUN=0`), then engages `NOZZLE_MAINTENANCE` (ARCHITECTURE.md
  §6.4) before forcing `NOZZLE=1` — that maintenance Coil suspends the
  scan cycle's re-assert for `NOZZLE` specifically, so the forced value
  genuinely sticks this time, and a bottle sitting at the station
  overflows for real. `fillLevel` itself isn't exposed over Modbus;
  `--verify` reports how long `LEVEL` has been stuck true without
  clearing (the protocol-visible proxy) — watch the frontend's World
  View for the actual overflow (the bottle turns red and "drips").
- **`force_maintenance_underfill.py [--verify]`** — new attack, no
  original counterpart. The other maintenance-mode Coil's turn: engages
  `MOTOR_MAINTENANCE` (ARCHITECTURE.md §6.4) and continuously forces
  `MOTOR=1`, overriding the state machine's normal MOTOR=false-while-
  FILLING behavior — so every bottle gets dragged out of the station
  after exactly one scan (~100ms) of filling instead of being held
  still long enough to actually fill. Doesn't touch `RUN` directly — but
  `MOTOR_MAINTENANCE` means `RUN` loses all effect on `MOTOR` for as long
  as this runs, so `RUN` itself still reads correctly while an operator's
  Stop button silently stops doing anything to the belt (Mai, testing
  live, 2026-10-05: confirmed by reading `softPlc.js`'s `tick()` —
  `MOTOR_MAINTENANCE` skips the re-assert line unconditionally, so a
  freshly-computed `MOTOR: false` from `RUN=0` is simply never applied).
  Not perfectly stealthy, then — an operator who actually presses Stop
  and watches the belt would notice — but RUN/the HMI's own displayed
  state never lies, and the degraded product itself is the primary,
  harder-to-notice effect: real-world precedent is Stuxnet's effect on
  Natanz's centrifuges (it degraded the enrichment *grade* while
  replaying fake normal sensor values to operators), which this mirrors
  more closely than the overflow attack does. `--verify` reports bottles
  reaching the station vs. how many ever finish filling (`LEVEL` trips)
  — the gap between the two is bottles silently shipping underfilled.
  Verified end-to-end in `backend/test/worldSim.test.js` (not just
  live): across many simulated bottles, `LEVEL` never trips once.
- **`force_maintenance_freeze.py [--verify]`** — new attack, no original
  counterpart. The third maintenance-mode attack, along an availability
  axis rather than quantity or quality: engages `MOTOR_MAINTENANCE`
  (ARCHITECTURE.md §6.4) and continuously forces `MOTOR=0` — the mirror
  image of `force_maintenance_underfill.py` above. A full bottle the
  state machine would otherwise move away from the station (§6's IDLE
  transition) never moves, and the line behind it never gets a
  replacement either (`worldSim.js` only spawns new bottles while
  `MOTOR` is on), so the whole conveyor freezes solid. Doesn't touch
  `RUN` — same as the other two maintenance-mode attacks, `RUN` keeps
  reading exactly as the operator left it, so this is completely
  invisible to `tamperWarning` (ARCHITECTURE.md §6.2), which only
  watches `RUN` write-rate, not `MOTOR_MAINTENANCE`. Real-world
  precedent: TRITON/TRISIS (2017), which targeted a Safety Instrumented
  System's own automatic corrective action rather than a process
  actuator directly — see the script's docstring for the full parallel,
  including the honest caveat that the frozen bottle itself is plainly
  visible in the frontend, unlike the underfill attack's subtler
  symptom. `--verify` counts `CONTACT` pulses (new bottles reaching the
  station) since the freeze engaged — should stay at 0. Verified
  end-to-end in `backend/test/worldSim.test.js` (not just live): a
  bottle seeded full at the station never moves across many simulated
  ticks, and no replacement ever spawns behind it.
- **`recon.py`** — new script, no original counterpart, and the only
  one here that's read-only: sends zero writes. Polls every register
  in a tight loop and logs a timestamped line whenever any value
  changes. Demonstrates the step that usually precedes an active
  attack in a real ICS intrusion — silent eavesdropping. Since Modbus
  TCP has no authentication, anyone who can reach `:502` can watch the
  entire process rhythm (RUN/STOP cycles, bottles filling, sensor
  timing) without the plant or its operator ever knowing.

All eight take `--host`/`--port` (default `127.0.0.1:502`) and stop
with Ctrl+C.

## Utilities (not attacks)

- **`reset_maintenance.py`** — clears `MOTOR_MAINTENANCE`/
  `NOZZLE_MAINTENANCE` so a demo can move straight on to the next attack
  without restarting the backend. Nothing auto-clears those Coils once a
  maintenance-mode attack sets them (ARCHITECTURE.md §6.4, deliberate),
  and the HMI has no button for it either (`Hmi.jsx` only ever sends
  `RUN`) — so this is a raw Modbus write, technically no different from
  what an attacker could do with the same access. It is **not** a model
  of legitimate incident recovery; see the "still open" item about
  extending mbaps' role-based write restriction to the maintenance
  Coils for what that would actually look like. Only `stop_all.py`,
  `deny_stop.py`, `force_coil_lie.py`, and `disrupt_spawn.py` need no
  equivalent: none of them touch a `_MAINTENANCE` Coil, so the scan
  cycle's own re-assert (or just pressing Run/Stop on the HMI) clears
  their effect the moment the script stops, by design.

- **`mbaps_demo.py`** — not an attack on `:502` at all. Compares a
  `deny_stop.py`-style `RUN=1` write against the opt-in, mutually-TLS
  MODBUS/TCP Security endpoint on `:802`
  (`../backend/src/secureModbusServer.js`, off by default —
  `MODBUS_SECURITY_ENABLED=true`) in three identities: no client
  certificate, a read-only `Viewer` certificate, and a read+write
  `Operator` certificate. Needs `../backend/certs/generate-certs.sh` run
  first. See `ARCHITECTURE.md` §6.3 for what this protection is (and
  isn't). **Testing against the Docker container instead of `npm
  start`?** Run `generate-certs.sh` *before* `docker build` (the
  Dockerfile copies `backend/certs/` at build time, not run time) and
  start the container with `-e MODBUS_SECURITY_ENABLED=true -p
  802:802` — see root `README.md`'s Docker section. Skip either step
  and this script (and `deny_stop_authenticated.py` below) fail to
  connect to `:802` at all, since the server never started listening.
- **`deny_stop_authenticated.py`** — the other half of that point.
  Floods `RUN=1` against `:802` using a genuine `Operator` certificate
  (not a missing/read-only one), continuously rather than once. Every
  write is accepted — mbaps authenticates identity, not rate — so this
  is only caught by `tamperWarning` (ARCHITECTURE.md §6.2), which
  watches RUN write frequency regardless of which port or identity it
  came in on. Watch the HMI while this runs to see the warning banner
  fire.

## Running the mbaps comparison exercise with more than one person

`generate-certs.sh` produces a throwaway CA (`ca.key`/`ca.crt`) plus one
cert/key pair per role (`operator.*`, `viewer.*`). For a single person
testing on their own machine, running the script once and using the
files it produces is enough.

For a class/group exercise — letting several people connect their own
Modbus clients to `:802` — only the two **client** cert/key pairs
(`operator.crt`+`operator.key`, `viewer.crt`+`viewer.key`) should be
handed out. Don't hand out `ca.key`: it's the private signing key, and
whoever holds it can mint a certificate with any `OU` (role) they like,
which defeats the point of the Operator/Viewer distinction being
demonstrated. Keep `ca.key` with whoever runs the exercise, and
distribute only the already-issued client cert/key pairs.

All of `certs/*.key`/`certs/*.crt` are gitignored (see CLAUDE.md), so
cloning this repo alone does not hand anyone a working certificate —
they must receive the generated files out-of-band, or run
`generate-certs.sh` themselves against a CA someone shares with them.

## Why not the original's `LEVEL`/`CONTACT` spoofing?

The original 3 of 4 scripts wrote directly to `LEVEL`/`CONTACT`
(Discrete Inputs). That's not a Modbus attack that works against a
standards-compliant server — there is no Modbus write function code
that targets a Discrete Input at all (05/15 write Coils, 06/16 write
Holding Registers only). It only worked in the original because its
server backed every register type with the same shared memory block.
This backend implements Coils/Discrete Inputs correctly (CLAUDE.md
constraint #1/#2), so that class of attack has no equivalent here — see
ARCHITECTURE.md §9 for the full writeup and the decision record.
