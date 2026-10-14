"""Unit tests for common.py — the connection helper and register map
every attack script imports.

The register-map sync test mirrors
`backend/test/frontendWorldConstantsSync.test.js`'s approach (regex-extract
the other language's source at test time): common.py's own docstring says
its addresses "match backend/src/registers.js exactly," but nothing
previously caught it if one side changed without the other.
"""

import re
from pathlib import Path

import pytest
from pymodbus.exceptions import ModbusException

import common

REGISTERS_JS_PATH = Path(__file__).parent.parent / "backend" / "src" / "registers.js"


def _extract_object_block(source, name):
    match = re.search(rf"const {name} = Object\.freeze\(\{{(.*?)\}}\);", source, re.DOTALL)
    assert match, (
        f"registers.js no longer declares `const {name} = Object.freeze({{...}});` "
        "— update this test's regex if it was intentionally refactored"
    )
    return {key: int(value) for key, value in re.findall(r"(\w+):\s*(\d+)", match.group(1))}


def _extract_const(source, name):
    match = re.search(rf"const {name} = (\d+);", source)
    assert match, f"registers.js no longer declares `const {name} = <number>;`"
    return int(match.group(1))


@pytest.fixture(scope="module")
def registers_js_source():
    return REGISTERS_JS_PATH.read_text()


def test_unit_id_matches_registers_js(registers_js_source):
    assert common.UNIT_ID == _extract_const(registers_js_source, "UNIT_ID")


def test_coil_addresses_match_registers_js(registers_js_source):
    coils = _extract_object_block(registers_js_source, "COILS")
    assert common.RUN == coils["RUN"]
    assert common.MOTOR == coils["MOTOR"]
    assert common.NOZZLE == coils["NOZZLE"]
    assert common.MOTOR_MAINTENANCE == coils["MOTOR_MAINTENANCE"]
    assert common.NOZZLE_MAINTENANCE == coils["NOZZLE_MAINTENANCE"]


def test_discrete_input_addresses_match_registers_js(registers_js_source):
    discrete_inputs = _extract_object_block(registers_js_source, "DISCRETE_INPUTS")
    assert common.LEVEL == discrete_inputs["LEVEL"]
    assert common.CONTACT == discrete_inputs["CONTACT"]


class _FakeClient:
    """Stand-in for pymodbus's ModbusTcpClient — connect()/close() only,
    since that's all common.connect()/run_until_interrupted() touch."""

    def __init__(self, connect_result=True):
        self._connect_result = connect_result
        self.closed = False

    def connect(self):
        return self._connect_result

    def close(self):
        self.closed = True


def test_connect_returns_client_on_success(monkeypatch):
    fake = _FakeClient(connect_result=True)
    monkeypatch.setattr(common, "ModbusTcpClient", lambda host, port: fake)
    assert common.connect("127.0.0.1", 502) is fake


def test_connect_exits_on_failure(monkeypatch, capsys):
    fake = _FakeClient(connect_result=False)
    monkeypatch.setattr(common, "ModbusTcpClient", lambda host, port: fake)
    with pytest.raises(SystemExit) as exc_info:
        common.connect("127.0.0.1", 502)
    assert exc_info.value.code == 1
    assert "Unable to connect" in capsys.readouterr().err


def test_run_until_interrupted_stops_on_keyboard_interrupt_and_closes_client():
    fake = _FakeClient()
    calls = []

    def step():
        calls.append(None)
        if len(calls) == 3:
            raise KeyboardInterrupt

    common.run_until_interrupted(fake, step)

    assert len(calls) == 3
    assert fake.closed is True


def test_run_until_interrupted_handles_modbus_exception_and_closes_client(capsys):
    fake = _FakeClient()

    def step():
        raise ModbusException("connection lost")

    common.run_until_interrupted(fake, step)  # must not raise

    assert fake.closed is True
    assert "Connection lost" in capsys.readouterr().err
