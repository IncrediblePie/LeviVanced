//go:build !windows

// SPDX-License-Identifier: GPL-3.0-only
package nativeinstall

// currentStoreMarket keeps the existing market on platforms without the
// Windows Store region setting. Windows resolves its user's country in the
// matching store_market_windows.go file.
func currentStoreMarket() string { return "US" }
