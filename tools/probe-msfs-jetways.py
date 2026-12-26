#!/usr/bin/env python3
"""Read the active airport's jetway placements through the MSFS SimConnect API.

Start MSFS 2024 and load a flight at the target airport before running this tool.
It is read-only: it connects to SimConnect and requests jetway telemetry only.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path


WM_SIMCONNECT = 0x0402
SIMCONNECT_RECV_ID_EXCEPTION = 1
SIMCONNECT_RECV_ID_JETWAY_DATA = 31
SIMCONNECT_EXCEPTION_JETWAY_DATA = 0  # decoded by text supplied by SimConnect


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
        ("lPrivate", wintypes.DWORD),
    ]


class WNDCLASSW(ctypes.Structure):
    pass


LRESULT = getattr(wintypes, "LRESULT", ctypes.c_ssize_t)
WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
WNDPROC = WINFUNCTYPE(
    LRESULT,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
WNDCLASSW._fields_ = [
    ("style", wintypes.UINT),
    ("lpfnWndProc", WNDPROC),
    ("cbClsExtra", ctypes.c_int),
    ("cbWndExtra", ctypes.c_int),
    ("hInstance", getattr(wintypes, "HINSTANCE", wintypes.HANDLE)),
    ("hIcon", getattr(wintypes, "HICON", wintypes.HANDLE)),
    ("hCursor", getattr(wintypes, "HCURSOR", wintypes.HANDLE)),
    ("hbrBackground", getattr(wintypes, "HBRUSH", wintypes.HANDLE)),
    ("lpszMenuName", wintypes.LPCWSTR),
    ("lpszClassName", wintypes.LPCWSTR),
]


class RECV_HEADER(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("size", wintypes.DWORD),
        ("version", wintypes.DWORD),
        ("message_id", wintypes.DWORD),
    ]


class JETWAY_DATA(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("airport_icao", ctypes.c_char * 8),
        ("parking_index", ctypes.c_int32),
        ("latitude", ctypes.c_double),
        ("longitude", ctypes.c_double),
        ("altitude", ctypes.c_double),
        ("pitch", ctypes.c_float),
        ("bank", ctypes.c_float),
        ("heading", ctypes.c_float),
        ("status", ctypes.c_int32),
        ("door", ctypes.c_int32),
        ("exit_door_x", ctypes.c_double),
        ("exit_door_y", ctypes.c_double),
        ("exit_door_z", ctypes.c_double),
        ("main_handle_x", ctypes.c_double),
        ("main_handle_y", ctypes.c_double),
        ("main_handle_z", ctypes.c_double),
        ("secondary_handle_x", ctypes.c_double),
        ("secondary_handle_y", ctypes.c_double),
        ("secondary_handle_z", ctypes.c_double),
        ("wheel_ground_lock_x", ctypes.c_double),
        ("wheel_ground_lock_y", ctypes.c_double),
        ("wheel_ground_lock_z", ctypes.c_double),
        ("jetway_object_id", wintypes.DWORD),
        ("attached_object_id", wintypes.DWORD),
    ]


def simconnect_dll() -> ctypes.WinDLL:
    root = Path(r"D:\MSFS 2024 SDK\SimConnect SDK\lib")
    dll_path = root / "SimConnect.dll"
    if not dll_path.exists():
        raise FileNotFoundError(f"SimConnect client library not found: {dll_path}")
    dll = ctypes.WinDLL(str(dll_path))
    dll.SimConnect_Open.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.c_char_p,
        wintypes.HWND,
        wintypes.DWORD,
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    dll.SimConnect_Open.restype = ctypes.c_long
    dll.SimConnect_RequestJetwayData.argtypes = [
        wintypes.HANDLE,
        ctypes.c_char_p,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_int32),
    ]
    dll.SimConnect_RequestJetwayData.restype = ctypes.c_long
    dll.SimConnect_GetNextDispatch.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    ]
    dll.SimConnect_GetNextDispatch.restype = ctypes.c_long
    dll.SimConnect_Close.argtypes = [wintypes.HANDLE]
    dll.SimConnect_Close.restype = ctypes.c_long
    return dll


def make_window(user32: ctypes.WinDLL) -> tuple[int, WNDPROC]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = getattr(
        wintypes, "HINSTANCE", wintypes.HANDLE
    )
    instance = kernel32.GetModuleHandleW(None)
    class_name = f"UAPJetwayProbe_{time.time_ns()}"

    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        getattr(wintypes, "HINSTANCE", wintypes.HANDLE),
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND

    @WNDPROC
    def window_proc(hwnd, message, wparam, lparam):
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    window_class = WNDCLASSW()
    window_class.lpfnWndProc = window_proc
    window_class.hInstance = instance
    window_class.lpszClassName = class_name
    if not user32.RegisterClassW(ctypes.byref(window_class)):
        raise ctypes.WinError()

    hwnd = user32.CreateWindowExW(
        0,
        class_name,
        class_name,
        0,
        0,
        0,
        0,
        0,
        None,
        None,
        instance,
        None,
    )
    if not hwnd:
        raise ctypes.WinError()
    return hwnd, window_proc


def parse_jetways(buffer: bytes) -> list[dict[str, object]]:
    if len(buffer) < 28:
        raise ValueError(f"Truncated jetway response ({len(buffer)} bytes)")
    array_size = int.from_bytes(buffer[16:20], "little")
    expected_size = 28 + array_size * ctypes.sizeof(JETWAY_DATA)
    if expected_size > len(buffer):
        raise ValueError(
            f"Truncated jetway array: expected {expected_size}, got {len(buffer)}"
        )

    result = []
    for i in range(array_size):
        item = JETWAY_DATA.from_buffer_copy(
            buffer, 28 + i * ctypes.sizeof(JETWAY_DATA)
        )
        result.append(
            {
                "airport": item.airport_icao.split(b"\0", 1)[0].decode("ascii"),
                "parkingIndex": item.parking_index,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "altitude": item.altitude,
                "pitch": item.pitch,
                "bank": item.bank,
                "heading": item.heading,
                "status": item.status,
                "door": item.door,
                "exitDoorRelativePos": [item.exit_door_x, item.exit_door_y, item.exit_door_z],
                "jetwayObjectId": item.jetway_object_id,
                "attachedObjectId": item.attached_object_id,
                "handles": {
                    "main": [item.main_handle_x, item.main_handle_y, item.main_handle_z],
                    "secondary": [
                        item.secondary_handle_x,
                        item.secondary_handle_y,
                        item.secondary_handle_z,
                    ],
                    "wheelGroundLock": [
                        item.wheel_ground_lock_x,
                        item.wheel_ground_lock_y,
                        item.wheel_ground_lock_z,
                    ],
                },
            }
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("airport", nargs="?", default="ZGSZ", help="ICAO (default: ZGSZ)")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    airport = args.airport.upper()
    if len(airport) != 4 or not airport.isascii() or not airport.isalnum():
        parser.error("airport must be a four-character ICAO code")
    if sys.platform != "win32":
        print("This probe requires Windows and the installed MSFS SimConnect SDK.", file=sys.stderr)
        return 2

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PeekMessageW.argtypes = [
        ctypes.POINTER(MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    hwnd, _window_proc = make_window(user32)
    dll = simconnect_dll()
    handle = wintypes.HANDLE()
    result = dll.SimConnect_Open(
        ctypes.byref(handle),
        b"UAP ZGSZ Jetway Probe",
        hwnd,
        WM_SIMCONNECT,
        None,
        0xFFFFFFFF,
    )
    if result < 0:
        print(
            "SimConnect is unavailable. Start MSFS 2024, load a flight at "
            f"{airport}, and run this probe again (HRESULT {result:#x}).",
            file=sys.stderr,
        )
        return 3

    try:
        result = dll.SimConnect_RequestJetwayData(handle, airport.encode("ascii"), 0, None)
        if result < 0:
            raise OSError(f"SimConnect_RequestJetwayData failed: HRESULT {result:#x}")

        deadline = time.monotonic() + args.timeout
        messages = MSG()
        jets: list[dict[str, object]] = []
        errors: list[dict[str, int]] = []
        while time.monotonic() < deadline:
            while user32.PeekMessageW(ctypes.byref(messages), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(messages))
                user32.DispatchMessageW(ctypes.byref(messages))
                if messages.message == WM_SIMCONNECT:
                    while True:
                        data_ptr = ctypes.c_void_p()
                        data_size = wintypes.DWORD()
                        result = dll.SimConnect_GetNextDispatch(
                            handle, ctypes.byref(data_ptr), ctypes.byref(data_size)
                        )
                        if result < 0 or not data_ptr.value:
                            break
                        buffer = ctypes.string_at(data_ptr, data_size.value)
                        header = RECV_HEADER.from_buffer_copy(buffer)
                        if header.message_id == SIMCONNECT_RECV_ID_JETWAY_DATA:
                            jets.extend(parse_jetways(buffer))
                        elif header.message_id == SIMCONNECT_RECV_ID_EXCEPTION:
                            errors.append(
                                {
                                    "code": int.from_bytes(buffer[12:16], "little"),
                                    "sendId": int.from_bytes(buffer[16:20], "little"),
                                    "index": int.from_bytes(buffer[20:24], "little"),
                                }
                            )
            if jets or errors:
                break
            time.sleep(0.01)

        report = {"airport": airport, "count": len(jets), "jetways": jets, "exceptions": errors}
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            args.output.write_text(output + "\n", encoding="utf-8")
        else:
            print(output)
        if not jets:
            print(
                "No jetways were returned. Confirm that a flight is loaded at the "
                "requested airport and retry.",
                file=sys.stderr,
            )
            return 4
        return 0
    finally:
        dll.SimConnect_Close(handle)
        user32.DestroyWindow(hwnd)


if __name__ == "__main__":
    raise SystemExit(main())
