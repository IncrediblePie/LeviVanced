//go:build windows

package nativeinstall

import "testing"

func TestNormalizeStoreMarket(t *testing.T) {
	for _, tc := range []struct {
		name  string
		input string
		want  string
		ok    bool
	}{
		{"india", "IN", "IN", true},
		{"lowercase", "gb", "GB", true},
		{"trimmed", " CA ", "CA", true},
		{"empty", "", "", false},
		{"long", "USA", "", false},
		{"numeric", "91", "", false},
		{"non-ascii", "éU", "", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, ok := normalizeStoreMarket(tc.input)
			if got != tc.want || ok != tc.ok {
				t.Fatalf("normalizeStoreMarket(%q) = (%q, %v), want (%q, %v)", tc.input, got, ok, tc.want, tc.ok)
			}
		})
	}
}
