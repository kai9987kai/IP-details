"""Check a local Windows bundle's CPU, launch, empty profile and normal exit.

Run from the repository with Python on a Windows desktop. The test starts
a temporary copy so it cannot close another instance with the same title.
"""

import argparse
import ctypes
import hashlib
import os
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path


def machine(binary: Path) -> str:
    with binary.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Missing DOS header")
        stream.seek(60)
        stream.seek(struct.unpack("<I", stream.read(4))[0])
        if stream.read(4) != b"PE\0\0":
            raise ValueError("Missing PE header")
        ident = struct.unpack("<H", stream.read(2))[0]
        return {0xAA64: "arm64", 0x8664: "x64", 0x014C: "x86"}[ident]


def app_window(executable: Path):
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def inspect(hwnd, unused):
        if not user.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        user.GetWindowTextW(hwnd, title, len(title))
        if "IP Details" not in title.value and "IP-Details" not in title.value:
            return True
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return True
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buffer))
            if (
                kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
                and Path(buffer.value) == executable
            ):
                result.append((hwnd, title.value))
                return False
        finally:
            kernel.CloseHandle(handle)
        return True

    user.EnumWindows(inspect, 0)
    return result[0] if result else (None, None)


@contextmanager
def temporary_bundle(binary: Path):
    with tempfile.TemporaryDirectory(prefix="ip-details-test-") as temp:
        root = Path(temp).resolve()
        exe = root / binary.name
        shutil.copyfile(binary, exe)
        try:
            yield exe
        finally:
            # Windows on ARM may keep an emulated executable mapped after
            # the process exits. Retry only the matching disposable copy.
            deadline = time.monotonic() + 90
            while True:
                try:
                    exe.unlink(missing_ok=True)
                    break
                except OSError as exc:
                    if getattr(exc, "winerror", None) not in (5, 32, 33) or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.5)


def check(binary: Path):
    cpu = machine(binary)
    if not binary.stem.endswith("-" + cpu):
        raise ValueError(f"Binary architecture {cpu} does not match its name.")
    with temporary_bundle(binary) as exe:
        root = exe.parent
        profile = root / "profile"
        db = profile / "details.sqlite3"
        with subprocess.Popen(
            [str(exe)], cwd=root, env={**os.environ, "IP_DETAILS_HOME": str(profile)}
        ) as process:
            end = time.monotonic() + 35
            hwnd = None
            try:
                while process.poll() is None and time.monotonic() < end:
                    hwnd, title = app_window(exe)
                    if hwnd:
                        break
                    time.sleep(0.2)
                if not hwnd or not title.startswith("IP Details") or not db.is_file():
                    raise RuntimeError(f"Expected the dashboard and a new local database. Got {title!r}.")
                time.sleep(0.5)
                if process.poll() is not None or not ctypes.windll.user32.IsWindowVisible(hwnd):
                    raise RuntimeError("Dashboard exited unexpectedly.")
            finally:
                if hwnd:
                    ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                elif process.poll() is None:
                    process.terminate()
            if process.wait(timeout=30) != 0:
                raise RuntimeError("The bundle did not close normally.")
        connection = sqlite3.connect(db)
        try:
            for table in ("targets", "snapshots"):
                if connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]:
                    raise RuntimeError(f"Unexpected {table} entries on first launch.")
        finally:
            connection.close()
    print(f"PASS  {binary.name}  {cpu}  {hashlib.sha256(binary.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundles", nargs="+", type=Path)
    for file in parser.parse_args().bundles:
        check(file)
