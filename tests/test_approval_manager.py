"""Cross-platform unit tests for the Phase 2 policy layer."""
import unittest
from src.approval_manager import ApprovalManager


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.alive = True
        self.created = 123456
        self.mgr = ApprovalManager(
            lambda record: self.alive and record["creation_time"] == self.created,
            lambda pid: self.created if pid == 42 else None,
        )
        self.window = {"hwnd": 100, "pid": 42, "title": "Test Notepad"}

    def test_valid_approval(self):
        self.assertTrue(self.mgr.approve(self.window))
        self.assertTrue(self.mgr.is_authorized(100))
        self.assertEqual(self.mgr.count(), 1)

    def test_unapproved_denied(self):
        self.assertFalse(self.mgr.is_authorized(999))

    def test_closed_window_revoked_on_authorization(self):
        self.assertTrue(self.mgr.approve(self.window))
        self.alive = False
        self.assertFalse(self.mgr.is_authorized(100))
        self.assertEqual(self.mgr.count(), 0)

    def test_revalidation_revokes_closed_window(self):
        self.assertTrue(self.mgr.approve(self.window))
        self.alive = False
        self.assertEqual(len(self.mgr.revalidate()), 1)
        self.assertEqual(self.mgr.count(), 0)

    def test_process_reuse_rejected(self):
        self.assertTrue(self.mgr.approve(self.window))
        self.created += 1
        self.assertFalse(self.mgr.is_authorized(100))

    def test_unknown_process_denied(self):
        self.assertFalse(self.mgr.approve({"hwnd": 101, "pid": 999, "title": "Unknown"}))

    def test_revoke_all(self):
        self.assertTrue(self.mgr.approve(self.window))
        self.assertEqual(self.mgr.revoke_all(), 1)
        self.assertFalse(self.mgr.is_authorized(100))

    def test_bad_window_denied(self):
        self.assertFalse(self.mgr.approve({"hwnd": 0, "pid": 42, "title": "Bad"}))


if __name__ == "__main__":
    unittest.main()
