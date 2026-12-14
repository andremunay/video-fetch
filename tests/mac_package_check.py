"""Run the packaged Mac worker against a URL, as the window does, and report what happened.

Run it with the app's own Python so the packaged paths are used:

    APP="/Applications/Video Fetch.app"
    "$APP/Contents/Resources/python/bin/python3.14" -I -B tests/mac_package_check.py --app "$APP" run URL [--choose N | --choose-title TEXT]
    "$APP/Contents/Resources/python/bin/python3.14" -I -B tests/mac_package_check.py --app "$APP" cancel URL --when transfer

run prints each worker event and, after a success, the saved video's streams from the bundled ffprobe.
It exits 1 unless the worker exits with status 0 and ffprobe reads a video stream from the saved file.
cancel stops the run once the worker reports a transfer (or once a browser has opened, with --when browser),
then lists any process the run started that is still alive. It exits 1 if one is.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep


def descendants(root):
    table = subprocess.run(["/bin/ps", "-A", "-o", "pid=,ppid=,pgid=,comm="], capture_output=True, text=True).stdout
    rows = [line.split(None, 3) for line in table.splitlines()]
    children = {}
    for pid, parent, group, command in rows:
        children.setdefault(int(parent), []).append((int(pid), int(group), command))
    found, pending = {}, [root]
    while pending:
        for pid, group, command in children.get(pending.pop(), []):
            found[pid] = (group, command)
            pending.append(pid)
            if group == pid:
                # A browser session leader started by the Playwright driver.
                pass
    return found


def alive(pids):
    table = subprocess.run(["/bin/ps", "-A", "-o", "pid=,comm="], capture_output=True, text=True).stdout
    current = {int(line.split(None, 1)[0]): line.split(None, 1)[1] for line in table.splitlines() if line.strip()}
    return {pid: current[pid] for pid in pids if pid in current}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("mode", choices=("run", "cancel"))
    parser.add_argument("url")
    parser.add_argument("--choose", type=int, default=0, help="title number to choose, from 0")
    parser.add_argument("--choose-title", help="choose the first title containing this text instead")
    parser.add_argument("--when", choices=("transfer", "browser"), default="transfer")
    parser.add_argument("--timeout", type=float, default=240,
                        help="seconds to wait for the run; the licensed sample can need 900")
    args = parser.parse_args()
    resources = args.app.resolve() / "Contents" / "Resources"
    sys.path.insert(0, str(resources / "app"))
    import package_runtime
    import run_session

    print(json.dumps({"mac_app": package_runtime.MAC_APP, "root": str(package_runtime.ROOT),
                      "python": sys.executable, "version": run_session.app_version()}), flush=True)
    worker = run_session.RunWorker(args.url)
    seen = {}
    stopped_at = None
    video = None
    status = None
    deadline = monotonic() + args.timeout
    try:
        while monotonic() < deadline:
            try:
                event = worker.events.get(timeout=0.2)
            except Exception:
                event = None
            if args.mode == "cancel" and stopped_at is None:
                seen.update(descendants(worker.process.pid))
            if event is None:
                continue
            print(json.dumps(event), flush=True)
            if event["kind"] == "choices":
                choice = args.choose
                if args.choose_title:
                    choice = next((index for index, title in enumerate(event["titles"]) if args.choose_title in title),
                                  None)
                    if choice is None:
                        print(json.dumps({"failed": f"No title contains {args.choose_title!r}"}), flush=True)
                        return 1
                worker.send(choice)
            if event["kind"] == "success":
                video = event["path"]
            trigger = (event["kind"] == "transfer" if args.when == "transfer"
                       else event["kind"] == "note" and event["message"].endswith(" opened"))
            if args.mode == "cancel" and stopped_at is None and trigger:
                seen.update(descendants(worker.process.pid))
                seen[worker.process.pid] = (worker.process.pid, "worker")
                print(json.dumps({"stopping": {str(pid): command for pid, (group, command) in seen.items()}}), flush=True)
                stopped_at = monotonic()
                worker.stop()
            if event["kind"] == "exit":
                status = event["status"]
                break
        else:
            print(json.dumps({"failed": f"The run did not finish within {args.timeout:g} seconds"}), flush=True)
            return 1
    finally:
        worker.stop()
    if args.mode == "cancel":
        sleep(1)
        left = alive(seen)
        print(json.dumps({"stopped_after_seconds": round(monotonic() - stopped_at, 2) if stopped_at else None,
                          "processes_seen": len(seen), "still_running": left}), flush=True)
        return 1 if left or stopped_at is None else 0
    if status != 0:
        print(json.dumps({"failed": f"The worker exited with status {status}"}), flush=True)
        return 1
    if not video:
        print(json.dumps({"failed": "The worker reported no saved video"}), flush=True)
        return 1
    ffprobe = resources / "bin" / "ffprobe"
    probe = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                            "stream=codec_type,codec_name,width,height,channels:format=duration,size",
                            "-of", "json", video], capture_output=True, text=True)
    try:
        streams = json.loads(probe.stdout or "{}")
    except ValueError:
        streams = {}
    print(json.dumps({"video": video, "ffprobe_status": probe.returncode, "ffprobe": streams}), flush=True)
    if probe.returncode != 0 or not any(stream.get("codec_type") == "video" for stream in streams.get("streams", [])):
        print(json.dumps({"failed": "ffprobe found no video stream", "stderr": probe.stderr}), flush=True)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
