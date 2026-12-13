"""Settings-file change notices."""

import os
import struct
import tempfile
import threading
import time
import unittest

from runtime.settings_watch import IN_MOVED_TO, SettingsWatcher, settings_events_name_file


def _event(name: bytes, mask: int = IN_MOVED_TO) -> bytes:
    encoded = name + b"\0"
    return struct.pack("iIII", 1, mask, 0, len(encoded)) + encoded


class TestSettingsWatch(unittest.TestCase):
    def test_replace_event_names_the_settings_file(self):
        data = _event(b".env") + _event(b".env.tmp")
        self.assertTrue(settings_events_name_file(data, ".env"))
        self.assertFalse(settings_events_name_file(_event(b".env.tmp"), ".env"))

    def test_wait_returns_when_the_file_is_replaced(self):
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, ".env")
        with open(path, "w") as handle:
            handle.write("ROUTE=Red\n")
        watcher = SettingsWatcher(path)
        seen = []

        def wait_for_change():
            watcher.wait()
            seen.append(True)

        thread = threading.Thread(target=wait_for_change)
        thread.start()
        time.sleep(0.1)
        temporary = path + ".tmp"
        with open(temporary, "w") as handle:
            handle.write("ROUTE=Blue\n")
        os.replace(temporary, path)
        thread.join(timeout=2)
        self.assertEqual(seen, [True])
        self.assertFalse(thread.is_alive())
