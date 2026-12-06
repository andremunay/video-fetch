"""List what UI Automation clients such as Narrator see in a Video Fetch window.

Run `py -3 tests/uia_probe.py` while the window is open. Uses the native
IUIAutomation client through ctypes, the same provider path Narrator uses.
"""

import argparse
import ctypes
from ctypes import wintypes as w
import json
import sys
import time
import uuid


ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
user32 = ctypes.WinDLL("user32", use_last_error=True)

CONTROL_TYPES = {
    50000: "Button", 50001: "Calendar", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
    50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar", 50011: "MenuItem",
    50012: "ProgressBar", 50013: "RadioButton", 50014: "ScrollBar", 50015: "Slider", 50016: "Spinner",
    50017: "StatusBar", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50022: "ToolTip",
    50023: "Tree", 50024: "TreeItem", 50025: "Custom", 50026: "Group", 50027: "Thumb", 50028: "DataGrid",
    50029: "DataItem", 50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header",
    50035: "HeaderItem", 50036: "Table", 50037: "TitleBar", 50038: "Separator",
}
PROPERTIES = {"ControlType": 30003, "Name": 30005, "AccessKey": 30007, "HasKeyboardFocus": 30008,
              "IsKeyboardFocusable": 30009, "IsEnabled": 30010, "IsOffscreen": 30022, "NativeWindowHandle": 30020,
              "LiveSetting": 30135, "Value": 30045, "RangeValue": 30047}
TREE_SCOPE_DESCENDANTS = 4
TREE_SCOPE_CHILDREN = 2
EVENT_OBJECT_LIVEREGIONCHANGED = 0x8019
WINEVENT_OUTOFCONTEXT = 0


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", w.BYTE * 8)]

    @classmethod
    def parse(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", w.USHORT), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD),
                ("value", ctypes.c_ulonglong), ("extra", ctypes.c_ulonglong)]


ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, w.DWORD)
ole32.CoCreateInstance.argtypes = (ctypes.POINTER(GUID), ctypes.c_void_p, w.DWORD, ctypes.POINTER(GUID),
                                   ctypes.POINTER(ctypes.c_void_p))
ole32.CoCreateInstance.restype = ctypes.HRESULT
oleaut32.VariantClear.argtypes = (ctypes.POINTER(VARIANT),)
CLSID_CUIAutomation = GUID.parse("ff48dba4-60ef-4201-aa87-54103eef594e")
IID_IUIAutomation = GUID.parse("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")


def method(pointer, index, *argtypes):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])


def release(pointer):
    if pointer:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)(table[2])(pointer)


class Automation:
    def __init__(self):
        ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED keeps calls off this thread's queue.
        self.pointer = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_CUIAutomation), None, 1, ctypes.byref(IID_IUIAutomation),
                               ctypes.byref(self.pointer))

    def element(self, hwnd):
        element = ctypes.c_void_p()
        method(self.pointer, 6, w.HWND, ctypes.POINTER(ctypes.c_void_p))(self.pointer, hwnd, ctypes.byref(element))
        return element

    def true_condition(self):
        condition = ctypes.c_void_p()
        method(self.pointer, 21, ctypes.POINTER(ctypes.c_void_p))(self.pointer, ctypes.byref(condition))
        return condition

    def focused(self):
        element = ctypes.c_void_p()
        method(self.pointer, 8, ctypes.POINTER(ctypes.c_void_p))(self.pointer, ctypes.byref(element))
        return element

    def descendants(self, element, scope=TREE_SCOPE_DESCENDANTS):
        condition = self.true_condition()
        array = ctypes.c_void_p()
        try:
            method(element, 6, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                element, scope, condition, ctypes.byref(array))
        finally:
            release(condition)
        length = ctypes.c_int()
        method(array, 3, ctypes.POINTER(ctypes.c_int))(array, ctypes.byref(length))
        items = []
        for index in range(length.value):
            item = ctypes.c_void_p()
            method(array, 4, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(array, index, ctypes.byref(item))
            items.append(item)
        release(array)
        return items

    @staticmethod
    def property(element, name):
        value = VARIANT()
        method(element, 10, ctypes.c_int, ctypes.POINTER(VARIANT))(element, PROPERTIES[name], ctypes.byref(value))
        try:
            if value.vt == 0:
                return None
            if value.vt == 8:  # VT_BSTR
                return ctypes.wstring_at(value.value) if value.value else ""
            if value.vt == 11:  # VT_BOOL
                return bool(value.value & 0xFFFF)
            if value.vt == 3:  # VT_I4
                return ctypes.c_int32(value.value & 0xFFFFFFFF).value
            if value.vt == 5:  # VT_R8
                return ctypes.c_double.from_buffer_copy(value.value.to_bytes(8, "little")).value
            return f"<vt {value.vt}>"
        finally:
            oleaut32.VariantClear(ctypes.byref(value))

    def describe(self, element):
        row = {name: self.property(element, name) for name in PROPERTIES}
        row["ControlType"] = CONTROL_TYPES.get(row["ControlType"], row["ControlType"])
        return row

    def tree(self, hwnd):
        root = self.element(hwnd)
        try:
            rows = []
            for item in self.descendants(root):
                rows.append(self.describe(item))
                release(item)
            return rows
        finally:
            release(root)

    def focused_row(self):
        element = self.focused()
        try:
            return self.describe(element)
        finally:
            release(element)

    def close(self):
        release(self.pointer)


def find_window(title="Video Fetch", class_name="VideoFetchProgressWindow", pid=None, timeout=10):
    deadline = time.monotonic() + timeout
    found = []
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    @callback_type
    def visit(hwnd, _):
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, name, 256)
        if name.value == class_name and user32.IsWindowVisible(hwnd):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if pid is None or owner.value == pid:
                found.append(hwnd)
        return True

    while time.monotonic() < deadline:
        found.clear()
        user32.EnumWindows(visit, 0)
        if found:
            return found[0]
        time.sleep(0.1)
    return None


class LiveRegionRecorder:
    """Count EVENT_OBJECT_LIVEREGIONCHANGED from one process on a message-pumping thread."""

    def __init__(self, pid):
        import threading
        self.events = []
        self.ready = threading.Event()
        self.pid = pid
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread_id = None
        self.thread.start()
        self.ready.wait(5)

    def run(self):
        kernel32 = ctypes.WinDLL("kernel32")
        self.thread_id = kernel32.GetCurrentThreadId()
        hook_type = ctypes.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)

        @hook_type
        def callback(hook, event, hwnd, object_id, child, thread, time_ms):
            length = user32.GetWindowTextLengthW(hwnd)
            text = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, text, length + 1)
            self.events.append((hwnd, object_id, text.value))

        user32.SetWinEventHook.restype = w.HANDLE
        user32.SetWinEventHook.argtypes = (w.DWORD, w.DWORD, w.HMODULE, hook_type, w.DWORD, w.DWORD, w.DWORD)
        hook = user32.SetWinEventHook(EVENT_OBJECT_LIVEREGIONCHANGED, EVENT_OBJECT_LIVEREGIONCHANGED, None,
                                      callback, self.pid, 0, WINEVENT_OUTOFCONTEXT)
        self.ready.set()
        message = w.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        user32.UnhookWinEvent(hook)

    def stop(self):
        user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
        self.thread.join(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args()
    hwnd = find_window(pid=options.pid)
    if not hwnd:
        print("No Video Fetch window found", file=sys.stderr)
        return 1
    automation = Automation()
    root = automation.element(hwnd)
    window = automation.describe(root)
    release(root)
    rows = automation.tree(hwnd)
    if options.json:
        print(json.dumps({"window": window, "descendants": rows}, indent=1, ensure_ascii=False))
    else:
        print(f"Window: {window['ControlType']} {window['Name']!r}")
        print(f"{'ControlType':12} {'Focusable':9} {'Enabled':7} {'Live':4} {'AccessKey':10} Name")
        for row in rows:
            print(f"{row['ControlType']:12} {str(row['IsKeyboardFocusable']):9} {str(row['IsEnabled']):7} "
                  f"{str(row['LiveSetting']):4} {str(row['AccessKey'] or ''):10} {row['Name']!r}")
    automation.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
