"""Windows side of the controller helpers: find the controller's USB drives and send SCSI commands
to them (IOCTL_SCSI_PASS_THROUGH_DIRECT), the same commands the Linux helpers send with SG_IO.

Standard library only (ctypes). Opening a drive for SCSI commands needs administrator rights.
Drives are opened as \\\\.\\PhysicalDriveN; the controller shows up as
  "Gamepad" / "Updater" / "1.00"   update mode (hold L3 and plug in)
  "Generic" / "Bootloader..."      the chip's recovery loader
"""
import ctypes
import re
import sys

if sys.platform != "win32":                      # importable everywhere (tests), usable on Windows
    raise ImportError("winstor is for Windows")

from ctypes import wintypes

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.DeviceIoControl.restype = wintypes.BOOL
k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
k32.CloseHandle.argtypes = [wintypes.HANDLE]

INVALID = wintypes.HANDLE(-1).value
GENERIC_RW, SHARE_RW, OPEN_EXISTING = 0xC0000000, 3, 3
IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
IOCTL_STORAGE_QUERY_PROPERTY = 0x2D1400
DATA_OUT, DATA_IN, DATA_NONE = 0, 1, 2
# errors meaning the device went away (unplugged, or the controller restarted)
GONE_ERRORS = {2, 3, 21, 433, 1167, 31, 1117}
MAX_DRIVES = 32


class SPTD(ctypes.Structure):                    # SCSI_PASS_THROUGH_DIRECT
    _fields_ = [("Length", ctypes.c_uint16), ("ScsiStatus", ctypes.c_uint8), ("PathId", ctypes.c_uint8),
                ("TargetId", ctypes.c_uint8), ("Lun", ctypes.c_uint8), ("CdbLength", ctypes.c_uint8),
                ("SenseInfoLength", ctypes.c_uint8), ("DataIn", ctypes.c_uint8),
                ("DataTransferLength", ctypes.c_uint32), ("TimeOutValue", ctypes.c_uint32),
                ("DataBuffer", ctypes.c_void_p), ("SenseInfoOffset", ctypes.c_uint32),
                ("Cdb", ctypes.c_uint8 * 16)]


class SPTDSense(ctypes.Structure):
    _fields_ = [("sptd", SPTD), ("filler", ctypes.c_uint32), ("sense", ctypes.c_uint8 * 32)]


class ScsiFailed(OSError):
    def __init__(self, msg, gone=False):
        super().__init__(msg)
        self.gone = gone


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def _open(path, access):
    h = k32.CreateFileW(path, access, SHARE_RW, None, OPEN_EXISTING, 0, None)
    if h in (None, INVALID):
        return None, ctypes.get_last_error()
    return h, 0


def describe(path):
    """(vendor, product, revision, removable) of a drive, read without administrator rights; None if absent."""
    h, _ = _open(path, 0)
    if h is None:
        return None
    try:
        query = (ctypes.c_uint32 * 3)(0, 0, 0)           # StorageDeviceProperty, PropertyStandardQuery
        out = ctypes.create_string_buffer(1024)
        n = wintypes.DWORD()
        if not k32.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, query, ctypes.sizeof(query),
                                   out, len(out), ctypes.byref(n), None):
            return None
        raw = out.raw[:n.value]

        def text(off):
            o = int.from_bytes(raw[off:off + 4], "little")
            if not o or o >= len(raw):
                return ""
            return raw[o:raw.index(b"\0", o)].decode("ascii", "replace").strip()
        return text(12), text(16), text(20), bool(raw[10]) if len(raw) > 10 else False
    finally:
        k32.CloseHandle(h)


def drives():
    """[(path, vendor, product, revision, removable)] for every disk drive present."""
    out = []
    for i in range(MAX_DRIVES):
        p = rf"\\.\PhysicalDrive{i}"
        d = describe(p)
        if d:
            out.append((p,) + d)
    return out


def find(vendor, product_prefix, revision=None):
    return [d[0] for d in drives() if d[1] == vendor and d[2].startswith(product_prefix)
            and (revision is None or d[3] == revision)]


def exists(path):
    h, _ = _open(path, 0)
    if h is None:
        return False
    k32.CloseHandle(h)
    return True


class Disk:
    """One open drive; scsi() sends one command."""

    def __init__(self, path):
        self.path = path
        h, err = _open(path, GENERIC_RW)
        if h is None:
            if err == 5:
                raise PermissionError(f"access denied opening {path}: start the app as administrator")
            raise ScsiFailed(f"could not open {path} (Windows error {err})", gone=err in GONE_ERRORS)
        self.h = h

    def close(self):
        if self.h is not None:
            k32.CloseHandle(self.h)
            self.h = None

    def scsi(self, cdb, direction, length, data=None, timeout_ms=5000):
        """direction: 'in', 'out' or None. Returns the bytes read (for 'in')."""
        buf = ctypes.create_string_buffer(bytes(data), length) if data is not None else \
            ctypes.create_string_buffer(max(length, 1))
        s = SPTDSense()
        s.sptd.Length = ctypes.sizeof(SPTD)
        s.sptd.CdbLength = len(cdb)
        s.sptd.SenseInfoLength = 32
        s.sptd.DataIn = {"in": DATA_IN, "out": DATA_OUT}.get(direction, DATA_NONE)
        s.sptd.DataTransferLength = length
        s.sptd.TimeOutValue = max(1, (timeout_ms + 999) // 1000)
        s.sptd.DataBuffer = ctypes.addressof(buf) if length else None
        s.sptd.SenseInfoOffset = SPTDSense.sense.offset
        for i, b in enumerate(cdb):
            s.sptd.Cdb[i] = b
        n = wintypes.DWORD()
        if not k32.DeviceIoControl(self.h, IOCTL_SCSI_PASS_THROUGH_DIRECT, ctypes.byref(s), ctypes.sizeof(s),
                                   ctypes.byref(s), ctypes.sizeof(s), ctypes.byref(n), None):
            err = ctypes.get_last_error()
            gone = err in GONE_ERRORS and not exists(self.path)
            raise ScsiFailed(f"command {cdb[0]:#04x}/{cdb[1]:#04x}: Windows error {err}", gone=gone)
        if s.sptd.ScsiStatus:
            raise ScsiFailed(f"command {cdb[0]:#04x}: SCSI status {s.sptd.ScsiStatus:#x}")
        return buf.raw[:length] if direction == "in" else None


def usb_devices():
    """Set of (instance id, vid, pid, '') for every USB device present (cfgmgr32)."""
    cfg = ctypes.WinDLL("cfgmgr32")
    flags = 0x1 | 0x100                     # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    size = ctypes.c_ulong()
    if cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", flags) != 0 or not size.value:
        return set()
    buf = ctypes.create_unicode_buffer(size.value)
    if cfg.CM_Get_Device_ID_ListW("USB", buf, size.value, flags) != 0:
        return set()
    out = set()
    for inst in buf[:size.value].split("\0"):
        m = re.match(r"USB\\VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", inst)
        if m:
            out.add((inst, m.group(1).lower(), m.group(2).lower(), ""))
    return out
