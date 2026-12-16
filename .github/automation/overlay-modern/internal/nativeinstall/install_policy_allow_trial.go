//go:build (windows || darwin) && allowtrialinstall

// SPDX-License-Identifier: GPL-3.0-only
package nativeinstall

// DefaultRequireFullLicense permits a valid Microsoft-returned Trial key.
const DefaultRequireFullLicense = false
