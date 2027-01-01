# Compare a PR with its base tip

This downstream example assumes a dependency-free Python `app.py` that
behaves like the counter. The two observations use the event’s exact
`pull_request.base.sha` and `pull_request.head.sha`. This measures base-tip
versus PR-head, including any difference due to a diverged base. It does
not test GitHub’s synthetic merge.

## Install in a downstream project

From a reviewed checkout of Flicker containing this feature, set `APP` to
an absolute path to your downstream repository. Use a fresh directory for
this rehearsal. Review existing files before copying into a real repository.

```sh
mkdir -p "$APP/ci/flicker_tui" "$APP/.github/workflows"
cp src/flicker_tui/*.py "$APP/ci/flicker_tui/"
cp LICENSE ORIGIN.md "$APP/ci/"
cp examples/counter.json examples/repaint-policy.json examples/ci/repaint.py "$APP/ci/"
cp examples/ci/repaint.yml "$APP/.github/workflows/"
# For a new sandbox only, create the example app.
sed 's/sys.argv\[1\]/"efficient"/' examples/counter.py > "$APP/app.py"
```

Commit these files on the trusted base first. The vendored source pins
the same instrument for both runs, even before publication. Keep the MIT
license and attribution with it. Replace the app, trusted plan, public
scenario ID in `repaint.py` and policy together as needed. For dependencies
use a common reviewed lockfile and isolated interpreter on both runners.
If they require different environments, investigate before gating on deltas.

For a synthetic regression, change just `"efficient"` on the **last line**
of app.py to `"wasteful"` in a second commit. Open a PR. Both captures
run on fresh Ubuntu 24.04 runners using Python 3.11.14 and the base
scenario’s 80 × 24 grid. Each job verifies the checkout. The base-owned
helper records the capture exit and validates a complete 0 or 1 before
returning one compact measurement through a job output. Missing reports,
timeouts, failed children, unexpectedly large outputs and failed capture
jobs make the comparison incomplete. Each output is capped at 96 KiB.
Larger workloads should use local comparison. The compare job always
runs on a fresh runner, checks identities and settings against the base,
uses the same strict comparator and writes the summary before returning
the gate’s exit code. Require **compare** in branch rules. The capture jobs
transport complete exit-1 evidence and cannot alone decide the verdict.

Here is the top of an Actions job summary with illustrative revision labels.

### Flicker FAIL · `a12f4051` → `a919c774` · `counter`

4 breaches (2 absolute, 2 relative)

Top change · `update` writes +1,926 (+192,600%)

| Phase | Metric | Base | Head | Delta | Change | Breach |
|---|---|---:|---:|---:|---:|---|
| `update` | writes | 1 | 1,927 | +1,926 | +192,600% | max 10, +10 / +15% |
| `update` | full clears | 0 | 1 | +1 | new | max 0, +0 |
| `update` | unchanged | 0 | 1,915 | +1,915 | new | - |

Reproduce with `flicker compare base.json head.json --strict --policy policy.json`.
Use `ci/repaint-policy.json` as policy.json. The full summary caps the table
at eight rows and counts omissions. The job summary lives on the Actions
run. It does not automatically appear in the PR conversation.

## Try two local commits without a network

From this Flicker checkout, with the downstream repo prepared as above,
run the helper on **trusted local commits only**. Pass any two locally
available commit references, for example the two sandbox commits.

```sh
PYTHONPATH="$PWD/src" python3 examples/ci/commits.py "$APP" HEAD~1 HEAD
PYTHONPATH="$PWD/src" python3 examples/ci/commits.py "$APP" HEAD HEAD~1
```

The first exits 1 and the second 0 for this fixture. The helper resolves
full IDs, creates an independent temporary clone and two detached worktrees,
uses the first commit’s plan and policy and removes the entire temporary
directory on success or error. Uncommitted changes stay outside both
measurements. The offline `compare` command itself never launches an app.

## Trust and optional comment

Use ephemeral GitHub-hosted runners with read-only defaults. Do not grant
fork builds write tokens, environments, private dependencies or secrets.
Keep review requirements for outside contributors. A read-only job still
runs arbitrary code that could fabricate measurements or modify files on
its runner. Treat even valid numbers as unauthenticated. Review changes
to workflows separately, protect them with repository rules and use
required trusted workflows where available. PR-edited plans, helpers,
vendored tools and policies are ignored by the supplied workflow because
it reads them from the base. A PR that can replace the workflow itself
can bypass that protection. Never execute a candidate via
`pull_request_target`.

Commenting is **off by default**. To enable it, commit `comment.py` under
`ci/` and `comment.yml` under `.github/workflows/` on the trusted default
branch, then set the Actions repository variable `FLICKER_COMMENT` to
`true`. Keep the workflow filenames and name unchanged. Review the code and
numeric data first. Same-repository runs then retain a one-day artifact
containing two validated numeric reports, public action metadata and run
identifiers. No raw traces, commands, scene data, arbitrary warnings or
Markdown are needed. The separate `workflow_run` job has read access to
Actions and source and write permission for PR comments. It checks out
only the event’s trusted default-branch revision. It never runs app code.

The reporter checks the originating repository, workflow path, run, attempt,
PR association, exact default-branch base and current head. It skips forks,
ambiguous or stale runs, incomplete evidence and other target branches.
It reads exactly one size-limited JSON member in memory, validates both
measurements, recomputes the gate against trusted settings and renders
fresh Markdown. Only a comment with its fixed marker authored by GitHub
Actions’ bot can be updated. Duplicate delivery is harmless. Missing
permissions or a skipped comment leave the original summary and verdict
intact. Test with `PYTHONPATH=src python3 -m unittest tests.test_workflow -v`
in Flicker. All API calls in the test use a local fake.
