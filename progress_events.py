"""Run milestones shared by the console, browser observer and Windows window."""

from contextvars import ContextVar


event_sink = ContextVar("video_fetch_events", default=None)

# Stable failure categories carried by error events. The window maps each to a
# next action; the console ignores them and prints the unchanged message.
ERROR_CODES = frozenset({
    "invalid-url", "http-error", "network", "no-media", "browser-missing", "dependency-missing",
    "download-failed", "output-folder", "unexpected",
})


def failure_code(error, default):
    code = getattr(error, "failure", None)
    return code if code in ERROR_CODES else default


def report(kind, message="", **details):
    sink = event_sink.get()
    if sink is not None:
        sink({"kind": kind, "message": message, **details})
    elif message:
        print(message, flush=True)
