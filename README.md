# Setup

In the authd repository, run the following commands:

```bash
git clone https://github.com/adombeck/authd-scripts .scripts
echo /.scripts/ >> .git/info/exclude
```

The artifact downloader, Go dependency reporter, and Go tool runners use shared
commands from `canonical/desktop-engineering`. Add a checkout containing those
commands to `PATH`, or select it explicitly:

```bash
export DESKTOP_ENGINEERING_DIR="$HOME/projects/desktop-engineering"
```

For a separate desktop-engineering worktree, point the variable at that
worktree instead.

The existing command names remain compatibility wrappers. Resolution uses
`DESKTOP_ENGINEERING_DIR` when set, otherwise `PATH`, then
`~/projects/desktop-engineering`. A missing shared command produces setup
instructions rather than silently using a different version.
The authd unit-test and E2E download presets retain their existing repository,
artifact selections, environment variables, and output directories.
`golangci-lint` and `govulncheck` now require a pinned version in the target
repository's `tools/go.mod`; there is no implicit `latest` fallback.

`worktree`, `debug-ci-job`, `fix-issue`, and `address-review-comment` also
delegate to shared tools. The sourced worktree wrapper still changes the
current shell's directory and enables IntelliJ setup; pass `--no-intellij`
to disable it. The launchers retain Guake and IntelliJ defaults and target
`${AUTHD_REPO_DIR:-$HOME/projects/authd}`. Override them with `--terminal current`,
`--no-intellij`, and `--repo-dir <directory>`, or invoke the shared `de-*`
commands directly for repository discovery and portable defaults.
Autopilot and unrestricted agent permissions are no longer enabled implicitly;
opt in with `--agent-arg=--autopilot` and `--agent-arg=--allow-all` if desired.
The authd-specific hosted E2E-log launcher remains separate.

To enable the pre-push hook:

```bash
ln -sf .scripts/pre-push .git/hooks/pre-push
```

The hook formats Robot Framework tests with Robocop. If formatting changes any
files, the push is rejected so you can review and commit those changes first.

It runs `golangci-lint` when pushed or local changes can affect Go lint results.
For new branches, it compares against `origin/main`; if that ref or a merge
base is unavailable, it runs lint conservatively. The lint cache remains per
worktree to avoid stale paths.

# Usage

Execute the scripts from the authd repo, like this:

```
.scripts/build-authd-deb --help
```

Check the usage messages of the scripts, they all support `--help` (except the pre-push hook).

To debug an end-to-end test run from its hosted log URL:

```
.scripts/debug-ci-e2e-test 'https://authd-e2e-test-logs.adrian-dombeck.workers.dev/pr-1927/run-35341372449-1/resolute-authd-msentraid/log.html'
.scripts/debug-ci-e2e-test 'https://authd-e2e-test-logs.adrian-dombeck.workers.dev/push-36452199482/run-36452199482-1/noble-authd-msentraid/log.html'
```

Non-PR log URLs use the event and workflow run ID in the first path segment.
The workflow also creates logs for pushes (to `main` and tags), manual
(`workflow_dispatch`), and scheduled (`schedule`) runs.
