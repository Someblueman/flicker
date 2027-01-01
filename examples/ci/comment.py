"""Opt-in workflow_run reporter. Only trusted default-branch code runs here."""

import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repaint import HERE, MAX, evaluate, markdown

from flicker_tui.evidence import revision
from flicker_tui.limits import fields, integer, loads, require

MARKER = "<!-- flicker-repaint-v1 -->"
WORKFLOW = ".github/workflows/repaint.yml"
LIMIT = 2 * MAX + 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GitHub:
    def __init__(self, repo, token):
        self.root = "https://api.github.com/repos/" + repo
        self.token = token

    def __call__(self, path, method="GET", body=None):
        request = urllib.request.Request(
            self.root + path,
            method=method,
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
            data=None if body is None else json.dumps({"body": body}).encode(),
        )
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=15) as response:
                data = response.read(4_000_001)
                require(len(data) <= 4_000_000, "oversize API reply")
                return loads(data)
        except urllib.error.HTTPError as exc:
            if exc.code != 302 or not path.endswith("/zip"):
                raise
            # Never send the API credential to the signed artifact URL.
            location = exc.headers["Location"]
            require(location.startswith("https://"), "invalid redirect")
            with urllib.request.urlopen(location, timeout=15) as response:
                return response.read(LIMIT + 1)


def unpack(data):
    require(len(data) <= LIMIT, "oversize archive")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        (entry,) = archive.infolist()
        require(
            entry.orig_filename == "numeric.json"
            and entry.file_size <= LIMIT
            and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            "unexpected artifact",
        )
        with archive.open(entry) as stream:
            payload = stream.read(LIMIT + 1)
    require(len(payload) <= LIMIT, "oversize packet")
    packet = loads(payload)
    fields(packet, "run attempt pr reports")
    require(type(packet["reports"]) is list and len(packet["reports"]) == 2, "invalid pair")
    return packet


def publish(api, repo, run_id, attempt, trusted_sha, directory=HERE):
    run_path = f"/actions/runs/{integer(run_id, 1)}"
    run = api(run_path)
    require(
        run["id"] == run_id
        and run["run_attempt"] == attempt
        and run["repository"]["full_name"] == run["head_repository"]["full_name"] == repo
        and run["event"] == "pull_request"
        and run["path"] == WORKFLOW
        and run["status"] == "completed"
        and run["conclusion"] in ("success", "failure"),
        "untrusted run",
    )
    (link,) = run["pull_requests"]
    number = integer(link["number"], 1)
    head = revision(run["head_sha"])
    base = revision(trusted_sha)
    require(link["head"]["sha"] == head and link["base"]["sha"] == base, "stale association")
    listing = api(run_path + "/artifacts?per_page=100")
    require(listing["total_count"] <= 100, "too many artifacts")
    (artifact,) = [a for a in listing["artifacts"] if a["name"] == f"flicker-{attempt}"]
    require(
        not artifact["expired"]
        and artifact["size_in_bytes"] <= LIMIT
        and artifact["workflow_run"]["id"] == run_id,
        "invalid artifact",
    )
    packet = unpack(api(f"/actions/artifacts/{integer(artifact['id'], 1)}/zip"))
    require(
        integer(packet["run"]) == run_id
        and integer(packet["attempt"]) == attempt
        and integer(packet["pr"]) == number,
        "wrong binding",
    )
    pair = [json.dumps(r, separators=(",", ":")).encode() for r in packet["reports"]]
    result, _ = evaluate(pair, base, head, directory)
    require(
        result.exit_code == ("success", "failure").index(run["conclusion"]), "conclusion mismatch"
    )
    body = MARKER + "\n" + markdown(result)
    path = f"/issues/{number}/comments"
    matches = []
    for page in range(1, 11):
        comments = api(f"{path}?per_page=100&page={page}")
        matches.extend(
            c
            for c in comments
            if c["user"]["id"] == 41898282
            and c["user"]["login"] == "github-actions[bot]"
            and c["user"]["type"] == "Bot"
            and c["body"].startswith(MARKER + "\n")
        )
        if len(comments) < 100:
            break
    else:
        raise ValueError("too many comments")
    require(len(matches) <= 1, "ambiguous comments")
    if matches and matches[0]["body"] == body:
        return
    # Check freshness immediately before the only mutation.
    workflow = integer(run["workflow_id"], 1)
    latest = api(
        f"/actions/workflows/{workflow}/runs?event=pull_request&head_sha={head}&per_page=1"
    )
    (newest,) = latest["workflow_runs"]
    require(newest["id"] == run_id and newest["run_attempt"] == attempt, "superseded run")
    pr = api(f"/pulls/{number}")
    require(
        pr["state"] == "open"
        and pr["number"] == number
        and pr["base"]["repo"]["full_name"] == pr["head"]["repo"]["full_name"] == repo
        and pr["head"]["sha"] == head
        and pr["base"]["sha"] == base,
        "stale PR",
    )
    if matches:
        api(f"/issues/comments/{integer(matches[0]['id'], 1)}", "PATCH", body)
    else:
        api(path, "POST", body)


def main(env):
    try:
        repository = env["GITHUB_REPOSITORY"]
        publish(
            GitHub(repository, env["GH_TOKEN"]),
            repository,
            int(env["RUN_ID"]),
            int(env["ATTEMPT"]),
            env["GITHUB_SHA"],
        )
    except (
        KeyError,
        OSError,
        ValueError,
        TypeError,
        OverflowError,
        RuntimeError,
        zipfile.BadZipFile,
    ):
        # Even HTTP errors can include sensitive URLs. Reporting never changes the gate.
        print("Flicker comment skipped. Check run freshness, artifact and permissions.")


if __name__ == "__main__":
    main(os.environ)
