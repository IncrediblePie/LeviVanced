"""Regression checks for release completeness, payload identity and patch guards."""

import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
import zipfile


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load release helper: {file}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load("release", "release.py")
patch = load("release_patch", "apply-release-patch.py")


class ReleaseTests(unittest.TestCase):
    def test_missing_macos_asset_requires_rebuild(self):
        metadata = {"assets": [{"name": name, "size": 100} for name in release.WINDOWS_ASSETS]}
        self.assertTrue(release.complete(metadata, False))
        self.assertFalse(release.complete(metadata, True))
        metadata["assets"].append({"name": release.MACOS_ASSET, "size": 100})
        self.assertTrue(release.complete(metadata, True))
        metadata["assets"][-1]["size"] = 0
        self.assertFalse(release.complete(metadata, True))

    def test_zip_must_contain_the_tested_portable(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            data = b"payload" * 200000
            for name in release.required_assets(True):
                (root / name).write_bytes(data)
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("LeviLauncher.exe", data)
            for name in ("LeviLauncher.zip", "LeviLauncher_windows_amd64.zip"):
                (root / name).write_bytes(archive.getvalue())
            self.assertEqual(len(release.verify(root, True)), 5)
            with zipfile.ZipFile(root / "LeviLauncher.zip", "w") as output:
                output.writestr("LeviLauncher.exe", b"different" * 200000)
            with self.assertRaisesRegex(ValueError, "differs"):
                release.verify(root, True)

    def test_patch_preserves_crlf_and_rejects_drift(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            path = root / "sample.go"
            path.write_bytes(b"line\r\noriginal\r\n")
            patch.replace_once(root, "sample.go", "original", "patched")
            patch.replace_once(root, "sample.go", "original", "patched")
            self.assertEqual(path.read_bytes(), b"line\r\npatched\r\n")
            path.write_text("upstream changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "layout changed"):
                patch.replace_once(root, "sample.go", "original", "patched")

    def test_macos_test_guards_and_skip_list_are_narrow(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)

            def write(relative, content):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                return path

            gdk = write("internal/gdk/migration_instance_files_external_refs_test.go",
                        'import (\n\t"path/filepath"\n\t"strings"\n)\n'
                        'func TestMigration_P7_GDKRegistrationAfterMigration(t *testing.T) {\n}\n')
            installer = write("internal/catalog/installer.go",
                              "package catalog\nname := filepath.Base(strings.TrimSpace(path))\n")
            remote_test = write("internal/pkgcore/gitproto/remote_test.go",
                                'import (\n\t"reflect"\n\t"slices"\n)\n'
                                'if len(entries) != 1 || !strings.HasSuffix(entries[0].Name(), ".tmp") {\n')
            signature_test = write("internal/uwp/delta_signature_test.go",
                                   'import (\n\t"os"\n\t"testing"\n)\n'
                                   'func TestVerifyAppxSignatureAcceptsMicrosoftPackage(t *testing.T) {\n}\n')

            patch.guard_darwin_tests(root)
            patch.guard_darwin_tests(root)

            gdk_content = gdk.read_text(encoding="utf-8")
            self.assertIn('"runtime"', gdk_content)
            self.assertIn('requires Windows GDK registration and path semantics', gdk_content)
            self.assertIn('strings.ReplaceAll(strings.TrimSpace(path), `\\`, "/")',
                          installer.read_text(encoding="utf-8"))
            self.assertIn('"runtime"', remote_test.read_text(encoding="utf-8"))
            self.assertIn('runtime.GOOS == "windows" &&', remote_test.read_text(encoding="utf-8"))
            self.assertIn('"runtime"', signature_test.read_text(encoding="utf-8"))
            self.assertIn('requires the Windows Microsoft Appx trust store',
                          signature_test.read_text(encoding="utf-8"))

        script = Path(__file__).with_name("build-macos.sh").read_text(encoding="utf-8")
        match = re.search(r"macos_test_skip='([^']+)'", script)
        if match is None:
            self.fail("Missing macOS migration test exclusions")
        skip = re.compile(match.group(1))
        for name in (
            "TestHunt_state_space_AllStoresInOneStart",
            "TestMigration_C2_EmptyOrTruncatedLegacyConfig",
            "TestMigration_X6_OtherProfileIgnored",
        ):
            self.assertIsNotNone(skip.fullmatch(name), name)
        for name in ("TestIdentityFromPath", "TestRemoteProgressAndTempFiles"):
            self.assertIsNone(skip.fullmatch(name), name)

    def test_prerelease_windows_resources_keep_numeric_and_display_versions(self):
        for version, numeric in (("1.2.0-beta.7", "1.2.0.7"), ("1.2.0", "1.2.0.0")):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch)
                (root / "build/windows").mkdir(parents=True)
                patch.write_windows_resources(root, version)
                info = json.loads((root / "build/windows/info.json").read_text(encoding="utf-8"))
                self.assertEqual(info["fixed"]["file_version"], numeric)
                self.assertEqual(info["info"]["0409"]["ProductVersion"], version)
                self.assertIn(f'version="{numeric}"', (root / "build/windows/wails.exe.manifest").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
