"""Drive the macOS window with synthetic keyboard events and report what VoiceOver would be given.

The window must run in the logged-in user's GUI session. From Terminal or SSH on the Mac, run

    python3 tests/mac_window_check.py --python PYTHON [--app "/path/Video Fetch.app"] --out report.json URL [URL ...]

It writes a temporary launcher app that starts PYTHON with this file inside the GUI session, waits
for it to quit and prints the JSON report. PYTHON is the app's own Python
(Contents/Resources/python/bin/python3.14) with --app, or a source checkout's Python 3.14 with
PyObjC installed, with the caller's PATH. Runs save under $HOME/vf-check-home/Downloads instead of the real Downloads folder.

For each URL the check types the link into the labeled field, presses Return, chooses the second
title with Return when a chooser appears, and records every status, announcement and focus change.
It then walks the window's accessibility tree, tabs through every control and copies the support
summary with Space. VoiceOver speech, the Downloads prompt and opening files stay manual checks.

Prefix a URL with its expected result, as in Completed=URL or Failed=URL, and the check fails
unless the run ends that way. A URL without a prefix only records its result.

Before each URL the check lists Downloads/Video Fetch, and after the run it reports what the run
added. A completed run must add exactly the video it reports, and a failed or cancelled run must
add nothing: no partial download, page dump or hidden work folder.

With --quit-during-discovery the check starts the first URL, waits until the browser has opened and
quits the app through NSApplication terminate:, as Command-Q does. The report then says whether the
run's scratch folder (with the browser profile) or its hidden work folder in Downloads/Video Fetch
was left behind.

The check exits 1 if the report lists failures.
"""

import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time



RESULTS = ("Completed", "Failed", "Cancelled")


def expected_result(spec):
    """Split an optional "Result=" prefix from a URL argument."""
    outcome, separator, url = spec.partition("=")
    return (outcome, url) if separator and outcome in RESULTS else (None, spec)


def launch(args):
    home = Path.home() / "vf-check-home"
    (home / "Downloads").mkdir(parents=True, exist_ok=True)
    out = Path(args.out).resolve()
    out.unlink(missing_ok=True)
    wrapper = Path(tempfile.mkdtemp(prefix="vf-window-check-")) / "Window Check.app"
    executable = wrapper / "Contents" / "MacOS" / "Window Check"
    executable.parent.mkdir(parents=True)
    command = [str(Path(args.python).absolute()), "-I", "-B", str(Path(__file__).resolve()), "--inside",
               "--out", str(out)]
    if args.quit_during_discovery:
        command.append("--quit-during-discovery")
    if args.app:
        command += ["--app", str(Path(args.app).resolve())]
    command += args.urls
    quoted = " ".join("'" + part.replace("'", "'\\''") + "'" for part in command)
    # Apps opened with open(1) get launchd's PATH; keep the caller's so a source run finds its tools.
    # The run's HOME changes, so point a source run's Playwright at the real browser cache.
    browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / "Library" / "Caches" / "ms-playwright"))
    exports = {"HOME": str(home), "PATH": os.environ.get("PATH", ""), "PLAYWRIGHT_BROWSERS_PATH": browsers}
    lines = "".join(f"export {key}='" + value.replace("'", "'\\''") + "'\n" for key, value in exports.items())
    executable.write_text(f"#!/bin/sh\n{lines}exec {quoted} 2>'{out}.log'\n", encoding="utf-8")
    executable.chmod(0o755)
    (wrapper / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleExecutable": "Window Check", "CFBundleIdentifier": "com.andremunay.videofetch.windowcheck",
        "CFBundlePackageType": "APPL", "CFBundleName": "Window Check"}))
    subprocess.run(["/usr/bin/open", "-n", "-W", str(wrapper)], check=True, timeout=args.timeout)
    shutil.rmtree(wrapper.parent)
    if not out.exists():
        raise SystemExit(f"No report. See {out}.log")
    report = json.loads(out.read_text(encoding="utf-8"))
    if "quit_scratch" in report:
        # The app has exited; its scratch and work folders must be gone.
        report["quit_scratch_left"] = Path(report["quit_scratch"]).exists()
        if report["quit_scratch_left"]:
            report.setdefault("failures", []).append("The scratch folder stayed after quitting")
        work = report.get("quit_work_folder")
        report["quit_work_folder_left"] = bool(work) and Path(work).exists()
        if report["quit_work_folder_left"]:
            report.setdefault("failures", []).append("The work folder stayed after quitting")
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, indent=1, default=str))
    if report.get("failures") or report.get("error"):
        raise SystemExit(1)


def inside(args):
    if args.app:
        sys.path.insert(0, str(Path(args.app) / "Contents" / "Resources" / "app"))
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import AppKit
    from AppKit import NSApp, NSEvent
    from Foundation import NSRunLoop, NSRunLoopCommonModes, NSTimer
    import mac_window
    import package_runtime

    report = {"mac_app": package_runtime.MAC_APP, "runs": [], "failures": []}
    announcements = []
    original = mac_window.announce

    def recording(text):
        announcements.append(text)
        original(text)

    mac_window.announce = recording
    package_runtime.configure_environment()
    window = mac_window.create_window()
    NSApp.activateIgnoringOtherApps_(True)
    win = window.window

    def name(responder):
        for attribute, value in vars(window).items():
            view = getattr(value, "view", None)
            if view is None:
                continue
            if responder is view:
                return attribute
            if (isinstance(responder, AppKit.NSTextView) and responder.isFieldEditor()
                    and responder.delegate() is view):
                return attribute
        if responder is window.history_text:
            return "history"
        return type(responder).__name__

    def key(characters, code, flags=0):
        for kind in (AppKit.NSEventTypeKeyDown, AppKit.NSEventTypeKeyUp):
            event = NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                kind, (0, 0), flags, time.monotonic(), win.windowNumber(), None, characters, characters, False, code)
            NSApp.sendEvent_(event)

    def ax_tree(element, depth=0):
        def value(attribute):
            try:
                result = element.accessibilityAttributeValue_(attribute)
            except Exception:
                return None
            return result

        node = {"role": value("AXRole")}
        for attribute in ("AXTitle", "AXDescription", "AXValue", "AXEnabled", "AXFocused"):
            item = value(attribute)
            if item is not None and not hasattr(item, "accessibilityAttributeValue_"):
                node[attribute] = item if isinstance(item, (bool, int, float)) else str(item)
        title = value("AXTitleUIElement")
        if title is not None:
            node["AXTitleUIElement"] = str(title.accessibilityAttributeValue_("AXValue"))
        children = value("AXChildren") or []
        if children and depth < 8:
            node["children"] = [ax_tree(child, depth + 1) for child in children]
        return node

    def flatten(node, rows):
        label = node.get("AXTitleUIElement") or node.get("AXTitle") or node.get("AXDescription")
        if node.get("role") not in {"AXWindow", None} and (label or node.get("role") in {"AXTextField", "AXTextArea"}):
            rows.append({key_: node.get(key_) for key_ in ("role", "AXTitleUIElement", "AXTitle", "AXDescription",
                                                           "AXEnabled") if node.get(key_) is not None})
        for child in node.get("children", []):
            flatten(child, rows)
        return rows

    def wait(condition, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.05))
            if condition():
                return True
        return False

    def tab_cycle():
        win.makeFirstResponder_(window.url.view)
        order = [name(win.firstResponder())]
        for _ in range(16):
            key("\t", 48)
            order.append(name(win.firstResponder()))
        back = []
        for _ in range(3):
            key("\x19", 48, AppKit.NSEventModifierFlagShift)
            back.append(name(win.firstResponder()))
        return order, back

    def script():
        report["initial_focus"] = name(win.firstResponder())
        field = window.url.view
        element = AppKit.NSAccessibilityUnignoredDescendant(field)
        title = element.accessibilityTitleUIElement()
        report["url_field"] = {
            "role": str(element.accessibilityRole()),
            "title_element": str(title.accessibilityValue() or title.accessibilityTitle()) if title else None,
            "label": str(element.accessibilityLabel() or ""),
            "placeholder": str(element.accessibilityPlaceholderValue() or "")}
        # VoiceOver reads the chooser's cell, so the cell must name its label too.
        chooser = AppKit.NSAccessibilityUnignoredDescendant(window.choice.view)
        chooser_title = chooser.accessibilityTitleUIElement()
        report["title_chooser"] = {
            "role": str(chooser.accessibilityRole()),
            "title_element": str(chooser_title.accessibilityValue() or chooser_title.accessibilityTitle())
            if chooser_title else None}
        if report["title_chooser"]["title_element"] != mac_window.TITLE_LABEL:
            report["failures"].append(f"The title chooser is not named {mac_window.TITLE_LABEL!r}")
        report["accessibility"] = flatten(ax_tree(win), [])
        if args.quit_during_discovery:
            quit_during_discovery(expected_result(args.urls[0])[1])
            return
        statuses = []
        set_status = window.set_status

        def recording_status(text):
            statuses.append(text)
            set_status(text)

        window.set_status = recording_status
        output = Path.home() / "Downloads" / "Video Fetch"

        def listing():
            return {path.name for path in output.iterdir()} if output.is_dir() else set()

        for spec in args.urls:
            outcome, url = expected_result(spec)
            # What this run adds, observed against the folder as it was just before it.
            before = listing()
            statuses.clear()
            announcements.clear()
            win.makeFirstResponder_(window.url.view)
            key("a", 0, AppKit.NSEventModifierFlagCommand)  # Select All, then type over it
            window.url.view.currentEditor().selectAll_(None)
            for character in url:
                key(character, 0)
            typed = window.url.text()
            key("\r", 36)
            run = {"url": url, "typed": typed, "started": bool(window.active)}
            if wait(lambda: window.choosing or not window.active, 90) and window.choosing:
                run["choices"] = [str(item.title()) for item in window.choice.view.itemArray()]
                run["focus_at_choice"] = name(win.firstResponder())
                window.choice.view.selectItemAtIndex_(min(1, len(run["choices"]) - 1))
                key("\r", 36)
            if not wait(lambda: not window.active, 120):
                report["failures"].append(f"{url} did not finish within 120 seconds")
            after = listing()
            added, removed = sorted(after - before), sorted(before - after)
            run.update(statuses=list(statuses), announcements=list(announcements),
                       status=window.status.text(), focus_after=name(win.firstResponder()),
                       location=window.location.text(), open_video=window.open_video.enabled(),
                       open_folder=window.open.enabled(), details_open=window.details_open,
                       history_tail=window.history_lines()[-4:], result=window.result,
                       video=str(window.video or ""), added=added, removed=removed)
            # A completed run adds exactly the video it reports; any other run adds nothing.
            # Neither a partial download, a page dump nor a hidden work folder may stay.
            if window.result == "Completed":
                expected = [window.video.name] if window.video and window.video.parent == output else None
                if added != expected:
                    report["failures"].append(f"{url} reported {window.video} but added {added} to Downloads/Video Fetch")
            elif added:
                report["failures"].append(f"{url} ended {window.result} but added {added} to Downloads/Video Fetch")
            if removed:
                report["failures"].append(f"{url} removed {removed} from Downloads/Video Fetch")
            if outcome and window.result != outcome:
                report["failures"].append(f"{url} ended {window.result}, expected {outcome}")
            report["runs"].append(run)
        order, back = tab_cycle()
        report["tab_order"] = order
        report["shift_tab"] = back
        # Space on the focused Copy support summary button.
        win.makeFirstResponder_(window.copy_summary.view)
        pasteboard = AppKit.NSPasteboard.generalPasteboard()
        before_copy = pasteboard.changeCount()
        key(" ", 49)
        # Read the clipboard only if this copy changed it to the window's summary; never report other contents.
        expected = window.support_text()
        copied = pasteboard.changeCount() != before_copy and str(
            pasteboard.stringForType_(AppKit.NSPasteboardTypeString) or "") == expected
        report["support_summary_copied"] = copied
        report["support_summary"] = expected.splitlines() if copied else "copy failed"
        if not copied:
            report["failures"].append("Space on Copy support summary did not copy the summary")
        report["detail_after_copy"] = window.detail.text()
        # Command-I through the menu shows or hides details.
        before = window.details_open
        key("i", 34, AppKit.NSEventModifierFlagCommand)
        report["command_i_toggles_details"] = window.details_open != before
        report["accessibility_after"] = flatten(ax_tree(win), [])
        Path(args.out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        NSApp.terminate_(None)

    def quit_during_discovery(url):
        window.url.view.setStringValue_(url)
        win.makeFirstResponder_(window.url.view)
        key("\r", 36)
        opened = wait(lambda: not window.active or any(
            line.endswith(" opened") for line in window.history_lines()), 90)
        report["quit_run"] = {"stage": window.stage, "history_tail": window.history_lines()[-4:]}
        if not (opened and window.active):
            report["failures"].append("The run ended before its browser opened")
            Path(args.out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
            NSApp.terminate_(None)
            return
        scratch = Path(window.active.scratch.name)
        report["quit_scratch"] = str(scratch)
        report["quit_work_folder"] = str(window.active.work_folder or "")
        report["quit_scratch_entries_before"] = sorted(path.name for path in scratch.iterdir())
        Path(args.out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        # As Command-Q: applicationWillTerminate: runs, then the process exits.
        NSApp.terminate_(None)

    def start(timer):
        try:
            script()
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            Path(args.out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
            NSApp.terminate_(None)

    timer = NSTimer.timerWithTimeInterval_repeats_block_(1.0, False, start)
    NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)
    NSApp.run()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--app")
    parser.add_argument("--out", required=True)
    parser.add_argument("--inside", action="store_true")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--quit-during-discovery", action="store_true")
    parser.add_argument("urls", nargs="*")
    args = parser.parse_args()
    if args.inside:
        inside(args)
    else:
        launch(args)


if __name__ == "__main__":
    main()
