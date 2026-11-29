"""Orchestrate the version PR, Android CI, and tagged RunTrip release."""

import base64
import json
import os
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


VERSION_NAME = r"^runTripVersionName=(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"
VERSION_CODE = r"^runTripVersionCode=([1-9]\d*)$"


def github(path, *, method="GET", data=None, query=None, optional=False):
    api = os.environ["GITHUB_API_URL"]
    repo = os.environ["GITHUB_REPOSITORY"]
    url = f"{api}/repos/{repo}/{path}"
    if query:
        url += "?" + urlencode(query)
    request = Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 404 and optional:
            return None
        try:
            message = json.load(exc).get("message", exc.reason)
        except ValueError:
            message = exc.reason
        raise RuntimeError(f"GitHub {method} {path}: {exc.code} {message}") from exc
    except URLError as exc:
        raise RuntimeError(f"GitHub {method} {path}: {exc.reason}") from exc


def version_properties(text):
    names = re.findall(VERSION_NAME, text, re.MULTILINE)
    codes = re.findall(VERSION_CODE, text, re.MULTILINE)
    if len(names) != 1 or len(codes) != 1:
        raise RuntimeError("gradle.properties must contain one valid version name and code.")
    return tuple(map(int, names[0])), int(codes[0])


def prepare_version(text, bump):
    version, code = version_properties(text)
    position = ("major", "minor", "patch").index(bump)
    numbers = version[:position] + (version[position] + 1,) + (0,) * (2 - position)
    name = ".".join(map(str, numbers))
    updated = re.sub(VERSION_NAME, f"runTripVersionName={name}", text, flags=re.MULTILINE)
    updated = re.sub(VERSION_CODE, f"runTripVersionCode={code + 1}", updated, flags=re.MULTILINE)
    return f"v{name}", updated


def read_properties(commit):
    file = github("contents/gradle.properties", query={"ref": commit})
    return base64.b64decode(file["content"]).decode(), file["sha"]


def ensure_main_version(original):
    main_tip = github("git/ref/heads/main")["object"]["sha"]
    if version_properties(read_properties(main_tip)[0]) != version_properties(original):
        raise RuntimeError("The main branch version has changed. Re-run the original publish workflow for the outstanding version.")


def tag_commit(tag):
    ref = github(f"git/ref/tags/{tag}", optional=True)
    if ref is None:
        return None
    target = ref["object"]
    while target["type"] == "tag":
        target = github(f"git/tags/{target['sha']}")["object"]
    if target["type"] != "commit":
        raise RuntimeError(f"Tag {tag} does not point to a commit.")
    return target["sha"]


def summary(message):
    print(message, flush=True)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
        output.write(message + "\n\n")


def wait_for_workflow(workflow, event, sha, branch):
    deadline = time.monotonic() + 45 * 60
    url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/{workflow}"
    print(f"Waiting for {workflow} ({event}, {branch}, {sha}): {url}", flush=True)
    previous_run = None
    while time.monotonic() < deadline:
        result = github(
            f"actions/workflows/{workflow}/runs",
            query={"event": event, "head_sha": sha, "branch": branch, "per_page": 1},
        )
        if result["workflow_runs"]:
            run = result["workflow_runs"][0]
            url = run["html_url"]
            if run["id"] != previous_run:
                summary(f"[{workflow} · {branch}]({url})")
                previous_run = run["id"]
            if run["status"] == "completed":
                if run["conclusion"] != "success":
                    raise RuntimeError(f"{workflow} finished with {run['conclusion']}: {url}")
                return
            if run["status"] in ("action_required", "waiting"):
                raise RuntimeError(f"{workflow} is waiting for approval: {url}")
        time.sleep(15)
    raise RuntimeError(f"Timed out waiting for {workflow} on {sha}: {url}")


def release_summary(release, tag):
    assets = {asset["name"]: asset for asset in release["assets"] if asset["state"] == "uploaded"}
    apk = f"RunTrip-{tag}.apk"
    checksum = f"{apk}.sha256"
    if release["draft"] or release["prerelease"] or not {apk, checksum} <= assets.keys():
        raise RuntimeError(f"Release {tag} is not final or does not have both APK assets.")
    summary(
        f"[RunTrip {tag}]({release['html_url']}) · "
        f"[APK]({assets[apk]['browser_download_url']}) · "
        f"[SHA-256]({assets[checksum]['browser_download_url']})"
    )


def ensure_release_commit(head, base, updated):
    commit = github(f"commits/{head}")
    if [parent["sha"] for parent in commit["parents"]] != [base]:
        raise RuntimeError(f"Release branch {head} is not a single commit on {base}. Re-run the original publish workflow.")
    if [file["filename"] for file in commit["files"]] != ["gradle.properties"] or read_properties(head)[0] != updated:
        raise RuntimeError(f"Release branch {head} does not contain exactly the expected version edit.")


def get_release_pr(branch):
    owner = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    matching = github("pulls", query={"state": "all", "head": f"{owner}:{branch}", "base": "main"})
    if len(matching) > 1:
        raise RuntimeError(f"More than one version PR uses {branch}.")
    return github(f"pulls/{matching[0]['number']}") if matching else None


def open_version_pr(branch, tag, base, file_sha, updated):
    ref = github(f"git/ref/heads/{branch}", optional=True)
    if ref is None:
        ref = github("git/refs", method="POST", data={"ref": f"refs/heads/{branch}", "sha": base})
    head = ref["object"]["sha"]
    title = f"chore: release {tag}"
    if head == base:
        change = github(
            "contents/gradle.properties",
            method="PUT",
            data={"message": title, "content": base64.b64encode(updated.encode()).decode(), "sha": file_sha, "branch": branch},
        )
        head = change["commit"]["sha"]
    ensure_release_commit(head, base, updated)
    return github(
        "pulls",
        method="POST",
        data={"head": branch, "base": "main", "title": title, "body": f"将 RunTrip 升级到 `{tag}`，`versionCode` 递增 1。"},
    )


def push_tag(tag, sha):
    git = ["git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    subprocess.run([*git, "fetch", "--no-tags", "origin", sha], check=True)
    subprocess.run(
        ["git", "-c", "user.name=RunTrip Release", "-c", "user.email=runtrip-release@users.noreply.github.com",
         "tag", "--annotate", tag, sha, "--message", f"RunTrip {tag}"],
        check=True,
    )
    subprocess.run([*git, "push", "origin", f"refs/tags/{tag}"], check=True)


def main():
    if os.environ["GITHUB_REF"] != "refs/heads/main":
        raise RuntimeError("Run Publish RunTrip on main.")
    base = os.environ["GITHUB_SHA"]
    original, file_sha = read_properties(base)
    tag, updated = prepare_version(original, os.environ["RUNTRIP_RELEASE_BUMP"])
    branch = f"release/{tag}"
    pr = get_release_pr(branch)
    tag_sha = tag_commit(tag)

    if pr is None:
        if tag_sha is not None:
            raise RuntimeError(f"Tag {tag} already exists without its matching version PR.")
        version, _ = version_properties(original)
        current_tag = "v" + ".".join(map(str, version))
        latest = github("releases/latest")
        if latest["tag_name"] != current_tag:
            raise RuntimeError(f"Baseline version {current_tag} is not the latest release. Re-run the original publish workflow.")
        current_tag_sha = tag_commit(current_tag)
        if current_tag_sha is None:
            raise RuntimeError(f"Latest release {current_tag} is missing its tag.")
        if current_tag_sha == base:
            summary("There are no changes since the current release.")
            release_summary(latest, current_tag)
            return
        ensure_main_version(original)
        pr = open_version_pr(branch, tag, base, file_sha, updated)

    head = pr["head"]["sha"]
    number = pr["number"]
    summary(f"[Version PR #{number}]({pr['html_url']})")
    if pr["head"]["ref"] != branch or (pr["head"]["repo"] or {}).get("full_name") != os.environ["GITHUB_REPOSITORY"]:
        raise RuntimeError("The version PR does not match the expected release branch.")
    ensure_release_commit(head, base, updated)
    if [file["filename"] for file in github(f"pulls/{number}/files", query={"per_page": 2})] != ["gradle.properties"]:
        raise RuntimeError(f"Version PR #{number} changes files other than gradle.properties.")
    if pr.get("merged"):
        merge_sha = pr["merge_commit_sha"]
        wait_for_workflow("android-ci.yml", "pull_request", head, branch)
    else:
        if pr["state"] != "open" or tag_sha is not None:
            raise RuntimeError(f"Version PR #{number} is closed or tag {tag} already exists before it was merged.")
        wait_for_workflow("android-ci.yml", "pull_request", head, branch)
        ensure_main_version(original)
        result = github(f"pulls/{number}/merge", method="PUT", data={"sha": head, "merge_method": "squash"})
        if not result["merged"]:
            raise RuntimeError(f"Version PR #{number} could not be merged: {result['message']}")
        merge_sha = result["sha"]

    if version_properties(read_properties(merge_sha)[0]) != version_properties(updated):
        raise RuntimeError(f"The merged version properties are incorrect at {merge_sha}.")
    if tag_sha is not None and tag_sha != merge_sha:
        raise RuntimeError(f"Tag {tag} points to {tag_sha}, expected {merge_sha}.")
    wait_for_workflow("android-ci.yml", "push", merge_sha, "main")
    if tag_sha is None:
        push_tag(tag, merge_sha)
    wait_for_workflow("release.yml", "push", merge_sha, tag)
    release_summary(github(f"releases/tags/{tag}"), tag)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        summary(f"Publish failed: {exc}")
        sys.exit(1)
