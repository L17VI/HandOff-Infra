import os
import tempfile
import unittest
from unittest.mock import patch

import dev


class DeployTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.old, self.new = [dev.IMAGE + "@sha256:" + digit * 64 for digit in "12"]
        self.sha = "a" * 40
        self.running = self.old
        dev.ENV.write_text(f"BACKEND_IMAGE={self.old}\nOTHER=unchanged\n")
        self.mock("candidate", return_value=(self.sha, self.new))
        self.mock("api", return_value={"sha": self.sha})
        self.mock("run", side_effect=self.docker)
        self.mock("ping")

    def mock(self, name, **kwargs):
        p = patch.object(dev, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def docker(self, *args, **kwargs):
        if "up" in args:
            self.assertIn("--no-deps", args)
            self.assertEqual(args[-1], "backend")
            self.running = kwargs["BACKEND_IMAGE"]
        if args[1] == "inspect":
            return self.running
        return self.sha

    def test_success_and_repeat(self):
        dev.update()
        self.assertEqual(dev.current(), self.new)
        self.assertIn("OTHER=unchanged", dev.ENV.read_text())
        self.assertEqual(dev.ENV.stat().st_mode & 0o777, 0o600)
        dev.update()
        self.assertEqual(sum("up" in call.args for call in dev.run.call_args_list), 1)

    def test_api_failure_rolls_back_once(self):
        dev.ping.side_effect = [None, RuntimeError("bad ping"), None]
        with self.assertRaises(RuntimeError):
            dev.update()
        self.assertEqual(self.running, self.old)
        self.assertEqual(dev.current(), self.old)
        dev.run.reset_mock()
        dev.update()
        dev.run.assert_not_called()

    def test_recover_after_interruption(self):
        dev.PENDING.write_text(self.old + " " + self.new)
        self.running = self.new
        dev.update()
        self.assertEqual(self.running, self.old)
        self.assertFalse(dev.PENDING.exists())

    def test_new_push_during_pull(self):
        dev.api.return_value = {"sha": "b" * 40}
        dev.update()
        self.assertEqual(self.running, self.old)

    def test_failed_rollback_keeps_marker(self):
        dev.ping.side_effect = [None, RuntimeError(), RuntimeError()]
        with self.assertRaises(RuntimeError):
            dev.update()
        self.assertTrue(dev.PENDING.exists())

    def test_reject_other_registry(self):
        with self.assertRaises(ValueError):
            dev.checked("other.io/backend@sha256:" + "a" * 64)


class CandidateTest(unittest.TestCase):
    @patch.object(dev, "run")
    @patch.object(dev, "api")
    def test_require_successful_publish(self, api, run):
        sha = "a" * 40
        workflow = {"id": 1, "head_sha": sha, "head_branch": "dev",
                    "event": "push", "conclusion": "success"}
        api.side_effect = [{"sha": sha}, {"workflow_runs": [workflow]},
                           {"jobs": [{"name": "verify", "conclusion": "success"},
                                     {"name": "publish", "conclusion": "skipped"}]}]
        self.assertIsNone(dev.candidate())
        run.assert_not_called()

    @patch.object(dev, "run")
    @patch.object(dev, "api")
    def test_pending_ci(self, api, run):
        api.side_effect = [{"sha": "a" * 40}, {"workflow_runs": [{"conclusion": None}]}]
        self.assertIsNone(dev.candidate())
        run.assert_not_called()
