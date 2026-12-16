# Automated upstream release mirror

`Mirror upstream release` checks `LiteLDev/LeviLauncher` every six hours. It selects the newest non-draft release once both Windows assets exist. If that release includes `LeviLauncher-macos-arm64-installer.dmg`, the fork must also build and test macOS before publishing. A fork release missing any required platform asset is incomplete and is rebuilt automatically.

## Build and publication

1. Sync upstream `main` to `upstream-main` as a source snapshot excluding upstream workflows; preserve the fork's automation branch.
2. Copy automation outside the checkout, fetch the exact upstream tag and preserve its annotated tag object. The scoped `LEVIVANCED_WORKFLOW_TOKEN` is used only for this tag push and is removed before upstream code runs.
3. Apply guarded fork changes and verify the pinned Windows legacy Preview DLL. Unknown source layouts or overlay collisions stop the build.
4. Build and test the Windows native loader, frontend and launcher; package the tested executable as the Inno Setup installer. Generate byte-identical canonical and compatibility updater ZIPs.
5. For macOS-capable upstream releases, use a GitHub-hosted `macos-15` Apple Silicon runner and the tested Windows loader artifact. Verify that the tag still points at the same commit. Build the native `.app` with the Wails version in `go.mod`, run tagged Go tests/vet and the frontend Wine bridge tests, then package the DMG.
6. Verify the macOS ad-hoc code signature and DMG, mount it, copy the app, check arm64 architecture/version/CLI output, and require the GUI's main WebKit view to finish navigation. Keep smoke-test logs as a workflow artifact.
7. Only after every applicable platform succeeds, verify all assets and publish the matching tag, upstream changelog and prerelease status. Stable releases become Latest; beta releases never replace Latest.

Assets are `LeviLauncher.exe`, `LeviLauncher-amd64-installer.exe`, `LeviLauncher.zip`, `LeviLauncher_windows_amd64.zip`, and, where supported, `LeviLauncher-macos-arm64-installer.dmg`. Release notes include all SHA-256 hashes. Both updater ZIPs must contain exactly the tested portable executable.

Manual runs accept an upstream tag and `force_rebuild`. A same-tag rebuild does not increment the launcher version, so existing users must reinstall to receive a fork-only change. Historic betas are not backfilled automatically.

## Installer and updater behavior

Windows Release keeps the native installation path. Windows Preview uses the pinned closed-source v0.3.13 extractor; its internal key/integrity handling remains unaudited. macOS retains upstream's native package installer and Wine runtime: no legacy Windows DLL is loaded by the macOS app. A usable package key is still required; this build does not grant game ownership or remove runtime restrictions.

All fork builds query `IncrediblePie/LeviVanced`, including when **Receive Beta Updates** is enabled. Windows downloads the canonical updater ZIP; macOS selects the DMG from fork release metadata. Both downloaded and cached assets require a valid GitHub `sha256:` digest before installation. The compatibility ZIP keeps installed v1.0.x fork builds working.

macOS requirements follow upstream: native launcher macOS 14.6+, managed Wine Apple Silicon/macOS 15+/Rosetta 2. DMGs are ad-hoc signed and not notarized. Hosted validation covers builds, backend tests, CLI and GUI startup; it does not sign into Microsoft or run a complete Minecraft session through Wine, and cannot establish game performance or mod compatibility.

## Source-layout compatibility

The v1.1 patch remains available for existing Windows-only releases. Its three previously approved test exclusions remain scoped to that older layout. The modern macOS-capable path runs the full tagged suites without those exclusions. Upstream v1.2 accepts valid Trial keys in its shared native installer already; that behavior is preserved.

Modern compatibility is maintained in `apply-release-patch.py` and `overlay-modern`; the original Windows Preview wrapper is shared. The Windows builder uses pinned Go 1.27.3 and selects Wails from the checked-out `go.mod`, so CLI and runtime versions match. Mac setup reads its Go version from the same file.

GitHub evaluates scheduled workflows from the default branch and may disable them after prolonged repository inactivity. Manual dispatch checks the mirror immediately. A failed build or smoke test blocks publication; no platform result is silently ignored.
