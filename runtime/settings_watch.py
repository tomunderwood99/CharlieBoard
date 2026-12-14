"""Wait until the settings file is replaced or rewritten.

A save replaces `.env` by renaming a temporary file over it, so the watch is
on the directory. Linux notifies the stream as soon as that happens. Other
systems fall back to checking the modification time.
"""

import ctypes
import ctypes.util
import os
import select
import struct
import time
from collections.abc import Iterator

IN_MODIFY = 0x00000002
IN_CLOSE_WRITE = 0x00000008
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_Q_OVERFLOW = 0x00004000
_EVENT_HEADER = struct.Struct("iIII")
_WATCH_MASK = IN_MODIFY | IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE


def _libc():
    name = ctypes.util.find_library("c")
    if not name:
        return None
    library = ctypes.CDLL(name, use_errno=True)
    if not hasattr(library, "inotify_init") or not hasattr(library, "inotify_add_watch"):
        return None
    library.inotify_init.restype = ctypes.c_int
    library.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
    library.inotify_add_watch.restype = ctypes.c_int
    return library


def settings_events_name_file(data: bytes, filename: str) -> bool:
    """Return whether an inotify buffer reports a change to filename."""
    offset = 0
    changed = False
    target = filename.encode()
    while offset + _EVENT_HEADER.size <= len(data):
        _wd, mask, _cookie, length = _EVENT_HEADER.unpack_from(data, offset)
        offset += _EVENT_HEADER.size
        name = data[offset : offset + length].split(b"\0", 1)[0]
        offset += length
        if mask & IN_Q_OVERFLOW or name == target:
            changed = True
    return changed


class SettingsWatcher:
    """Block until the settings file changes."""

    def __init__(self, env_file: str) -> None:
        self.env_file = os.path.abspath(env_file)
        self.filename = os.path.basename(self.env_file)
        self._fd = None
        self._mtime = self._current_mtime()
        library = _libc()
        if library is None:
            return
        fd = library.inotify_init()
        if fd < 0:
            return
        directory = os.path.dirname(self.env_file) or "."
        watch = library.inotify_add_watch(fd, directory.encode(), _WATCH_MASK)
        if watch < 0:
            os.close(fd)
            return
        self._fd = fd

    def _current_mtime(self):
        try:
            return os.path.getmtime(self.env_file)
        except OSError:
            return None

    def wait(self) -> None:
        """Return after the settings file has changed."""
        if self._fd is None:
            self._wait_for_mtime()
            return
        while True:
            ready, _, _ = select.select([self._fd], [], [])
            if not ready:
                continue
            data = os.read(self._fd, 4096)
            if settings_events_name_file(data, self.filename):
                self._mtime = self._current_mtime()
                return

    def _wait_for_mtime(self) -> None:
        while True:
            time.sleep(0.05)
            current = self._current_mtime()
            if current is None or current == self._mtime:
                continue
            self._mtime = current
            return


def watch_settings_file(env_file: str) -> Iterator[None]:
    """Yield each time the settings file changes."""
    watcher = SettingsWatcher(env_file)
    while True:
        watcher.wait()
        yield
