import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from actions import whatsapp_security
from core import confirm

with patch("threading.Thread.start"):
    from actions import whatsapp_manager as manager


class DispatchTests(unittest.TestCase):
    def test_missed_job_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(manager, "DB", Path(temp)/"jobs.db"), patch.object(manager, "_provider", return_value="waha"), patch.object(whatsapp_security, "_unlocked", True), patch.object(manager, "_send_text") as send:
            with manager._db() as conn:
                conn.execute("INSERT INTO scheduled(id,recipient,message,send_at,created_at,provider) VALUES ('job','fixture','hello','2001-01-01T00:00:00+00:00','','waha')")
            manager._dispatch_due()
            with manager._db() as conn:
                self.assertEqual(conn.execute("SELECT status FROM scheduled").fetchone()[0], "missed")
            with patch.object(confirm, "_show_cb", lambda *_: None), patch.object(confirm, "_pending", None):
                manager.whatsapp_manager({"action":"resume","id":"job"})
                self.assertIn("fixture", confirm.pending_identity().detail)
                send.assert_not_called()
                confirm.pending_identity().run()
                manager._dispatch_due()
                manager._dispatch_due()
                send.assert_called_once_with("fixture", "hello")

    def test_cancelled_voice_send_never_dispatches(self):
        with patch.object(whatsapp_security, "_unlocked", True), patch.object(confirm, "_show_cb", lambda *_: None), patch.object(confirm, "_pending", None), patch.object(manager, "_send_text") as send:
            manager.whatsapp_manager({"action":"send","recipient":"fixture","message":"hello","confirmed":"yes"})
            self.assertIn("hello", confirm.pending_identity().detail)
            confirm.resolve(False)
            send.assert_not_called()
