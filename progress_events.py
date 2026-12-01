"""Run milestones shared by the console, browser observer and Windows window."""

from contextvars import ContextVar


event_sink = ContextVar("video_fetch_events", default=None)


def report(kind, message="", **details):
    sink = event_sink.get()
    if sink is not None:
        sink({"kind": kind, "message": message, **details})
    elif message:
        print(message, flush=True)
