"""Transport = the cable. Two versions with the same methods (CLAUDE.md rule 2):

VisaTransport  real analyzer over GPIB (PyVISA)
SimTransport   built-in simulator

Switching Demo / GPIB only changes which one create_transport() returns.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Protocol

from aq6317.instrument.commands import MAX_WRITE
from aq6317.instrument.simulator import Simulator


DRAIN_TIMEOUT_MS = 1000             # wait this long for a reply that came too late
DRAIN_READS = 50                    # a long data reply comes in several parts


class TransportError(Exception):
    """The connection failed."""


class TransportTimeout(TransportError):
    """No reply in time. The connection itself may still be good."""


class Transport(Protocol):
    def open(self, address: int, timeout_ms: int) -> None: ...
    def close(self) -> None: ...
    def write(self, cmd: str) -> None: ...
    def query(self, cmd: str, timeout_ms: int | None = None) -> str: ...
    def read_stb(self) -> int: ...          # serial poll status byte
    def go_to_local(self) -> None: ...


def _check_length(cmd: str) -> None:
    if len(cmd) > MAX_WRITE:
        raise ValueError(f"write of {len(cmd)} bytes; the limit is {MAX_WRITE}")


def _driver_help(error: Exception) -> str:
    """This 64-bit program cannot load a 32-bit VISA driver, although NI MAX lists it (NI-VISA
    works with 64-bit programs from version 4.4)."""
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    only_32 = (windows / "SysWOW64" / "visa32.dll").is_file() and not (windows / "System32" / "visa64.dll").is_file()
    what = ("The VISA driver on this PC works with 32-bit programs only (NI-VISA before 4.4 is like that)."
            if only_32 else "No 64-bit VISA driver found.")
    return (f"{what} Install the newest 64-bit driver and restart the PC: NI-488.2 with NI-VISA (NI "
            f"adapter) or Keysight IO Libraries (Keysight adapter). ({error})")


class VisaTransport:
    """GPIB through the installed VISA driver (NI-VISA or Keysight IO Libraries).

    Never sends a device clear: DCL / SDC resets the analyzer like a power-on (manual p. 9-60).
    """

    def __init__(self, resource_manager=None, board: int = 0):
        self._rm = resource_manager          # tests pass a fake one
        self._inst = None
        self.board = board                   # 0 = GPIB0, the first adapter in the PC
        self._late = False                   # a query got no reply in time: it may still come

    def _manager(self):
        if self._rm is None:
            try:
                import pyvisa
                self._rm = pyvisa.ResourceManager()
            except (ImportError, ValueError, OSError) as e:
                raise TransportError(_driver_help(e)) from e
        return self._rm

    def open(self, address: int, timeout_ms: int) -> None:
        manager = self._manager()
        self._late = False
        self._inst = self._call(lambda: manager.open_resource(
            f"GPIB{self.board}::{address}::INSTR", read_termination="\r\n", write_termination="\r\n",
            timeout=timeout_ms))

    def find(self) -> list[tuple[int, int]]:
        """(board, address) of every instrument on the GPIB adapters of this PC. VISA only looks
        for devices that listen; nothing is sent to them."""
        manager = self._manager()
        names = self._call(lambda: manager.list_resources("GPIB?*INSTR"))
        found = (re.fullmatch(r"GPIB(\d+)::(\d+)::INSTR", name) for name in names)
        return sorted((int(m.group(1)), int(m.group(2))) for m in found if m)

    def close(self) -> None:
        inst, self._inst = self._inst, None
        if inst is not None:
            self._call(inst.close)

    def write(self, cmd: str) -> None:
        _check_length(cmd)
        self._call(lambda: self._device().write(cmd))

    def query(self, cmd: str, timeout_ms: int | None = None) -> str:
        _check_length(cmd)
        inst = self._device()
        self._drop_late_reply()
        normal = inst.timeout
        try:
            if timeout_ms is not None:
                inst.timeout = timeout_ms
            return self._call(lambda: inst.query(cmd))
        except TransportTimeout:
            self._late = True
            raise
        finally:
            if timeout_ms is not None:
                self._call(lambda: setattr(inst, "timeout", normal))

    def _drop_late_reply(self) -> None:
        """After a timeout the reply may still wait in the analyzer. Without this the next query
        would read it and every value after it would be wrong. (A device clear is not allowed.)"""
        if not self._late:
            return
        inst = self._device()
        normal = inst.timeout
        try:
            inst.timeout = DRAIN_TIMEOUT_MS
            for _ in range(DRAIN_READS):
                self._call(inst.read_raw)
            raise TransportError("the analyzer keeps sending data that was not asked for")
        except TransportTimeout:                 # nothing left
            self._late = False
        finally:
            self._call(lambda: setattr(inst, "timeout", normal))

    def read_stb(self) -> int:
        return int(self._call(lambda: self._device().read_stb()))

    def go_to_local(self) -> None:
        """GTL to this device only. Never local lockout (LLO)."""
        from pyvisa.constants import RENLineOperation
        self._call(lambda: self._device().control_ren(RENLineOperation.address_gtl))

    def _device(self):
        if self._inst is None:
            raise TransportError("not connected")
        return self._inst

    @staticmethod
    def _call(action):
        """Run a PyVISA call; turn its errors into ours."""
        from pyvisa import errors
        from pyvisa.constants import StatusCode
        try:
            return action()
        except errors.VisaIOError as e:
            kind = TransportTimeout if e.error_code == StatusCode.error_timeout else TransportError
            raise kind(str(e)) from e
        except (errors.Error, OSError, UnicodeDecodeError) as e:
            raise TransportError(str(e)) from e


class SimTransport:
    def __init__(self, simulator: Simulator | None = None):
        self.simulator = simulator or Simulator()
        self._open = False

    def open(self, address: int, timeout_ms: int) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def write(self, cmd: str) -> None:
        self._check_open()
        _check_length(cmd)
        self.simulator.receive(cmd + "\r\n")

    def query(self, cmd: str, timeout_ms: int | None = None) -> str:
        self.write(cmd)
        reply = self.simulator.talk()
        if reply is None:
            raise TransportTimeout(f"no reply to {cmd}")
        return reply.removesuffix("\r\n")

    def read_stb(self) -> int:
        self._check_open()
        return self.simulator.serial_poll()

    def go_to_local(self) -> None:
        self._check_open()

    def _check_open(self) -> None:
        if not self._open:
            raise TransportError("not connected")


def create_transport(demo: bool, spectrum: str = "FBG", board: int = 0) -> Transport:
    return SimTransport(Simulator(spectrum)) if demo else VisaTransport(board=board)
