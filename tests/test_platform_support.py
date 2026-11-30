"""Cross-platform tests for src.platform_support (no screen capture needed)."""

import os
import sys
import unittest
from unittest import mock

import src.platform_support as platform_support
from src.window_discovery import validate_approved_window


class PlatformApiTests(unittest.TestCase):
    def test_backend_exposes_full_api(self):
        for name in platform_support.__all__:
            self.assertTrue(hasattr(platform_support, name), name)
        expected = {"win32": "Windows", "darwin": "macOS"}.get(
            sys.platform, "unsupported"
        )
        self.assertEqual(platform_support.PLATFORM_NAME, expected)

    def test_capture_supported_returns_flag_and_reason(self):
        supported, reason = platform_support.capture_supported()
        self.assertIsInstance(supported, bool)
        self.assertIsInstance(reason, str)
        if not supported:
            self.assertTrue(reason)

    def test_invalid_pids_have_no_identity(self):
        for pid in (0, -1, "12", None):
            self.assertIsNone(platform_support.get_process_creation_time(pid))
            self.assertIsNone(platform_support.get_process_executable(pid))

    def test_discovered_windows_have_expected_shape(self):
        for window in platform_support.discover_windows():
            self.assertEqual(set(window), {"hwnd", "pid", "title"})
            self.assertIsInstance(window["hwnd"], int)
            self.assertGreater(window["hwnd"], 0)
            self.assertIsInstance(window["pid"], int)
            self.assertTrue(window["title"].strip())


@unittest.skipUnless(
    sys.platform in ("win32", "darwin"), "process identity needs Windows or macOS"
)
class ProcessIdentityTests(unittest.TestCase):
    def test_own_process_creation_time_is_stable(self):
        first = platform_support.get_process_creation_time(os.getpid())
        second = platform_support.get_process_creation_time(os.getpid())
        self.assertIsInstance(first, int)
        self.assertGreater(first, 0)
        self.assertEqual(first, second)

    def test_own_executable_exists(self):
        path = platform_support.get_process_executable(os.getpid())
        self.assertTrue(path and os.path.exists(path), path)

    def test_missing_window_is_not_valid(self):
        self.assertFalse(
            platform_support.validate_window_identity(0x7FFFFFF0, os.getpid())
        )
        self.assertFalse(
            validate_approved_window({
                "hwnd": 0x7FFFFFF0,
                "pid": os.getpid(),
                "creation_time": platform_support.get_process_creation_time(
                    os.getpid()
                ),
            })
        )


@unittest.skipUnless(sys.platform == "darwin", "macOS backend")
class MacBackendTests(unittest.TestCase):
    def setUp(self):
        from src.platform_support import macos

        self.macos = macos

    def test_title_composition(self):
        compose = self.macos._compose_title
        self.assertEqual(compose("Code", "config.py", 7), "config.py — Code")
        self.assertEqual(compose("Finder", "", 9), "Finder — window 9")
        self.assertEqual(compose("", "", 9), "")

    def test_capture_binds_one_window_only(self):
        capture = self.macos.MacWindowCapture
        with self.assertRaises(ValueError):
            capture(monitor_index=0, window_hwnd=None)
        with self.assertRaises(ValueError):
            capture(window_name="Notepad", window_hwnd=None)
        with self.assertRaises(ValueError):
            capture(window_hwnd=0x7FFFFFF0)  # window does not exist

    def test_other_apps_need_screen_recording_permission(self):
        info = {"kCGWindowOwnerPID": os.getpid() + 1, "kCGWindowNumber": 5}
        with mock.patch.object(self.macos, "_window_info", return_value=info), \
                mock.patch.object(self.macos, "has_screen_recording_permission",
                                  return_value=False), \
                mock.patch.object(self.macos, "request_screen_recording_permission",
                                  return_value=False) as request:
            with self.assertRaises(PermissionError):
                self.macos.MacWindowCapture(window_hwnd=5)
            request.assert_called_once()

    def test_closed_window_ends_capture(self):
        info = {"kCGWindowOwnerPID": os.getpid(), "kCGWindowNumber": 5}
        with mock.patch.object(self.macos, "_window_info", return_value=info):
            capture = self.macos.MacWindowCapture(window_hwnd=5)
        closed = []

        @capture.event
        def on_frame_arrived(frame, control):  # pragma: no cover - not reached
            raise AssertionError("closed window must not produce frames")

        @capture.event
        def on_closed():
            closed.append(True)

        with mock.patch.object(self.macos, "_window_info", return_value=None):
            control = capture.start_free_threaded()
            self.assertTrue(control.wait(2.0))
        self.assertEqual(closed, [True])
        self.assertTrue(control.is_finished())

    def test_frame_events_stop_on_request(self):
        info = {"kCGWindowOwnerPID": os.getpid(), "kCGWindowNumber": 5,
                "kCGWindowIsOnscreen": True}
        with mock.patch.object(self.macos, "_window_info", return_value=info):
            capture = self.macos.MacWindowCapture(window_hwnd=5)
            frames = []

            @capture.event
            def on_frame_arrived(frame, control):
                frames.append(frame.window_id)
                control.stop()

            capture.start()
        self.assertEqual(frames, [5])

    def test_rejects_unknown_events(self):
        info = {"kCGWindowOwnerPID": os.getpid(), "kCGWindowNumber": 5}
        with mock.patch.object(self.macos, "_window_info", return_value=info):
            capture = self.macos.MacWindowCapture(window_hwnd=5)

        def on_something():
            pass

        with self.assertRaises(ValueError):
            capture.event(on_something)


if __name__ == "__main__":
    unittest.main()
