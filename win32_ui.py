"""Native Win32 controls for the Video Fetch window, through ctypes.

Standard USER and common controls expose names, roles and states to UI
Automation, so Narrator and keyboard navigation work without extra runtimes.
"""

import ctypes
from ctypes import wintypes as w
import os
import sys
import tempfile
import threading
import traceback


user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

WM_DESTROY, WM_SIZE, WM_SETFOCUS, WM_ACTIVATE, WM_CLOSE = 0x0002, 0x0005, 0x0007, 0x0006, 0x0010
WM_SETTEXT, WM_GETTEXT, WM_GETTEXTLENGTH, WM_SETFONT = 0x000C, 0x000D, 0x000E, 0x0030
WM_SETTINGCHANGE, WM_GETMINMAXINFO, WM_COMMAND, WM_TIMER = 0x001A, 0x0024, 0x0111, 0x0113
WM_CTLCOLOREDIT, WM_CTLCOLORSTATIC, WM_DPICHANGED, WM_QUIT = 0x0133, 0x0138, 0x02E0, 0x0012
WM_THEMECHANGED, WM_SYSCOLORCHANGE, WM_KEYDOWN, WM_NEXTDLGCTL = 0x031A, 0x0015, 0x0100, 0x0028
WM_CHAR, WM_SYSKEYDOWN, WM_SYSCHAR, WM_VSCROLL, WM_MOUSEWHEEL = 0x0102, 0x0104, 0x0106, 0x0115, 0x020A
WS_OVERLAPPEDWINDOW, WS_CHILD, WS_VISIBLE, WS_TABSTOP = 0x00CF0000, 0x40000000, 0x10000000, 0x00010000
WS_VSCROLL, WS_BORDER, WS_DISABLED, WS_CLIPCHILDREN, WS_GROUP = 0x00200000, 0x00800000, 0x08000000, 0x02000000, 0x00020000
WS_EX_CLIENTEDGE, WS_EX_CONTROLPARENT = 0x00000200, 0x00010000
ES_MULTILINE, ES_AUTOVSCROLL, ES_AUTOHSCROLL, ES_READONLY = 0x0004, 0x0040, 0x0080, 0x0800
EM_SETSEL, EM_SETREADONLY, EM_REPLACESEL, EM_SCROLLCARET = 0x00B1, 0x00CF, 0x00C2, 0x00B7
SS_LEFT, SS_RIGHT, SS_NOPREFIX = 0x0000, 0x0002, 0x0080
BS_PUSHBUTTON = 0x0000
CBS_DROPDOWNLIST = 0x0003
CB_ADDSTRING, CB_GETCURSEL, CB_RESETCONTENT, CB_SETCURSEL = 0x0143, 0x0147, 0x014B, 0x014E
CB_SETMINVISIBLE, CB_GETDROPPEDSTATE = 0x1701, 0x0157
PBM_SETRANGE32, PBM_SETPOS = 0x0406, 0x0402
SB_VERT, SIF_RANGE, SIF_PAGE, SIF_POS, SIF_TRACKPOS = 1, 0x0001, 0x0002, 0x0004, 0x0010
SB_LINEUP, SB_LINEDOWN, SB_PAGEUP, SB_PAGEDOWN, SB_THUMBPOSITION, SB_THUMBTRACK, SB_TOP, SB_BOTTOM = range(8)
SIZE_MINIMIZED = 1
BN_CLICKED = 0
IDOK = 1
SW_HIDE, SW_SHOW, SW_SHOWNORMAL, SW_SHOWNOACTIVATE, SW_SHOWDEFAULT = 0, 5, 1, 4, 10
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_NOMOVE = 0x0001, 0x0004, 0x0010, 0x0002
COLOR_WINDOW, COLOR_WINDOWTEXT = 5, 8
RDW_INVALIDATE, RDW_ERASE, RDW_ALLCHILDREN = 0x0001, 0x0004, 0x0080
SPI_GETNONCLIENTMETRICS, SPI_GETWORKAREA = 0x0029, 0x0030
CW_USEDEFAULT = -0x80000000
PM_REMOVE = 0x0001
DT_WORDBREAK, DT_CALCRECT, DT_NOPREFIX, DT_EDITCONTROL = 0x0010, 0x0400, 0x0800, 0x2000
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
OBJID_CLIENT, CHILDID_SELF = -4, 0
EVENT_OBJECT_LIVEREGIONCHANGED = 0x8019
WA_INACTIVE = 0
MONITOR_DEFAULTTONEAREST = 2
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
FW_BOLD = 700
IDC_ARROW = 32512


class LOGFONTW(ctypes.Structure):
    _fields_ = [("lfHeight", w.LONG), ("lfWidth", w.LONG), ("lfEscapement", w.LONG), ("lfOrientation", w.LONG),
                ("lfWeight", w.LONG), ("lfItalic", w.BYTE), ("lfUnderline", w.BYTE), ("lfStrikeOut", w.BYTE),
                ("lfCharSet", w.BYTE), ("lfOutPrecision", w.BYTE), ("lfClipPrecision", w.BYTE),
                ("lfQuality", w.BYTE), ("lfPitchAndFamily", w.BYTE), ("lfFaceName", w.WCHAR * 32)]


class NONCLIENTMETRICSW(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("iBorderWidth", ctypes.c_int), ("iScrollWidth", ctypes.c_int),
                ("iScrollHeight", ctypes.c_int), ("iCaptionWidth", ctypes.c_int), ("iCaptionHeight", ctypes.c_int),
                ("lfCaptionFont", LOGFONTW), ("iSmCaptionWidth", ctypes.c_int), ("iSmCaptionHeight", ctypes.c_int),
                ("lfSmCaptionFont", LOGFONTW), ("iMenuWidth", ctypes.c_int), ("iMenuHeight", ctypes.c_int),
                ("lfMenuFont", LOGFONTW), ("lfStatusFont", LOGFONTW), ("lfMessageFont", LOGFONTW),
                ("iPaddedBorderWidth", ctypes.c_int)]


class TEXTMETRICW(ctypes.Structure):
    _fields_ = [("tmHeight", w.LONG), ("tmAscent", w.LONG), ("tmDescent", w.LONG), ("tmInternalLeading", w.LONG),
                ("tmExternalLeading", w.LONG), ("tmAveCharWidth", w.LONG), ("tmMaxCharWidth", w.LONG),
                ("tmWeight", w.LONG), ("tmOverhang", w.LONG), ("tmDigitizedAspectX", w.LONG),
                ("tmDigitizedAspectY", w.LONG), ("tmFirstChar", w.WCHAR), ("tmLastChar", w.WCHAR),
                ("tmDefaultChar", w.WCHAR), ("tmBreakChar", w.WCHAR), ("tmItalic", w.BYTE),
                ("tmUnderlined", w.BYTE), ("tmStruckOut", w.BYTE), ("tmPitchAndFamily", w.BYTE),
                ("tmCharSet", w.BYTE)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR),
                ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HICON)]


class MINMAXINFO(ctypes.Structure):
    _fields_ = [("ptReserved", w.POINT), ("ptMaxSize", w.POINT), ("ptMaxPosition", w.POINT),
                ("ptMinTrackSize", w.POINT), ("ptMaxTrackSize", w.POINT)]


class SCROLLINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("fMask", w.UINT), ("nMin", ctypes.c_int), ("nMax", ctypes.c_int),
                ("nPage", w.UINT), ("nPos", ctypes.c_int), ("nTrackPos", ctypes.c_int)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


class ACTCTXW(ctypes.Structure):
    _fields_ = [("cbSize", w.ULONG), ("dwFlags", w.DWORD), ("lpSource", w.LPCWSTR),
                ("wProcessorArchitecture", w.USHORT), ("wLangId", w.LANGID), ("lpAssemblyDirectory", w.LPCWSTR),
                ("lpResourceName", w.LPCWSTR), ("lpApplicationName", w.LPCWSTR), ("hModule", w.HMODULE)]


class INITCOMMONCONTROLSEX(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("dwICC", w.DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", w.BYTE * 8)]

    @classmethod
    def parse(cls, text):
        import uuid
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class VARIANT(ctypes.Structure):
    # The 16-byte value union is enough for the VT_I4 values used here.
    _fields_ = [("vt", w.USHORT), ("reserved1", w.WORD), ("reserved2", w.WORD), ("reserved3", w.WORD),
                ("lVal", w.LONG), ("padding", w.LONG), ("extra", ctypes.c_void_p)]


def _signature(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = argtypes


_signature(user32.RegisterClassExW, w.ATOM, ctypes.POINTER(WNDCLASSEXW))
_signature(user32.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
           ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_signature(user32.DefWindowProcW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_signature(user32.DestroyWindow, w.BOOL, w.HWND)
_signature(user32.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
_signature(user32.UpdateWindow, w.BOOL, w.HWND)
_signature(user32.IsWindow, w.BOOL, w.HWND)
_signature(user32.IsWindowVisible, w.BOOL, w.HWND)
_signature(user32.IsWindowEnabled, w.BOOL, w.HWND)
_signature(user32.IsIconic, w.BOOL, w.HWND)
_signature(user32.IsZoomed, w.BOOL, w.HWND)
_signature(user32.SetScrollInfo, ctypes.c_int, w.HWND, ctypes.c_int, ctypes.POINTER(SCROLLINFO), w.BOOL)
_signature(user32.GetScrollInfo, w.BOOL, w.HWND, ctypes.c_int, ctypes.POINTER(SCROLLINFO))
_signature(user32.EnableWindow, w.BOOL, w.HWND, w.BOOL)
_signature(user32.SetWindowTextW, w.BOOL, w.HWND, w.LPCWSTR)
_signature(user32.GetWindowTextW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_signature(user32.GetWindowTextLengthW, ctypes.c_int, w.HWND)
_signature(user32.SendMessageW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_signature(user32.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_signature(user32.SetWindowPos, w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
           w.UINT)
_signature(user32.MoveWindow, w.BOOL, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.BOOL)
_signature(user32.RedrawWindow, w.BOOL, w.HWND, ctypes.c_void_p, ctypes.c_void_p, w.UINT)
_signature(user32.GetClientRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_signature(user32.GetWindowRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_signature(user32.SetFocus, w.HWND, w.HWND)
_signature(user32.GetFocus, w.HWND)
_signature(user32.GetMessageW, w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_signature(user32.PeekMessageW, w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
_signature(user32.TranslateMessage, w.BOOL, ctypes.POINTER(w.MSG))
_signature(user32.DispatchMessageW, LRESULT, ctypes.POINTER(w.MSG))
_signature(user32.IsDialogMessageW, w.BOOL, w.HWND, ctypes.POINTER(w.MSG))
_signature(user32.PostQuitMessage, None, ctypes.c_int)
_signature(user32.SetTimer, ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
_signature(user32.KillTimer, w.BOOL, w.HWND, ctypes.c_size_t)
_signature(user32.GetDC, w.HDC, w.HWND)
_signature(user32.ReleaseDC, ctypes.c_int, w.HWND, w.HDC)
_signature(user32.DrawTextW, ctypes.c_int, w.HDC, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.RECT), w.UINT)
_signature(user32.GetSysColorBrush, w.HBRUSH, ctypes.c_int)
_signature(user32.GetSysColor, w.DWORD, ctypes.c_int)
_signature(user32.LoadCursorW, w.HANDLE, w.HINSTANCE, w.LPVOID)
_signature(user32.NotifyWinEvent, None, w.DWORD, w.HWND, w.LONG, w.LONG)
_signature(user32.GetAncestor, w.HWND, w.HWND, w.UINT)
_signature(user32.IsChild, w.BOOL, w.HWND, w.HWND)
_signature(user32.GetNextDlgTabItem, w.HWND, w.HWND, w.HWND, w.BOOL)
_signature(user32.GetKeyState, ctypes.c_short, ctypes.c_int)
_signature(user32.GetDlgCtrlID, ctypes.c_int, w.HWND)
_signature(user32.GetWindowLongW, w.LONG, w.HWND, ctypes.c_int)
_signature(user32.OpenClipboard, w.BOOL, w.HWND)
_signature(user32.CloseClipboard, w.BOOL)
_signature(user32.EmptyClipboard, w.BOOL)
_signature(user32.SetClipboardData, w.HANDLE, w.UINT, w.HANDLE)
_signature(user32.GetClipboardData, w.HANDLE, w.UINT)
_signature(user32.MonitorFromWindow, w.HMONITOR, w.HWND, w.DWORD)
_signature(user32.GetMonitorInfoW, w.BOOL, w.HMONITOR, ctypes.POINTER(MONITORINFO))
_signature(user32.AdjustWindowRectEx, w.BOOL, ctypes.POINTER(w.RECT), w.DWORD, w.BOOL, w.DWORD)
_signature(gdi32.CreateFontIndirectW, w.HFONT, ctypes.POINTER(LOGFONTW))
_signature(gdi32.DeleteObject, w.BOOL, w.HGDIOBJ)
_signature(gdi32.SelectObject, w.HGDIOBJ, w.HDC, w.HGDIOBJ)
_signature(gdi32.GetTextMetricsW, w.BOOL, w.HDC, ctypes.POINTER(TEXTMETRICW))
_signature(gdi32.GetTextExtentPoint32W, w.BOOL, w.HDC, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.SIZE))
_signature(gdi32.SetBkColor, w.COLORREF, w.HDC, w.COLORREF)
_signature(gdi32.SetTextColor, w.COLORREF, w.HDC, w.COLORREF)
_signature(kernel32.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
_signature(kernel32.GlobalAlloc, w.HGLOBAL, w.UINT, ctypes.c_size_t)
_signature(kernel32.GlobalLock, w.LPVOID, w.HGLOBAL)
_signature(kernel32.GlobalUnlock, w.BOOL, w.HGLOBAL)
_signature(kernel32.GlobalFree, w.HGLOBAL, w.HGLOBAL)
_signature(kernel32.CreateActCtxW, w.HANDLE, ctypes.POINTER(ACTCTXW))
_signature(kernel32.ActivateActCtx, w.BOOL, w.HANDLE, ctypes.POINTER(ctypes.c_size_t))
_signature(kernel32.DeactivateActCtx, w.BOOL, w.DWORD, ctypes.c_size_t)
_signature(ole32.CoInitializeEx, ctypes.HRESULT, w.LPVOID, w.DWORD)
_signature(ole32.CoCreateInstance, ctypes.HRESULT, ctypes.POINTER(GUID), w.LPVOID, w.DWORD, ctypes.POINTER(GUID),
           ctypes.POINTER(ctypes.c_void_p))

HINSTANCE = kernel32.GetModuleHandleW(None)
COMMON_CONTROLS_MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <dependency><dependentAssembly>
    <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0"
                      processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
  </dependentAssembly></dependency>
</assembly>
"""
CLSID_ACC_PROP_SERVICES = GUID.parse("b5f8350b-0548-48b1-a6ee-88bd00b4a5e7")
IID_IACC_PROP_SERVICES = GUID.parse("6e26e776-04f0-495d-80e4-3330352e3169")
LIVE_SETTING_PROPERTY = GUID.parse("c12bcd8e-2a8e-4950-8ae7-3625111d58eb")
PROPID_ACC_NAME = GUID.parse("608d3df8-8128-4aa7-a428-f55e49267291")
LIVE_POLITE = 1
CLSCTX_INPROC_SERVER = 1
COINIT_APARTMENTTHREADED = 2

_actctx = None
_comctl32 = None
_class_lock = threading.Lock()
_registered = set()
_windows = {}
_creating = threading.local()
# Read-only multiline edits keep Tab for themselves. Move focus past them so
# keyboard users are never trapped in the activity log.
tab_through = set()
VK_TAB, VK_SHIFT, VK_ESCAPE = 0x09, 0x10, 0x1B
KEYBOARD_MESSAGES = {WM_KEYDOWN, WM_CHAR, WM_SYSKEYDOWN, WM_SYSCHAR}


def set_dpi_awareness():
    """Opt the process into per-monitor v2 DPI scaling before any window exists."""
    try:
        user32.SetProcessDpiAwarenessContext.restype = w.BOOL
        user32.SetProcessDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        if user32.SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
            return
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
        user32.SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    except AttributeError:
        pass


def _activation_context():
    # Python's executables do not request Common Controls 6. Load it through a
    # temporary manifest so controls use visual styles and current UIA proxies.
    global _actctx, _comctl32
    with _class_lock:
        if _actctx is None:
            handle = None
            descriptor, path = tempfile.mkstemp(prefix="video-fetch-", suffix=".manifest")
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as manifest:
                    manifest.write(COMMON_CONTROLS_MANIFEST)
                context = ACTCTXW(cbSize=ctypes.sizeof(ACTCTXW), lpSource=path)
                handle = kernel32.CreateActCtxW(ctypes.byref(context))
            finally:
                os.unlink(path)
            _actctx = handle if handle and handle != w.HANDLE(-1).value else 0
        return _actctx


class activated:
    """Activate Common Controls 6 on the current thread while creating controls."""

    def __enter__(self):
        global _comctl32
        self.cookie = ctypes.c_size_t()
        context = _activation_context()
        self.active = bool(context) and kernel32.ActivateActCtx(context, ctypes.byref(self.cookie))
        if _comctl32 is None:
            _comctl32 = ctypes.WinDLL("comctl32")
            _comctl32.InitCommonControlsEx.argtypes = (ctypes.POINTER(INITCOMMONCONTROLSEX),)
            # ICC_STANDARD_CLASSES | ICC_PROGRESS_CLASS
            _comctl32.InitCommonControlsEx(ctypes.byref(INITCOMMONCONTROLSEX(8, 0x4000 | 0x20)))
        return self

    def __exit__(self, *exc):
        if self.active:
            kernel32.DeactivateActCtx(0, self.cookie.value)


def ensure_com():
    # The UI thread is a single-threaded apartment for accessibility services.
    try:
        ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    except OSError:
        pass  # Already initialized with another threading model.


class AccessibilityAnnotations:
    """Dynamic Annotation through IAccPropServices for names and live regions."""

    def __init__(self):
        ensure_com()
        self.pointer = ctypes.c_void_p()
        try:
            ole32.CoCreateInstance(ctypes.byref(CLSID_ACC_PROP_SERVICES), None, CLSCTX_INPROC_SERVER,
                                   ctypes.byref(IID_IACC_PROP_SERVICES), ctypes.byref(self.pointer))
        except OSError:
            self.pointer = None

    def method(self, index, *argtypes):
        table = ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])

    def live_region(self, hwnd):
        if not self.pointer:
            return False
        value = VARIANT(vt=3, lVal=LIVE_POLITE)  # VT_I4
        set_hwnd_prop = self.method(6, w.HWND, w.DWORD, w.DWORD, GUID, VARIANT)
        try:
            set_hwnd_prop(self.pointer, hwnd, OBJID_CLIENT & 0xFFFFFFFF, CHILDID_SELF, LIVE_SETTING_PROPERTY, value)
        except OSError:
            return False
        return True

    def name(self, hwnd, text):
        if not self.pointer:
            return False
        set_hwnd_prop_str = self.method(7, w.HWND, w.DWORD, w.DWORD, GUID, w.LPCWSTR)
        try:
            set_hwnd_prop_str(self.pointer, hwnd, OBJID_CLIENT & 0xFFFFFFFF, CHILDID_SELF, PROPID_ACC_NAME, text)
        except OSError:
            return False
        return True

    def release(self):
        if self.pointer:
            ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(
                ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][2])(self.pointer)
            self.pointer = None


def announce(hwnd):
    """Tell assistive technology that a live region's text changed."""
    user32.NotifyWinEvent(EVENT_OBJECT_LIVEREGIONCHANGED, hwnd, OBJID_CLIENT, CHILDID_SELF)


@WNDPROC
def _window_procedure(hwnd, message, wparam, lparam):
    window = _windows.get(hwnd)
    if window is None:
        window = getattr(_creating, "window", None)
        if window is not None:
            window.hwnd = hwnd
            _windows[hwnd] = window
    if window is not None:
        try:
            result = window.handle_message(message, wparam, lparam)
        except Exception:
            window.callback_errors.append(traceback.format_exc())
            if sys.stderr:
                traceback.print_exc()
            result = None
        if message == WM_DESTROY:
            _windows.pop(hwnd, None)
        if result is not None:
            return result
    return user32.DefWindowProcW(hwnd, message, wparam, lparam)


def register_class(name):
    with _class_lock:
        if name in _registered:
            return
        cls = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=_window_procedure, hInstance=HINSTANCE,
                          hCursor=user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW)),
                          hbrBackground=user32.GetSysColorBrush(COLOR_WINDOW), lpszClassName=name)
        if not user32.RegisterClassExW(ctypes.byref(cls)):
            raise ctypes.WinError(ctypes.get_last_error())
        _registered.add(name)


def create_top_level(window, class_name, title, width, height):
    register_class(class_name)
    _creating.window = window
    try:
        hwnd = user32.CreateWindowExW(WS_EX_CONTROLPARENT, class_name, title, WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
                                      CW_USEDEFAULT, CW_USEDEFAULT, width, height, None, None, HINSTANCE, None)
    finally:
        _creating.window = None
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    return hwnd


class Control:
    """A child window with the few operations the progress window needs."""

    def __init__(self, parent, class_name, text, style, ex_style=0, ident=0):
        self.parent = parent
        self.ident = ident
        self.hwnd = user32.CreateWindowExW(ex_style, class_name, text, WS_CHILD | style, 0, 0, 0, 0, parent,
                                           w.HMENU(ident), HINSTANCE, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        # Hidden controls are also disabled, so the dialog manager never routes
        # an access key or Enter to them. This is the state to restore on show.
        self.wanted_enabled = not style & WS_DISABLED
        if not style & WS_VISIBLE:
            user32.EnableWindow(self.hwnd, False)

    def text(self):
        length = user32.GetWindowTextLengthW(self.hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(self.hwnd, buffer, length + 1)
        return buffer.value

    def set_text(self, value):
        if self.text() != value:
            user32.SetWindowTextW(self.hwnd, value)
            return True
        return False

    def enabled(self):
        # Whether the control is available when shown. A hidden control is
        # also disabled in Windows until it is shown again.
        return self.wanted_enabled

    def enable(self, flag=True):
        self.wanted_enabled = bool(flag)
        user32.EnableWindow(self.hwnd, self.wanted_enabled and self.visible())

    def visible(self):
        # The control's own state, even while its top-level window is hidden.
        return bool(user32.GetWindowLongW(self.hwnd, -16) & WS_VISIBLE)

    def show(self, flag=True):
        if not flag:
            user32.EnableWindow(self.hwnd, False)
        user32.ShowWindow(self.hwnd, SW_SHOW if flag else SW_HIDE)
        if flag:
            user32.EnableWindow(self.hwnd, self.wanted_enabled)

    def focus(self):
        user32.SetFocus(self.hwnd)

    def focused(self):
        return user32.GetFocus() == self.hwnd

    def send(self, message, wparam=0, lparam=0):
        return user32.SendMessageW(self.hwnd, message, wparam, lparam)

    def place(self, x, y, width, height):
        user32.MoveWindow(self.hwnd, x, y, max(width, 0), max(height, 0), True)

    def window_height(self):
        rect = w.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        return rect.bottom - rect.top


def client_size(hwnd):
    rect = w.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.right - rect.left, rect.bottom - rect.top


def window_dpi(hwnd):
    try:
        user32.GetDpiForWindow.restype = w.UINT
        user32.GetDpiForWindow.argtypes = (w.HWND,)
        return user32.GetDpiForWindow(hwnd) or 96
    except AttributeError:
        return 96


def message_font(dpi, *, bold=False, scale=1.0):
    """Create the system message font at this DPI, honoring the Text size setting."""
    metrics = NONCLIENTMETRICSW(cbSize=ctypes.sizeof(NONCLIENTMETRICSW))
    try:
        function = user32.SystemParametersInfoForDpi
        function.restype = w.BOOL
        function.argtypes = (w.UINT, w.UINT, w.LPVOID, w.UINT, w.UINT)
        found = function(SPI_GETNONCLIENTMETRICS, metrics.cbSize, ctypes.byref(metrics), 0, dpi)
    except AttributeError:
        found = False
    if not found:
        user32.SystemParametersInfoW.restype = w.BOOL
        user32.SystemParametersInfoW.argtypes = (w.UINT, w.UINT, w.LPVOID, w.UINT)
        if user32.SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, metrics.cbSize, ctypes.byref(metrics), 0):
            metrics.lfMessageFont.lfHeight = round(metrics.lfMessageFont.lfHeight * dpi / 96)
        else:
            metrics.lfMessageFont.lfHeight = -round(12 * dpi / 96)
            metrics.lfMessageFont.lfFaceName = "Segoe UI"
    font = metrics.lfMessageFont
    font.lfHeight = round(font.lfHeight * scale)
    if bold:
        font.lfWeight = FW_BOLD
    return gdi32.CreateFontIndirectW(ctypes.byref(font))


class Measure:
    """Measure text in a window's device context with a chosen font."""

    def __init__(self, hwnd):
        self.hwnd = hwnd

    def __enter__(self):
        self.dc = user32.GetDC(self.hwnd)
        self.original = None
        return self

    def __exit__(self, *exc):
        if self.original:
            gdi32.SelectObject(self.dc, self.original)
        user32.ReleaseDC(self.hwnd, self.dc)

    def use(self, font):
        previous = gdi32.SelectObject(self.dc, font)
        if self.original is None:
            self.original = previous

    def line_height(self):
        metrics = TEXTMETRICW()
        gdi32.GetTextMetricsW(self.dc, ctypes.byref(metrics))
        return metrics.tmHeight + metrics.tmExternalLeading

    def width(self, text):
        size = w.SIZE()
        visible = text.replace("&", "")
        gdi32.GetTextExtentPoint32W(self.dc, visible, len(visible), ctypes.byref(size))
        return size.cx

    def wrapped_height(self, text, width):
        rect = w.RECT(0, 0, max(width, 1), 0)
        user32.DrawTextW(self.dc, text or " ", -1, ctypes.byref(rect),
                         DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX | DT_EDITCONTROL)
        return rect.bottom - rect.top


def work_area(hwnd):
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info))
    return info.rcWork


def outer_size(hwnd, width, height):
    rect = w.RECT(0, 0, width, height)
    try:
        function = user32.AdjustWindowRectExForDpi
        function.restype = w.BOOL
        function.argtypes = (ctypes.POINTER(w.RECT), w.DWORD, w.BOOL, w.DWORD, w.UINT)
        function(ctypes.byref(rect), WS_OVERLAPPEDWINDOW, False, WS_EX_CONTROLPARENT, window_dpi(hwnd))
    except AttributeError:
        user32.AdjustWindowRectEx(ctypes.byref(rect), WS_OVERLAPPEDWINDOW, False, WS_EX_CONTROLPARENT)
    return rect.right - rect.left, rect.bottom - rect.top


def set_clipboard_text(hwnd, text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    open_clipboard(hwnd)
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        target = kernel32.GlobalLock(handle)
        ctypes.memmove(target, data, size)
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        user32.CloseClipboard()


def open_clipboard(hwnd):
    # Clipboard history and other viewers briefly open it after each change.
    for _ in range(20):
        if user32.OpenClipboard(hwnd):
            return
        threading.Event().wait(0.05)
    raise ctypes.WinError(ctypes.get_last_error())


def get_clipboard_text(hwnd=None):
    open_clipboard(hwnd)
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def pump(hwnd):
    """Process pending messages without blocking, as a test or modal helper."""
    message = w.MSG()
    while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_REMOVE):
        if message.message == WM_QUIT:
            user32.PostQuitMessage(message.wParam)
            return False
        dispatch(hwnd, message)
    return True


def dispatch(hwnd, message):
    keyboard = message.message in KEYBOARD_MESSAGES
    before = user32.GetFocus() if keyboard else None
    _dispatch(hwnd, message)
    if keyboard:
        # Tab, Shift+Tab and access keys move focus inside the dialog manager.
        # Let the window bring the newly focused control into view.
        after = user32.GetFocus()
        window = _windows.get(hwnd)
        if after and after != before and window is not None and hasattr(window, "focus_moved"):
            try:
                window.focus_moved(after)
            except Exception:
                window.callback_errors.append(traceback.format_exc())
                if sys.stderr:
                    traceback.print_exc()


def _dispatch(hwnd, message):
    if message.hWnd in tab_through:
        if message.message == WM_KEYDOWN and message.wParam == VK_TAB:
            parent = user32.GetAncestor(message.hWnd, 1)  # GA_PARENT
            backward = user32.GetKeyState(VK_SHIFT) < 0
            target = user32.GetNextDlgTabItem(parent, message.hWnd, backward)
            if target:
                user32.SetFocus(target)
            return
        if message.message in (WM_KEYDOWN, WM_CHAR) and message.wParam == VK_ESCAPE:
            # A multiline edit sends WM_CLOSE to its dialog on Escape. In the
            # activity log that would end a running download, so ignore it.
            return
    if hwnd and user32.IsWindow(hwnd) and user32.IsDialogMessageW(hwnd, ctypes.byref(message)):
        return
    user32.TranslateMessage(ctypes.byref(message))
    user32.DispatchMessageW(ctypes.byref(message))


def run_loop(hwnd):
    message = w.MSG()
    while True:
        result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
        if result in (0, -1):
            return
        dispatch(hwnd, message)
