#!/usr/bin/env python
"""Utility, not an attack: clears the maintenance-mode Coils so the demo
can move on to the next attack without restarting the backend.

Nothing auto-clears MOTOR_MAINTENANCE/NOZZLE_MAINTENANCE once a
maintenance-mode attack (force_maintenance_overflow.py,
force_maintenance_underfill.py, force_maintenance_freeze.py) sets them —
that persistence is deliberate (ARCHITECTURE.md §6.4), and the HMI has
no button for it either, by design: it only ever sends RUN (Hmi.jsx),
so clearing a maintenance Coil always takes a raw Modbus write, same as
setting one does.

Writes RUN=0 first, then clears both maintenance Coils. One scan later
(~100ms) the state machine's own STOPPED branch re-asserts MOTOR=0 and
NOZZLE=0 on its own — no need to force those directly. Bottle positions
and any floor puddles are NOT reset (only softPlc.js's registers are);
restart the backend instead for a fully clean World View between demos.
"""

import argparse

from common import MOTOR_MAINTENANCE, NOZZLE_MAINTENANCE, RUN, UNIT_ID, connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=502)
    args = parser.parse_args()

    client = connect(args.host, args.port)
    try:
        client.write_coil(RUN, False, slave=UNIT_ID)
        client.write_coil(MOTOR_MAINTENANCE, False, slave=UNIT_ID)
        client.write_coil(NOZZLE_MAINTENANCE, False, slave=UNIT_ID)
        print(f"Cleared RUN, MOTOR_MAINTENANCE, NOZZLE_MAINTENANCE on {args.host}:{args.port}.")
        print("MOTOR/NOZZLE self-correct to 0 on the next scan (~100ms) — ready for the next demo.")
    finally:
        client.close()


if __name__ == "__main__":
    main()
