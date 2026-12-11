"""Video Fetch window for macOS, built from standard AppKit controls through PyObjC.

The window starts the shared worker in run_session, shows its events and offers
the same actions as the Windows window. Controls are laid out in reading order,
so Tab follows the same order as VoiceOver. Every button is reachable with Tab
even when the system's keyboard navigation setting is off.
"""

from pathlib import Path
from queue import Empty
import sys
from time import monotonic

if __name__ == "__main__":
    # The app starts this file in an isolated interpreter that does not add its folder.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import objc
import AppKit
from AppKit import (
    NSAlert, NSApp, NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered, NSButton,
    NSFont, NSMakeRect, NSMenu, NSMenuItem, NSPasteboard, NSPasteboardTypeString, NSPopUpButton,
    NSProgressIndicator, NSTextField, NSTextView, NSView, NSWindow,
)
from Foundation import NSObject, NSRunLoop, NSRunLoopCommonModes, NSTimer

import package_runtime
import platform_support
from run_session import (POLL_MS, UNKNOWN_TOTAL_ANNOUNCE_SECONDS, RunWorker, app_version, close_worker,
                         copyright_line, next_action, site_host, support_summary)

URL_LABEL = "Paste the link to a video page or video file"
TITLE_LABEL = "Choose a title"
PAD, GAP, SMALL = 20, 8, 4
BIG = 1.0e7


def announce(text):
    """Ask VoiceOver to read text without moving focus."""
    if not text:
        return
    info = {AppKit.NSAccessibilityAnnouncementKey: text,
            AppKit.NSAccessibilityPriorityKey: AppKit.NSAccessibilityPriorityHigh}
    # NSApp is PyObjC's lazy proxy. Post on the application object itself.
    application = NSApplication.sharedApplication()
    AppKit.NSAccessibilityPostNotificationWithUserInfo(
        application.mainWindow() or application, AppKit.NSAccessibilityAnnouncementRequestedNotification, info)


def link_title(view, title):
    """Name a control after its visible label. VoiceOver reads the cells, so link both views and cells."""
    view.setAccessibilityTitleUIElement_(title)
    AppKit.NSAccessibilityUnignoredDescendant(view).setAccessibilityTitleUIElement_(
        AppKit.NSAccessibilityUnignoredDescendant(title))


class KeyButton(NSButton):
    """A push button that Tab reaches whatever the system keyboard navigation setting is."""

    def acceptsFirstResponder(self):
        return self.isEnabled()

    def canBecomeKeyView(self):
        return self.isEnabled() and not self.isHiddenOrHasHiddenAncestor()


class KeyPopUpButton(NSPopUpButton):
    def acceptsFirstResponder(self):
        return self.isEnabled()

    def canBecomeKeyView(self):
        return self.isEnabled() and not self.isHiddenOrHasHiddenAncestor()


class FlippedView(NSView):
    def isFlipped(self):
        return True


class Action(NSObject):
    """Forward a control or menu action to a Python callable."""

    def initWithHandler_enabled_(self, handler, enabled):
        self = objc.super(Action, self).init()
        if self is None:
            return None
        self.handler = handler
        self.enabled = enabled
        return self

    def perform_(self, sender):
        self.handler()

    def validateMenuItem_(self, item):
        return bool(self.enabled())


class FieldDelegate(NSObject):
    def initWithWindow_(self, owner):
        self = objc.super(FieldDelegate, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def control_textView_doCommandBySelector_(self, control, view, selector):
        # Return in the link field starts the download, as Enter does on Windows.
        if selector == "insertNewline:" and control is self.owner.url.view:
            self.owner.start()
            return True
        return False


class WindowDelegate(NSObject):
    def initWithWindow_(self, owner):
        self = objc.super(WindowDelegate, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def windowDidResize_(self, notification):
        self.owner.layout()

    def windowWillClose_(self, notification):
        self.owner.closed()


class AppDelegate(NSObject):
    def initWithWindow_(self, owner):
        self = objc.super(AppDelegate, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def applicationShouldTerminateAfterLastWindowClosed_(self, application):
        return True

    def applicationWillTerminate_(self, notification):
        self.owner.closed()


class Control:
    """The few operations the run logic needs, on top of an AppKit view."""

    def __init__(self, view):
        self.view = view

    def text(self):
        if isinstance(self.view, NSButton) and not isinstance(self.view, NSPopUpButton):
            return str(self.view.title())
        return str(self.view.stringValue())

    def set_text(self, text):
        if self.text() == text:
            return False
        if isinstance(self.view, NSButton):
            self.view.setTitle_(text)
        else:
            self.view.setStringValue_(text)
        return True

    def enable(self, flag):
        self.view.setEnabled_(bool(flag))

    def enabled(self):
        return bool(self.view.isEnabled())

    def show(self, flag):
        self.view.setHidden_(not flag)

    def visible(self):
        return not self.view.isHidden()


class MacWindow:
    def __init__(self, *, show=True):
        self.retained = []
        self.timer = None
        self.active = None
        self.folder = self.html = self.rendered = self.video = None
        self.discovering_since = None
        self.stage = "URL entry"
        self.outcome = self.code = self.formats = self.input_kind = self.result = None
        self.submitted = ""
        self.stopping = False
        self.last_transfer = None
        self.announced_bucket = self.announced_at = None
        self.awaiting_retry = False
        self.choosing = False
        self.details_open = False
        self.finished_once = False
        self.positions = []
        self.build()
        self.layout()
        if show:
            self.window.center()
            self.window.makeKeyAndOrderFront_(None)
        self.focus(self.url)

    # Controls are created in reading order. Each label precedes the field it names.
    def build(self):
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 760, 600),
            AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable |
            AppKit.NSWindowStyleMaskMiniaturizable | AppKit.NSWindowStyleMaskResizable,
            NSBackingStoreBuffered, False)
        self.window.setTitle_("Video Fetch")
        self.window.setReleasedWhenClosed_(False)
        self.window_delegate = WindowDelegate.alloc().initWithWindow_(self)
        self.window.setDelegate_(self.window_delegate)
        self.content = FlippedView.alloc().initWithFrame_(NSMakeRect(0, 0, 760, 600))
        self.window.setContentView_(self.content)
        self.font = NSFont.systemFontOfSize_(NSFont.systemFontSize())
        self.views = []

        def add(view):
            self.content.addSubview_(view)
            self.views.append(view)
            return Control(view)

        def label(text, *, bold=False, wrap=True):
            view = NSTextField.wrappingLabelWithString_(text) if wrap else NSTextField.labelWithString_(text)
            view.setSelectable_(False)
            view.setFont_(NSFont.boldSystemFontOfSize_(NSFont.systemFontSize() * 1.15) if bold else self.font)
            return add(view)

        def button(text, handler, *, enabled=True, visible=True, key=""):
            view = KeyButton.buttonWithTitle_target_action_(text, None, None)
            self.target(view, handler)
            view.setKeyEquivalent_(key)
            view.setEnabled_(enabled)
            view.setHidden_(not visible)
            return add(view)

        def field(*, editable=False, title=None, visible=True):
            view = NSTextField.textFieldWithString_("")
            view.setEditable_(editable)
            view.setSelectable_(True)
            view.setHidden_(not visible)
            control = add(view)
            if title is not None:
                link_title(view, title.view)
            return control

        self.url_label = label(URL_LABEL)
        self.url = field(editable=True, title=self.url_label)
        self.url.view.setPlaceholderString_("https://")
        self.field_delegate = FieldDelegate.alloc().initWithWindow_(self)
        self.url.view.setDelegate_(self.field_delegate)
        self.start_button = button("Download", self.start)
        self.status = label("Ready", bold=True)
        progress = NSProgressIndicator.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 16))
        progress.setIndeterminate_(False)
        progress.setMinValue_(0)
        progress.setMaxValue_(100)
        progress.setAccessibilityLabel_("Download progress")
        self.progress = add(progress)
        self.detail = label("")
        self.elapsed = label("", wrap=False)
        self.elapsed.view.setAlignment_(AppKit.NSTextAlignmentRight)
        self.choice_label = label(TITLE_LABEL)
        self.choice_label.show(False)
        popup = KeyPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0, 0, 200, 26), False)
        link_title(popup, self.choice_label.view)
        popup.setHidden_(True)
        self.choice = add(popup)
        self.select_button = button("Download title", self.select, visible=False)
        self.retry = button("Retry without filtering", self.retry_unfiltered, visible=False)
        self.continue_titles = button("Continue with available titles",
                                      lambda: self.retry_unfiltered(answer="continue"), visible=False)
        self.location_label = label("Saved video")
        self.location_label.show(False)
        self.location = field(title=self.location_label, visible=False)
        self.open_video = button("Open video", self.open_saved_video, enabled=False)
        self.open = button("Open folder", self.open_folder, enabled=False)
        self.copy_summary = button("Copy support summary", self.copy_support_summary, enabled=False)
        self.details = button("Show details", self.toggle_details)
        # Notices ship only in the app. A source checkout has no button.
        self.notices = button("Notices", self.open_notices) if package_runtime.ROOT is not None else None
        self.cancel = button("Cancel", self.interrupt, enabled=False, key="\x1b")
        self.format_label = label("Selected format")
        self.format_label.show(False)
        self.format = field(title=self.format_label, visible=False)
        self.view = button("View HTML", lambda: self.view_html(self.html), enabled=False, visible=False)
        self.rendered_view = button("View rendered HTML", lambda: self.view_html(self.rendered),
                                    enabled=False, visible=False)
        self.history_label = label("Activity", wrap=False)
        self.copyright = label(copyright_line(), wrap=False)
        scroll = NSTextView.scrollableTextView()
        scroll.setHasVerticalScroller_(True)
        scroll.setBorderType_(AppKit.NSBezelBorder)
        text = scroll.documentView()
        text.setEditable_(False)
        text.setSelectable_(True)
        text.setFont_(self.font)
        text.setAccessibilityTitleUIElement_(self.history_label.view)
        self.history_text = text
        self.history = add(scroll)
        self.window.setAutorecalculatesKeyViewLoop_(True)
        self.window.setInitialFirstResponder_(self.url.view)
        self.window.setDefaultButtonCell_(self.start_button.view.cell())

    def target(self, view, handler, enabled=None):
        action = Action.alloc().initWithHandler_enabled_(handler, enabled or (lambda: True))
        self.retained.append(action)
        view.setTarget_(action)
        view.setAction_("perform:")
        return action

    def build_menu(self):
        main = NSMenu.alloc().init()

        def submenu(title):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
            menu = NSMenu.alloc().initWithTitle_(title)
            item.setSubmenu_(menu)
            main.addItem_(item)
            return menu

        def item(menu, title, key, handler=None, enabled=None, action=None, modifiers=None):
            entry = menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
            if modifiers is not None:
                entry.setKeyEquivalentModifierMask_(modifiers)
            if handler is not None:
                target = self.target(entry, handler, enabled)
                entry.setTarget_(target)
            return entry

        command = AppKit.NSEventModifierFlagCommand
        option = AppKit.NSEventModifierFlagOption
        shift = AppKit.NSEventModifierFlagShift
        app = submenu("Video Fetch")
        item(app, "About Video Fetch", "", action="orderFrontStandardAboutPanel:")
        app.addItem_(NSMenuItem.separatorItem())
        item(app, "Hide Video Fetch", "h", action="hide:")
        item(app, "Hide Others", "h", action="hideOtherApplications:", modifiers=command | option)
        item(app, "Show All", "", action="unhideAllApplications:")
        app.addItem_(NSMenuItem.separatorItem())
        item(app, "Quit Video Fetch", "q", action="terminate:")
        edit = submenu("Edit")
        item(edit, "Undo", "z", action="undo:")
        item(edit, "Redo", "z", action="redo:", modifiers=command | shift)
        edit.addItem_(NSMenuItem.separatorItem())
        item(edit, "Cut", "x", action="cut:")
        item(edit, "Copy", "c", action="copy:")
        item(edit, "Paste", "v", action="paste:")
        item(edit, "Select All", "a", action="selectAll:")
        run = submenu("Download")
        item(run, "Download", "d", self.start, lambda: not self.active)
        item(run, "Cancel", ".", self.interrupt, lambda: self.cancel.enabled())
        run.addItem_(NSMenuItem.separatorItem())
        item(run, "Open Video", "o", self.open_saved_video, lambda: self.open_video.enabled())
        item(run, "Open Folder", "o", self.open_folder, lambda: self.open.enabled(), modifiers=command | shift)
        item(run, "Copy Support Summary", "c", self.copy_support_summary, lambda: self.copy_summary.enabled(),
             modifiers=command | option)
        item(run, "Show or Hide Details", "i", self.toggle_details)
        item(run, "View HTML", "", lambda: self.view_html(self.html), lambda: self.view.enabled())
        item(run, "View Rendered HTML", "", lambda: self.view_html(self.rendered),
             lambda: self.rendered_view.enabled())
        window = submenu("Window")
        item(window, "Minimize", "m", action="performMiniaturize:")
        item(window, "Close", "w", action="performClose:")
        NSApp.setWindowsMenu_(window)
        help_menu = submenu("Help")
        if self.notices:
            item(help_menu, "Notices", "", self.open_notices)
        NSApp.setHelpMenu_(help_menu)
        NSApp.setMainMenu_(main)

    # Layout ---------------------------------------------------------------
    def layout(self):
        width = self.content.frame().size.width
        inner = max(width - 2 * PAD, 200)
        places = []

        def size(control):
            return control.view.fittingSize()

        def text_height(control, available):
            cell = control.view.cell()
            return max(cell.cellSizeForBounds_(NSMakeRect(0, 0, available, BIG)).height, 17)

        def flow(buttons, top):
            x, bottom = PAD, top
            for control in buttons:
                if not control.visible():
                    continue
                w, h = size(control)
                w = min(max(w, 88), inner)
                if x > PAD and x + w > PAD + inner:
                    x, top = PAD, bottom + SMALL
                places.append((control, x, top, w, h))
                bottom = max(bottom, top + h)
                x += w + GAP
            return bottom

        def field_row(label, control, trailing, top):
            # Labels sit above their fields so long text wraps instead of clipping.
            height = text_height(label, inner)
            places.append((label, PAD, top, inner, height))
            top += height + SMALL
            field_height = max(size(control)[1], 22)
            if trailing:
                tw, th = size(trailing)
                tw = max(tw, 88)
                places.append((control, PAD, top, inner - tw - GAP, field_height))
                places.append((trailing, PAD + inner - tw, top + (field_height - th) / 2, tw, th))
                return top + max(field_height, th)
            places.append((control, PAD, top, inner, field_height))
            return top + field_height

        y = PAD
        y = field_row(self.url_label, self.url, self.start_button, y) + GAP
        height = text_height(self.status, inner)
        places.append((self.status, PAD, y, inner, height))
        y += height + SMALL
        places.append((self.progress, PAD, y, inner, 16))
        y += 16 + SMALL
        elapsed = min(size(self.elapsed)[0] + 8, inner / 3) if self.elapsed.text() else 0
        detail_width = inner - elapsed - (GAP if elapsed else 0)
        height = text_height(self.detail, detail_width) if self.detail.text() else 17
        places.append((self.detail, PAD, y, detail_width, height))
        if elapsed:
            places.append((self.elapsed, PAD + inner - elapsed, y, elapsed, 17))
        y += height + GAP
        if self.choosing:
            y = field_row(self.choice_label, self.choice, self.select_button, y) + GAP
        if self.awaiting_retry:
            y = flow([self.retry, self.continue_titles], y) + GAP
        if self.location.visible():
            y = field_row(self.location_label, self.location, None, y) + GAP
        actions = [self.open_video, self.open, self.copy_summary, self.details]
        if self.notices:
            actions.append(self.notices)
        y = flow(actions + [self.cancel], y) + GAP
        if self.details_open:
            y = field_row(self.format_label, self.format, None, y) + SMALL
            y = flow([self.view, self.rendered_view], y) + GAP
        notice_width = size(self.copyright)[0]
        label_width, label_height = size(self.history_label)
        if inner - notice_width - GAP >= label_width:
            places.append((self.history_label, PAD, y, label_width, label_height))
            places.append((self.copyright, PAD + inner - notice_width, y, notice_width, label_height))
            y += label_height + SMALL
        else:
            places.append((self.copyright, PAD, y, inner, label_height))
            y += label_height + SMALL
            places.append((self.history_label, PAD, y, label_width, label_height))
            y += label_height + SMALL
        minimum_history = 90
        self.required_height = y + minimum_history + PAD
        content_height = self.content.frame().size.height
        places.append((self.history, PAD, y, inner, max(content_height - y - PAD, minimum_history)))
        for control, x, top, w, h in places:
            control.view.setFrame_(NSMakeRect(x, top, w, h))
        widest = max(size(control)[0] for control in actions)
        self.window.setContentMinSize_((max(520, widest + 2 * PAD), self.required_height))
        if content_height < self.required_height:
            frame = self.window.frame()
            grow = self.required_height - content_height
            frame.origin.y -= grow
            frame.size.height += grow
            self.window.setFrame_display_(frame, True)
        self.positions = [control for control, *_ in places]

    # Accessible state helpers ---------------------------------------------
    def focused(self, control):
        responder = self.window.firstResponder()
        if responder is control.view:
            return True
        return (isinstance(responder, NSTextView) and responder.isFieldEditor()
                and responder.delegate() is control.view)

    def focus(self, control):
        self.window.makeFirstResponder_(control.view)

    def set_status(self, text):
        if self.status.set_text(text):
            self.layout()
            announce(text)

    def set_detail(self, text, *, announce_text=False):
        if self.detail.set_text(text):
            self.layout()
        if announce_text:
            announce(text)

    def set_progress(self, percent):
        self.progress.view.setDoubleValue_(float(percent or 0))

    def progress_value(self):
        return float(self.progress.view.doubleValue())

    def keep_focus(self, *controls, fallback=None):
        if any(self.focused(control) for control in controls):
            self.focus(fallback or self.url)

    def set_enabled(self, control, flag, *, fallback=None):
        if not flag:
            self.keep_focus(control, fallback=fallback)
        control.enable(flag)

    def set_visible(self, control, flag, *, fallback=None):
        if not flag:
            self.keep_focus(control, fallback=fallback)
        control.show(flag)

    def set_url_editable(self, flag):
        self.url.view.setEditable_(flag)

    def log(self, message):
        storage = self.history_text.textStorage()
        text = ("\n" if storage.length() else "") + message.replace("\r\n", "\n")
        storage.appendAttributedString_(AppKit.NSAttributedString.alloc().initWithString_attributes_(
            text, {AppKit.NSFontAttributeName: self.font,
                   AppKit.NSForegroundColorAttributeName: AppKit.NSColor.textColor()}))
        self.history_text.scrollToEndOfDocument_(None)

    def history_lines(self):
        return str(self.history_text.string()).splitlines()

    # Run control -----------------------------------------------------------
    def start(self):
        if self.active:
            return
        self.history_text.setString_("")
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
            self.log(f"Could not start the run: {error}")
            self.outcome, self.code, self.result = "error", "unexpected", "Failed"
            self.finished_once = True
            self.copy_summary.enable(True)
            self.set_status(f"Failed · Could not start the run. {next_action(self.code)}")
            self.focus(self.url)
            return
        self.set_url_editable(False)
        self.cancel.enable(True)
        self.set_enabled(self.start_button, False, fallback=self.cancel)
        self.window.setDefaultButtonCell_(None)
        self.timer = NSTimer.timerWithTimeInterval_repeats_block_(POLL_MS / 1000, True, lambda timer: self.poll())
        NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)
        self.layout()

    def show_choices(self, titles):
        menu = self.choice.view
        menu.removeAllItems()
        for title in titles:
            # Titles can repeat; menu items keep each entry and its position.
            menu.menu().addItemWithTitle_action_keyEquivalent_(title, None, "")
        menu.selectItemAtIndex_(0)
        self.choosing = True
        for control in (self.choice_label, self.choice, self.select_button):
            control.show(True)
        self.window.setDefaultButtonCell_(self.select_button.view.cell())
        self.layout()
        self.focus(self.choice)

    def hide_choices(self):
        self.choosing = False
        for control in (self.choice_label, self.choice, self.select_button):
            self.set_visible(control, False, fallback=self.cancel if self.cancel.enabled() else self.url)
        self.window.setDefaultButtonCell_(None if self.active else self.start_button.view.cell())
        self.layout()

    def select(self):
        index = self.choice.view.indexOfSelectedItem()
        if self.active and not self.stopping and self.choosing and index >= 0:
            try:
                self.active.send(int(index))
            except OSError as error:
                self.log(f"Could not send the choice: {error}")
            self.hide_choices()

    def hide_retry(self):
        self.awaiting_retry = False
        fallback = self.cancel if self.cancel.enabled() else self.url
        self.set_visible(self.retry, False, fallback=fallback)
        self.set_visible(self.continue_titles, False, fallback=fallback)
        self.layout()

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
        if not self.active:
            return
        for _ in range(100):
            try:
                event = self.active.events.get_nowait()
            except Empty:
                break
            if event["kind"] == "exit":
                self.finish(event["status"])
                return
            self.show(event)
        # The elapsed time changes once a second. Lay out only then, not every poll.
        if (self.discovering_since is not None
                and self.elapsed.set_text(f"Discovery · {int(monotonic() - self.discovering_since)} s")):
            self.layout()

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
                speak = event["finished"] or now - self.announced_at >= UNKNOWN_TOTAL_ANNOUNCE_SECONDS
                if speak:
                    self.announced_at = now
            else:
                bucket = int(percent // 25)
                speak = bucket > (self.announced_bucket or 0)
                if speak:
                    self.announced_bucket = bucket
            self.set_detail(message, announce_text=speak)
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
            self.layout()
            self.focus(self.retry)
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
        self.layout()

    def finish(self, code):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self.active.stop()
        self.active = None
        self.hide_choices()
        self.hide_retry()
        self.discovering_since = None
        self.elapsed.set_text("")
        self.set_url_editable(True)
        self.start_button.enable(True)
        self.window.setDefaultButtonCell_(self.start_button.view.cell())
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
            status = "Verified · Download complete"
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
        if self.folder and self.folder.is_dir():
            self.open.enable(True)
            if not succeeded:
                self.show_location("Run folder", self.folder)
        self.copy_summary.enable(True)
        self.set_status(status)
        self.layout()
        self.focus(focus)

    def interrupt(self):
        if self.active and not self.stopping:
            self.stopping = True
            self.set_enabled(self.cancel, False)
            self.hide_choices()
            self.hide_retry()
            self.active.stop()

    def closed(self):
        # Closing the last window or quitting ends in exit() right after this
        # returns. Finish the worker's cleanup first, so its scratch folder
        # and browser profile do not stay behind.
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        worker, self.active = self.active, None
        if worker:
            close_worker(worker)

    # Actions ---------------------------------------------------------------
    def toggle_details(self, open_=None):
        self.details_open = (not self.details_open) if open_ is None else open_
        self.details.set_text("Hide details" if self.details_open else "Show details")
        for control in (self.format_label, self.format, self.view, self.rendered_view):
            self.set_visible(control, self.details_open, fallback=self.details)
        self.layout()

    def support_text(self):
        outcome = self.result or ("Cancelled" if self.stopping or self.outcome == "cancelled" else "Failed")
        input_kind = "invalid" if self.code == "invalid-url" else self.input_kind or "not retrieved"
        return support_summary(version=app_version(), macos=platform_support.macos_version(), outcome=outcome,
                               stage=self.stage, code=self.code, input_kind=input_kind,
                               host=None if input_kind == "invalid" else site_host(self.submitted), newline="\n")

    def copy_support_summary(self):
        if not self.finished_once:
            return
        board = NSPasteboard.generalPasteboard()
        board.clearContents()
        if not board.setString_forType_(self.support_text(), NSPasteboardTypeString):
            self.log("Could not copy the support summary to the clipboard.")
            return
        # Confirm the copy without replacing the run result.
        self.set_detail("Support summary copied", announce_text=True)

    def view_html(self, path):
        if path is None:
            return
        try:
            platform_support.view_text(path)
        except (OSError, ValueError) as error:
            self.log(f"Could not open HTML: {error}")

    def open_notices(self):
        if package_runtime.ROOT is None:
            return
        try:
            platform_support.open_path(package_runtime.ROOT / "Notices")
        except (OSError, ValueError) as error:
            self.log(f"Could not open notices: {error}")

    def open_folder(self):
        if not self.open.enabled():
            return
        try:
            platform_support.open_path(self.folder)
        except (OSError, ValueError) as error:
            self.log(f"Could not open folder: {error}")

    def open_saved_video(self):
        if not self.open_video.enabled():
            return
        try:
            platform_support.open_path(self.video)
        except (OSError, ValueError) as error:
            self.log(f"Could not open the video: {error}")


def create_window(*, show=True):
    application = NSApplication.sharedApplication()
    application.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    window = MacWindow(show=show)
    window.app_delegate = AppDelegate.alloc().initWithWindow_(window)
    application.setDelegate_(window.app_delegate)
    window.build_menu()
    return window


def main():
    package_runtime.configure_environment()
    try:
        create_window()
    except Exception as error:
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Video Fetch could not open its window.")
        alert.setInformativeText_(f"{type(error).__name__}: {error}")
        alert.runModal()
        return 1
    NSApp.activateIgnoringOtherApps_(True)
    NSApp.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
