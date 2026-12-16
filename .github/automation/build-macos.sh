#!/usr/bin/env bash
set -euo pipefail

test "$(uname -s)" = Darwin
test "$(uname -m)" = arm64
export MACOSX_DEPLOYMENT_TARGET=14.6
export CGO_ENABLED=1
export GOTOOLCHAIN=local

wails_version=$(go list -m -f '{{.Version}}' github.com/wailsapp/wails/v3)
go install "github.com/wailsapp/wails/v3/cmd/wails3@${wails_version}"
export PATH="$(go env GOPATH)/bin:$PATH"
python3 build/native/macos.py --loader internal/leviloader/LeviLauncher.dll --output bin/LeviLauncher.app

# Test the actual Darwin implementations, including Keychain helpers, Wine
# configuration/launch preparation, installer dispatch and fork update checks.
go vet -tags allowtrialinstall ./...
go test -count=1 -tags allowtrialinstall ./...
go test -race -tags allowtrialinstall ./internal/update ./internal/downloader
(
  cd frontend
  npm run test:wine-bridge
)

python3 build/native/dmg.py --app bin/LeviLauncher.app --output bin/LeviLauncher-macos-arm64-installer.dmg
codesign --verify --deep --strict bin/LeviLauncher.app
hdiutil verify bin/LeviLauncher-macos-arm64-installer.dmg
