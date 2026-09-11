#!/usr/bin/env python
"""New attack, not present in the original VirtuaPlant.

Toggles RUN back and forth on a timer (rather than holding it at one
value the way stop_all.py/deny_stop.py do). Unlike force_coil_lie.py's
finding (forcing MOTOR/NOZZLE directly has *zero* physical effect on the
simulation), toggling RUN — a legitimate Coil an operator is meant to
use — genuinely does disrupt the physical process: the conveyor motor
only runs while RUN is true, so cycling it on/off simply stops the
conveyor for roughly half of every cycle.

Verified (2026-09-11) with --verify: under continuous RUN=1, bottles
reach the station at a rock-steady ~0.80s interval (matching
SPAWN_INTERVAL_TICKS * SCAN_INTERVAL_MS in registers.js). Toggling RUN
every 0.3s instead produces irregular, mostly *longer* gaps (observed
1.3-4.0s in one run) — not shorter/"bunched up" as a naive reading of
worldSim.js's free-running spawn-tick counter (`_tickCount`, incremented
every scan regardless of MOTOR) might suggest. The counter *does* keep
advancing during a RUN=0 pause without the conveyor moving, but that
turns out not to show up as bunching at the station in practice, since
each pause also stretches the travel time to get there by the same
amount. Bottle positions aren't exposed over Modbus at all (only
RUN/MOTOR/NOZZLE/LEVEL/CONTACT are), so --verify observes this
indirectly by timing CONTACT's False->True transitions (a bottle
arriving at the station) — the only protocol-visible proxy available.
"""

import argparse
import time

from common import CONTACT, RUN, UNIT_ID, connect, run_until_interrupted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=502)
    parser.add_argument(
        "--toggle-seconds",
        type=float,
        default=0.3,
        help="how long to hold RUN at each value before flipping it (default: 0.3)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="poll CONTACT and report the time between bottles arriving at the station",
    )
    args = parser.parse_args()

    client = connect(args.host, args.port)
    print(
        f"Toggling RUN every {args.toggle_seconds}s on {args.host}:{args.port} "
        f"(Ctrl+C to stop)..."
    )

    run_value = True
    last_flip = time.monotonic()
    last_contact = False
    last_arrival = None

    def step():
        nonlocal run_value, last_flip, last_contact, last_arrival

        now = time.monotonic()
        if now - last_flip >= args.toggle_seconds:
            run_value = not run_value
            last_flip = now
        client.write_coil(RUN, run_value, slave=UNIT_ID)

        if not args.verify:
            return

        rr = client.read_discrete_inputs(CONTACT, count=1, slave=UNIT_ID)
        if rr.isError():
            return
        contact = rr.bits[0]
        if contact and not last_contact:
            if last_arrival is not None:
                gap = now - last_arrival
                print(f"  bottle arrived at station; {gap:.2f}s since the previous one")
            last_arrival = now
        last_contact = contact

    run_until_interrupted(client, step)


if __name__ == "__main__":
    main()
