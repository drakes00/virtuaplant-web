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
- Physics engine: not yet chosen (candidate: `matter.js`) — verify this
  works adequately before committing to it; a fallback of hand-rolled
  simple physics (bottles/liquid only really need 1D motion + basic
  collision) is acceptable if a full physics library proves too heavy for
  the target hardware
- Containerization: Docker, single container for the whole backend

## Non-negotiable constraints

These come from the project's actual purpose (a genuinely attackable ICS
teaching target) and from the supervisor's explicit instructions — don't
"simplify past" them even if they seem like odd choices for a normal web
app:

1. **The Modbus TCP server must be a real, standards-compliant Modbus TCP
   server, reachable from outside the Docker container**, on port 502.
   This is the actual attack surface the project exists to provide; it is
   not optional, and it should not be watered down, authenticated, or
   otherwise made "safer" than real Modbus TCP is (real Modbus has no
   authentication or encryption at all — that's the point).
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
backend/
  src/
    registers.js   — tag/address map, ports, scan interval (constants only)
    softPlc.js      — the state machine + register store (ARCHITECTURE.md §6/§6.1)
    server.js       — wires softPlc.js to a Modbus TCP server + WebSocket server
  test/
    softPlc.test.js — unit tests for the state machine (no external deps; run with `npm test`)
  package.json
  Dockerfile
frontend/            — not started yet (Week 4), see frontend/README.md
```

**Status as of 2026-09-10:** `softPlc.js`'s state machine is implemented
and unit-tested (`npm test` — all 6 passing, no external dependencies
needed). `server.js` (the Modbus TCP + WebSocket wiring) is also now
verified: `npm install && npm start`, then
`node test/manual-modbus-check.js` — all 7 checks passed on Mai's own
machine (2026-09-10), including the key §6.1 behavior (forcing
`MOTOR`/`NOZZLE` directly reverts within ~100ms; forcing `RUN` sticks).
Not yet done: a GitHub repo hasn't been created and this directory isn't
under git yet (`git init` + push is a Week 2 task); the World Simulation
(`ARCHITECTURE.md` §3.2) and frontend (`frontend/`) haven't been started
(Week 3–4).

## What not to do

- Don't reintroduce the original's five-separate-Modbus-server topology
  (PLC/MOTOR/NOZZLE/LEVEL/CONTACT on separate ports). This has been
  deliberately consolidated into a single register space (supervisor
  approved this simplification — see `ARCHITECTURE.md` §4).
- Don't add authentication, encryption, or any other protection to the
  Modbus TCP server. It needs to be attackable exactly the way real
  unprotected Modbus TCP is.
- Don't try to reuse the original repository's `attacks/` scripts as-is —
  they're in Python 2 syntax and don't run under current Python. They're
  reference material for later, not working code.
- Don't hand-wave the DI/CO distinction back into "everything is a
  Holding Register" the way the original implementation effectively did.

## Reference material

- `ARCHITECTURE.md` — full system design (read this first)
- Original simulator: https://github.com/drakes00/virtuaplant
  (`plants/bottle-filling/`)
