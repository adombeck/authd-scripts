import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


class SharedToolWrappersTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        (self.scripts / "lib").mkdir()
        shutil.copy2(
            SCRIPTS / "lib/desktop-engineering.sh",
            self.scripts / "lib/desktop-engineering.sh",
        )
        for name in (
            "download-ci-workflow-artifacts",
            "download-ci-unit-test-logs",
            "download-ci-e2e-test-logs",
            "updated-go-dependencies",
            "golangci-lint",
            "govulncheck",
            "worktree",
            "debug-ci-job",
            "fix-issue",
            "address-review-comment",
        ):
            shutil.copy2(SCRIPTS / name, self.scripts / name)
        self.shared = self.root / "shared checkout"
        (self.shared / "bin").mkdir(parents=True)
        for name in (
            "de-download-ci-workflow-artifacts",
            "de-updated-go-dependencies",
            "de-go-tool",
            "de-debug-ci-job",
            "de-fix-issue",
            "de-address-review-comment",
        ):
            command = self.shared / "bin" / name
            command.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "print(json.dumps(sys.argv[1:]))\n"
            )
            command.chmod(0o755)
        self.env = {
            **os.environ,
            "HOME": str(self.root),
            "DESKTOP_ENGINEERING_DIR": str(self.shared),
            "AUTHD_ARTIFACTS_DIR": str(self.root / "unit logs"),
            "AUTHD_E2E_ARTIFACTS_DIR": str(self.root / "e2e logs"),
        }

    def run_wrapper(self, name, *args):
        return subprocess.run(
            [self.scripts / name, *args],
            check=False,
            env=self.env,
            cwd=self.root,
            text=True,
            capture_output=True,
            timeout=10,
        )

    def test_wrappers_forward_arguments_to_shared_commands(self):
        for name, prefix in (
            ("download-ci-workflow-artifacts", []),
            ("updated-go-dependencies", []),
            ("golangci-lint", ["golangci-lint"]),
            ("govulncheck", ["govulncheck"]),
        ):
            with self.subTest(name=name):
                result = self.run_wrapper(name, "-C", "directory with spaces")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    json.loads(result.stdout),
                    [*prefix, "-C", "directory with spaces"],
                )

    def test_authd_download_presets_preserve_defaults_and_overrides(self):
        for name, output, artifact in (
            (
                "download-ci-unit-test-logs",
                "AUTHD_ARTIFACTS_DIR",
                "authd-go-tests-coverage-artifacts",
            ),
            ("download-ci-e2e-test-logs", "AUTHD_E2E_ARTIFACTS_DIR", "e2e-tests-"),
        ):
            with self.subTest(name=name):
                result = self.run_wrapper(name, "--days", "7")
                self.assertEqual(result.returncode, 0, result.stderr)
                args = json.loads(result.stdout)
                self.assertEqual(args[args.index("--repo") + 1], "canonical/authd")
                self.assertEqual(args[args.index("--output") + 1], self.env[output])
                self.assertEqual(args[args.index("--artifact-prefix") + 1], artifact)
                self.assertEqual(args[-2:], ["--days", "7"])

    def test_path_installation_and_invalid_explicit_checkout(self):
        del self.env["DESKTOP_ENGINEERING_DIR"]
        self.env["PATH"] = f"{self.shared / 'bin'}:{os.environ['PATH']}"
        result = self.run_wrapper("golangci-lint", "run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["golangci-lint", "run"])
        self.env["DESKTOP_ENGINEERING_DIR"] = str(self.root / "missing")
        result = self.run_wrapper("golangci-lint", "run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DESKTOP_ENGINEERING_DIR", result.stderr)

    def test_workflow_wrappers_keep_authd_defaults_but_allow_overrides(self):
        for name in ("debug-ci-job", "fix-issue", "address-review-comment"):
            with self.subTest(name=name):
                result = self.run_wrapper(
                    name,
                    "https://example.com/task",
                    "--terminal",
                    "current",
                    "--no-intellij",
                    "--repo-dir",
                    "another checkout",
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    json.loads(result.stdout),
                    [
                        "--repo-dir",
                        str(self.root / "projects/authd"),
                        "--terminal",
                        "guake",
                        "--intellij",
                        "https://example.com/task",
                        "--terminal",
                        "current",
                        "--no-intellij",
                        "--repo-dir",
                        "another checkout",
                    ],
                )

    def test_sourced_worktree_wrapper_changes_bash_and_zsh_directory(self):
        path = self.root / "worktree with spaces"
        path.mkdir()
        command = self.shared / "bin/de-worktree"
        command.write_text(
            "#!/usr/bin/env python3\nimport os\nprint(os.environ['WORKTREE_RESULT'])\n"
        )
        command.chmod(0o755)
        self.env["WORKTREE_RESULT"] = str(path)
        for shell in ("bash", "zsh"):
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell):
                result = subprocess.run(
                    [
                        shell,
                        "-c",
                        'source "$1" topic; pwd',
                        shell,
                        str(self.scripts / "worktree"),
                    ],
                    check=False,
                    env=self.env,
                    cwd=self.root,
                    text=True,
                    capture_output=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), str(path))


if __name__ == "__main__":
    unittest.main()
