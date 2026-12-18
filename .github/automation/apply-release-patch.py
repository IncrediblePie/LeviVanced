#!/usr/bin/env python3
"""Apply reviewed fork changes to upstream releases with native macOS support."""

import argparse
import hashlib
import json
from pathlib import Path
import re


def replace_once(root, relative, before, after):
    path = root / relative
    raw = path.read_bytes()
    ending = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if text.count(after) == 1 and (text.count(before) == 0 or before in after):
        return
    if text.count(before) != 1 or text.count(after):
        raise ValueError(f"Upstream layout changed at {relative}; review before building")
    path.write_bytes(text.replace(before, after).replace("\n", ending).encode("utf-8"))


def copy_reviewed(source, target, modern_events=False):
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        data = path.read_bytes()
        if modern_events and relative.as_posix() == "internal/mcservice/install_dispatch_custom_windows.go":
            text = data.decode("utf-8").replace("\r\n", "\n")
            text = text.replace('"github.com/wailsapp/wails/v3/pkg/application"',
                                '"github.com/liteldev/LeviLauncher/internal/eventsink"')
            text = text.replace("application.Get().Event.Emit(", "eventsink.From(ctx).Emit(")
            data = text.encode("utf-8")
        dest = target / relative
        if dest.exists() and dest.read_bytes().replace(b"\r\n", b"\n") != data.replace(b"\r\n", b"\n"):
            raise ValueError(f"Overlay would overwrite different upstream content: {relative}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_bytes(data)


def write_windows_resources(root, version):
    parts = re.findall(r"\d+", version)[:4]
    numeric = ".".join(parts + ["0"] * (4 - len(parts)))
    manifest = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1" xmlns:asmv3="urn:schemas-microsoft-com:asm.v3">
  <assemblyIdentity type="win32" name="org.levimc.launcher" version="{numeric}" processorArchitecture="*"/>
  <dependency><dependentAssembly><assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/></dependentAssembly></dependency>
  <asmv3:application><asmv3:windowsSettings>
    <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
    <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">permonitorv2,permonitor</dpiAwareness>
  </asmv3:windowsSettings></asmv3:application>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
</assembly>
'''
    (root / "build/windows/wails.exe.manifest").write_text(manifest, encoding="utf-8")
    info = {"fixed": {"file_version": numeric}, "info": {"0409": {
        "ProductVersion": version, "CompanyName": "LeviMC", "ProductName": "LeviLauncher",
        "FileDescription": "LeviVanced community build", "LegalCopyright": "(c) 2024-2026, LeviMC",
    }}}
    (root / "build/windows/info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")


def guard_windows_tests(root):
    # These suites exercise Win32 hidden attributes, file sharing and UWP
    # registration. Their missing build tags prevent Darwin's test build.
    for relative, package in (
        ("internal/storage/migration_instance_files_external_refs_test.go", "storage"),
        ("internal/storage/migration_journal_crash_downgrade_test.go", "storage"),
        ("internal/uwp/migration_instance_files_external_refs_test.go", "uwp"),
    ):
        replace_once(root, relative, f"package {package}\n",
                     f"//go:build windows\n\npackage {package}\n")
    # POSIX permits renaming files that are open. Only these cases require
    # Windows deny-delete sharing to simulate an instance that is in use.
    for filename, tests in (
        ("migrate_test.go", ("TestPrepareUndoesEverythingWhenAnInstanceIsInUse",
                             "TestPrepareUndoRestoresTheExistingCurrentLayout")),
        ("migration_critic_test.go", ("TestMigration_CR1ConcurrentPrepareDoesNotUndoALiveMigration",)),
        ("hunt_runtime_consumers_test.go", ("TestHunt_runtime_consumers_UnmovedPendingPathReportedMoved",)),
    ):
        relative = "internal/storage/" + filename
        replace_once(root, relative, "import (\n", 'import (\n\t"runtime"\n')
        for name in tests:
            signature = f"func {name}(t *testing.T) {{\n"
            replace_once(root, relative, signature, signature +
                         '\tif runtime.GOOS != "windows" {\n'
                         '\t\tt.Skip("requires Windows deny-delete file sharing")\n\t}\n')


def patch_license_messages(locales, *, has_insights):
    """Keep the fork's text in the existing, lazily loaded locale files."""
    messages = json.loads(Path(__file__).with_name('license-messages.json').read_text(encoding='utf-8'))
    if not (locales / 'en_US.json').is_file():
        raise ValueError('Missing English license messages')
    for path in sorted(locales.glob('*.json')):
        raw = path.read_bytes()
        data = json.loads(raw)
        text = messages.get(path.stem, messages['en_US'])
        data['useravatar']['authorization']['trial'] = text['trial']
        if has_insights:
            # Some upstream locales only translate the badge. Supply the
            # fork's messages without replacing unrelated fallback strings.
            notices = data.setdefault('troubleshoot', {}).setdefault('license', {})
            if path.stem == 'en_US' and not {'title', 'body', 'banner'} <= notices.get('trial', {}).keys():
                raise ValueError('Upstream trial message layout changed')
            trial_title = '{{channel}} · ' + text['trial']
            notices['trial'] = {
                'title': trial_title,
                'banner': text['install'],
                'body': text['install'] + ' ' + text['full'],
            }
            notices['none'] = {'title': text['missing'], 'banner': text['claim'], 'body': text['claim']}
            notices.setdefault('signed_out', {})['banner'] = text['sign_in']
            # A Store status describes the account. It does not predict the
            # result of a Windows Preview install.
            notices['release_only'] = {'title': text['preview'], 'banner': text['separate'], 'body': text['separate']}
            notices.setdefault('preview_only', {}).update(banner=text['claim'], body=text['claim'] + ' ' + text['full'])
            checks = data.setdefault('diagnostics', {}).setdefault('check', {})
            checks.setdefault('license', {})['channel_trial'] = trial_title + '. ' + text['install']
            checks.setdefault('account', {})['signed_out'] = text['sign_in']
        ending = '\r\n' if b'\r\n' in raw else '\n'
        formatted = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        path.write_bytes(formatted.replace('\n', ending).encode('utf-8'))


def patch_license_ui(root):
    """Keep the account popover, Download banner and diagnostics in sync."""
    helper = 'frontend/src/utils/troubleshoot.ts'
    avatar = 'frontend/src/components/UserAvatar.tsx'
    download = 'frontend/src/pages/DownloadPage.tsx'
    has_insights = (root / helper).is_file()
    patch_license_messages(root / 'frontend/src/assets/locales', has_insights=has_insights)
    if not has_insights:
        return  # Older builds only have the license badges.
    replace_once(root, helper,
                 '  const denied = (s: LicenseState) => s === "not_entitled" || s === "trial";',
                 '  const denied = (s: LicenseState) => s === "not_entitled";')
    replace_once(root, helper, '    if (owned(release) || owned(preview)) return "partial_error";',
                 '    if (owned(release) || owned(preview) || release === "trial" || preview === "trial") return "partial_error";')
    replace_once(root, helper, '// licenseInsight explains a combination of Release and Preview license',
                 'export const trialChannels = (release: LicenseState, preview: LicenseState) =>\n'
                 '  [release === "trial" && "Release", preview === "trial" && "Preview"].filter(Boolean).join(" / ");\n\n'
                 '// licenseInsight explains a combination of Release and Preview license')
    replace_once(root, download, 'import { licenseInsight }', 'import { licenseInsight, trialChannels }')
    replace_once(root, avatar, 'import { faqUrl, licenseInsight,', 'import { faqUrl, licenseInsight, trialChannels,')
    for component, states in ((avatar, 'releaseState, previewState'), (download, 'license.release, license.preview')):
        replace_once(root, component, 't(`troubleshoot.license.${insight}.title`)',
                     't(`troubleshoot.license.${insight}.title`, { channel: trialChannels(' + states + ') })')
    replace_once(root, download, '        {!signedOut && (', '        {!signedOut && insight !== "trial" && (')
    replace_once(root, avatar, '  FaQuestionCircle,', '  FaQuestionCircle,\n  FaInfoCircle,')
    replace_once(root, avatar, 'state === "error" ? FaExclamationCircle : FaQuestionCircle;',
                 'state === "trial" ? FaInfoCircle : state === "error" ? FaExclamationCircle : FaQuestionCircle;')
    replace_once(root, avatar, 'state === "trial" || state === "not_entitled" ? "text-warning"',
                 'state === "trial" ? "text-accent" : state === "not_entitled" ? "text-warning"')
    replace_once(root, avatar, 'faqUrl(LICENSE_FAQ[insight] ?? "license_not_entitled", i18n.language)',
                 '["trial", "none", "preview_only"].includes(insight)\n'
                 '                        ? "https://github.com/IncrediblePie/LeviVanced#using-the-minecraft-for-windows-trial"\n'
                 '                        : faqUrl(LICENSE_FAQ[insight] ?? "license_not_entitled", i18n.language)')
    # A trial is an informational result for its own channel. Retain warnings
    # for other channels and the original states in the diagnostic report.
    replace_once(root, 'internal/diagnose/checks.go', '\t\tcase "trial", "not_entitled":',
                 '\t\tcase "trial":\n\t\t\tstatuses = append(statuses, StatusInfo)\n\t\tcase "not_entitled":')
    replace_once(root, 'frontend/src/utils/diagnostics.ts', 'preview !== "authorized" && release === "authorized"',
                 'preview === "not_entitled" && (release === "authorized" || release === "trial")')
    replace_once(root, 'frontend/scripts/troubleshoot.test.mjs',
                 '  assert.equal(tr.licenseInsight("authorized", "trial"), "release_only");',
                 '  assert.equal(tr.licenseInsight("authorized", "trial"), "trial");\n'
                 '  assert.equal(tr.licenseInsight("trial", "authorized"), "trial");\n'
                 '  assert.equal(tr.licenseInsight("trial", "error"), "partial_error");\n'
                 '  assert.equal(tr.licenseInsight("trial", "trial"), "trial");\n'
                 '  assert.equal(tr.trialChannels("trial", "not_entitled"), "Release");\n'
                 '  assert.equal(tr.trialChannels("authorized", "trial"), "Preview");\n'
                 '  assert.equal(tr.trialChannels("trial", "trial"), "Release / Preview");')
def guard_darwin_tests(root):
    # GDK registration migration models Windows registry paths and NTFS path
    # spellings; keep compiling it everywhere, but execute it only on Windows.
    gdk_test = "internal/gdk/migration_instance_files_external_refs_test.go"
    replace_once(root, gdk_test, '"path/filepath"\n\t"strings"',
                 '"path/filepath"\n\t"runtime"\n\t"strings"')
    signature = "func TestMigration_P7_GDKRegistrationAfterMigration(t *testing.T) {\n"
    replace_once(root, gdk_test, signature, signature +
                 '\tif runtime.GOOS != "windows" {\n'
                 '\t\tt.Skip("requires Windows GDK registration and path semantics")\n\t}\n')

    # Installer names may arrive with Windows separators even when the
    # launcher is running on macOS.
    replace_once(root, "internal/catalog/installer.go",
                 "name := filepath.Base(strings.TrimSpace(path))",
                 'name := filepath.Base(strings.ReplaceAll(strings.TrimSpace(path), `\\`, "/"))')

    # POSIX can unlink an open temp file, so its name need not remain visible
    # while the pack callback runs. Windows still checks the named temp file;
    # every platform checks that it is gone after FetchBlobs returns.
    remote_test = "internal/pkgcore/gitproto/remote_test.go"
    replace_once(root, remote_test, '"reflect"\n\t"slices"',
                 '"reflect"\n\t"runtime"\n\t"slices"')
    replace_once(root, remote_test,
                 'if len(entries) != 1 || !strings.HasSuffix(entries[0].Name(), ".tmp") {',
                 'if runtime.GOOS == "windows" && (len(entries) != 1 || !strings.HasSuffix(entries[0].Name(), ".tmp")) {')

    # This fixture relies on the Windows trust store containing Microsoft's
    # Appx signing root; the native macOS installer doesn't consume Appx.
    signature_test = "internal/uwp/delta_signature_test.go"
    replace_once(root, signature_test, '"os"\n\t"testing"',
                 '"os"\n\t"runtime"\n\t"testing"')
    signature = "func TestVerifyAppxSignatureAcceptsMicrosoftPackage(t *testing.T) {\n"
    replace_once(root, signature_test, signature, signature +
                 '\tif runtime.GOOS != "windows" {\n'
                 '\t\tt.Skip("requires the Windows Microsoft Appx trust store")\n\t}\n')


def apply(root, overlay, prerelease):
    core = overlay / "internal/legacyextractor/launcher_core.dll"
    if hashlib.sha256(core.read_bytes()).hexdigest() != "f557c21c08cd89c58bb6d47dd87d27402d4043ad8741b30fc5df91f796ff89aa":
        raise ValueError("Legacy extractor integrity check failed")
    # v1.2 already accepts valid Trial keys in the shared native installer.
    # Keep that upstream behavior on both platforms; only Windows Preview
    # is dispatched to the legacy Windows DLL.
    installer = (root / "internal/mcservice/installer.go").read_text(encoding="utf-8")
    if installer.count("RequireFullLicense: false,") != 1:
        raise ValueError("Review upstream's native install policy before building")
    replace_once(root, "internal/mcservice/installer.go",
                 "func InstallExtractMsixvc(ctx context.Context, name string, folderName string, isPreview bool) string {",
                 "func installExtractMsixvcNative(ctx context.Context, name string, folderName string, isPreview bool) string {")
    replace_once(root, "cmd/msixvc-native/main_windows.go",
                 'flag.Bool("require-full", true, "Reject trial licenses")',
                 'flag.Bool("require-full", nativeinstall.DefaultRequireFullLicense, "Reject trial licenses")')
    replace_once(root, "build/windows/inno/project.iss",
                 '#define AppVersion GetVersionNumbersString(AppBinaryPath)',
                 '#ifndef AppVersion\n  #define AppVersion GetVersionNumbersString(AppBinaryPath)\n#endif')
    replace_once(root, "build/windows/inno/project.iss",
                 'VersionInfoVersion={#AppVersion}',
                 'VersionInfoVersion={#GetVersionNumbersString(AppBinaryPath)}\nVersionInfoTextVersion={#AppVersion}')
    replace_once(root, "build/windows/inno/project.iss",
                 'VersionInfoProductVersion={#AppVersion}',
                 'VersionInfoProductVersion={#GetVersionNumbersString(AppBinaryPath)}\nVersionInfoProductTextVersion={#AppVersion}')
    replace_once(root, "build/windows/inno/project.iss",
                 '#define AppUrl "https://github.com/LiteLDev/LeviLauncher"',
                 '#define AppUrl "https://github.com/IncrediblePie/LeviVanced"')
    replace_once(root, "internal/update/update.go",
                 'const oriUrl = "https://api.github.com/repos/LiteLDev/LeviLauncher/releases"',
                 'const oriUrl = "https://api.github.com/repos/IncrediblePie/LeviVanced/releases"')
    replace_once(root, "internal/update/update.go",
                 '"https://github.com/LiteLDev/LeviLauncher/releases/download/" + ver + "/LeviLauncher.zip"',
                 '"https://github.com/IncrediblePie/LeviVanced/releases/download/" + ver + "/LeviLauncher.zip"')
    replace_once(root, "internal/cli/cmd_version.go",
                 'repoURL    = "https://github.com/LiteLDev/LeviLauncher"',
                 'repoURL    = "https://github.com/IncrediblePie/LeviVanced"')
    replace_once(root, "internal/update/update.go",
                 '\tSize               int64  `json:"size"`\n}',
                 '\tSize               int64  `json:"size"`\n\tDigest             string `json:"digest"`\n}')
    replace_once(root, "internal/update/update.go",
                 "\tif fi, statErr := os.Stat(zipPath); statErr == nil && fi.Size() > 0 {",
                 "\tif fi, statErr := os.Stat(zipPath); statErr == nil && fi.Size() > 0 && verifyForkReleaseAssetDigest(release, zipPath) == nil {")
    replace_once(root, "internal/update/update.go",
                 "\t\tif err := downloadUpdateAsset(ctx, buildSelfUpdateCandidateURLs(ver), zipPath); err != nil {",
                 "\t\t_ = os.Remove(zipPath)\n\t\tif err := downloadUpdateAsset(ctx, buildSelfUpdateCandidateURLs(ver), zipPath); err != nil {")
    replace_once(root, "internal/update/update.go",
                 "\n\tu := &updater.Updater{",
                 '\n\tif err := verifyForkReleaseAssetDigest(release, zipPath); err != nil {\n\t\t_ = os.Remove(zipPath)\n\t\treturn res, emitUpdateErrorTo(ctx, "ERR_UPDATE_DOWNLOAD_FAILED", err)\n\t}\n\n\tu := &updater.Updater{')
    replace_once(root, "internal/update/update.go",
                 "fi.Size() > 0 && (asset.Size <= 0 || fi.Size() == asset.Size)",
                 "fi.Size() > 0 && verifyForkAssetDigest(asset, dmgPath) == nil")
    replace_once(root, "internal/update/update.go",
                 "\t\t\tif err := downloadUpdateAsset(ctx, buildMirrorCandidateURLs(asset.BrowserDownloadURL), dmgPath); err != nil {",
                 "\t\t\t_ = os.Remove(dmgPath)\n\t\t\tif err := downloadUpdateAsset(ctx, buildMirrorCandidateURLs(asset.BrowserDownloadURL), dmgPath); err != nil {")
    replace_once(root, "internal/update/update.go",
                 "\t\tres.InstallerPath = dmgPath",
                 '\t\tif err := verifyForkAssetDigest(asset, dmgPath); err != nil {\n\t\t\t_ = os.Remove(dmgPath)\n\t\t\treturn res, emitUpdateErrorTo(ctx, "ERR_UPDATE_DOWNLOAD_FAILED", err)\n\t\t}\n\t\tres.InstallerPath = dmgPath')
    replace_once(root, "build/native/macos.py", "'-tags production'", "'-tags production,allowtrialinstall'")
    replace_once(root, "build/native/macos.py", "'-tags', 'production',", "'-tags', 'production,allowtrialinstall',")
    # An observable WebKit navigation event makes the hosted GUI smoke test
    # distinguish a loaded app from a process that merely stays alive.
    replace_once(root, "main_darwin.go", "\t\tdiagnostics.MarkStartupComplete()",
                 '\t\tdiagnostics.MarkStartupComplete()\n\t\tlog.Printf("[startup] main webview loaded")')
    config = root / "build/config.yml"
    text = config.read_text(encoding="utf-8")
    text, count = re.subn(r'(?m)^(\s*beta:\s*)"(?:true|false)"',
                         lambda m: m[1] + '"' + str(prerelease).lower() + '"', text)
    if count != 1:
        raise ValueError("Expected one beta setting in build/config.yml")
    version = re.search(r'(?m)^  version:\s*"([^\"]+)"', text)
    if not version:
        raise ValueError("Missing app version in build/config.yml")
    config.write_text(text, encoding="utf-8")
    write_windows_resources(root, version[1])
    guard_windows_tests(root)
    guard_darwin_tests(root)
    patch_license_ui(root)
    copy_reviewed(overlay, root, modern_events=True)
    copy_reviewed(Path(__file__).parent / "overlay-modern", root)
    mod = root / "go.mod"
    text = mod.read_text(encoding="utf-8")
    if "github.com/Microsoft/go-winio " not in text:
        mod.write_text(text.rstrip() + "\n\nrequire github.com/Microsoft/go-winio v0.6.2\n", encoding="utf-8")
    elif not re.search(r"github.com/Microsoft/go-winio v0\.6\.2\b", text):
        raise ValueError("Review changed go-winio dependency")
    sums = root / "go.sum"
    text = sums.read_text(encoding="utf-8")
    for line in ("github.com/Microsoft/go-winio v0.6.2 h1:F2VQgta7ecxGYO8k3ZZz3RS8fVIXVxONVUPlNERoyfY=",
                 "github.com/Microsoft/go-winio v0.6.2/go.mod h1:yd8OoFMLzJbo9gZq8j5qaps8bJ9aShtEA8Ipt1oGCvU="):
        if line not in text:
            text = text.rstrip() + "\n" + line + "\n"
    sums.write_text(text, encoding="utf-8")
    notices = root / "THIRD_PARTY_NOTICES"
    text = notices.read_text(encoding="utf-8")
    marker = "== Restored legacy Preview extractor (LeviVanced custom build) =="
    if marker not in text:
        text += "\n\n" + marker + "\n\n" + (core.parent / "NOTICE.txt").read_text(encoding="utf-8")
        notices.write_text(text, encoding="utf-8")
    print(f"Applied Windows/macOS fork patch for {version[1]} (prerelease={prerelease})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, default=Path(__file__).parent / "overlay")
    parser.add_argument("--prerelease", choices=("true", "false"), required=True)
    args = parser.parse_args()
    apply(args.repo.resolve(), args.overlay.resolve(), args.prerelease == "true")
