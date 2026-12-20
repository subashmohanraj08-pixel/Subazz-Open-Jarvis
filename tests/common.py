import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis_pc.config import Config
from jarvis_pc.context import Context


class Base(unittest.TestCase):
    """Every test gets its own ~/.jarvis and a sandbox folder called work/."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "work"
        self.work.mkdir()
        patcher = mock.patch.dict(os.environ, {"JARVIS_HOME": str(self.root / "jarvis_home")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ctx = Context(Config({"file_roots": [str(self.work)]}))
