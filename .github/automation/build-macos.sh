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
# These exact migration tests assume Windows APPDATA/LOCALAPPDATA and NTFS
# case-insensitive path semantics; the native macOS startup path does not run
# the Windows profile migration. Keep every other package/test strict.
macos_test_skip='^(TestHunt_state_space_(AllStoresInOneStart|LegacyModeRunThenMigrate)|TestPrepareRenamesCustomDataRootInPlace|TestMigration_(C2_EmptyOrTruncatedLegacyConfig|C5_CaseVariantAndDuplicateBaseRootKey|C7_WhitespaceBaseRoot|K1_NewLayoutFromEarlierRun|K2_InstancesNameCollision|K3_BackupsWorldsCollision|K7_RecordPresentCurrentWins|CR2NoMigrationUnderARunningLegacyModeLauncher|CR3LegacyModeCacheIsMergedIntoTheCurrentCache|CR4RuntimeInstallersGoToTheDecidedDataRoot|E1_V1xFullDefault|E2_V03xDefault|E3_V01V02Default|E4_V0015To0029Default|E5_V0010WithEraALeftovers|E6_EraAOnlyLocal|E6_EraASingularBackupReachable|E7_UninstalledLeftoversNoConfig|E8_OnlyAuxiliaryData|E9_CapitalisedLegacyNames|X3_TwoStoresOneCustomRoot|X4_ExeNameCase|X6_OtherProfileIgnored))$'
go test -count=1 -tags allowtrialinstall -skip "$macos_test_skip" ./...
go test -race -tags allowtrialinstall ./internal/update ./internal/downloader
(
  cd frontend
  npm run test:wine-bridge
)

python3 build/native/dmg.py --app bin/LeviLauncher.app --output bin/LeviLauncher-macos-arm64-installer.dmg
codesign --verify --deep --strict bin/LeviLauncher.app
hdiutil verify bin/LeviLauncher-macos-arm64-installer.dmg
