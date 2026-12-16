//go:build (windows || darwin) && !allowtrialinstall

// SPDX-License-Identifier: GPL-3.0-only
package nativeinstall

// DefaultRequireFullLicense preserves the diagnostic CLI's upstream default.
const DefaultRequireFullLicense = true
