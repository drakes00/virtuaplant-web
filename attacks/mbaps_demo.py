#!/usr/bin/env python
"""Compares a deny_stop.py-style RUN=1 write against the mbaps
(MODBUS/TCP Security, port 802) endpoint instead of the plain,
deliberately unprotected Modbus TCP server (:502) every other script in
this directory targets. See ../backend/src/secureModbusServer.js and
../backend/ARCHITECTURE.md §6.3 for what this protection actually is
(mutual TLS + a role read from the client's certificate) and, just as
important, what it does not solve.

Requires ../backend/certs/*.{crt,key} (run
../backend/certs/generate-certs.sh once) and the backend started with
MODBUS_SECURITY_ENABLED=true.

Tries the same single write in three identities:
  1. No client certificate at all      -> rejected before any Modbus reply
  2. Viewer role (read-only)           -> Modbus exception (Illegal Function)
  3. Operator role (read + write)      -> succeeds

That third case is the point of this script: authentication answers
*who* is writing, not *how often*. An Operator flooding RUN is still a
legitimate, authenticated write as far as mbaps is concerned — stopping
that is what the RUN write-rate detector (tamperWarning, ARCHITECTURE.md
§6.2) is for, not this. The two protections are complementary, not
redundant.
"""

import argparse
import ssl

from pymodbus.client import ModbusTlsClient

from common import RUN, UNIT_ID


def build_ssl_context(ca_file, certfile=None, keyfile=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cafile=ca_file)  # verify the SERVER's cert too (mutual)
    # Hostname checking is skipped: pymodbus's TLS transport doesn't pass
    # server_hostname through to ssl.SSLContext.wrap_socket(), which
    # raises rather than silently skipping the check if check_hostname is
    # left on. CERT_REQUIRED still verifies the server cert chains to our
    # CA, which is the property this demo actually cares about.
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    if certfile and keyfile:
        ctx.load_cert_chain(certfile=certfile, keyfile=keyfile)
    return ctx


def try_write_run(label, host, port, ca_file, certfile=None, keyfile=None):
    print(f"-- {label} --")
    try:
        ctx = build_ssl_context(ca_file, certfile, keyfile)
        client = ModbusTlsClient(host, port=port, sslctx=ctx)
        if not client.connect():
            print("  connection/handshake failed (rejected before any Modbus request)")
            return
        try:
            rr = client.write_coil(RUN, True, slave=UNIT_ID)
            if rr.isError():
                print(f"  write REJECTED at the Modbus level: {rr}")
            else:
                print("  write ACCEPTED — RUN=1 landed")
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001 - the whole point here is showing *how* each identity fails
        print(f"  connection refused during the TLS handshake: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=802)
    parser.add_argument("--certs-dir", default="../backend/certs")
    args = parser.parse_args()

    ca = f"{args.certs_dir}/ca.crt"

    try_write_run("No client certificate at all", args.host, args.port, ca)
    print()
    try_write_run(
        "Viewer role (read-only)",
        args.host,
        args.port,
        ca,
        f"{args.certs_dir}/viewer.crt",
        f"{args.certs_dir}/viewer.key",
    )
    print()
    try_write_run(
        "Operator role (read + write)",
        args.host,
        args.port,
        ca,
        f"{args.certs_dir}/operator.crt",
        f"{args.certs_dir}/operator.key",
    )

    print(
        "\nTakeaway: mutual TLS + roles stop an uncredentialed attacker and a "
        "read-only Viewer from writing at all — but an authenticated Operator "
        "flooding RUN still gets through every single write. That's a different "
        "problem (tamperWarning, ARCHITECTURE.md §6.2), not a gap in this one."
    )


if __name__ == "__main__":
    main()
