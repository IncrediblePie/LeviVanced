// SPDX-License-Identifier: GPL-3.0-only
package update

import (
	"encoding/hex"
	"fmt"
	"os"
	"strings"
)

func verifyForkAssetDigest(asset githubReleaseAsset, path string) error {
	digest := strings.ToLower(strings.TrimSpace(asset.Digest))
	if !strings.HasPrefix(digest, "sha256:") {
		return fmt.Errorf("release asset %q has no SHA-256 digest", asset.Name)
	}
	want := strings.TrimPrefix(digest, "sha256:")
	decoded, err := hex.DecodeString(want)
	if err != nil || len(decoded) != 32 {
		return fmt.Errorf("release asset %q has an invalid SHA-256 digest", asset.Name)
	}
	info, err := os.Stat(path)
	if err != nil {
		return err
	}
	if !info.Mode().IsRegular() || info.Size() == 0 || (asset.Size > 0 && info.Size() != asset.Size) {
		return fmt.Errorf("release asset %q has an unexpected file size", asset.Name)
	}
	return verifyFileSHA256(path, want)
}

func verifyForkReleaseAssetDigest(release githubRelease, path string) error {
	for _, asset := range release.Assets {
		if asset.Name == "LeviLauncher.zip" {
			return verifyForkAssetDigest(asset, path)
		}
	}
	return fmt.Errorf("release asset LeviLauncher.zip not found")
}
