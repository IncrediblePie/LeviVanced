#!/usr/bin/env python3
"""Check out an exact upstream tag, preserving automation outside the checkout."""

import argparse
import base64
import os
from pathlib import Path
import shutil
import subprocess
import sys


def git(*args, env=None):
    return subprocess.run(["git", *args], check=True, text=True, stdout=subprocess.PIPE, env=env).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--push-tag", action="store_true")
    args = parser.parse_args()
    tag = os.environ["RELEASE_TAG"]
    if not tag.startswith("v") or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_" for c in tag):
        raise ValueError("Unsupported release tag")
    automation = Path(os.environ["RUNNER_TEMP"]) / "levivanced-automation"
    shutil.copytree(Path(".github/automation"), automation)
    upstream = os.environ["UPSTREAM_REPOSITORY"]
    fork = os.environ["GITHUB_REPOSITORY"]
    git("fetch", f"https://github.com/{upstream}.git", f"refs/tags/{tag}:refs/tags/upstream/{tag}", "--force")
    commit = git("rev-list", "-n", "1", f"refs/tags/upstream/{tag}")
    expected = os.environ.get("EXPECTED_COMMIT", "")
    if expected and expected != commit:
        raise ValueError("Upstream tag moved between platform builds; refusing mixed-source release")
    token = os.environ.pop("SYNC_TOKEN", "")
    if args.push_tag:
        if not token:
            raise ValueError("LEVIVANCED_WORKFLOW_TOKEN is not configured")
        auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        push_env = dict(os.environ, GIT_CONFIG_COUNT="1",
                        GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
                        GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {auth}")
        git("push", "--force", f"https://github.com/{fork}.git", f"refs/tags/upstream/{tag}:refs/tags/{tag}", env=push_env)
        del push_env, auth
    del token
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"source_commit={commit}\n")
    git("checkout", "--detach", commit)
    git("submodule", "update", "--init", "--recursive")
    Path("scripts").mkdir(exist_ok=True)
    shutil.copyfile(automation / "build-allow-trial-install.ps1", "scripts/build-allow-trial-install.ps1")
    if Path("build/native/macos.py").is_file():
        subprocess.run([sys.executable, str(automation / "apply-release-patch.py"), "--repo", str(Path.cwd()),
                        "--prerelease", os.environ["IS_PRERELEASE"]], check=True)
    else:
        subprocess.run(["pwsh", "-NoProfile", "-Command",
                        "& $env:RUNNER_TEMP/levivanced-automation/apply-allow-trial-install.ps1 -RepoRoot $env:GITHUB_WORKSPACE -Prerelease ($env:IS_PRERELEASE -eq 'true')"], check=True)
    print(f"Prepared exact upstream commit {commit}")


if __name__ == "__main__":
    main()
