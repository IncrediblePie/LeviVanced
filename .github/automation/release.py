#!/usr/bin/env python3
"""Select and publish complete, tested multi-platform fork releases."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

WINDOWS_ASSETS = ("LeviLauncher.exe", "LeviLauncher-amd64-installer.exe",
                  "LeviLauncher_windows_amd64.zip", "LeviLauncher.zip")
MACOS_ASSET = "LeviLauncher-macos-arm64-installer.dmg"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, stdout=subprocess.PIPE).stdout


def api(endpoint):
    return json.loads(gh("api", endpoint))


def required_assets(macos):
    return WINDOWS_ASSETS + ((MACOS_ASSET,) if macos else ())


def complete(release, macos):
    assets = {asset["name"] for asset in release.get("assets", []) if asset.get("size", 0) > 0}
    return set(required_assets(macos)).issubset(assets)


def select():
    upstream, fork = os.environ["UPSTREAM_REPOSITORY"], os.environ["GITHUB_REPOSITORY"]
    tag = os.environ.get("REQUESTED_TAG", "")
    releases = [api(f"repos/{upstream}/releases/tags/{tag}")] if tag else api(f"repos/{upstream}/releases?per_page=100")
    releases = [r for r in releases if not r["draft"] and
                {"LeviLauncher.exe", "LeviLauncher-amd64-installer.exe"}.issubset(a["name"] for a in r["assets"])]
    if not releases:
        raise ValueError("No published upstream release with both Windows assets")
    release = releases[0]
    macos = any(a["name"] == MACOS_ASSET for a in release["assets"])
    existing = next((r for r in api(f"repos/{fork}/releases?per_page=100") if r["tag_name"] == release["tag_name"]), None)
    build = os.environ.get("FORCE_REBUILD") == "true" or not existing or not complete(existing, macos)
    outputs = {"should_build": str(build).lower(), "tag": release["tag_name"],
               "prerelease": str(release["prerelease"]).lower(), "macos": str(macos).lower()}
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for key, value in outputs.items():
            output.write(f"{key}={value}\n")
    print(json.dumps(outputs))


def verify(folder, macos):
    checksums = {}
    for name in required_assets(macos):
        path = folder / name
        if not path.is_file() or path.stat().st_size < 1024 * 1024:
            raise ValueError(f"Missing or incomplete release asset: {path}")
        with path.open("rb") as payload:
            checksums[name] = hashlib.file_digest(payload, "sha256").hexdigest()
    portable = checksums["LeviLauncher.exe"]
    for name in ("LeviLauncher.zip", "LeviLauncher_windows_amd64.zip"):
        with zipfile.ZipFile(folder / name) as archive:
            if archive.namelist() != ["LeviLauncher.exe"] or hashlib.sha256(archive.read("LeviLauncher.exe")).hexdigest() != portable:
                raise ValueError(f"Updater payload differs from tested executable: {name}")
    if checksums["LeviLauncher.zip"] != checksums["LeviLauncher_windows_amd64.zip"]:
        raise ValueError("Compatibility updater ZIPs must be identical")
    lines = "".join(f"{digest}  {name}\n" for name, digest in checksums.items())
    (folder / "SHA256SUMS.txt").write_text(lines, encoding="utf-8")
    print(lines)
    return checksums


def publish(folder, macos):
    checksums = verify(folder, macos)
    upstream, fork, tag = (os.environ[name] for name in ("UPSTREAM_REPOSITORY", "GITHUB_REPOSITORY", "RELEASE_TAG"))
    source = api(f"repos/{upstream}/releases/tags/{tag}")
    prerelease = source["prerelease"]
    notes = (
        f"> Automated **LeviVanced {'beta' if prerelease else 'stable'} build** of [{upstream} {tag}]({source['html_url']}).\n"
        "> Valid Microsoft-returned Trial/Full package keys are accepted. Windows Preview uses the pinned legacy extractor. "
        "macOS uses the native installer and Wine; the legacy Windows Preview DLL is not used on macOS. "
        "This does not grant game ownership or remove game-runtime access restrictions.\n"
    )
    if macos:
        notes += (
            "> macOS: Apple Silicon; managed Wine requires macOS 15+ and Rosetta 2. "
            "The DMG is ad-hoc signed and not notarized. Hosted macOS tests cover the backend, CLI, GUI startup and DMG installation; "
            "Microsoft sign-in and Minecraft gameplay are not end-to-end tested.\n"
        )
    notes += "\n## SHA-256\n\n```text\n" + (folder / "SHA256SUMS.txt").read_text(encoding="utf-8") + "```\n\n---\n\n" + (source["body"] or "")
    body = Path(os.environ["RUNNER_TEMP"]) / "levivanced-release-notes.md"
    body.write_text(notes, encoding="utf-8")
    existing = next((r for r in api(f"repos/{fork}/releases?per_page=100") if r["tag_name"] == tag), None)
    flags = ["--repo", fork, "--title", f"LeviVanced {tag}", "--notes-file", str(body),
             f"--prerelease={str(prerelease).lower()}", f"--latest={str(not prerelease).lower()}"]
    assets = [str(folder / name) for name in required_assets(macos)]
    if existing:
        gh("release", "upload", tag, *assets, "--clobber", "--repo", fork)
        gh("release", "edit", tag, *flags)
    else:
        gh("release", "create", tag, *assets, "--verify-tag", *flags)
    published = api(f"repos/{fork}/releases/tags/{tag}")
    if published["draft"] or published["prerelease"] != prerelease or not complete(published, macos):
        raise ValueError("Published release metadata or assets are incomplete")
    for asset in published["assets"]:
        if asset["name"] in checksums and asset.get("digest") != "sha256:" + checksums[asset["name"]]:
            raise ValueError(f"Published digest mismatch: {asset['name']}")
    print(f"Verified published release: {published['html_url']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("select", "verify", "publish"))
    parser.add_argument("--folder", type=Path, default=Path("bin"))
    parser.add_argument("--macos", choices=("true", "false"), default="false")
    args = parser.parse_args()
    if args.operation == "select":
        select()
    elif args.operation == "verify":
        verify(args.folder, args.macos == "true")
    else:
        publish(args.folder, args.macos == "true")
