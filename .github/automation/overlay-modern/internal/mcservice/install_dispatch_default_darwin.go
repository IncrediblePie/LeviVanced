//go:build darwin

// SPDX-License-Identifier: GPL-3.0-only
package mcservice

import "context"

// macOS retains the upstream native installer. The legacy extractor is a
// Windows DLL and must never be loaded into the native macOS application.
func InstallExtractMsixvc(ctx context.Context, name, folderName string, isPreview bool) string {
	return installExtractMsixvcNative(ctx, name, folderName, isPreview)
}
