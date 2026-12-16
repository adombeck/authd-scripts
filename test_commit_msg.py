import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class CommitMessageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.env.pop("ALLOW_LONG_COMMIT_MESSAGE", None)
        self.git("init", "--quiet")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        (self.repo / ".git/hooks/commit-msg").symlink_to(
            Path(__file__).with_name("commit-msg").resolve()
        )
        self.message = self.repo / "message"

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )

    def commit(self, message, override=None):
        self.message.write_text(message, encoding="utf-8")
        env = self.env.copy()
        if override is not None:
            env["ALLOW_LONG_COMMIT_MESSAGE"] = override
        return subprocess.run(
            ["git", "commit", "--quiet", "--allow-empty", "-F", str(self.message)],
            check=False,
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_limit_applies_to_subject_and_body(self):
        self.assertEqual(self.commit("a" * 72).returncode, 0)
        for message, line in (("a" * 73, 1), ("Subject\n\n" + "b" * 73, 3)):
            with self.subTest(line=line):
                result = self.commit(message)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"line {line} has 73 characters", result.stderr)
                self.assertIn("ALLOW_LONG_COMMIT_MESSAGE=1", result.stderr)

    def test_long_urls_do_not_exempt_long_prose(self):
        long_url = "https://example.com/" + "a" * 80
        for message, accepted in (
            (f"Subject\n\nRelated issue: {long_url}", True),
            ("a" * 73 + " " + long_url, False),
            ("a" * 65 + " https://example.com", False),
        ):
            with self.subTest(message=message):
                result = self.commit(message)
                self.assertEqual(result.returncode == 0, accepted, result.stderr)

    def test_override_is_explicit_and_per_commit(self):
        message = "a" * 73
        result = self.commit(message, override="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.strip(), message)
        for override in (None, "0"):
            with self.subTest(override=override):
                self.assertNotEqual(self.commit(message, override).returncode, 0)

    def test_ignores_editor_comments_and_verbose_diff(self):
        self.git("config", "core.commentChar", ";")
        self.message.write_text(
            "Subject\n\n; " + "comment " * 20 + "\n"
            "; ------------------------ >8 ------------------------\n"
            "+" + "diff " * 30 + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [self.repo / ".git/hooks/commit-msg", self.message],
            check=False,
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
