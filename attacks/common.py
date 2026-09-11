"""Shared connection helper and register map for the attack scripts.

Register map matches backend/src/registers.js exactly (ARCHITECTURE.md
§4) — this is the single source of truth for addresses on the attack
side, since there's no shared module between the Node.js backend and
these standalone Python scripts.
"""

import sys

from pymodbus.client import ModbusTcpClient

UNIT_ID = 1

# Coils (RW)
RUN = 0
MOTOR = 1
NOZZLE = 2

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
