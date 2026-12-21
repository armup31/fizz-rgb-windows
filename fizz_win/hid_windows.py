import ctypes
import sys
import threading
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .logger import get_logger
from .protocol import PERKEY_PACKET_LEN, PID, VID

IS_WINDOWS = sys.platform == "win32"
_log = get_logger("hid")


@dataclass
class HidDeviceInfo:
    path: str
    vendor_id: int
    product_id: int
    version_number: int
    usage_page: int
    usage: int
    feature_report_len: int
    output_report_len: int
    input_report_len: int


class BaseHidTransport:
    def connect(self) -> bool:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def is_connected(self) -> bool:
        raise NotImplementedError

    def device_info(self) -> Optional[dict]:
        raise NotImplementedError

    def send_feature_report(self, frame: bytes) -> bool:
        raise NotImplementedError


class MockHidTransport(BaseHidTransport):
    def __init__(self) -> None:
        self._connected = True
        self.frames_sent = 0
        self.last_frame: Optional[bytes] = None

    def connect(self) -> bool:
        self._connected = True
        return True

    def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def device_info(self) -> Optional[dict]:
        return {
            "mode": "mock",
            "path": "mock://redragon-k617-fizz",
            "vendorId": f"0x{VID:04X}",
            "productId": f"0x{PID:04X}",
            "featureReportLen": PERKEY_PACKET_LEN,
            "framesSent": self.frames_sent,
        }

    def send_feature_report(self, frame: bytes) -> bool:
        if len(frame) != PERKEY_PACKET_LEN:
            raise ValueError(f"Invalid frame length: {len(frame)}")
        self.last_frame = bytes(frame)
        self.frames_sent += 1
        return True


if IS_WINDOWS:
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("InterfaceClassGuid", GUID),
            ("Flags", wintypes.DWORD),
            ("Reserved", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class HIDD_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Size", wintypes.ULONG),
            ("VendorID", wintypes.USHORT),
            ("ProductID", wintypes.USHORT),
            ("VersionNumber", wintypes.USHORT),
        ]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wintypes.USHORT),
            ("UsagePage", wintypes.USHORT),
            ("InputReportByteLength", wintypes.USHORT),
            ("OutputReportByteLength", wintypes.USHORT),
            ("FeatureReportByteLength", wintypes.USHORT),
            ("Reserved", wintypes.USHORT * 17),
            ("NumberLinkCollectionNodes", wintypes.USHORT),
            ("NumberInputButtonCaps", wintypes.USHORT),
            ("NumberInputValueCaps", wintypes.USHORT),
            ("NumberInputDataIndices", wintypes.USHORT),
            ("NumberOutputButtonCaps", wintypes.USHORT),
            ("NumberOutputValueCaps", wintypes.USHORT),
            ("NumberOutputDataIndices", wintypes.USHORT),
            ("NumberFeatureButtonCaps", wintypes.USHORT),
            ("NumberFeatureValueCaps", wintypes.USHORT),
            ("NumberFeatureDataIndices", wintypes.USHORT),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    _hid = ctypes.WinDLL("hid", use_last_error=True)

    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    HIDP_STATUS_SUCCESS = 0x00110000

    _hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    _hid.HidD_GetHidGuid.restype = None

    _setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(GUID),
        wintypes.LPCWSTR,
        wintypes.HWND,
        wintypes.DWORD,
    ]
    _setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p

    _setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(GUID),
        wintypes.DWORD,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ]
    _setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL

    _setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    _setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL

    _setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    _setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    _kernel32.CreateFileW.restype = ctypes.c_void_p

    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDD_ATTRIBUTES)]
    _hid.HidD_GetAttributes.restype = wintypes.BOOLEAN

    _hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    _hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN

    _hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    _hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN

    _hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    _hid.HidP_GetCaps.restype = wintypes.LONG

    _hid.HidD_SetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
    _hid.HidD_SetFeature.restype = wintypes.BOOLEAN


def enumerate_k617_devices(vid: int = VID, pid: int = PID) -> List[HidDeviceInfo]:
    if not IS_WINDOWS:
        return []

    hid_guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))

    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid),
        None,
        None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if not dev_info or dev_info == INVALID_HANDLE_VALUE:
        return []

    found: List[HidDeviceInfo] = []
    try:
        index = 0
        while True:
            iface_data = SP_DEVICE_INTERFACE_DATA()
            iface_data.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not _setupapi.SetupDiEnumDeviceInterfaces(
                dev_info, None, ctypes.byref(hid_guid), index, ctypes.byref(iface_data)
            ):
                break
            index += 1

            required_size = wintypes.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info,
                ctypes.byref(iface_data),
                None,
                0,
                ctypes.byref(required_size),
                None,
            )
            if required_size.value == 0:
                continue

            buf = ctypes.create_string_buffer(required_size.value)
            cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            ctypes.memmove(buf, ctypes.byref(wintypes.DWORD(cb_size)), 4)

            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info,
                ctypes.byref(iface_data),
                buf,
                required_size.value,
                None,
                None,
            ):
                continue

            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)

            handle = _kernel32.CreateFileW(
                path,
                0,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if not handle or handle == INVALID_HANDLE_VALUE:
                continue

            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if not _hid.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                    continue
                if attrs.VendorID != vid or attrs.ProductID != pid:
                    continue

                usage_page = 0
                usage = 0
                feat_len = 0
                out_len = 0
                in_len = 0
                preparsed = ctypes.c_void_p(0)
                if _hid.HidD_GetPreparsedData(handle, ctypes.byref(preparsed)):
                    try:
                        caps = HIDP_CAPS()
                        if _hid.HidP_GetCaps(preparsed, ctypes.byref(caps)) == HIDP_STATUS_SUCCESS:
                            usage_page = caps.UsagePage
                            usage = caps.Usage
                            feat_len = caps.FeatureReportByteLength
                            out_len = caps.OutputReportByteLength
                            in_len = caps.InputReportByteLength
                    finally:
                        _hid.HidD_FreePreparsedData(preparsed)

                found.append(
                    HidDeviceInfo(
                        path=path,
                        vendor_id=attrs.VendorID,
                        product_id=attrs.ProductID,
                        version_number=attrs.VersionNumber,
                        usage_page=usage_page,
                        usage=usage,
                        feature_report_len=feat_len,
                        output_report_len=out_len,
                        input_report_len=in_len,
                    )
                )
            finally:
                _kernel32.CloseHandle(handle)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(dev_info)

    return found


def score_device_candidate(info: HidDeviceInfo) -> Tuple[int, int, int, int]:
    exact_len = 1 if info.feature_report_len == PERKEY_PACKET_LEN else 0
    ge_len = 1 if info.feature_report_len >= PERKEY_PACKET_LEN else 0
    is_mi01 = 1 if "mi_01" in info.path.lower() else 0
    is_vendor_page = 1 if info.usage_page >= 0xFF00 else 0
    return (exact_len, is_mi01, is_vendor_page, ge_len)


class WindowsHidTransport(BaseHidTransport):
    def __init__(self, vid: int = VID, pid: int = PID) -> None:
        self.vid = vid
        self.pid = pid
        self._lock = threading.Lock()
        self._handle: Optional[int] = None
        self._info: Optional[HidDeviceInfo] = None
        self._tx_buf: Optional[ctypes.Array] = None
        self._consecutive_failures = 0
        self.frames_sent = 0
        self.frames_failed = 0
        self.last_error: Optional[str] = None

    def _open_path(self, path: str) -> Optional[int]:
        if not IS_WINDOWS:
            return None
        for access in (GENERIC_READ | GENERIC_WRITE, 0):
            handle = _kernel32.CreateFileW(
                path,
                access,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle and handle != INVALID_HANDLE_VALUE:
                return handle
        return None

    def connect(self) -> bool:
        if not IS_WINDOWS:
            self.last_error = "Windows HID transport requires Windows"
            return False

        # Enumerate outside the lock so status queries never stall on SetupAPI
        candidates = enumerate_k617_devices(self.vid, self.pid)
        with self._lock:
            self._close_locked()
            if not candidates:
                self.last_error = f"Device {self.vid:04X}:{self.pid:04X} not found"
                return False

            candidates.sort(key=score_device_candidate, reverse=True)
            for candidate in candidates:
                handle = self._open_path(candidate.path)
                if handle is not None:
                    self._handle = handle
                    self._info = candidate
                    self._tx_buf = None
                    self._consecutive_failures = 0
                    self.last_error = None
                    _log.info("Connected HID %s (featureReportLen=%d)", candidate.path, candidate.feature_report_len)
                    return True

            self.last_error = "Found K617 device but could not open HID handle"
            _log.warning(self.last_error)
            return False

    def _close_locked(self) -> None:
        if self._handle is not None and IS_WINDOWS:
            try:
                _kernel32.CloseHandle(self._handle)
            except Exception:
                pass
        self._handle = None
        self._info = None
        self._tx_buf = None

    def disconnect(self) -> None:
        with self._lock:
            self._close_locked()

    def is_connected(self) -> bool:
        with self._lock:
            return self._handle is not None

    def device_info(self) -> Optional[dict]:
        with self._lock:
            if not self._info:
                return None
            return {
                "mode": "windows-hid",
                "path": self._info.path,
                "vendorId": f"0x{self._info.vendor_id:04X}",
                "productId": f"0x{self._info.product_id:04X}",
                "usagePage": f"0x{self._info.usage_page:04X}",
                "usage": f"0x{self._info.usage:04X}",
                "featureReportLen": self._info.feature_report_len,
                "framesSent": self.frames_sent,
            }

    def send_feature_report(self, frame: bytes) -> bool:
        if not IS_WINDOWS:
            return False
        if len(frame) != PERKEY_PACKET_LEN:
            raise ValueError(f"Expected {PERKEY_PACKET_LEN} bytes, got {len(frame)}")

        with self._lock:
            if self._handle is None:
                return False

            report_len = self._info.feature_report_len if self._info and self._info.feature_report_len > 0 else PERKEY_PACKET_LEN
            target_len = max(report_len, len(frame))
            if self._tx_buf is None or len(self._tx_buf) != target_len:
                self._tx_buf = ctypes.create_string_buffer(target_len)
            ctypes.memmove(self._tx_buf, frame, len(frame))
            if target_len > len(frame):
                ctypes.memset(ctypes.addressof(self._tx_buf) + len(frame), 0, target_len - len(frame))
            buf = self._tx_buf

            for attempt in range(3):
                ok = _hid.HidD_SetFeature(self._handle, buf, target_len)
                if ok:
                    self._consecutive_failures = 0
                    self.frames_sent += 1
                    return True
                err = ctypes.get_last_error()
                self.last_error = f"HidD_SetFeature failed (Win32 error {err})"
                if attempt < 2:
                    time.sleep(0.002)

            self._consecutive_failures += 1
            self.frames_failed += 1
            _log.warning("%s (consecutive=%d)", self.last_error, self._consecutive_failures)
            if self._consecutive_failures >= 3:
                _log.warning("Closing HID handle after 3 consecutive failures")
                self._close_locked()
            return False
