//go:build windows

// SPDX-License-Identifier: GPL-3.0-only
package nativeinstall

import (
	"strings"

	"golang.org/x/sys/windows/registry"
)

const fallbackStoreMarket = "US"

// currentStoreMarket returns the Windows user's country/region setting, which
// is also used by Microsoft Store licensing. Preserve the historical US
// default only when Windows does not expose a valid ISO country code.
func currentStoreMarket() string {
	key, err := registry.OpenKey(registry.CURRENT_USER, `Control Panel\International\Geo`, registry.QUERY_VALUE)
	if err != nil {
		return fallbackStoreMarket
	}
	defer key.Close()

	name, _, err := key.GetStringValue("Name")
	if err != nil {
		return fallbackStoreMarket
	}
	if market, ok := normalizeStoreMarket(name); ok {
		return market
	}
	return fallbackStoreMarket
}

func normalizeStoreMarket(name string) (string, bool) {
	market := strings.ToUpper(strings.TrimSpace(name))
	if len(market) != 2 || market[0] < 'A' || market[0] > 'Z' || market[1] < 'A' || market[1] > 'Z' {
		return "", false
	}
	return market, true
}
