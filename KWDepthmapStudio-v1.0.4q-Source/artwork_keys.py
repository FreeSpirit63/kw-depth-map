# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
import ctypes
from ctypes import wintypes
import os
from pathlib import Path

from depth_output import atomic_output


KEY_NAMES = {
    "OpenAI": ("openai", "OPENAI_API_KEY"),
    "Google Gemini": ("gemini", "GEMINI_API_KEY"),
}


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protected_data(data, encrypt):
    if os.name != "nt":
        raise OSError("Saving keys is supported only on Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    function.argtypes = [
        ctypes.POINTER(DataBlob), wintypes.LPCWSTR if encrypt else ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, result = DataBlob(len(data), buffer), DataBlob()
    try:
        if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(ctypes.addressof(buffer), 0, len(buffer))
        if result.data:
            ctypes.memset(result.data, 0, result.size)
            kernel.LocalFree(result.data)


def key_path(provider):
    folder = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DepthMapStudio" / "artwork-keys"
    return folder / f"{KEY_NAMES[provider][0]}.bin"


def key_status(provider):
    try:
        data = key_path(provider).read_bytes()
    except FileNotFoundError:
        return os.environ.get(KEY_NAMES[provider][1], ""), False
    return protected_data(data, False).decode("utf-8"), True


def save_key(provider, value):
    path = key_path(provider)
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as temp:
        temp.write_bytes(protected_data(value.encode("utf-8"), True))


def forget_key(provider):
    key_path(provider).unlink(missing_ok=True)
