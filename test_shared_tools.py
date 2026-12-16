import importlib.machinery
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class AdvisoryTriageTests(unittest.TestCase):
    URL = "https://github.com/canonical/authd/security/advisories/GHSA-aaaa-bbbb-cccc"

    def setUp(self):
        loader = importlib.machinery.SourceFileLoader(
            "triage_security_advisory", str(SCRIPTS / "triage-security-advisory"),
        )
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.script = importlib.util.module_from_spec(spec)
        loader.exec_module(self.script)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_current_terminal_reads_advisory_and_limits_copilot_to_read_tools(self):
        def run(command, **kwargs):
            if command[0] == "gh":
                kwargs["stdout"].write('{"summary": "Mock advisory"}')
            elif command[0] == "copilot":
                directory = Path(command[command.index("--add-dir") + 1])
                snapshot = directory / "advisory.json"
                self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
                self.assertEqual(json.loads(snapshot.read_text()), {"summary": "Mock advisory"})
                self.assertIn(str(snapshot), command[-1])

        with (
            patch.dict(os.environ, {"COPILOT_HOME": str(self.root / ".copilot")}),
            patch.object(self.script.sys, "argv", [
                "triage-security-advisory", "--terminal", "current",
                "--repo-dir", str(self.root), self.URL + "?view=1#details",
            ]),
            patch.object(self.script.subprocess, "run", side_effect=run) as commands,
        ):
            self.assertEqual(self.script.main(), 0)
        gh, copilot = commands.call_args_list
        self.assertEqual(gh.args[0], [
            "gh", "api", "--hostname", "github.com", "--method", "GET",
            "repos/canonical/authd/security-advisories/GHSA-aaaa-bbbb-cccc",
        ])
        self.assertEqual(copilot.kwargs["cwd"], self.root)
        args = copilot.args[0]
        self.assertEqual(
            args[args.index("--available-tools") + 1:args.index("-i")],
            ["view", "glob", "grep"],
        )
        self.assertEqual(list((self.root / ".copilot").iterdir()), [])

    def test_guake_relaunch_preserves_checkout_and_strips_url_suffix(self):
        checkout = self.root / "repo 'with spaces'"
        checkout.mkdir()
        with (
            patch.dict(os.environ, {"AUTHD_REPO_DIR": str(checkout)}),
            patch.object(self.script.sys, "argv", ["triage-security-advisory", self.URL + "/#details"]),
            patch.object(self.script.subprocess, "run") as commands,
        ):
            self.assertEqual(self.script.main(), 0)
        launch, show = (call.args[0] for call in commands.call_args_list)
        self.assertTrue(launch[-2].endswith(".execute_command"))
        self.assertEqual(shlex.split(json.loads(launch[-1])), [
            str(SCRIPTS / "triage-security-advisory"), "--terminal", "current",
            "--repo-dir", str(checkout), self.URL,
        ])
        self.assertTrue(show[-1].endswith(".show"))

    def test_failed_fetch_does_not_launch_copilot(self):
        with (
            patch.dict(os.environ, {"COPILOT_HOME": str(self.root / ".copilot")}),
            patch.object(self.script.sys, "argv", [
                "triage-security-advisory", "--terminal", "current",
                "--repo-dir", str(self.root), self.URL,
            ]),
            patch.object(
                self.script.subprocess, "run",
                side_effect=subprocess.CalledProcessError(1, ["gh"]),
            ) as commands,
            patch("sys.stderr"),
        ):
            self.assertEqual(self.script.main(), 1)
        commands.assert_called_once()
        self.assertEqual(list((self.root / ".copilot").iterdir()), [])

    def test_non_github_url_is_rejected_before_launch(self):
        url = self.URL.replace("github.com", "github.com.example.invalid")
        with (
            patch.object(self.script.sys, "argv", ["triage-security-advisory", url]),
            patch.object(self.script.subprocess, "run") as commands,
            patch("sys.stderr"),
        ):
            with self.assertRaises(SystemExit) as error:
                self.script.main()
        self.assertEqual(error.exception.code, 2)
        commands.assert_not_called()


class DebugE2EWorktreeTests(unittest.TestCase):
    def setUp(self):
        loader = importlib.machinery.SourceFileLoader(
            "debug_ci_e2e_test", str(SCRIPTS / "debug-ci-e2e-test"),
        )
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.script = importlib.util.module_from_spec(spec)
        loader.exec_module(self.script)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "authd"
        subprocess.run(["git", "init", "--quiet", str(self.repo)], check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=Test",
             "-c", "user.email=test@example.invalid", "commit", "--quiet",
             "--allow-empty", "-m", "Initial commit"],
            check=True,
        )
        self.script.AUTHD_REPO = self.repo
        self.branch = "dependabot/uv/e2e-tests/e2e-python-545dc70a9d"

    def test_hosted_log_launch_uses_registered_worktree_path(self):
        real_run = subprocess.run

        for dirname in (
            "authd-" + self.branch.replace("/", "-"),
            "authd-debug-ci-job-42020481434-127221696800 with spaces",
        ):
            with self.subTest(dirname=dirname):
                worktree = self.root / dirname
                real_run(
                    ["git", "-C", str(self.repo), "worktree", "add",
                     "--quiet", "-B", self.branch, str(worktree)],
                    check=True,
                )

                def run(command, **kwargs):
                    if command[0] == "authd-worktree":
                        return subprocess.CompletedProcess(command, 0)
                    return real_run(command, **kwargs)

                with (
                    patch.object(self.script.subprocess, "run", side_effect=run),
                    patch.object(self.script, "gh_api_json", side_effect=[
                        {"event": "pull_request", "created_at": "2026-11-05T00:00:00Z",
                         "head_branch": self.branch},
                        {"head": {"ref": self.branch}},
                    ]),
                    patch.object(self.script.sys, "argv", [
                        "debug-ci-e2e-test",
                        "https://authd-e2e-test-logs.adrian-dombeck.workers.dev/"
                        "pr-2197/run-42027555154-1/noble-authd-msentraid/log.html",
                    ]),
                    patch.object(self.script, "guake_call") as guake,
                ):
                    self.script.main()
                launch = guake.call_args_list[0].args
                self.assertEqual(launch[0], "execute_command")
                self.assertIn(f" cd {self.script.shlex.quote(str(worktree))};", launch[1])
                self.assertEqual(guake.call_args_list[1].args, ("show",))
                real_run(
                    ["git", "-C", str(self.repo), "worktree", "remove", str(worktree)],
                    check=True,
                )

    def test_failed_worktree_command_stops_before_listing(self):
        with patch.object(
            self.script.subprocess, "run",
            return_value=subprocess.CompletedProcess([], 1),
        ) as run:
            with self.assertRaises(SystemExit):
                self.script.ensure_worktree(self.branch, self.repo)
        run.assert_called_once_with(["authd-worktree", self.branch], cwd=self.repo)

    def test_success_without_registered_worktree_is_rejected(self):
        real_run = subprocess.run

        def run(command, **kwargs):
            if command[0] == "authd-worktree":
                return subprocess.CompletedProcess(command, 0)
            return real_run(command, **kwargs)

        with patch.object(self.script.subprocess, "run", side_effect=run):
            with self.assertRaises(SystemExit):
                self.script.ensure_worktree(self.branch, self.repo)

    def test_private_run_uses_private_checkout_and_artifact_repository(self):
        private_repo = self.root / "authd-private"
        private_repo.mkdir()
        worktree = self.root / "private-worktree"
        worktree.mkdir()
        with (
            patch.object(self.script, "gh_api_json", side_effect=[
                None,
                {"event": "pull_request", "created_at": "2026-11-12T00:00:00Z",
                 "head_branch": self.branch},
                {"head": {"ref": self.branch}},
            ]) as api,
            patch.object(self.script, "ensure_worktree", return_value=worktree) as ensure,
            patch.object(self.script.sys, "argv", [
                "debug-ci-e2e-test",
                "https://authd-e2e-test-logs.adrian-dombeck.workers.dev/"
                "pr-112/run-43042806939-2/resolute-authd-msentraid/log.html",
            ]),
            patch.object(self.script, "guake_call") as guake,
        ):
            self.script.main()

        self.assertEqual(api.call_args_list[0].args, (
            "repos/canonical/authd/actions/runs/43042806939",
        ))
        self.assertEqual(api.call_args_list[1].args, (
            "repos/canonical/authd-private/actions/runs/43042806939",
        ))
        self.assertEqual(api.call_args_list[2].args, (
            "repos/canonical/authd-private/pulls/112",
        ))
        ensure.assert_called_once_with(self.branch, private_repo)
        launch = guake.call_args_list[0].args[1]
        self.assertIn("https://github.com/canonical/authd-private/actions/runs/"
                      "43042806939/attempts/2", launch)
        self.assertIn("--repo canonical/authd-private", launch)
        self.assertIn(f" cd {worktree};", launch)

    def test_missing_run_in_both_repositories_does_not_create_worktree(self):
        with (
            patch.object(self.script, "gh_api_json", return_value=None) as api,
            patch.object(self.script, "ensure_worktree") as ensure,
            patch.object(self.script.sys, "argv", [
                "debug-ci-e2e-test",
                "https://authd-e2e-test-logs.adrian-dombeck.workers.dev/"
                "pr-112/run-43042806939-2/resolute-authd-msentraid/log.html",
            ]),
        ):
            with self.assertRaises(SystemExit):
                self.script.main()
        self.assertEqual(api.call_count, 2)
        ensure.assert_not_called()

    def test_only_not_found_errors_allow_repository_fallback(self):
        for status in (404, 403, 500):
            with (
                self.subTest(status=status),
                patch.object(self.script.subprocess, "run", return_value=(
                    subprocess.CompletedProcess(
                        [], 1, json.dumps({"status": str(status)}), "API error",
                    )
                )),
            ):
                if status == 404:
                    self.assertIsNone(self.script.get_run_metadata("canonical", "authd", "123"))
                    with self.assertRaises(SystemExit):
                        self.script.gh_api_json("repos/canonical/authd/pulls/112")
                else:
                    with self.assertRaises(SystemExit):
                        self.script.get_run_metadata("canonical", "authd", "123")


if __name__ == "__main__":
    unittest.main()
