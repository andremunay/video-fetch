"""Responsive Windows front end for the shared Video Fetch workflow."""

from contextlib import redirect_stdout
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic, sleep
from urllib.parse import urlsplit
from xml.etree import ElementTree

import package_runtime
from process_output import output_lines
from progress_events import ERROR_CODES, event_sink, report
from video_fetch import candidate_label, run
from windows_job import WindowsJob

if os.name == "nt":
    import win32_ui as ui


def worker():
    # The parent installs the job before sending the first command. Only the
    # structured event writer uses stdout, including when a dependency logs.
    wire = sys.stdout

    def send(event):
        print(json.dumps(event, ensure_ascii=True), file=wire, flush=True)

    def choose(candidates, *, confirm_single=False):
        if len(candidates) == 1 and not confirm_single:
            return candidates[0]
        titles = [f"{candidate_label(item)}  [{item.kind}]  {item.url}" for item in candidates]
        report("choices", "Choose a title", titles=titles)
        index = json.loads(sys.stdin.readline())
        return candidates[index] if isinstance(index, int) and 0 <= index < len(candidates) else None

    def retry_unfiltered(allow_continue=False):
        answer = json.loads(sys.stdin.readline())
        return "continue" if allow_continue and answer == "continue" else answer is True

    with redirect_stdout(sys.stderr):
        event_sink.set(send)
        try:
            return run(json.loads(sys.stdin.readline()), choose, retry_unfiltered)
        except Exception as error:
            report("error", f"The run stopped: {error}", code="unexpected")
            return 1


def worker_event(line):
    event = json.loads(line)

    def text(value):
        # Window text APIs stop at NUL and need encodable (non-surrogate) text.
        return isinstance(value, str) and "\x00" not in value and value.encode("utf-8")

    if not isinstance(event, dict) or not text(event.get("kind")):
        raise ValueError("Expected a worker event with a kind")
    kind = event["kind"]
    if kind not in {"folder", "html", "rendered", "stage", "note", "choices", "retry", "transfer",
                    "success", "cancelled", "error"}:
        raise ValueError(f"Unknown worker event: {kind}")
    if event.get("message") != "" and not text(event.get("message")):
        raise ValueError("Expected a message")
    if ("stage" in event or kind in {"stage", "transfer"}) and not text(event.get("stage")):
        raise ValueError("Expected a stage")
    if "code" in event and (kind != "error" or not isinstance(event["code"], str) or event["code"] not in ERROR_CODES):
        raise ValueError("Unknown error code")
    if "input" in event and event["input"] != "direct media":
        raise ValueError("Unknown input type")
    if "formats" in event and not text(event["formats"]):
        raise ValueError("Expected format text")
    if kind == "folder" and not text(event.get("folder")):
        raise ValueError("Expected a run folder")
    if kind in {"html", "rendered", "success"} and not text(event.get("path")):
        raise ValueError("Expected a file path")
    if kind == "choices":
        titles = event.get("titles")
        if not isinstance(titles, list) or not titles or not all(map(text, titles)):
            raise ValueError("Expected a list of titles")
    if kind == "transfer":
        percent = event.get("percent")
        if ("percent" not in event or type(event.get("finished")) is not bool or
                percent is not None and (type(percent) not in {int, float} or not 0 <= percent <= 100)):
            raise ValueError("Invalid transfer progress")
    return event


class RunWorker:
    def __init__(self, url):
        self.events = SimpleQueue()
        self.input_lock = Lock()
        self.scratch = TemporaryDirectory(prefix="video-fetch-run-")
        python = Path(sys.executable).with_name("python.exe")
        # Keep temporary downloader metadata and Chromium profiles under a
        # parent-owned directory, including when the worker cannot unwind.
        env = {**os.environ, **dict.fromkeys(("TMP", "TEMP", "TMPDIR"), self.scratch.name),
               "PYTHONIOENCODING": "utf-8"}
        try:
            self.process = subprocess.Popen([python, "-B", "-u", str(Path(__file__).resolve()), "--worker"], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                            env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            self.scratch.cleanup()
            raise
        try:
            self.job = WindowsJob(self.process.pid)
        except OSError:
            self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.scratch.cleanup()
            raise
        Thread(target=self.receive).start()
        try:
            self.send(url)
        except OSError:
            self.stop()
            raise

    def send(self, value):
        with self.input_lock:
            if self.process.stdin.closed:
                raise BrokenPipeError("The worker has stopped")
            self.process.stdin.write(json.dumps(value) + "\n")
            self.process.stdin.flush()

    def receive(self):
        try:
            with self.process.stdout:
                for line in output_lines(self.process):
                    self.events.put(worker_event(line))
        except (ValueError, OSError, RecursionError) as error:
            self.events.put({"kind": "error", "message": f"Could not read worker progress: {error}",
                             "code": "unexpected"})
            self.stop()
        finally:
            status = self.process.wait()
            self.stop()
            with self.input_lock:
                try:
                    self.process.stdin.close()
                except BrokenPipeError:
                    pass
            # Job termination may release the last child's file handle just
            # after the worker exits. Retry on this background thread.
            for attempt in range(21):
                try:
                    self.scratch.cleanup()
                    break
                except OSError as error:
                    if attempt == 20:
                        self.events.put({"kind": "note", "message": f"Could not clean {self.scratch.name}: {error}"})
                    else:
                        sleep(0.1)
            self.events.put({"kind": "exit", "status": status})

    def stop(self):
        self.job.close()


# Plain next steps for each failure category. Package installs are repaired
# from Windows Settings; source checkouts install the named component.
NEXT_ACTIONS = {
    "invalid-url": "Check that the link is complete and try again.",
    "http-error": "The site did not return a usable page. Open the link in a web browser to check it, then try again.",
    "network": "Check your internet connection, then try again.",
    "no-media": "This page has no downloadable video. Choose View HTML to see what was saved.",
    "browser-missing": "Install or repair Microsoft Edge or Google Chrome, then try again.",
    "dependency-missing": "Repair or reinstall Video Fetch from Settings > Apps.",
    "download-failed": "Try again later. If it fails again, choose Copy support summary and report the problem.",
    "output-folder": "Check that your Downloads folder is available and has free space, then try again.",
    "unexpected": "Try again. If it fails again, choose Copy support summary and report the problem.",
}
SOURCE_DEPENDENCY_ACTION = "Install the missing component named in the activity list, then try again."
KNOWN_STAGES = {
    "URL entry", "Page retrieval", "Saving original HTML", "Site discovery", "Static discovery", "Browser discovery",
    "Title selection", "Preparing download", "Browser download", "Merging video and audio", "FFmpeg verification",
    "Output folder",
}
TRANSFER_STAGE = re.compile(r"(Video and audio|Video|Audio|Media) transfer\b")


def next_action(code, *, packaged=None):
    if packaged is None:
        packaged = package_runtime.ROOT is not None
    if code == "dependency-missing" and not packaged:
        return SOURCE_DEPENDENCY_ACTION
    return NEXT_ACTIONS.get(code, NEXT_ACTIONS["unexpected"])


def site_host(url):
    """Return only the lowercase host name of a URL, or None."""
    try:
        host = urlsplit(url.strip()).hostname
        if host:
            host = host.encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None
    if host and re.fullmatch(r"[a-z0-9.-]{1,253}|[0-9a-f:.]{2,45}", host):
        return host
    return None


def summary_stage(stage):
    if stage in KNOWN_STAGES:
        return stage
    if stage and (match := TRANSFER_STAGE.match(stage)):
        return match.group(0)
    return "Other" if stage else "None"


def support_summary(*, version, windows, outcome, stage, code, input_kind, host):
    """Build the support text only from structured, non-identifying fields."""
    failed = outcome in {"Failed", "Cancelled"}
    return "\r\n".join((
        "Video Fetch support summary",
        f"App version: {version}",
        f"Windows: {windows}",
        f"Outcome: {outcome}",
        f"Failed stage: {summary_stage(stage) if failed else 'None'}",
        f"Error code: {code if code in ERROR_CODES else 'None'}",
        f"Input type: {input_kind}",
        f"Site host: {host or 'Not available'}",
    ))


def package_version():
    """Return the installed package's four-part version, or None outside a readable package."""
    if package_runtime.ROOT is None:
        return None
    try:
        identity = ElementTree.parse(package_runtime.ROOT / "AppxManifest.xml").getroot().find(
            "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}Identity")
        version = identity.get("Version") if identity is not None else None
        if version and re.fullmatch(r"\d+(\.\d+){3}", version):
            return version
    except (OSError, ElementTree.ParseError):
        pass
    return None


# The publisher's notice, as in LICENSE. The Windows SDK terms for the Microsoft runtime
# inside yt-dlp require a valid copyright notice on the program.
COPYRIGHT = "Copyright © 2026 andremunay"


def copyright_line():
    version = package_version()
    return f"Video Fetch {version} · {COPYRIGHT}" if version else f"Video Fetch · {COPYRIGHT}"


def app_version():
    if package_runtime.ROOT is not None:
        return package_version() or "package (version unavailable)"
    try:
        result = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12"], cwd=package_runtime.APP,
                                capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        described = result.stdout.strip()
        if result.returncode == 0 and re.fullmatch(r"[\w.+-]{1,80}", described):
            return f"source {described}"
    except (OSError, subprocess.SubprocessError):
        pass
    return "source"


def windows_build():
    try:
        version = sys.getwindowsversion()
        return f"{version.major}.{version.minor}.{version.build}"
    except AttributeError:
        return "Not Windows"


TIMER_ID = 1
POLL_MS = 75
UNKNOWN_TOTAL_ANNOUNCE_SECONDS = 10
URL_LABEL = "&Paste the link to a video page or video file"


class ProgressWindow:
    CLASS_NAME = "VideoFetchProgressWindow"

    def __init__(self, *, show=True, quit_on_close=False):
        ui.ensure_com()
        self.callback_errors = []
        self.ready = False
        self.quit_on_close = quit_on_close
        self.annotations = ui.AccessibilityAnnotations()
        self.handlers = {}
        self.font = self.bold = None
        self.saved_focus = None
        self.laying_out = False
        self.grow_pending = False
        self.required_height = self.minimum_width = self.detail_height = 0
        self.detail_width = 1
        # Vertical scroll offset, and each control's top and height in the
        # scrolled content, for windows too short for enlarged text.
        self.scroll_y = self.line = 0
        self.positions = {}
        self.hwnd = ui.create_top_level(self, self.CLASS_NAME, "Video Fetch", 0, 0)
        self.dpi = ui.window_dpi(self.hwnd)
        with ui.activated():
            self.create_controls()
        # Narrator reads these politely when their text changes.
        self.live_regions = [self.annotations.live_region(control.hwnd) for control in (self.status, self.detail)]
        self.annotations.name(self.progress.hwnd, "Download progress")
        self.active = None
        self.folder = self.html = self.rendered = self.video = None
        self.discovering_since = None
        self.stage = "URL entry"
        self.outcome = None
        self.code = None
        self.formats = None
        self.input_kind = None
        self.submitted = ""
        self.stopping = False
        self.last_transfer = None
        self.announced_bucket = self.announced_at = None
        self.result = None
        self.awaiting_retry = False
        self.choosing = False
        self.details_open = False
        self.finished_once = False
        self.ready = True
        self.apply_fonts()
        self.initial_size()
        if show:
            # Honor the launcher's requested show state, as Start and shortcuts expect.
            ui.user32.ShowWindow(self.hwnd, ui.SW_SHOWDEFAULT)
            ui.user32.UpdateWindow(self.hwnd)
        self.focus_control(self.url)

    # Controls are created in tab order. Each label precedes the field it names.
    def create_controls(self):
        child = self.hwnd
        identifiers = iter(range(100, 200))  # Button command IDs, unique within this window.

        def label(text, style=0):
            return ui.Control(child, "STATIC", text, ui.WS_VISIBLE | ui.SS_LEFT | style)

        def button(text, handler, *, visible=True, enabled=True):
            ident = next(identifiers)
            style = ui.WS_TABSTOP | ui.BS_PUSHBUTTON | (ui.WS_VISIBLE if visible else 0)
            control = ui.Control(child, "BUTTON", text, style | (0 if enabled else ui.WS_DISABLED), ident=ident)
            self.handlers[ident] = handler
            return control

        def field(style=0, *, visible=True):
            control = ui.Control(child, "EDIT", "", ui.WS_TABSTOP | ui.ES_AUTOHSCROLL | style |
                                 (ui.WS_VISIBLE if visible else 0), ui.WS_EX_CLIENTEDGE)
            return control

        self.url_label = label(URL_LABEL)
        self.url = field()
        self.start_button = button("&Download", self.start)
        self.status = label("Ready", ui.SS_NOPREFIX)
        self.progress = ui.Control(child, "msctls_progress32", "", ui.WS_VISIBLE)
        self.progress.send(ui.PBM_SETRANGE32, 0, 1000)
        self.detail = label("", ui.SS_NOPREFIX)
        self.elapsed = ui.Control(child, "STATIC", "", ui.WS_VISIBLE | ui.SS_RIGHT | ui.SS_NOPREFIX)
        self.choice_label = ui.Control(child, "STATIC", "Choose a &title", ui.SS_LEFT)
        self.choice = ui.Control(child, "COMBOBOX", "", ui.WS_TABSTOP | ui.WS_VSCROLL | ui.CBS_DROPDOWNLIST)
        self.choice.send(ui.CB_SETMINVISIBLE, 8)
        self.select_button = button("Do&wnload title", self.select, visible=False)
        self.retry = button("&Retry without filtering", self.retry_unfiltered, visible=False)
        self.continue_titles = button("C&ontinue with available titles",
                                      lambda: self.retry_unfiltered(answer="continue"), visible=False)
        self.location_label = ui.Control(child, "STATIC", "Saved video", ui.SS_LEFT | ui.SS_NOPREFIX)
        self.location = field(ui.ES_READONLY, visible=False)
        self.open_video = button("Open &video", self.open_saved_video, enabled=False)
        self.open = button("Open &folder", self.open_folder, enabled=False)
        self.copy_summary = button("Cop&y support summary", self.copy_support_summary, enabled=False)
        self.details = button("Show d&etails", self.toggle_details)
        # Notices ship only in the package. A source checkout has no button.
        self.notices = button("Not&ices", self.open_notices) if package_runtime.ROOT is not None else None
        self.cancel = button("&Cancel", self.interrupt, enabled=False)
        self.format_label = ui.Control(child, "STATIC", "Selected format", ui.SS_LEFT | ui.SS_NOPREFIX)
        self.format = field(ui.ES_READONLY, visible=False)
        self.view = button("View &HTML", lambda: self.view_html(self.html), visible=False, enabled=False)
        self.rendered_view = button("View re&ndered HTML", lambda: self.view_html(self.rendered),
                                    visible=False, enabled=False)
        # Created before the Activity label, so Narrator reads it first and the label
        # stays directly before the Activity log.
        self.copyright = label(copyright_line(), ui.SS_NOPREFIX)
        self.history_label = label("Activity", ui.SS_NOPREFIX)
        self.history = ui.Control(child, "EDIT", "", ui.WS_VISIBLE | ui.WS_TABSTOP | ui.WS_VSCROLL | ui.ES_MULTILINE |
                                  ui.ES_AUTOVSCROLL | ui.ES_READONLY, ui.WS_EX_CLIENTEDGE)
        self.history.send(0x00C5, 0x7FFFFFFE)  # EM_SETLIMITTEXT
        ui.tab_through.add(self.history.hwnd)
        self.labels = {self.url.hwnd: self.url_label.hwnd, self.choice.hwnd: self.choice_label.hwnd,
                       self.location.hwnd: self.location_label.hwnd, self.format.hwnd: self.format_label.hwnd,
                       self.history.hwnd: self.history_label.hwnd}
        self.text_controls = [self.url_label, self.url, self.start_button, self.progress, self.detail, self.elapsed,
                              self.choice_label, self.choice, self.select_button, self.retry, self.continue_titles,
                              self.location_label, self.location, self.open_video, self.open, self.copy_summary,
                              self.details, self.cancel, self.format_label, self.format, self.view,
                              self.rendered_view, self.copyright, self.history_label, self.history]
        if self.notices:
            self.text_controls.append(self.notices)

    # Window procedure ------------------------------------------------------
    def handle_message(self, message, wparam, lparam):
        if message == ui.WM_COMMAND:
            ident, notification = wparam & 0xFFFF, (wparam >> 16) & 0xFFFF
            if lparam and notification == ui.BN_CLICKED and ident in self.handlers:
                # Only a shown button acts, whatever routed the click to it.
                if ui.user32.GetWindowLongW(lparam, -16) & ui.WS_VISIBLE and ui.user32.IsWindowEnabled(lparam):
                    self.handlers[ident]()
                return 0
            if not lparam and ident == ui.IDOK and self.ready:
                # Enter activates the focused button, starts from the URL and
                # downloads the title chosen in the list.
                focus = ui.user32.GetFocus()
                button = self.handlers.get(ui.user32.GetDlgCtrlID(focus)) if focus else None
                if focus == self.url.hwnd:
                    self.start()
                elif focus == self.choice.hwnd:
                    self.select()
                elif button and ui.user32.IsWindowEnabled(focus) and ui.user32.IsChild(self.hwnd, focus):
                    button()
                return 0
            return None
        if message == ui.WM_TIMER and wparam == TIMER_ID:
            if self.active:
                self.poll()
            return 0
        if message == ui.WM_SIZE and self.ready:
            # A minimized window has no client area. Keep the last layout for restore.
            if wparam != ui.SIZE_MINIMIZED:
                self.layout(grow=self.grow_pending)
            return 0
        if message == ui.WM_GETMINMAXINFO and self.ready:
            info = ui.MINMAXINFO.from_address(lparam)
            width, height = ui.outer_size(self.hwnd, self.minimum_width, self.required_height)
            # Content taller than the work area scrolls instead of leaving the screen.
            area = ui.work_area(self.hwnd)
            height = min(height, area.bottom - area.top, info.ptMaxTrackSize.y or height)
            info.ptMinTrackSize.x, info.ptMinTrackSize.y = width, height
            return 0
        if message == ui.WM_VSCROLL and not lparam:
            self.handle_scroll(wparam & 0xFFFF)
            return 0
        if message == ui.WM_MOUSEWHEEL and self.scrollable():
            delta = ctypes.c_short((wparam >> 16) & 0xFFFF).value
            self.scroll_to(self.scroll_y - round(delta * 3 * self.line / 120))
            return 0
        if message == ui.WM_DPICHANGED:
            self.dpi = wparam & 0xFFFF
            if self.ready:
                self.apply_fonts(resize=False)
            rect = ui.w.RECT.from_address(lparam)
            ui.user32.SetWindowPos(self.hwnd, None, rect.left, rect.top, rect.right - rect.left,
                                   rect.bottom - rect.top, ui.SWP_NOZORDER | ui.SWP_NOACTIVATE)
            if self.ready:
                self.layout(grow=True)
            return 0
        if message == ui.WM_SETTINGCHANGE and self.ready:
            # Text size and other font settings arrive here.
            self.apply_fonts()
            return None
        if message in (ui.WM_CTLCOLORSTATIC, ui.WM_CTLCOLOREDIT):
            ui.gdi32.SetTextColor(wparam, ui.user32.GetSysColor(ui.COLOR_WINDOWTEXT))
            ui.gdi32.SetBkColor(wparam, ui.user32.GetSysColor(ui.COLOR_WINDOW))
            return ui.user32.GetSysColorBrush(ui.COLOR_WINDOW)
        if message == ui.WM_ACTIVATE:
            if wparam & 0xFFFF == ui.WA_INACTIVE:
                focus = ui.user32.GetFocus()
                if focus and ui.user32.IsChild(self.hwnd, focus):
                    self.saved_focus = focus
            return None
        if message == ui.WM_SETFOCUS and self.ready:
            target = self.saved_focus
            if not (target and ui.user32.IsWindow(target) and ui.user32.IsWindowVisible(target)
                    and ui.user32.IsWindowEnabled(target)):
                target = self.url.hwnd
            ui.user32.SetFocus(target)
            self.ensure_visible(target)
            return 0
        if message == ui.WM_CLOSE:
            self.close()
            return 0
        if message == ui.WM_DESTROY:
            ui.tab_through.discard(self.history.hwnd)
            if self.active:
                self.active.stop()
            self.release_fonts()
            self.annotations.release()
            if self.quit_on_close:
                ui.user32.PostQuitMessage(0)
            return 0
        return None

    # Fonts and layout ------------------------------------------------------
    def release_fonts(self):
        for font in (self.font, self.bold):
            if font:
                ui.gdi32.DeleteObject(font)
        self.font = self.bold = None

    def apply_fonts(self, resize=True):
        old = (self.font, self.bold)
        self.font = ui.message_font(self.dpi)
        self.bold = ui.message_font(self.dpi, bold=True, scale=1.15)
        for control in self.text_controls:
            control.send(ui.WM_SETFONT, self.font, 0)
        self.status.send(ui.WM_SETFONT, self.bold, 0)
        for font in old:
            if font:
                ui.gdi32.DeleteObject(font)
        if resize:
            self.layout(grow=True)

    def scaled(self, value):
        return round(value * self.dpi / 96)

    def initial_size(self):
        with ui.Measure(self.hwnd) as measure:
            measure.use(self.font)
            label = measure.width(URL_LABEL)
            line = measure.line_height()
        area = ui.work_area(self.hwnd)
        width = max(label + self.scaled(320), line * 48)
        width = min(width, area.right - area.left - self.scaled(40))
        self.layout(apply=False, width=width)
        height = self.required_height + line * 6
        outer_width, outer_height = ui.outer_size(self.hwnd, width, height)
        outer_height = min(outer_height, area.bottom - area.top - self.scaled(20))
        self.laying_out = True
        try:
            ui.user32.SetWindowPos(self.hwnd, None, area.left + self.scaled(60), area.top + self.scaled(40),
                                   outer_width, outer_height, ui.SWP_NOZORDER | ui.SWP_NOACTIVATE)
            self.fit_in_work_area()
        finally:
            self.laying_out = False
        self.layout()

    def layout(self, *, apply=True, width=None, grow=False, _depth=0):
        if self.laying_out or not self.font:
            return
        client_width, client_height = ui.client_size(self.hwnd)
        if apply and (ui.user32.IsIconic(self.hwnd) or client_width <= 0 or client_height <= 0):
            # Measuring a minimized window's empty client would replace the
            # minimum size with a huge one. Lay out again when it is restored.
            self.grow_pending = self.grow_pending or grow
            return
        width = width or client_width
        pad, gap, small = self.scaled(12), self.scaled(8), self.scaled(4)
        inner = max(width - 2 * pad, 1)
        places = []
        with ui.Measure(self.hwnd) as measure:
            measure.use(self.font)
            line = measure.line_height()
            edit_height = line + self.scaled(10)
            button_height = line + self.scaled(12)

            def button_width(control):
                return min(max(measure.width(control.text()) + self.scaled(28), self.scaled(88)), inner)

            def text_height(control, available):
                return max(measure.wrapped_height(control.text().replace("&", ""), available), line)

            def flow(buttons, top):
                x, bottom = pad, top
                for control in buttons:
                    size = button_width(control)
                    if x > pad and x + size > pad + inner:
                        x, top = pad, bottom + small
                    places.append((control, x, top, size, button_height))
                    bottom = top + button_height
                    x += size + gap
                return bottom

            def field_row(label, control, trailing, top):
                # Labels sit above their fields so long text wraps instead of clipping.
                height = text_height(label, inner)
                places.append((label, pad, top, inner, height))
                top += height + small
                trailing_width = button_width(trailing) if trailing else 0
                if trailing and inner - trailing_width - gap >= line * 8:
                    field_height = max(edit_height, control_height(control))
                    places.append((control, pad, top, inner - trailing_width - gap, field_height))
                    places.append((trailing, pad + inner - trailing_width, top, trailing_width, button_height))
                    return top + max(field_height, button_height)
                field_height = max(edit_height, control_height(control))
                places.append((control, pad, top, inner, field_height))
                top += field_height
                if trailing:
                    places.append((trailing, pad, top + small, trailing_width, button_height))
                    top += small + button_height
                return top

            def control_height(control):
                return self.choice.window_height() if control is self.choice else edit_height

            y = pad
            y = field_row(self.url_label, self.url, self.start_button, y) + gap
            measure.use(self.bold)
            status_height = max(measure.wrapped_height(self.status.text(), inner), line)
            measure.use(self.font)
            places.append((self.status, pad, y, inner, status_height))
            y += status_height + small
            places.append((self.progress, pad, y, inner, self.scaled(16)))
            y += self.scaled(16) + small
            elapsed_width = min(measure.width("Discovery · 0000 s") + self.scaled(8), inner // 3)
            self.detail_width = inner - elapsed_width - gap
            detail_height = self.detail_height = text_height(self.detail, self.detail_width)
            places.append((self.detail, pad, y, inner - elapsed_width - gap, detail_height))
            places.append((self.elapsed, pad + inner - elapsed_width, y, elapsed_width, line))
            y += detail_height + gap
            if self.choosing:
                y = field_row(self.choice_label, self.choice, self.select_button, y) + gap
            if self.awaiting_retry:
                buttons = [self.retry] + ([self.continue_titles] if self.continue_titles.visible() else [])
                y = flow(buttons, y) + gap
            if self.location.visible():
                y = field_row(self.location_label, self.location, None, y) + gap
            actions = [self.open_video, self.open, self.copy_summary, self.details]
            if self.notices:
                actions.append(self.notices)
            y = flow(actions + [self.cancel], y) + gap
            if self.details_open:
                y = field_row(self.format_label, self.format, None, y) + small
                y = flow([self.view, self.rendered_view], y) + gap
            # The copyright line shares the Activity label's row when it fits. Otherwise it
            # wraps on its own lines above the label, which stays directly above the log.
            notice_width = measure.width(self.copyright.text()) + self.scaled(4)
            beside = inner - notice_width - gap
            if beside >= measure.width(self.history_label.text()) + gap:
                label_height = text_height(self.history_label, beside)
                places.append((self.history_label, pad, y, beside, label_height))
                places.append((self.copyright, pad + inner - notice_width, y, notice_width, line))
                y += max(label_height, line) + small
            else:
                notice_height = text_height(self.copyright, inner)
                places.append((self.copyright, pad, y, inner, notice_height))
                y += notice_height + small
                label_height = text_height(self.history_label, inner)
                places.append((self.history_label, pad, y, inner, label_height))
                y += label_height + small
            minimum_history = line * 3 + self.scaled(10)
            self.required_height = y + minimum_history + pad
            self.minimum_width = max(self.scaled(260), max(button_width(c) for c in actions) + 2 * pad)
            history_height = max(client_height - y - pad, minimum_history)
            places.append((self.history, pad, y, inner, history_height))
        self.line = line
        if not apply:
            return
        self.grow_pending = False
        if _depth < 3:
            # Growing the window or showing or hiding the scroll bar changes the
            # client size. Lay out again at the new size.
            if grow and self.required_height > client_height and self.grow_window(client_width):
                return self.layout(_depth=_depth + 1)
            if self.update_scroll(client_height) != (client_width, client_height):
                return self.layout(_depth=_depth + 1)
        self.positions = {control.hwnd: (top, height) for control, _, top, _, height in places}
        self.laying_out = True
        try:
            for control, x, top, size, height in places:
                if control is self.choice:
                    height += line * 10  # Room for the dropped list.
                control.place(x, top - self.scroll_y, size, height)
        finally:
            self.laying_out = False
        # Sibling controls do not clip each other, so a control moved over a
        # sibling that has not moved yet can keep stale pixels. Repaint them all.
        ui.user32.RedrawWindow(self.hwnd, None, None, ui.RDW_INVALIDATE | ui.RDW_ERASE | ui.RDW_ALLCHILDREN)

    def grow_window(self, client_width):
        """Grow toward the required height within the work area. Return whether the size changed."""
        if ui.user32.IsZoomed(self.hwnd):
            return False
        area = ui.work_area(self.hwnd)
        rect = ui.w.RECT()
        ui.user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        _, outer_height = ui.outer_size(self.hwnd, client_width, self.required_height)
        outer_height = min(outer_height, area.bottom - area.top)
        if outer_height <= rect.bottom - rect.top:
            return False
        self.laying_out = True
        try:
            ui.user32.SetWindowPos(self.hwnd, None, 0, 0, rect.right - rect.left, outer_height,
                                   ui.SWP_NOZORDER | ui.SWP_NOACTIVATE | ui.SWP_NOMOVE)
            self.fit_in_work_area()
        finally:
            self.laying_out = False
        return True

    def fit_in_work_area(self):
        # Move up just enough that the bottom edge, and the controls there, stay on screen.
        area = ui.work_area(self.hwnd)
        rect = ui.w.RECT()
        ui.user32.GetWindowRect(self.hwnd, ctypes.byref(rect))
        top = max(min(rect.top, area.bottom - (rect.bottom - rect.top)), area.top)
        if top != rect.top:
            ui.user32.SetWindowPos(self.hwnd, None, rect.left, top, 0, 0,
                                   ui.SWP_NOZORDER | ui.SWP_NOACTIVATE | ui.SWP_NOSIZE)

    def update_scroll(self, client_height):
        """Show a scroll bar only when the content is taller than the client. Return the new client size."""
        self.scroll_y = min(max(self.scroll_y, 0), max(self.required_height - client_height, 0))
        info = ui.SCROLLINFO(cbSize=ctypes.sizeof(ui.SCROLLINFO), fMask=ui.SIF_RANGE | ui.SIF_PAGE | ui.SIF_POS,
                             nMin=0, nMax=max(self.required_height - 1, 0), nPage=client_height, nPos=self.scroll_y)
        self.laying_out = True
        try:
            # Without SIF_DISABLENOSCROLL the bar hides when the page covers the range.
            ui.user32.SetScrollInfo(self.hwnd, ui.SB_VERT, ctypes.byref(info), True)
        finally:
            self.laying_out = False
        return ui.client_size(self.hwnd)

    def scrollable(self):
        return self.required_height > ui.client_size(self.hwnd)[1]

    def scroll_to(self, y):
        limit = max(self.required_height - ui.client_size(self.hwnd)[1], 0)
        y = min(max(int(y), 0), limit)
        if y != self.scroll_y:
            self.scroll_y = y
            self.layout()

    def handle_scroll(self, request):
        _, client_height = ui.client_size(self.hwnd)
        line = self.line or self.scaled(16)
        if request in (ui.SB_THUMBTRACK, ui.SB_THUMBPOSITION):
            info = ui.SCROLLINFO(cbSize=ctypes.sizeof(ui.SCROLLINFO), fMask=ui.SIF_TRACKPOS)
            ui.user32.GetScrollInfo(self.hwnd, ui.SB_VERT, ctypes.byref(info))
            self.scroll_to(info.nTrackPos)
            return
        targets = {ui.SB_LINEUP: self.scroll_y - line, ui.SB_LINEDOWN: self.scroll_y + line,
                   ui.SB_PAGEUP: self.scroll_y - client_height + line,
                   ui.SB_PAGEDOWN: self.scroll_y + client_height - line,
                   ui.SB_TOP: 0, ui.SB_BOTTOM: self.required_height}
        if request in targets:
            self.scroll_to(targets[request])

    def ensure_visible(self, hwnd):
        """Scroll the focused control fully into view."""
        while hwnd and hwnd not in self.positions and ui.user32.IsChild(self.hwnd, hwnd):
            hwnd = ui.user32.GetAncestor(hwnd, 1)  # GA_PARENT, for a control's own child window
        if hwnd not in self.positions:
            return
        top, height = self.positions[hwnd]
        label = self.labels.get(hwnd)
        _, client_height = ui.client_size(self.hwnd)
        margin = self.scaled(4)
        if label in self.positions and top + height - self.positions[label][0] + 2 * margin <= client_height:
            # Show the field's label with it when both fit.
            height += top - self.positions[label][0]
            top = self.positions[label][0]
        if top - margin < self.scroll_y or height + 2 * margin > client_height:
            self.scroll_to(top - margin)
        elif top + height + margin > self.scroll_y + client_height:
            self.scroll_to(top + height + margin - client_height)

    def focus_moved(self, hwnd):
        # Called after a key moved focus, such as Tab or an access key.
        if ui.user32.IsChild(self.hwnd, hwnd):
            self.saved_focus = hwnd
            self.ensure_visible(hwnd)

    def focus_control(self, control):
        """Focus a control, remember it for reactivation and bring it into view."""
        control.focus()
        self.saved_focus = control.hwnd
        self.ensure_visible(control.hwnd)

    def refresh_layout(self):
        self.layout(grow=True)

    # Accessible state helpers ---------------------------------------------
    def set_status(self, text):
        if self.status.set_text(text):
            self.refresh_layout()
            ui.announce(self.status.hwnd)

    def set_detail(self, text, *, announce=False):
        if self.detail.set_text(text) and self.font:
            if ui.user32.IsIconic(self.hwnd):
                self.grow_pending = True  # Measure and lay out when the window is restored.
            else:
                with ui.Measure(self.hwnd) as measure:
                    measure.use(self.font)
                    height = max(measure.wrapped_height(text, self.detail_width), measure.line_height())
                if height != self.detail_height:
                    self.refresh_layout()
        if announce:
            ui.announce(self.detail.hwnd)

    def set_progress(self, percent):
        self.progress.send(ui.PBM_SETPOS, int(round((percent or 0) * 10)))

    def progress_value(self):
        return self.progress.send(0x0408, 0) / 10  # PBM_GETPOS

    def keep_focus(self, *controls, fallback=None):
        focus = ui.user32.GetFocus()
        if any(focus == control.hwnd for control in controls):
            self.focus_control(fallback or self.url)

    def set_enabled(self, control, flag, *, fallback=None):
        if not flag:
            self.keep_focus(control, fallback=fallback)
        control.enable(flag)

    def set_visible(self, control, flag, *, fallback=None):
        if not flag:
            self.keep_focus(control, fallback=fallback)
        control.show(flag)

    def log(self, message):
        end = self.history.send(ui.WM_GETTEXTLENGTH)
        self.history.send(ui.EM_SETSEL, end, end)
        text = ("\r\n" if end else "") + message.replace("\r\n", "\n").replace("\n", "\r\n")
        buffer = ctypes.create_unicode_buffer(text)
        self.history.send(ui.EM_REPLACESEL, 0, ctypes.addressof(buffer))
        self.history.send(ui.EM_SCROLLCARET)

    def history_lines(self):
        return self.history.text().splitlines()

    # Run control -----------------------------------------------------------
    def start(self):
        if self.active:
            return
        self.history.set_text("")
        self.folder = self.html = self.rendered = self.video = None
        self.last_transfer = self.outcome = self.code = self.formats = self.input_kind = self.result = None
        self.discovering_since = None
        self.announced_bucket = self.announced_at = None
        self.elapsed.set_text("")
        self.set_detail("")
        self.set_progress(0)
        self.stopping = False
        self.stage = "URL entry"
        self.submitted = self.url.text()
        for control in (self.open, self.open_video, self.view, self.rendered_view, self.copy_summary):
            self.set_enabled(control, False)
        self.format.set_text("")
        self.location.set_text("")
        self.set_visible(self.location, False)
        self.set_visible(self.location_label, False)
        self.set_status("Starting")
        try:
            self.active = RunWorker(self.submitted)
        except OSError as error:
            # A terminal failure like any other, so the summary can be copied.
            # Only the structured outcome reaches the summary, not this error text.
            self.log(f"Could not start the run: {error}")
            self.outcome, self.code, self.result = "error", "unexpected", "Failed"
            self.finished_once = True
            self.copy_summary.enable(True)
            self.set_status(f"Failed · Could not start the run. {next_action(self.code)}")
            self.focus_control(self.url)
            return
        self.url.send(ui.EM_SETREADONLY, 1)
        self.cancel.enable(True)
        self.set_enabled(self.start_button, False, fallback=self.cancel)
        ui.user32.SetTimer(self.hwnd, TIMER_ID, POLL_MS, None)
        self.refresh_layout()

    def show_choices(self, titles):
        self.choice.send(ui.CB_RESETCONTENT)
        for title in titles:
            buffer = ctypes.create_unicode_buffer(title)
            self.choice.send(ui.CB_ADDSTRING, 0, ctypes.addressof(buffer))
        self.choice.send(ui.CB_SETCURSEL, 0)
        self.choosing = True
        for control in (self.choice_label, self.choice, self.select_button):
            control.show(True)
        self.refresh_layout()
        self.focus_control(self.choice)

    def hide_choices(self):
        self.choosing = False
        for control in (self.choice_label, self.choice, self.select_button):
            self.set_visible(control, False, fallback=self.cancel if self.cancel.enabled() else self.url)
        self.refresh_layout()

    def select(self):
        index = self.choice.send(ui.CB_GETCURSEL)
        if self.active and not self.stopping and self.choosing and index >= 0:
            try:
                self.active.send(index)
            except OSError as error:
                self.log(f"Could not send the choice: {error}")
            self.hide_choices()

    def hide_retry(self):
        self.awaiting_retry = False
        fallback = self.cancel if self.cancel.enabled() else self.url
        self.set_visible(self.retry, False, fallback=fallback)
        self.set_visible(self.continue_titles, False, fallback=fallback)
        self.refresh_layout()

    def retry_unfiltered(self, *, answer=True):
        if answer == "continue" and not self.continue_titles.visible():
            return  # Continuing was not offered for this retry.
        if self.awaiting_retry and self.active and not self.stopping:
            self.hide_retry()
            try:
                self.active.send(answer)
            except OSError as error:
                self.log(f"Could not send the retry choice: {error}")

    def poll(self):
        for _ in range(100):
            try:
                event = self.active.events.get_nowait()
            except Empty:
                break
            if event["kind"] == "exit":
                self.finish(event["status"])
                return
            self.show(event)
        if self.discovering_since is not None:
            self.elapsed.set_text(f"Discovery · {int(monotonic() - self.discovering_since)} s")

    def show(self, event):
        kind = event["kind"]
        message = event["message"]
        if kind == "folder":
            self.folder = Path(event["folder"])
            self.show_location("Run folder", self.folder)
            return
        if kind == "html":
            self.html = Path(event["path"])
            self.folder = self.html.parent
            self.input_kind = "page"
            self.view.enable(True)
            self.show_location("Run folder", self.folder)
        if kind == "rendered":
            self.rendered = Path(event["path"])
            self.rendered_view.enable(True)
        if event.get("input") == "direct media":
            self.input_kind = "direct media"
        if stage := event.get("stage"):
            if stage != self.stage:
                self.announced_bucket = self.announced_at = None
            self.stage = stage
            if stage in {"Static discovery", "Browser discovery"}:
                if self.discovering_since is None:
                    self.discovering_since = monotonic()
            else:
                self.discovering_since = None
                self.elapsed.set_text("")
            self.set_status(stage)
        if kind == "transfer":
            percent = event["percent"]
            self.set_progress(percent)
            # Announce transfers only at coarse quarter steps, never per tick.
            # Without a known total, announce the byte count now and then.
            if percent is None:
                now = monotonic()
                if self.announced_at is None:
                    self.announced_at = now
                announce = event["finished"] or now - self.announced_at >= UNKNOWN_TOTAL_ANNOUNCE_SECONDS
                if announce:
                    self.announced_at = now
            else:
                bucket = int(percent // 25)
                announce = bucket > (self.announced_bucket or 0)
                if announce:
                    self.announced_bucket = bucket
            self.set_detail(message, announce=announce)
            if self.last_transfer != self.stage or event["finished"]:
                self.log(message)
            self.last_transfer = self.stage
            return
        self.last_transfer = None
        if kind in {"choices", "retry", "error", "cancelled", "success"}:
            self.discovering_since = None
            self.elapsed.set_text("")
        if kind == "choices" and not self.stopping:
            self.set_status("Choose a title")
            self.show_choices(event["titles"])
        if kind == "retry" and not self.stopping:
            self.set_status("Retry available")
            self.awaiting_retry = True
            self.retry.show(True)
            self.continue_titles.show(bool(event.get("allow_continue")))
            self.refresh_layout()
            self.focus_control(self.retry)
        if kind in {"error", "cancelled", "success"}:
            self.outcome = kind
            self.set_enabled(self.cancel, False)
        if kind == "error":
            self.code = event.get("code") or self.code
        if kind == "success":
            self.video = Path(event["path"])
            self.formats = event.get("formats") or (
                message.splitlines()[0].removeprefix("Selected formats: ") if message else None)
        if kind == "stage":
            self.set_detail("")
            self.set_progress(0)
        if message:
            self.log(message)

    def show_location(self, label, path):
        self.location_label.set_text(label)
        self.location.set_text(str(path))
        if not self.location.visible():
            self.location_label.show(True)
            self.location.show(True)
        self.refresh_layout()

    def finish(self, code):
        ui.user32.KillTimer(self.hwnd, TIMER_ID)
        self.active.stop()
        self.active = None
        self.hide_choices()
        self.hide_retry()
        self.discovering_since = None
        self.elapsed.set_text("")
        self.url.send(ui.EM_SETREADONLY, 0)
        self.start_button.enable(True)
        self.set_enabled(self.cancel, False)
        self.set_detail("")
        self.finished_once = True
        focus = self.url
        succeeded = self.outcome == "success" and code == 0
        cancelled = not succeeded and (self.stopping or self.outcome == "cancelled")
        # The window and the support summary report this one result.
        self.result = "Completed" if succeeded else "Cancelled" if cancelled else "Failed"
        if succeeded:
            self.set_progress(100)
            self.format.set_text(self.formats or "")
            if self.video:
                self.show_location("Saved video", self.video)
                self.open_video.enable(self.video.is_file())
                if self.open_video.enabled():
                    focus = self.open_video
            self.set_status("Verified · Download complete")
        else:
            result = self.result
            self.log(f"{result} during {self.stage}. Run incomplete.")
            if self.outcome is None and not cancelled:
                self.log(f"The worker stopped with exit code {code}.")
            if self.folder and self.folder.is_dir():
                self.log(f"Run folder: {self.folder}")
                for path in sorted(self.folder.iterdir()):
                    if path.is_file():
                        self.log(f"Retained: {path}")
                        if path.name == "page.dump":
                            self.html = path
                            self.view.enable(True)
                        elif path.name == "rendered-retry.dump" or (path.name == "rendered.dump" and not self.rendered):
                            self.rendered = path
                            self.rendered_view.enable(True)
            if not cancelled and not self.code:
                self.code = "unexpected"
            status = f"{result} · {self.stage}"
            if not cancelled:
                status += f". {next_action(self.code)}"
            if self.html and not cancelled and self.code in {"no-media", "browser-missing", "unexpected"}:
                self.toggle_details(open_=True)
                if self.code == "no-media":
                    focus = self.view
            self.set_status(status)
        if self.folder and self.folder.is_dir():
            self.open.enable(True)
            if not succeeded:
                self.show_location("Run folder", self.folder)
        self.copy_summary.enable(True)
        self.refresh_layout()
        self.focus_control(focus)

    def interrupt(self):
        if self.active and not self.stopping:
            self.stopping = True
            self.set_enabled(self.cancel, False)
            self.hide_choices()
            self.hide_retry()
            self.active.stop()

    def close(self):
        if self.active:
            self.active.stop()
        self.destroy()

    def destroy(self):
        if self.hwnd and ui.user32.IsWindow(self.hwnd):
            ui.user32.DestroyWindow(self.hwnd)

    def pump(self):
        return ui.pump(self.hwnd)

    def mainloop(self):
        ui.run_loop(self.hwnd)

    # Actions ---------------------------------------------------------------
    def toggle_details(self, open_=None):
        self.details_open = (not self.details_open) if open_ is None else open_
        self.details.set_text("Hide d&etails" if self.details_open else "Show d&etails")
        for control in (self.format_label, self.format, self.view, self.rendered_view):
            self.set_visible(control, self.details_open, fallback=self.details)
        self.refresh_layout()

    def support_text(self):
        outcome = self.result or ("Cancelled" if self.stopping or self.outcome == "cancelled" else "Failed")
        if self.code == "invalid-url":
            input_kind = "invalid"
        else:
            input_kind = self.input_kind or "not retrieved"
        return support_summary(version=app_version(), windows=windows_build(), outcome=outcome, stage=self.stage,
                               code=self.code, input_kind=input_kind,
                               host=None if input_kind == "invalid" else site_host(self.submitted))

    def copy_support_summary(self):
        if not self.finished_once:
            return
        try:
            ui.set_clipboard_text(self.hwnd, self.support_text())
        except OSError as error:
            self.log(f"Could not copy the support summary: {error}")
            return
        self.set_status_note("Support summary copied")

    def set_status_note(self, text):
        # Confirm the copy without replacing the run result.
        self.set_detail(text, announce=True)

    def view_html(self, path):
        try:
            subprocess.Popen(["notepad.exe", str(path)])
        except OSError as error:
            self.log(f"Could not open HTML: {error}")

    def open_notices(self):
        if package_runtime.ROOT is None:
            return
        try:
            os.startfile(package_runtime.ROOT / "Notices")
        except OSError as error:
            self.log(f"Could not open notices: {error}")

    def open_folder(self):
        try:
            os.startfile(self.folder)
        except OSError as error:
            self.log(f"Could not open folder: {error}")

    def open_saved_video(self):
        try:
            os.startfile(self.video)
        except OSError as error:
            self.log(f"Could not open the video: {error}")


def create_window():
    ui.set_dpi_awareness()
    return ProgressWindow(quit_on_close=True)


if __name__ == "__main__":
    package_runtime.configure_environment()
    if sys.argv[1:] == ["--worker"]:
        sys.exit(worker())
    create_window().mainloop()
