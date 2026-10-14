#!/usr/bin/env python
"""New attack, not present in the original VirtuaPlant.

Read-only reconnaissance: polls every register (RUN/MOTOR/NOZZLE as
Coils, LEVEL/CONTACT as Discrete Inputs) in a tight loop and logs a
timestamped line whenever any value changes. Sends zero writes.

Unlike the other four scripts here, this isn't an active attack at
all — it demonstrates the step that usually comes *before* one in a
real ICS intrusion: silent eavesdropping. Modbus TCP has no
authentication (modbus-study-guide.md §8), so anyone who can reach
port 502 can watch the entire process state — RUN/STOP cycles, bottles
filling, sensor timing — without the plant, its operator, or any of the
other attack scripts here ever knowing they're being observed. A real
attacker typically runs something like this first, to learn the
process's normal rhythm before crafting a convincing active attack
(the same idea documented in the Stuxnet case).
"""

import argparse
import time

from common import (
    LEVEL,
    RUN,
    UNIT_ID,
    connect,
    run_until_interrupted,
)

TAGS = ["RUN", "MOTOR", "NOZZLE", "LEVEL", "CONTACT"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=502)
    args = parser.parse_args()

    client = connect(args.host, args.port)
    print(f"Watching {args.host}:{args.port} (read-only, Ctrl+C to stop)...")

    last = None

    def step():
        nonlocal last

        coils = client.read_coils(RUN, count=3, slave=UNIT_ID)  # RUN, MOTOR, NOZZLE
        inputs = client.read_discrete_inputs(LEVEL, count=2, slave=UNIT_ID)  # LEVEL, CONTACT
        if coils.isError() or inputs.isError():
            return

        current = {
            "RUN": coils.bits[0],
            "MOTOR": coils.bits[1],
            "NOZZLE": coils.bits[2],
            "LEVEL": inputs.bits[0],
            "CONTACT": inputs.bits[1],
        }
        if current == last:
            return

        ts = time.strftime("%H:%M:%S")
        if last is None:
            snapshot = " ".join(f"{tag}={current[tag]}" for tag in TAGS)
            print(f"[{ts}] initial state: {snapshot}")
        else:
            changes = " ".join(
                f"{tag}: {last[tag]} -> {current[tag]}" for tag in TAGS if last[tag] != current[tag]
            )
            print(f"[{ts}] {changes}")
        last = current

    run_until_interrupted(client, step)


if __name__ == "__main__":
    main()
