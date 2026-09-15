# CLAUDE.md

This file gives Claude Code context for working in this repository. Read
`ARCHITECTURE.md` first for the full system design — this file is about
conventions and constraints for actually writing the code, not a design
document in its own right.

## Project summary

A web-based reimplementation of [VirtuaPlant](https://github.com/drakes00/virtuaplant),
an ICS/SCADA teaching simulator (bottle-filling plant). Backend in Node.js
(Soft-PLC + physics simulation + Modbus TCP server + WebSocket server),
frontend in React (World View + HMI). Full design: `ARCHITECTURE.md`.

This is **not** a faithful port of the original Python code — the
supervisor (Maxime Puys, LIMOS/UCA) explicitly said the original
architecture is poorly designed and invited a full redesign. Don't feel
bound to mirror the original's file/class structure; do stay faithful to
the physical process being simulated (a bottle-filling line with a
conveyor, fill nozzle, and two sensors) and to the Modbus register
semantics in `ARCHITECTURE.md` §4.

## Tech stack

- Backend: Node.js
- Frontend: React
- Modbus TCP server: `modbus-serial` (`ServerTCP` class) — see
  `ARCHITECTURE.md` §3.3 for why this library was chosen
- Physics engine: decided (2026-09-10) — hand-rolled 1D motion, no
  library. `matter.js` was the earlier candidate; not needed because the
  actual simulation is bottles moving in a straight line with no
  rotation/gravity/multi-body collision. See `ARCHITECTURE.md` §3.2/§3.2.1
  and `backend/src/worldSim.js`.
- Containerization: Docker, single container for the whole backend

## Non-negotiable constraints

These come from the project's actual purpose (a genuinely attackable ICS
teaching target) and from the supervisor's explicit instructions — don't
"simplify past" them even if they seem like odd choices for a normal web
app:

1. **The plain Modbus TCP server on port 502 must be a real,
   standards-compliant Modbus TCP server, reachable from outside the
   Docker container, and must stay exactly as unprotected as real Modbus
   TCP is** — no auth, no encryption, no watering it down. This is the
   actual attack surface the project exists to provide; it is not
   optional. This does **not** forbid a *separate, additional, opt-in*
   protected endpoint alongside it — `secureModbusServer.js` (mbaps,
   ARCHITECTURE.md §6.3) is exactly that, added 2026-09-14 after Mai
   confirmed directly with the supervisor that building a protected
   variant for comparison is welcome. The constraint is about :502 never
   changing, not about a second port never existing.
2. **Keep DI and CO semantically distinct**, even though every value here
   is boolean and it would be technically possible to cram everything into
   one register type the way the original codebase did. Sensors
   (`LEVEL`, `CONTACT`) are Discrete Inputs (read-only); commands/outputs
   (`RUN`, `MOTOR`, `NOZZLE`) are Coils (read-write). See
   `ARCHITECTURE.md` §4 for the full map.
3. **Control logic lives only in the Soft-PLC module**, implemented as the
   explicit state machine in `ARCHITECTURE.md` §6 — not scattered into the
   physics/rendering code the way the original did it.
4. **Keep the implementation compact.** The target deployment is a small
   single-board computer (e.g. Raspberry Pi). Prefer lighter dependencies
   and simpler designs over more "complete" but heavier ones when there's
   a real tradeoff — this applies across the stack (Docker image size,
   physics engine choice, general dependency footprint), not just the
   state machine.
5. **World Simulation state is authoritative on the backend.** The
   frontend only renders what it's told; never move simulation or control
   logic into frontend code, even for convenience.
6. **`MOTOR`/`NOZZLE` stay ordinary writable Coils, not read-only.** Don't
   "fix" this into a read-only register out of a instinct that computed
   values shouldn't be externally writable — the forceability is
   deliberate (see `ARCHITECTURE.md` §6.1). What keeps the simulation
   correct is the Soft-PLC's scan loop unconditionally re-asserting the
   computed value every tick, not blocking the write.

## Register map (do not invent your own addressing without updating `ARCHITECTURE.md`)

| Tag | Type | Address |
|---|---|---|
| `RUN` | Coil | 0 |
| `MOTOR` | Coil | 1 |
| `NOZZLE` | Coil | 2 |
| `LEVEL` | Discrete Input | 0 |
| `CONTACT` | Discrete Input | 1 |

Unit ID: `1` (fixed).

## State machine (do not add states without a real reason — see `ARCHITECTURE.md` §6)

`STOPPED` (RUN=0) → `IDLE` (RUN=1, CONTACT=0 or LEVEL=1) → `FILLING`
(RUN=1, CONTACT=1, LEVEL=0) → back to `IDLE` or `STOPPED`.

Runs on a fixed 100ms (10Hz) scan cycle, not just on register-write
events — see `ARCHITECTURE.md` §6.1 for the exact per-tick order and why
that matters for the attack surface. Implemented in `backend/src/softPlc.js`.

## Repository layout

```
Dockerfile             — multi-stage: builds frontend/, copies its dist into the backend image as backend/public (ARCHITECTURE.md §7)
backend/
  src/
    registers.js      — tag/address map, ports, scan interval, World Sim constants (ARCHITECTURE.md §3.2.1)
    softPlc.js         — the state machine + register store (ARCHITECTURE.md §6/§6.1)
    worldSim.js        — bottle motion/fill/sensor simulation (ARCHITECTURE.md §3.2/§3.2.1)
    staticServer.js     — minimal static file handler for the built frontend, no express dep (ARCHITECTURE.md §7)
    secureModbusServer.js — mbaps (MODBUS/TCP Security), opt-in mutual-TLS + role-based Modbus endpoint on :802 (ARCHITECTURE.md §6.3)
    server.js          — wires softPlc.js + worldSim.js to a Modbus TCP server + one HTTP server (static frontend + WebSocket, shared port 3000)
  certs/               — self-signed CA/server/client certs for secureModbusServer.js, see certs/generate-certs.sh (gitignored, regenerate anytime)
  test/
    softPlc.test.js   — unit tests for the state machine (no external deps; run with `npm test`)
    worldSim.test.js  — unit tests for the World Simulation (no external deps; run with `npm test`)
    secureModbusServer.test.js — unit tests for mbaps's request/role logic (no external deps; run with `npm test`)
  package.json
frontend/            — React + Vite (plain JS). World View + HMI implemented (ARCHITECTURE.md §3.5/§3.6), see frontend/README.md
attacks/             — Python 3 + pymodbus attack scripts against the Modbus TCP server, see attacks/README.md and ARCHITECTURE.md §9
```

**Status as of 2026-09-10:** `softPlc.js`'s state machine and
`server.js`'s Modbus TCP + WebSocket wiring are both implemented and
✅ verified end-to-end on Mai's own machine (`npm install && npm test &&
npm start`, then `node test/manual-modbus-check.js` — all checks
passed), including the key §6.1 behavior (forcing `MOTOR`/`NOZZLE`
directly reverts within ~100ms; forcing `RUN` sticks). GitHub repo
created and pushed (`https://github.com/m41-o/virtuaplant-web`), CI
running `npm test` on push/PR to `backend/` — Week 2 fully done.

Week 3 (World Simulation) is now done on the backend side: `worldSim.js`
is implemented, unit-tested (13/13 `npm test` cases passing, including a
combined softPlc+worldSim integration smoke test), and wired into
`server.js` off the Soft-PLC's own scan tick (see ARCHITECTURE.md §3.2.1
for the exact per-scan order). **✅ Verified end-to-end on Mai's machine
(2026-09-10)**: `npm start` + `node test/manual-websocket-check.js` — a
bottle spawns and its position advances across `state_update` messages,
all 4 checks passed. (One gotcha hit during verification, not a bug:
running `manual-modbus-check.js` right after `manual-websocket-check.js`
without restarting the server sees a bottle already parked at the
station from the previous run — correct persistent-state behavior, since
the World Simulation lives in the same long-running server process. That
script's "no bottle yet" checks only hold right after a fresh restart;
noted in a comment at the top of the file.)

Frontend (Week 4) is now implemented: `frontend/` is a React + Vite app
(plain JavaScript). `WorldView.jsx` (ARCHITECTURE.md §3.5) renders the
conveyor/bottles/nozzle/sensors purely from `state_update` WebSocket
messages; `Hmi.jsx` (§3.6) provides the Run/Stop control and a read-only
register table. UI text is English throughout. **✅ Verified end-to-end
on Mai's machine (2026-09-10/11)**: `npm run dev` + backend running,
driven with Playwright — Run/Stop toggling correctly moves
MOTOR/NOZZLE/bottles and the sensor lamps in both the World View and the
HMI table, no console errors. Pushed to GitHub (`649f67f`), with a
`frontend-checks.yml` CI workflow (lint + build) passing.

**Frontend automated tests added (2026-09-11)**: Vitest + React Testing
Library (`frontend/src/**/*.test.{js,jsx}`), 18 cases covering
`useSimulationSocket` (connect/reconnect/state updates/sendCommand, with
a mock `WebSocket`) and the `WorldView`/`Hmi` components (rendering from
props, Run/Stop click behavior). Run with `npm test` inside `frontend/`;
`frontend-checks.yml` now runs lint → test → build.

**Docker (§7) implemented and verified (2026-09-11)**: the root
`Dockerfile` now builds the frontend and serves it from the same backend
process/port as the WebSocket server (`backend/src/staticServer.js`) —
`docker build -t virtuaplant-web .` (build context = repo root) then
`docker run -p 502:502 -p 3000:3000 virtuaplant-web`. Verified on Mai's
machine: the page loads and connects over WebSocket when served from the
container on :3000, and an external Modbus TCP client can read/write
Coils against the container's :502 (`RUN` write round-tripped
correctly).

**Crash-safety hardening (2026-09-11)**: a second round of code review
found `staticServer.js`'s own crash fix hadn't actually closed the gap
(the `fs.readFile` callback body ran outside its enclosing try/catch's
scope) — rewritten as `fs.promises` + `async/await`, which doesn't have
that gap (verified: `fs.promises.stat` never throws synchronously even
for a NUL-byte path, always rejects instead, so `await` + `try/catch`
catches it uniformly). Separately, `server.js`'s WS message handler and
`tick` handler had zero error handling; added targeted `try/catch` to
both rather than a blanket process-level handler — see ARCHITECTURE.md
§9 for the full reasoning — plus `docker run
--restart=unless-stopped` (root `README.md`) so a genuinely unexpected
crash self-heals in seconds instead of staying down. Verified with fault
injection (monkey-patched `world.advance`/`plc.setCoil` to throw,
confirmed the process kept running and later ticks/messages still
worked) and the existing manual-modbus-check.js (7/7 still passing).
21/21 automated backend tests pass.

**Attack scripts (2026-09-11)**: `attacks/` (Python 3 + pymodbus) added —
`stop_all.py`, `deny_stop.py`, `force_coil_lie.py`, `recon.py`, and
`disrupt_spawn.py` — replacing the original's Python 2 / DI-spoofing
scripts (see ARCHITECTURE.md §9 for why they differ). Pushed to GitHub;
`main` is fully in sync with `origin/main`.

**Tamper detection (2026-09-14)**: added a RUN write-rate anomaly
detector in `softPlc.js` (`tamperWarning`, ARCHITECTURE.md §6.2), driven
by a 2026-09-14 supervisor-meeting learning goal (visible signal when
tampering occurs — see `notes/2026-09-14.md`). Flags when RUN gets
written more than `TAMPER_DETECTION.RUN_WRITE_THRESHOLD` times within a
`RUN_WRITE_WINDOW_TICKS`-tick rolling window (`registers.js`), forwarded
over WebSocket, and rendered as a warning banner in `Hmi.jsx`. Verified
end-to-end: 3 new backend tests (26/26 passing) plus 2 new frontend
tests (24/24 passing) covering the trip/decay logic and the banner
render, and a live check — backend running, `attacks/deny_stop.py`
flooding RUN — confirmed via a WebSocket listener that `tamperWarning`
flips `true` during the flood and back to `false` within one window
after it stops, and via Playwright (real Chromium) that the HMI banner
appears/disappears in step, with zero console errors.

**World Simulation tuning + a stop/spawn bug fix (2026-09-14)**: adjusted
`CONVEYOR_SPEED` (5→3), `FILL_RATE` (25→15), `CONVEYOR_LENGTH` (100→80,
also fixed in the frontend's separately-maintained copy in
`WorldView.jsx`), and `SPAWN_INTERVAL_TICKS` (8→5) per Mai's feedback on
the visual pacing. While doing so, found and fixed a real bug: bottle
spawning in `worldSim.js` ran on the tick clock regardless of `MOTOR`,
so a long Stop could silently queue an extra bottle that wouldn't
otherwise exist — spawning is now gated on `MOTOR` being on (test added,
27/27 passing at the time).

**mbaps — MODBUS/TCP Security, opt-in (2026-09-14)**: implemented the
real MODBUS/TCP Security spec (mutual TLS + certificate-based role
authorization) as a second, additional Modbus endpoint on `:802`
(`secureModbusServer.js`, `MODBUS_SECURITY_ENABLED=true`), after Mai
confirmed directly with the supervisor that this is welcome, framed as a
comparison exercise (run the same attacks against the protected and
unprotected targets). The plain `:502` server is untouched — see
ARCHITECTURE.md §6.3 for the full design, the two real bugs found and
fixed while building it (a peer-certificate shape mismatch that crashed
the process, and `rejectUnauthorized` not actually rejecting a
no-certificate client on its own), and the honest limit of the
protection (an authenticated Operator can still flood `RUN`; that's
`tamperWarning`'s job, not this one's). Verified: 7 new unit tests
(35/35 backend tests passing with the feature off by default),
`test/manual-modbus-security-check.js` (real mutual-TLS handshake, both
roles, a no-cert rejection) and `attacks/mbaps_demo.py` (the three-way
comparison) both passing against a live server.

## What not to do

- Don't reintroduce the original's five-separate-Modbus-server topology
  (PLC/MOTOR/NOZZLE/LEVEL/CONTACT on separate ports). This has been
  deliberately consolidated into a single register space (supervisor
  approved this simplification — see `ARCHITECTURE.md` §4).
- Don't add authentication, encryption, or any other protection to the
  plain Modbus TCP server on :502. It needs to stay attackable exactly
  the way real unprotected Modbus TCP is — that's constraint #1. (A
  separate, additional, opt-in port for that is fine and already exists:
  `secureModbusServer.js`, ARCHITECTURE.md §6.3.)
- Don't try to reuse the original repository's `attacks/` scripts as-is —
  they're in Python 2 syntax and don't run under current Python, and 3 of
  the 4 depend on writing directly to `LEVEL`/`CONTACT` (Discrete
  Inputs), which only "worked" against the original's buggy shared-block
  server and isn't a real Modbus attack at all (see next bullet and
  ARCHITECTURE.md §9). This repo's own `attacks/` (Python 3, working) are
  the replacements, not ports.
- Don't hand-wave the DI/CO distinction back into "everything is a
  Holding Register" the way the original implementation effectively did
  — including under pressure to make an old attack script work again.
  There is no Modbus write function code that targets a Discrete Input;
  a writable DI is not "a more realistic ICS," it's a non-compliant
  server, which directly contradicts constraint #1 above. See
  ARCHITECTURE.md §9 for the full decision record (2026-09-11).
- Don't assume forcing `MOTOR`/`NOZZLE` via Modbus affects the physical
  simulation — verified (ARCHITECTURE.md §9) that it doesn't;
  `worldSim.advance()` only ever runs off the Soft-PLC's freshly
  computed value, never a value force-written mid-scan. Framing a new
  attack script around "hold the forced value long enough to move a
  bottle" would be building on a false premise.

## Work log (for daily reports — always keep this updated)

Mai keeps a running work log at `~/internship/notes/<YYYY-MM-DD>.md` (a
sibling directory next to this repo, not inside it) and uses it as the
source material for her internship daily reports. This applies **no
matter which tool did the work** — a Claude Code session here, or a
separate claude.ai/Cowork session working on the same project. Whichever
one is doing the work for the day is the one responsible for keeping the
log current.

Whenever you finish a meaningful chunk of work in this repo (implemented
something, fixed a bug, made a design/library decision, ran a
verification, etc.), append a dated entry to today's
`~/internship/notes/<YYYY-MM-DD>.md` — create the file for today if it
doesn't exist yet — with a few sentences on what was done and why, in the
same style as the existing entries there (Japanese, numbered `##`
sections per topic). Do this as you go, not only in one big write-up at
the end of a session. If that notes directory isn't reachable from where
you're running (e.g. no filesystem access to it), just say so rather than
skipping it silently — Mai would rather know logging didn't happen than
have a silent gap on that day's report.

## Learning notes (for Mai — always keep this updated too)

Alongside the dated work log above, Mai keeps a standing (non-dated)
explainer file at `~/internship/notes/web-app-explained.md` — written for
her own learning, in Japanese. It covers: what the project is and why,
the current architecture in plain terms, a comparison table against the
original Python VirtuaPlant implementation (`~/internship/virtuaplant/plants/bottle-filling/`),
a running "current progress" section, and a small glossary. This applies
no matter which tool did the work, same as the dated work log.

Whenever you finish a meaningful chunk of work in this repo, update this
file too (not just the dated log): refresh the "現在の進捗" section, and
if the change affects how a component works or diverges further from the
original VirtuaPlant, update the relevant explanation/comparison-table
row — don't just append, keep it accurate as a snapshot. If this file
isn't reachable from where you're running, say so rather than skipping
it silently, same as for the dated work log.

## Reference material

- `ARCHITECTURE.md` — full system design (read this first)
- `REGISTER_MAP.md` — standalone, attacker-facing register map/control
  logic reference (for external readers writing attack scripts; no
  design history, unlike ARCHITECTURE.md §4)
- Original simulator: https://github.com/drakes00/virtuaplant
  (`plants/bottle-filling/`)
