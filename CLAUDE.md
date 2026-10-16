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
   computed value every tick, not blocking the write — **except while
   that variable's maintenance-mode Coil (`MOTOR_MAINTENANCE`/
   `NOZZLE_MAINTENANCE`, `ARCHITECTURE.md` §6.4) is set, which
   deliberately suspends the re-assert for exactly that variable,
   modeling a real PLC's force-I/O feature.** Don't treat that suspension
   as a bug to "fix" either — it's the whole point of maintenance mode.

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
client/              — prototype: standalone GTK3 operator client (pymodbus), see client/README.md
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

**Maintenance mode — force I/O-style actuator override (2026-09-30)**:
implemented the failure mode the original overflow-attack request
(Maxime Puys, 2026-09-25 progress meeting) actually needed, confirmed
with him 2026-09-30 after a design round-trip (see ARCHITECTURE.md §6.4
for the full design and `notes/questions-for-supervisor.md` for the
exchange) — also independently suggested by Tomiyama-sensei the same
week, citing Stuxnet. Two new Coils, `MOTOR_MAINTENANCE`/
`NOZZLE_MAINTENANCE`, let an external Modbus write suspend `softPlc.js`'s
scan-cycle re-assert for that one variable, so a forced value genuinely
sticks instead of reverting within one scan (constraint #6 above, now
qualified). `worldSim.js`'s `fillLevel` clamp at `BOTTLE_CAPACITY` was
also removed — inert under normal operation (the state machine already
turns `NOZZLE` off once `LEVEL` trips), but it's what lets a
`NOZZLE_MAINTENANCE`-forced `NOZZLE` genuinely overflow a bottle now.
A `NOZZLE_MAINTENANCE`-forced `NOZZLE` with no bottle at the station now
sprays onto the floor instead of silently doing nothing (`worldSim.js`'s
`floorSpill`, station-level state, forwarded over WebSocket same as
`fillLevel`). The HMI's register table now lists both maintenance Coils.
New attack script: `attacks/force_maintenance_overflow.py` (stops the
line, engages `NOZZLE_MAINTENANCE`, forces `NOZZLE`) —
`force_coil_lie.py`'s docstring updated to point to it, since it's the
"not possible" case that script documented, now closed by a second,
separate mechanism rather than by changing what `force_coil_lie.py`
itself does. Verified: 6 new backend unit tests + 4 new worldSim tests
(41/41 backend passing), `test/manual-modbus-check.js` extended with a
maintenance-mode check and run against a live server, and a live
end-to-end check over real Modbus + WebSocket confirming a bottle's
`fillLevel` climbed from 15 to 480 (well past the 100 capacity) while
frozen at the station.

**Frontend overflow visual: several rejected rounds, then reset, then
landed (2026-09-30, all same day).** `WorldView.jsx` went through many
attempts at a real overflow treatment before one stuck — an all-red fill,
animated drip marks, a spreading multi-blob cluster, a single
asymptotically-growing puddle shape (fixing a real bug along the way
where a linear growth formula drew a puddle over 1500px across once an
attack script left running pushed `fillLevel` past 16000), and a small
fixed cluster of separated water-drop circles (fixing another real bug:
an earlier version's drops were spaced under 1px apart edge-to-edge and
rendered as one merged blob anyway) — were each tried live with Mai and
rejected ("kimoi", "looks like pee", "too big" — see
`notes/2026-09-30.md` for the full back-and-forth). It was reset once,
all the way back to the plain `[0, 1]`-clamped fill bar with zero
overflow-specific rendering, before Mai gave a concrete spec to rebuild
from: represent the water as small circles (never one large circle),
falling realistically from the bottle's own mouth, spilling onto the
lane, and spreading there continuously as more overflows. That's the
current design — see ARCHITECTURE.md §6.4's Visibility bullet for the
mechanism (a falling drip + a small-drop cluster whose *count and spread*
grow, never any single drop's size). `fillLevel > BOTTLE_CAPACITY +
FILL_RATE`, not just `> BOTTLE_CAPACITY`, is the threshold (a normal fill
cycle can transiently overshoot capacity by up to one `FILL_RATE` on its
own, the one-tick sensor lag in §3.2.1's scan order — caught as a
false-positive risk before any version of this visual shipped). One more
live-found bug after this shipped: the falling drip was gated on
`overflowing`/`floorSpill > 0` alone, both of which never reset — so it
kept "raining" forever even after `NOZZLE_MAINTENANCE` was cleared and
`NOZZLE` genuinely closed. Fixed by also gating on `state.NOZZLE` itself
(the already-spilled puddle on the lane correctly stays either way; only
the actively-falling drip needs to track live `NOZZLE` state). Fall
animation also sped up (1s → 0.4s per drip) per Mai's feedback.

Two more rounds of live feedback, same session: the drops were vertically
centered on the conveyor rect ("some unclear place, not on the lane") —
moved to sit right on its top surface instead (`PUDDLE_BASE_Y`). And the
spread had no awareness of other bottles, passing straight through them —
`laneBounds()` now computes how far a puddle may spread before reaching
a neighboring bottle's near edge, and `laneDrops()` clamps to that bound
instead of skipping, so drops that can't spread further pile up there
(pooling against the obstacle, per Mai's request) rather than overlapping
it. Verified: 10 new frontend tests (37/37 frontend, 41/41 backend
passing), including regressions for the one-tick overshoot false
positive, drop size never growing regardless of overflow amount, the
drip-keeps-falling-after-NOZZLE-closes bug, and the pooling-against-a-
neighboring-bottle behavior.

Two more small tweaks, same day: the falling drip's speed wasn't tied to
anything real (an arbitrary 0.4s), so it's now `2 * SCAN_INTERVAL_MS` set
via a CSS custom property (`--drip-fall-duration`) from a
`SCAN_INTERVAL_MS` constant added to `WorldView.jsx` (now covered by
`frontendWorldConstantsSync.test.js` too, alongside the `WORLD` block
constants). And settled water-drop circles get a slow, staggered
`water-drop-idle` pulse so the puddle doesn't read as frozen once placed
— Mai's feedback was that it "just sat there," and a completely static
puddle undercut the rest of the motion this visual otherwise has.

Then a real "stopped growing" bug, caught from a live screenshot: with a
neighboring bottle blocking most of the spread, `MAX_LANE_DROPS` (40) was
actually being reached and plateauing, and separately the pooled-stack
height cycled through only 4 fixed values, so every 4th blocked drop
landed exactly on an earlier one — together this looked like "water stops
accumulating after a while" even though the underlying data kept
climbing. Raised the cap to 400 (a genuine rendering-cost safety net, not
a limit meant to matter) and replaced the `% 4` cycle with an asymptotic
rise toward `POOL_MAX_RISE`, matching this design's other "keeps
increasing, never a hard plateau" curves. Verified: 2 new frontend tests
(38/38 frontend, 41/41 backend passing).

One more from a follow-up screenshot: "water only ever pools right around
bottles, never on open lane" — a calibration issue, not a mechanism bug.
Bottles typically sit ~90px apart, but at 7px/drop and one new drop per
25 units overflowed, reaching even the midpoint between two bottles took
~300 units — in practice water almost always hit a neighbor and started
pooling before it ever got far enough to visibly spread across open lane.
`LANE_DROP_SPACING` raised 7→18px, growth rate 1-per-25→1-per-15 units.

That fix immediately surfaced a real, separate bug Mai caught from another
screenshot: "water only pools on the *side* of the bottle." With a busy
conveyor, hundreds of drops can end up pooled against one nearby bottle,
and `POOL_MAX_RISE` was originally 40 — close to `BOTTLE_HEIGHT` (46) —
so nearly all of them bunched up near that asymptote, forming a dense
band of water floating almost as high as the bottle itself, instead of a
shallow puddle at ground level. `POOL_MAX_RISE` dropped 40→6. Verified: 1
new frontend test (39/39 frontend, 41/41 backend passing) asserting no
pooled drop ever rises more than 15px above the lane, regardless of how
extreme the overflow amount.

Shallower still wasn't the real fix, though — Mai's next screenshot made
the actual problem clear: with a busy conveyor (bottles ~90px apart is
typical), a bottle is very often boxed in tightly by neighbors on both
sides, and clamping outward-spreading drops to those two edges (then
piling extras up in place, however shallowly) puts nearly every drop at
just the two edges — reading as water stuck to each bottle's *side*
regardless of stack height, never as a puddle actually filling the gap
between them. Replaced the whole clamp-and-pile-up mechanism for that
case: `laneDrops()` now checks whether the natural spread would need more
room than `laneBounds()` actually allows, and if so, distributes the
*same* drop count evenly across the whole available gap instead — the
vertical `POOL_MAX_RISE`/`POOL_RISE_SCALE` stacking is gone entirely,
replaced by this horizontal even-fill. The open-lane case (room on at
least one side) is unchanged — natural outward spread from the source,
clamped only if it does reach a bottle. Verified: rewrote the two pooling
tests to match (39/39 frontend, 41/41 backend still passing) — one
confirming a boxed-in gap gets filled through its middle, not just its
edges, the other confirming drops still never rise far above the lane
under the new mechanism either.

Also, separately: after being told to stop, `attacks/force_maintenance_overflow.py`
still had NOZZLE_MAINTENANCE/NOZZLE stuck true server-side (expected,
constraint #6 above — nothing auto-clears it) even across a frontend page
reload, which only reconnects to the same backend state rather than
resetting anything. Cleared by hand over Modbus each time this came up
during the session; there's no code fix here, just a reminder that a
frontend reload never resets backend register state.

One more real bug, from a screenshot showing water sitting next to a
bottle nowhere near the nozzle: `fillLevel` travels WITH a bottle once it
leaves the station (`worldSim.js` never resets it) and never decreases,
so a bottle that overflowed once and has long since moved on down the
conveyor still reads as `overflowing` wherever it currently sits —
without a check, it kept spawning a *fresh* puddle at its current
position, even though the actual spill only ever happens at the station
(`worldSim.js`'s `advance()` only ever fills whichever bottle
`_bottleAtStation()` finds). Added an `atStation` gate (`STATION_POSITION
± CONVEYOR_SPEED / 2`, the same window `_bottleAtStation()` itself uses)
so the puddle/drip only ever render for the bottle currently actually at
the station — a new `CONVEYOR_SPEED` constant added to `WorldView.jsx`
for this, covered by `frontendWorldConstantsSync.test.js` alongside the
others. Verified: 1 new frontend test (40/40 frontend, 41/41 backend
passing) confirming a departed, still-"overflowing" bottle shows no
puddle wherever it currently sits.

**Dead end, then two more real bugs, then a cross-day wrap-up
(2026-09-30 → 2026-10-01).** After the station-gating fix above, Mai kept
reporting the puddle "still moves and comes back" with screenshots that
looked like a completely different (older, solid-pill-shaped) design.
Extensive server-side tracing (polling live `state_update`s and
replaying `laneDrops`'s exact logic against them) repeatedly showed the
rendered center position never actually moving — which turned out to be
right, but beside the point: `lsof` found **three** Vite dev servers
running simultaneously (today's, one from the previous Friday, one from
2026-09-14), any of which `localhost:517{3,4,5}` could have been
pointing at. The two stale ones were killed. That still didn't fix it —
a private window on the correct port still showed the old-looking solid
shape, and `curl`ing the dev server directly confirmed it *was* serving
current source. The real explanation: enough overflow in a bounded gap
packs hundreds of overlapping small circles densely enough that the
whole cluster reads as one solid shape anyway, even though each circle
individually is small — exactly the "one large shape" look rejected from
the very start of this feature. Fixed with `MIN_DROP_SPACING` (a real
circle-size floor) and `SATURATED_DROP_MAX_R` (radius grows slightly,
capped low, once a gap is packed that densely, so there's still an
"still accumulating" signal). A second, related complaint followed
immediately — an evenly-spaced row of drops spanning a wide-open gap (no
bottle nearby to bound it) looked like an artificial, mechanical grid
rather than real spilled water — fixed with a small deterministic
`jitter()`, scaled to a safe fraction of each drop's own slot so it can't
reintroduce the overlap the spacing fix just solved. The attack script
that had been running continuously for the whole investigation (~2.7
hours, `floorSpill` past 1.4 million) was killed and the server reset for
a clean, short (10s), controlled re-test. Verified: 42/42 frontend, 41/41
backend passing. Takeaway for next time: when a report doesn't match
what the code should produce, check *which server the browser is
actually pointed at* (`lsof -iTCP -sTCP:LISTEN`) early, not last — several
hours here went into server-side logic tracing that could never have
found a wrong-port bug by construction, and it wasn't even the actual
answer this time either (the browser *was* on the right port; the real
bugs were in rendering density, found only once a longer-running live
session produced a dramatically large accumulated amount than any earlier
manual test had).

**The actual root cause of "moves and comes back" (2026-10-01, root
cause found).** Even after the density/jitter fixes above, Mai reported
the puddle still relocating and returning — critically, *even after
stopping the attack and confirming NOZZLE was off*, ruling out anything
tied to active spraying. A deliberately engineered 120-tick trace (freeze
a bottle at the station with `RUN=0`, engage the attack, then flip
`RUN=1` partway through) surfaced two things: first, that in ordinary
cycling, a bottle's own `LEVEL` sensor trips at `fillLevel >= 100` and
autonomously drives `MOTOR` on via the state machine — completely
independent of `NOZZLE_MAINTENANCE` — so a bottle at the station always
gets shoved along at `fillLevel` ≈105, just under the 115 overflow
threshold, and in practice *never* triggers its own bottle-anchored
puddle during normal cycling; essentially all visible water is
`floorSpill`. Second, and this was the actual bug: `laneDrops()` is a
pure function of `(amount, bounds)`, and `bounds` is recomputed fresh
every render from whichever bottles currently happen to be near the
station. Bottles keep passing near the station constantly during
ordinary operation, so the *entire* floor-spill layout kept reshuffling
every single time a nearby bottle merely moved — with zero connection to
whether `floorSpill` itself had changed at all. That's "moves and comes
back": not a metaphor, the rendered positions literally were being
thrown out and recomputed from scratch on unrelated bottle movement,
over and over, forever, including long after an attack had stopped and
nothing was accumulating. Fixed with `stableLaneDrops()` (a
`useRef`-backed cache): the layout is only recomputed when the amount
has grown enough to need meaningfully more drops, or the cached layout
would now spill outside the current bounds — never merely because
bounds fluctuated. A related, smaller complaint from the same round —
"the spread doesn't grow" — turned out to be `SATURATED_GROWTH_SCALE`
(300) making the saturated-growth radius signal from the density fix
nearly imperceptible within a short test window; dropped to 40.
Verified: a dedicated regression test re-renders with an unchanged
`floorSpill` but a moved neighbor bottle and asserts byte-identical drop
positions (43/43 frontend, 41/41 backend passing).

**That still wasn't the fix.** Mai reported the same "moves and comes
back" immediately after, confirming it happened even with `MOTOR` the
only thing still running (attack stopped, `NOZZLE` off). The cache above
recomputed whenever the cached layout would spill outside the *current*
bounds — reasoning that only a genuinely-closer bottle would trigger
that. What that missed: `MOTOR` cycles bottles past the station
continuously *on its own*, independent of any attack (a bottle's `LEVEL`
sensor autonomously drives it once full), so bounds narrow and widen on
a short repeating cycle regardless of whether anything is accumulating.
Every narrowing pass was a real bounds violation by that rule, so it
kept recomputing into a cramped layout each time a bottle cycled back
close — the layout never settled, it just kept re-chasing the
nearest bottle's current position. Fixed by removing bounds as a
recompute trigger entirely, in both directions — only `amount` growth
recomputes now. Verified: widened the regression test to cover
narrowing specifically (the direction the first version didn't protect)
and repeated near/far cycling (5 round trips), all asserting positions
never change (43/43 frontend, 41/41 backend passing).

**Design reversal: the puddle now travels with a departing bottle
(2026-10-01).** A screen recording Mai captured directly showed what the
server-side traces above couldn't: a bottle visibly carrying an
overflowed fill level moving down the belt, while the puddle it had
spilled stayed behind at its old position instead of moving with it —
"普通ならボトルと一緒にレーンの端までこぼれた水も行くはずなのに行って
ないですね." Asked whether the puddle should (a) travel with the
bottle, (b) stay fixed to the lane, or (c) something else, Mai picked
"realistically it should move with the lane/belt" and then clarified
further: BOTH behaviors are wanted at once — a puddle that's already
formed travels with the bottle that spilled it, while water *currently*
falling from the nozzle stays at the nozzle's fixed position
("こぼれた水がボトルと一緒に移動するのもノズルから今現在溢れてる水が
その場にあり続けるのも" どちらも). This is a direct reversal of the
2026-09-30 `atStation` fix (§ above) that had made the puddle disappear
once a bottle left the station window — that fix was solving a real bug
(a stale puddle appearing under whichever different bottle later passed
through the station), but the real cause was that the layout was computed
in absolute pixel coordinates with no memory of which bottle it belonged
to, not that the puddle itself was wrong to keep existing.
Implementation: `laneDrops()` now returns each drop as `{ dx, dy, r }` —
an offset *relative to* `centerX` — instead of an absolute `cx`;
`stableLaneDrops()` caches that relative shape and re-applies it to
whatever `centerX` currently is on every single render (`cx = centerX +
dx`), so a cached layout translates smoothly as a bottle moves instead of
staying frozen in place. The `atStation` gate was removed from the
puddle's existence check entirely and now gates only the falling-drip
circle (the actively-dripping-right-now indicator, which correctly should
stay pinned to the physical nozzle). One consequence required a design
fix of its own: once puddle existence isn't limited to the single narrow
`atStation` window, more than one bottle can be `overflowing`
simultaneously — a single shared position cache (fine when only one
bottle could ever match) would thrash between two bottles' layouts every
render. Switched to a `Map`-based cache keyed by each bottle's index in
the `bottles` array (bottles have no stable id in `worldSim.js`; index is
stable for a bottle's whole lifetime except the one tick its predecessor
is discharged off the conveyor, a rare one-tick cosmetic edge case judged
far cheaper than a shared-cache thrash on every render). Verified: 2 new
regression tests (one asserting a moving bottle's puddle translates by a
uniform delta across a re-render rather than reshuffling, one asserting
two simultaneously-overflowing bottles' puddles both stay stable across a
re-render) plus a rewrite of the now-obsolete "puddle disappears after
leaving the station" test into its inverse; 47/47 frontend, 41/41 backend
passing.

**Overflow now actually drains as it moves (2026-10-01).** Immediately
after the puddle-travels-with-the-bottle reversal above, Mai flagged that
a puddle riding along forever at a constant amount looked wrong —
"レーンが動いた時にボトルによって水もある程度動くはずなのに水の量が
減っていない." Asked whether this should be a frontend-only visual decay
or an actual `fillLevel` change, she chose the real thing. Added
`WORLD.OVERFLOW_DRAIN_RATE` (`registers.js`) and a drain step in
`worldSim.js`'s `advance()`: while `MOTOR` is actually moving a bottle,
whatever `fillLevel` sits above `BOTTLE_CAPACITY` drains by that rate per
tick, floored at `BOTTLE_CAPACITY` (never touching the bottle's
legitimately-held contents) — gated on `MOTOR` specifically so a
motionless overflowing bottle (e.g. parked at the station mid-attack,
`RUN=0`) loses nothing, matching her own framing that water only moves
(or drains) when the belt itself is actually moving it. This exposed a
real latent bug in `stableLaneDrops()`: its recompute-threshold check was
one-directional (`neededCount - cache.neededCount < RECOMPUTE_THRESHOLD`
— a negative number is always less than 5), so it only ever triggered on
*growth*; a shrinking `overflowAmount` never crossed it, leaving the
puddle frozen at its largest-ever rendered size even as the real
`fillLevel` drained back toward capacity underneath it. Fixed to a
symmetric `Math.abs(neededCount - cache.neededCount)` check. Verified: 3
new backend tests (drains while moving, floored at capacity; does not
drain at all while motionless; never touches an at-or-under-capacity
bottle) and 1 new frontend test (a large-then-drained `fillLevel`
re-render shows fewer `.water-drop` elements, not the same stuck count);
48/48 frontend, 44/44 backend passing. Server restarted on the new code.

**Floor puddles now travel with the belt too (2026-10-01).** While
explaining why the floor-spill puddle (NOZZLE sprayed with no bottle
present) stayed fixed under the nozzle forever, Mai asked why — "水が
ずっと定位置に固定されてるのがよくわからない." The honest answer: it
had no `position` to move at all, just a single scalar total
(`floorSpill`) with nothing to attach a location to. Asked whether it
should move with the belt like the bottle puddle now does, she confirmed
yes. Replaced `worldSim.js`'s scalar `floorSpill` with `floorPuddles`, an
array of `{ position, amount }` — `advance()`'s move step now advances
each one's position by `CONVEYOR_SPEED` under `MOTOR` and discharges any
past `CONVEYOR_LENGTH`, exactly mirroring how a bottle moves and is
discharged. Needed to be an array, not a single evolved value: once a
puddle can move away from the station, a later spray with nothing there
to catch it has to start a genuinely new puddle (`_floorPuddleAtStation()`,
mirroring `_bottleAtStation()`) rather than reaching into one that's
already moved on — otherwise a spray landing at tick 50 would somehow
"reach back" and add to a puddle already halfway down the conveyor from
an earlier spray. `server.js`'s `state_update` payload field renamed
`floorSpill` → `floorPuddles` to match. `WorldView.jsx` rewritten to
`.map()` over the array the same way it already does for bottles — each
puddle gets its own `stableLaneDrops()` cache entry (a `Map` keyed by
array index, same pattern and same reasoning as the per-bottle puddle
cache above: more than one floor puddle can exist at once, so a single
shared cache would thrash). The falling-drip that depicts water landing
right now stays pinned to the nozzle's fixed position regardless —
same split as the bottle case, existing puddles travel but freshly
landing water always lands at the nozzle. Verified: rewrote 4 existing
frontend tests from the old scalar `floorSpill` prop to the new
`floorPuddles` array shape, added 4 new backend tests (puddle travels
under MOTOR; a fresh spray after the old puddle has moved on starts a
second puddle rather than reaching back into it; discharge past
`CONVEYOR_LENGTH`) and 2 new frontend tests (a floor puddle translates
smoothly as its position moves; two simultaneous floor puddles both stay
independently stable); 50/50 frontend, 47/47 backend passing. Server
restarted on the new code.

**Overflow growth must never plateau — rows instead of radius
(2026-10-01).** Mai's next report: "ある程度の量になると増えなくなる"
(once it reaches a certain amount, it stops increasing) — the
radius-growth "still accumulating" signal from the 2026-09-30 session
(`MIN_DROP_SPACING`/`SATURATED_DROP_MAX_R`, an asymptotic approach to a
fixed cap) was, by construction, always going to become imperceptible
eventually, no matter how the curve was tuned. Asked how she pictured
the water actually escaping once a gap filled up, she confirmed: it
should spill out past the lane's own edges, like a real puddle
overflowing a bounded trough. Rewrote `laneDrops()`'s boxed-in branch to
stack genuinely additional ROWS once a row's own capacity
(`maxFittingDrops`) is exceeded — `rowIndex = Math.floor(i /
maxFittingDrops)` — a hard linear addition with no ceiling short of
`MAX_LANE_DROPS` (a pure rendering-cost safety net, not a visual cap),
instead of growing each existing drop's radius. Deliberately
single-direction (`dy` only grows downward, below the belt, never
upward): going upward risks landing right back on the earlier-rejected
"water climbing the bottle's own side" look from the same 2026-09-30
session — spilling off the conveyor's edge downward reads unambiguously
as overflow instead. Removed `SATURATED_DROP_MAX_R`/
`SATURATED_GROWTH_SCALE` entirely — no longer needed, every drop is now
a fixed `LANE_DROP_R`. One subtlety: a single-row amount (no overflow
into a second row yet) still has to spread edge-to-edge across the
*whole* available gap using its own actual count as the column count,
reproducing the original single-row behavior exactly — using the fixed
`maxFittingDrops` grid for a lone partial row (what a first pass at this
did) left it clustered short of the gap's far edge instead, breaking an
existing "pools against the neighboring bottle" test. Only once there's
a genuine second row do all rows switch to sharing the same
`maxFittingDrops` columns, so they stack directly on top of each other.
Verified: reworked the existing "never merge into one solid shape" test
to group drops by row (cy) and check spacing *within* each row — two
drops in different rows are already far apart vertically, so comparing
their raw horizontal distance regardless of row said nothing real about
visual overlap — and added a new test confirming strictly more distinct
rows exist at an extreme overflow amount than at a moderate one, which
exercises the actual "never stops growing" property rather than just
checking the old bug's absence. 51/51 frontend, 47/47 backend passing
(backend untouched this round, re-verified anyway).

**A third maintenance-mode attack — freeze, an availability failure
(2026-10-07).** Mai asked what attacks are actually realistic in the
field before picking the next one to build; settled on TRITON/TRISIS
(2017, a Saudi petrochemical plant) as the precedent, which targeted a
Safety Instrumented System's own automatic corrective reaction rather
than a process actuator directly. `attacks/force_maintenance_freeze.py`
reproduces that shape structurally: engages `MOTOR_MAINTENANCE` and
continuously forces `MOTOR=0` — the mirror image of
`force_maintenance_underfill.py` — so a full bottle the state machine
would otherwise move away from the station (§6's IDLE transition) never
moves, and the line never spawns a replacement either (`worldSim.js`
only spawns while `MOTOR` is on), freezing the whole conveyor rather
than just jamming the station. Same `RUN`-blindness as the other two
maintenance-mode attacks — `RUN` is never written, so this is
completely invisible to `tamperWarning` (§6.2), which only watches
`RUN` write-rate, and no HMI Stop/Start cycle can clear it either (only
clearing the maintenance Coil itself can). Honest caveat written into
the script's own docstring, matching the underfill attack's precedent:
unlike underfill, this is *not* visually stealthy — a motionless, full
bottle is plainly visible in the World View; what's hidden is only
which Modbus register would ever betray it to passive monitoring.
Verified end-to-end (not just predicted): a new `backend/test/worldSim.test.js`
regression test (50/50 backend tests passing) seeds a bottle already
full at the station and confirms it never moves and no replacement ever
spawns across many simulated ticks, plus a live check against a running
server — a bottle filled normally, then froze in place with
`LEVEL`/`CONTACT`/`RUN` all unchanged for 2s of forced ticks, zero new
`CONTACT` pulses. `attacks/README.md` and `ARCHITECTURE.md` §6.4 updated
to match (eight attack scripts now, up from seven).

**Operator client prototype — `client/` (2026-10-08).** A "time
permitting" idea from the supervisor (Maxime Puys): a standalone
Linux-native client that connects over Modbus, closer to the original
VirtuaPlant's own topology (an independent operator terminal talking to
the PLC over Modbus, rather than only a browser UI). `client/hmi_client.py`
is the GTK3 counterpart to the original's `hmi.py`, but rebuilt against
this project's real register map — real Modbus TCP Coils/Discrete Inputs
via `pymodbus` (same library and connection pattern as `attacks/`), not
the original's single holding-register block. Same six status rows and
Run/Stop controls as the original, plus something neither the original
nor `frontend/src/Hmi.jsx` has: status rows and Clear buttons for
`MOTOR_MAINTENANCE`/`NOZZLE_MAINTENANCE` (§6.4) — until now the only way
to clear those Coils was `attacks/reset_maintenance.py`, a raw
unauthenticated write with no operator-facing UI at all. This prototype
still talks to the plain, unauthenticated `:502` server (no mbaps-style
RBAC) — see the 2026-10-15 entry below for `--secure`, which closes
this gap.

First draft also ported the original's Open/Close Nozzle/Start/Stop
Conveyor buttons — caught, the same day, from Mai asking whether
`update_status()` sharing `recon.py`'s read-only polling logic meant
"buttons other than RUN don't actually do anything." Right instinct,
wrong mechanism: `MOTOR`/`NOZZLE` are recomputed unconditionally every
~100ms scan from `RUN`/`CONTACT`/`LEVEL` (constraint #6), so a direct
write to either reverts before this client's own 1s poll could ever
show it — the same transient-write effect `attacks/force_coil_lie.py`
demonstrates (§9's "don't assume forcing MOTOR/NOZZLE..." note applies
here too). `Hmi.jsx` had already made the same call; those 4 buttons
were removed, replaced with an in-UI note explaining why, and `RUN` is
the only standing manual command. Same review pass added: a
confirmation dialog on the two Clear buttons (an operationally
significant override, not a one-click toggle); a timestamped action
log (`operator_actions.log`, also to stdout) of every write, closing
the "no record of who cleared it or when" half of the
`reset_maintenance.py` gap quoted above; and narrowed `write_coil`'s
error handling from a bare `except Exception: pass` (silently swallowed
write failures) to catching `ModbusException` and surfacing the failure
in the Connection Status row.

Verified end-to-end: `poetry install` builds `pygobject` against
Homebrew's GTK3 on Mai's machine; with the backend running, launched the
client and confirmed Coil/DI reads render correctly, `RUN` writes
propagate to `MOTOR` as expected, and writing `MOTOR_MAINTENANCE=False`
(the same write the Clear button's dialog makes on confirm) clears a
maintenance Coil set externally, with both that write and a `RUN` write
correctly appearing in `operator_actions.log` — no crash across repeated
polls. Status: prototype, not a finished deliverable; not mentioned in
CLAUDE.md's "What not to do" list below because it doesn't touch any of
those constraints (it's a Modbus *client*, not a server change).

**Documentation/code-quality pass (2026-10-12).** Maxime Puys's
direction after the implementation phase wrapped: spend a few days on
documentation and code quality — he'll test everything himself the
morning of 2026-10-15. (He separately floated, explicitly as "worth
investigating but not doing," a future second scenario besides the
bottle-filling plant with a different GUI/variable set — noted for
later, not started.)

Added `ruff` as a dev dependency to both `attacks/pyproject.toml` and
`client/pyproject.toml` (neither Python directory had any linter before
this, unlike the frontend's `oxlint`). It found 3 genuinely dead
imports — `attacks/recon.py` importing `MOTOR`/`NOZZLE`/`CONTACT` and
`attacks/force_maintenance_freeze.py` importing `CONTACT`, none actually
referenced by name because both scripts read contiguous register ranges
(`read_coils(RUN, count=3)` etc.) instead — plus import-ordering and a
couple of stale `# noqa: E402` comments in `client/hmi_client.py`, all
fixed via `ruff --fix`. `mbaps_demo.py`'s intentionally-blind
`except Exception` (already explained in an existing comment — showing
*how* each TLS identity fails, not one specific exception type) got an
explicit `# noqa: BLE001` instead of being rewritten. `EXE001`
(shebang present but not `chmod +x`) is disabled project-wide in both
`pyproject.toml`s with a comment — every script here runs via
`poetry run python3 <script>.py` (never executed directly), so the rule
doesn't apply to how this repo actually invokes them.

Added `oxlint` to `backend/` too (`npm run lint`), matching the
frontend. Found zero issues even with the `node`/`promise` plugins
enabled — added for parity/going forward, not because anything was
actually wrong.

Investigated the frontend's 10 pre-existing `oxlint` `react/refs`
warnings (`WorldView.jsx`'s `stableLaneDrops()` ref-based caching,
§ above). Deliberately did **not** refactor: the cache's whole reason
to exist is giving a dynamically-many set of overflowing
bottles/floor puddles each their own stable layout, and the number of
puddles varies at runtime — Rules of Hooks forbids calling
`useMemo`/`useRef` a variable number of times inside `.map()`, which is
exactly why this uses a manually-managed ref `Map` instead. That
mechanism took many rounds of live-tested iteration (the 2026-09-30 to
2026-10-01 entries above) to land correctly; rewriting it now, days
before Maxime's own test pass, to silence a lint rule with no
observed runtime problem was judged not worth the regression risk.
Disabled `react/refs` in `frontend/.oxlintrc.json` instead, with a
comment explaining why.

Found and fixed one **real, currently-broken CI workflow**:
`.github/workflows/docker-build.yml` still ran
`pip install -r attacks/requirements.txt`, a file deleted by the
2026-10-07/08 Poetry migration (the attacks/ Poetry entry above) —
meaning this workflow would fail outright on its next trigger. Rewrote
it to `pip install poetry` + `poetry install` +
`poetry run python3 ...` for the smoke test. Also fixed a stale comment
in `backend-tests.yml` claiming only `softPlc.test.js` runs there (it
runs all 5 backend test files) and added an `npm run lint` step next to
it.

All fixes verified: 50/50 backend tests, 52/52 frontend tests, and all
three lint commands (`attacks`/`client` `poetry run ruff check .`,
`backend`/`frontend` `npm run lint`) passing after every change above.

**Python-side test coverage added — attacks/ and client/ had zero
automated tests before this (2026-10-14).** Puys's 10/12 direction was
"ドキュメントとテストに集中してほしい" (documentation AND tests, not
just general "code quality" — a framing the 2026-10-12 entry above
missed); `attacks/`'s only existing coverage was `docker-build.yml`'s
live Docker smoke test (`stop_all.py` against a real container), and
`client/` had none at all, since both are standalone Python directories
outside Node's `npm test`.

Added `pytest` as a dev dependency to both `attacks/pyproject.toml` and
`client/pyproject.toml` — pinned to `^8.0`, not the newer `^9.1` Poetry
resolved by default, since `pytest` 9 requires Python >=3.10 and both
`pyproject.toml`s declare `python = "^3.9"`. New `attacks/test_common.py`
(7 cases) and `client/test_common.py` (5 cases) cover each directory's
`common.py`: `connect()`/`run_until_interrupted()` against a mocked
`ModbusTcpClient` (no live server needed), plus — the more valuable
half — a register-map sync check. Both `common.py` modules hand-copy
`backend/src/registers.js`'s Coil/Discrete Input addresses (their own
docstrings say so) with nothing to catch drift if one side changes
without the other; `backend/test/frontendWorldConstantsSync.test.js`
already closes this same gap between `registers.js` and `WorldView.jsx`
on the frontend side (regex-extracting the other language's source at
test time) — these two new tests apply that identical technique to the
Python side.

New `.github/workflows/attacks-tests.yml` (ruff + pytest, triggered on
`attacks/**`) gives `attacks/` its first unit-level CI, separate from
`docker-build.yml`'s existing live integration smoke test. **Deliberately
did not** add an equivalent workflow for `client/`: its only
non-test dependency is `pygobject`, which needs GTK3's native dev
libraries to build (verified working only against Homebrew's GTK3 on
Mai's own machine, per the 2026-10-08 entry above) — getting that right
on a bare `ubuntu-latest` runner needs apt packages this pass couldn't
verify, and a broken/flaky CI workflow two days before Puys's own test
would be a worse outcome than no CI at all for this prototype.
`client/test_common.py` itself only imports `common.py` (no `gi`/GTK),
so it runs standalone via `poetry run pytest` without GTK installed at
all — it just isn't wired into CI. Both READMEs got a short "Tests"
section documenting this.

Verified: `poetry run pytest` (7/7 `attacks`, 5/5 `client`) and
`poetry run ruff check .` both pass in both directories; existing 50/50
backend + 52/52 frontend suites untouched and still passing.

**Docker build was silently missing mbaps — found by Puys testing the
container himself (2026-10-15).** Testing ahead of his planned 10/15
morning pass, he hit certificate errors in `deny_stop_authenticated.py`
and `mbaps_demo.py` against the Docker image specifically (not against
`npm start`). Root cause: the Dockerfile never `COPY`'d `backend/certs/`
into the image at all, and the root `README.md`'s `docker run` example
didn't publish `:802` or set `MODBUS_SECURITY_ENABLED=true` either — so
`secureModbusServer.js` never had certs to read and never started in
any image built from this Dockerfile, including his. Fixed: Dockerfile
now copies `backend/certs/` (whatever's there at build time — certs
must be generated with `generate-certs.sh` *before* `docker build`,
same as the existing local-dev workflow, just now actually reaching the
image); root `README.md` and `attacks/README.md` document the full
build+run command for testing mbaps via Docker; `ARCHITECTURE.md` §7's
port list now includes `:802` and states explicitly that the web HMI
never uses Modbus (plain or mbaps) at all, only WebSocket — answering
another question from his testing. `docker-build.yml` CI extended with
a live mbaps smoke test (generates certs, builds, runs with mbaps
enabled, confirms no-cert/Viewer rejected and Operator accepted)
so this exact gap can't silently regress again.

**Operator client (`client/`) gets `--secure` — real mbaps support, not
just documentation (2026-10-15).** Puys's testing also surfaced that
`client/`'s own docstring/README referred to extending it to mbaps as a
"still open" item pointing at an `ARCHITECTURE.md` §9 section that, by
this point, no longer actually existed — a stale cross-reference, not
a real design decision to leave it unauthenticated forever (the
2026-10-08 entry above already flagged it as deferred, not refused).
Implemented: `client/common.py` gains `connect_secure()` (mutual TLS,
Operator role by default — mirrors `attacks/mbaps_demo.py`'s
`build_ssl_context`, duplicated rather than imported, same reasoning as
the register-map duplication already in this file), and
`hmi_client.py` gains `--secure`/`--certs-dir` flags that switch the
whole client onto `:802` instead of `:502`. Doesn't change which Coils
the client can write — mbaps authenticates the connection's identity,
not per-register permissions beyond the existing Operator/Viewer
read-write split — it only changes how that connection itself is
authenticated, closing the "still unauthenticated" half of the
audit-log gap the 2026-10-08 entry left open. Verified end-to-end
against a live backend (`MODBUS_SECURITY_ENABLED=true`), not just
mocked: `connect_secure` with the Operator cert wrote `RUN` and read it
back successfully; the same call with the Viewer cert was correctly
rejected at the Modbus level. 2 new `client/test_common.py` cases (a
fake `ssl.SSLContext`/`ModbusTlsClient`, same mocking style as the
existing `connect()` tests) plus a register-map sync test for
`MODBUS_PORT`/`MODBUS_SECURITY_PORT` (10/10 `client` tests passing,
`ruff check .` clean). `client/README.md` documents the new flag.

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
and a small glossary. This applies no matter which tool did the work,
same as the dated work log.

(This file used to also carry a running "現在の進捗" section, removed
2026-10-15 — Mai felt it duplicated the dated work log above with no
real added value, since both ended up tracking the same chronological
progress. The dated log is the one place that history lives now.)

Whenever you finish a meaningful chunk of work in this repo that changes
how a component works or diverges further from the original VirtuaPlant,
update this file's relevant explanation/comparison-table row too (not
just the dated log) — don't just append, keep it accurate as a
snapshot. If this file isn't reachable from where you're running, say so
rather than skipping it silently, same as for the dated work log.

## Reference material

- `ARCHITECTURE.md` — full system design (read this first)
- `REGISTER_MAP.md` — standalone, attacker-facing register map/control
  logic reference (for external readers writing attack scripts; no
  design history, unlike ARCHITECTURE.md §4)
- Original simulator: https://github.com/drakes00/virtuaplant
  (`plants/bottle-filling/`)
