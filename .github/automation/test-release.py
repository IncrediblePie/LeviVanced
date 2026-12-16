"""Regression checks for release completeness, payload identity and patch guards."""

import importlib.util
import io
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
