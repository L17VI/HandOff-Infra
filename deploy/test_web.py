import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("web", Path(__file__).with_name("dev.py"))
web = importlib.util.module_from_spec(spec)
with patch.dict(os.environ, HANDOFF_SERVICE="frontend"):
    spec.loader.exec_module(web)


class WebTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.old, self.new = [web.IMAGE + "@sha256:" + digit * 64 for digit in "12"]
        self.sha = "a" * 40
        self.running = self.old
        self.mock("candidate", return_value=(self.sha, self.new))
        self.mock("api", return_value={"sha": self.sha})
        self.mock("run", side_effect=self.docker)
        self.mock("ping")

    def mock(self, name, **kwargs):
        p = patch.object(web, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def docker(self, *args, **kwargs):
        if args[1] == "compose":
            self.assertIn("handoff-web-dev", args)
            self.assertEqual(args[-1], "frontend")
            if "up" in args:
                self.running = kwargs["FRONTEND_IMAGE"]
        if args[1] == "inspect":
            return self.running
        return self.sha

    def test_bootstrap(self):
        web.update()
        self.assertEqual(web.current(), self.new)
        self.assertEqual(web.STATE.read_text().split(), [self.sha, self.new])

    def test_failed_first_start(self):
        web.ping.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            web.update()
        self.assertFalse(web.ENV.exists())
        self.assertFalse(web.STATE.exists())

    def test_failed_update(self):
        web.ENV.write_text("FRONTEND_IMAGE=" + self.old)
        web.ping.side_effect = [None, RuntimeError(), None]
        with self.assertRaises(RuntimeError):
            web.update()
        self.assertEqual(web.current(), self.old)
        self.assertEqual(self.running, self.old)
        self.assertEqual(web.FAILED.read_text(), self.new)
