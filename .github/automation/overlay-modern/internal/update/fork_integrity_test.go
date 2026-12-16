package update

import (
	"crypto/sha256"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestForkAssetIntegrityForZIPAndDMG(t *testing.T) {
	for _, name := range []string{"LeviLauncher.zip", "LeviLauncher-macos-arm64-installer.dmg"} {
		t.Run(name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), name)
			data := []byte("release payload")
			if err := os.WriteFile(path, data, 0600); err != nil {
				t.Fatal(err)
			}
			asset := githubReleaseAsset{Name: name, Size: int64(len(data)), Digest: fmt.Sprintf("sha256:%x", sha256.Sum256(data))}
			if err := verifyForkAssetDigest(asset, path); err != nil {
				t.Fatal(err)
			}
			for _, digest := range []string{"", "sha256:xyz", "sha512:" + asset.Digest[7:], "sha256:" + fmt.Sprintf("%064d", 0)} {
				bad := asset
				bad.Digest = digest
				if verifyForkAssetDigest(bad, path) == nil {
					t.Fatalf("accepted missing, invalid or mismatched digest %q", digest)
				}
			}
			if err := os.WriteFile(path, []byte("tampered bytes!"), 0600); err != nil {
				t.Fatal(err)
			}
			if verifyForkAssetDigest(asset, path) == nil {
				t.Fatal("accepted tampered cached update")
			}
		})
	}
}

func TestForkUpdateChannelsUseForkRepository(t *testing.T) {
	urls := getReleaseAPIURLs()
	if len(urls) == 0 || urls[0] != "https://api.github.com/repos/IncrediblePie/LeviVanced/releases" {
		t.Fatalf("update metadata must use the fork: %v", urls)
	}
	for _, url := range urls {
		if !strings.Contains(url, "/repos/IncrediblePie/LeviVanced/releases") {
			t.Fatalf("update mirror points outside the fork: %s", url)
		}
	}
	if verifyForkReleaseAssetDigest(githubRelease{}, "missing.zip") == nil {
		t.Fatal("accepted a release without the required updater asset")
	}
}
