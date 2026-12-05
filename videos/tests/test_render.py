import tempfile
import unittest
from pathlib import Path

from videos.render import workspace_path


class WorkspacePathTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            workspace_path("../../pipeline/config/channel.yaml")

    def test_rejects_unknown_extension(self):
        with self.assertRaises(ValueError):
            workspace_path("config/topics.yaml")

    def test_missing_asset_fails_closed(self):
        with self.assertRaises(FileNotFoundError):
            workspace_path("assets/not-created.png")


if __name__ == "__main__":
    unittest.main()
