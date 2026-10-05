"""Shared connection helper and register map for the attack scripts.

Register map matches backend/src/registers.js exactly (ARCHITECTURE.md
§4) — this is the single source of truth for addresses on the attack
side, since there's no shared module between the Node.js backend and
these standalone Python scripts.
"""

import sys

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

UNIT_ID = 1

# Coils (RW)
RUN = 0
MOTOR = 1
NOZZLE = 2
MOTOR_MAINTENANCE = 3  # ARCHITECTURE.md §6.4 — suspends MOTOR's scan re-assert while set
NOZZLE_MAINTENANCE = 4  # ARCHITECTURE.md §6.4 — suspends NOZZLE's scan re-assert while set

# Discrete Inputs (RO — see ARCHITECTURE.md §9 "Existing attack
# scripts" for why these are NOT writable here, unlike the original
# VirtuaPlant's attacks/)
LEVEL = 0
CONTACT = 1


def connect(host="127.0.0.1", port=502):
    client = ModbusTcpClient(host, port=port)
    if not client.connect():
        print(f"Unable to connect to {host}:{port}", file=sys.stderr)
        sys.exit(1)
    return client


def run_until_interrupted(client, step):
    """Calls step() in a tight loop until Ctrl+C, then always closes
    client. A dropped connection mid-flood (the backend restarting, a
    network blip during a live demo) makes pymodbus raise a
    ModbusException from inside step() rather than just returning an
    error value — caught here so the script ends with a clean message
    instead of a raw traceback, since that's an expected occurrence for
    a script meant to run indefinitely, not a bug.
    """
    try:
        while True:
            step()
    except KeyboardInterrupt:
        pass
    except ModbusException as exc:
        print(f"\nConnection lost: {exc}", file=sys.stderr)
    finally:
        client.close()
