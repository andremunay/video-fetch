"""Drain a subprocess's UTF-8 output without waiting for inherited writers."""

import os
import subprocess

if os.name == "nt":
    from _winapi import PeekNamedPipe
    from msvcrt import get_osfhandle

    def pending_bytes(fd):
        try:
            return PeekNamedPipe(get_osfhandle(fd), 0)[0]
        except BrokenPipeError:
            return 0
else:
    from array import array
    from fcntl import ioctl
    from termios import FIONREAD

    def pending_bytes(fd):
        count = array("i", [0])
        ioctl(fd, FIONREAD, count, True)
        return count[0]


def output_lines(process, *, errors="strict"):
    """The caller owns the pipe. After exit, deliver the bytes already written."""
    fd = process.stdout.fileno()
    partial = bytearray()
    while True:
        exited = process.poll() is not None
        available = remaining = pending_bytes(fd)
        while remaining:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)
            lines = chunk.split(b"\n")
            for line in lines[:-1]:
                partial.extend(line)
                yield partial.decode("utf-8", errors).rstrip("\r")
                partial.clear()
            partial.extend(lines[-1])
        if exited:
            if partial:
                yield partial.decode("utf-8", errors)
            return
        if available:
            continue
        try:
            process.wait(timeout=0.05)
        except subprocess.TimeoutExpired:
            pass
