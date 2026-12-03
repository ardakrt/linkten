import logging
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from linkten.job_state import JobState
from linkten.oci_downloads import OciDownloads


class OciDownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        self.state = JobState(path / "jobs.sqlite3")
        self.addCleanup(lambda: self.state._conn and self.state._conn.close())
        self.file = path / "video.mp4"
        self.file.write_bytes(b"test-content")
        self.job = {"id": "e" * 32, "owner": "member:test"}
        self.state.save(self.job)
        self.expires = time.time() + 3600
        self.store = OciDownloads(self.state, "downloads", 20, logging.getLogger(__name__))
        self.rpc = Mock(side_effect=lambda action, **details: {
            "id": "par", "url": "https://objectstorage.example.test/p/test-download",
        } if action == "link" else {})
        self.store._call = self.rpc

    def publish(self):
        self.store.upload(self.job["id"], self.file, self.expires, "video/mp4", "attachment")

    def test_expiring_private_link_and_cleanup_after_restart(self):
        self.publish()
        url = self.store.download_url(self.job["id"], self.expires)
        self.assertEqual(url, "https://objectstorage.example.test/p/test-download")
        self.assertEqual(self.store.download_url(self.job["id"], self.expires), url)
        name = self.rpc.call_args_list[0].kwargs["name"]
        self.assertEqual(self.rpc.call_count, 2)
        self.assertEqual(self.rpc.call_args.args, ("link",))
        self.assertEqual(self.rpc.call_args.kwargs, {"name": name, "expires": self.expires})
        restarted = OciDownloads(self.state, "downloads", 20, logging.getLogger(__name__))
        restarted._call = self.rpc
        with patch("linkten.oci_downloads.time.time", return_value=self.expires + 1):
            self.assertIsNone(restarted.download_url(self.job["id"], self.expires))
            restarted.purge_expired()
        self.assertEqual([call.args for call in self.rpc.call_args_list[-2:]],
                         [("delete_object",), ("delete_link",)])
        self.assertEqual([call.kwargs for call in self.rpc.call_args_list[-2:]],
                         [{"name": name}, {"name": "par"}])
        with self.state.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM oci_downloads").fetchone(), (0,))

    def test_capacity_and_failed_upload_keep_download_local(self):
        self.rpc.side_effect = OSError("upload failed")
        with self.assertLogs(__name__, level="WARNING"):
            self.publish()
        self.assertIsNone(self.store.download_url(self.job["id"], self.expires))
        self.publish()
        self.rpc.assert_called_once()
        self.state.delete(self.job["id"])
        self.rpc.side_effect = None
        self.rpc.return_value = {}
        self.store.purge_expired()
        self.assertEqual(self.rpc.call_args.args, ("delete_object",))


if __name__ == "__main__":
    unittest.main()
