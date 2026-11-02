import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class RunE2ETests(unittest.TestCase):
    def test_build_provisions_the_whole_vm_before_running_selected_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scripts = root / "scripts"
            scripts.mkdir()
            wrapper = scripts / "run-e2e-tests"
            shutil.copy2(Path(__file__).with_name("run-e2e-tests"), wrapper)
            build = scripts / "build-authd-deb"
            build.write_text("#!/bin/sh\nexit 0\n")
            build.chmod(0o755)
            repo = root / "repo"
            vm = repo / "e2e-tests/vm"
            vm.mkdir(parents=True)
            calls = root / "calls.jsonl"
            for path, stage in (
                (vm / "provision.sh", "provision"),
                (repo / "e2e-tests/run-tests.sh", "test"),
            ):
                path.write_text(
                    "#!/usr/bin/python3\n"
                    "import json, os, sys\n"
                    "with open(os.environ['CALL_LOG'], 'a') as log:\n"
                    f"    log.write(json.dumps([{stage!r}, *sys.argv[1:]]) + '\\n')\n"
                )
                path.chmod(0o755)
            artifacts = root / "artifacts"
            artifacts.mkdir()
            deb = artifacts / "authd_0.0_amd64.deb"
            snap = artifacts / "authd-msentraid_0.0_amd64.snap"
            deb.touch()
            snap.touch()
            result = subprocess.run(
                [
                    wrapper,
                    "--build",
                    "authd",
                    "--repo",
                    repo,
                    "--build-dir",
                    artifacts,
                    "--broker",
                    "authd-msentraid",
                    "--release",
                    "noble",
                    "--test",
                    "local case",
                    "local.robot",
                ],
                env={**os.environ, "CALL_LOG": str(calls)},
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            provision, test = map(json.loads, calls.read_text().splitlines())
            self.assertEqual(
                provision,
                [
                    "provision",
                    "--broker",
                    "authd-msentraid",
                    "--release",
                    "noble",
                    "--authd-deb",
                    str(deb),
                    "--broker-snap",
                    str(snap),
                ],
            )
            self.assertEqual(
                test,
                [
                    "test",
                    "--broker",
                    "authd-msentraid",
                    "--release",
                    "noble",
                    "--test",
                    "local case",
                    "local.robot",
                ],
            )


if __name__ == "__main__":
    unittest.main()
