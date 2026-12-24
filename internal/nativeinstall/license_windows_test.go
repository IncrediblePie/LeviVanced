//go:build windows

package nativeinstall

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
)

type licenseTransport func(*http.Request) (*http.Response, error)

func (f licenseTransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestLicenseRejectsNoEntitlementAndTrial(t *testing.T) {
	for _, tc := range []struct{ name, body, code string }{
		{"no-entitlement", `{"satisfactionFailure":{"code":1,"description":"no entitlement"}}`, "ERR_LICENSE_NOT_ENTITLED"},
		{"trial", fmt.Sprintf(`{"license":{"keys":[{"value":%q}]}}`, base64.StdEncoding.EncodeToString([]byte(`<License><LicenseInfo Type="Trial"/><SPLicenseBlock/></License>`))), "ERR_LICENSE_FULL_REQUIRED"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			original := http.DefaultTransport
			defer func() { http.DefaultTransport = original; active = nil; userTicket = ""; userReference = "" }()
			diagnostic := map[string]any{}
			http.DefaultTransport = licenseTransport(func(r *http.Request) (*http.Response, error) {
				if r.URL.Host != "licensing.mp.microsoft.com" {
					t.Fatalf("unexpected request host %s", r.URL.Host)
				}
				payload, err := io.ReadAll(r.Body)
				if err != nil {
					t.Fatal(err)
				}
				var request struct {
					Market string `json:"market"`
				}
				if err := json.Unmarshal(payload, &request); err != nil {
					t.Fatal(err)
				}
				if request.Market != "IN" {
					t.Fatalf("license request market = %q, want IN", request.Market)
				}
				return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(tc.body)), Header: make(http.Header)}, nil
			})
			active = &installation{ctx: context.Background(), options: Options{
				RequireFullLicense: true,
				Market:             "IN",
				Diagnostic: func(fields map[string]any) {
					for key, value := range fields {
						diagnostic[key] = value
					}
				},
			}}
			userTicket, userReference = "synthetic-ticket", "synthetic-user"
			err := caught(func() { license("synthetic-device", "synthetic-content") })
			if failure, ok := err.(*Error); !ok || failure.Code != tc.code {
				t.Fatalf("expected %s, got %v", tc.code, err)
			}
			if len(contentKey) != 0 {
				t.Fatal("rejected license yielded a content key")
			}
			if tc.code == "ERR_LICENSE_NOT_ENTITLED" {
				if diagnostic["license_satisfaction_failure_code"] != "0x00000001" || diagnostic["license_market"] != "IN" || diagnostic["license_content_id"] != "synthetic-content" {
					t.Fatalf("unsafe or incomplete license denial diagnostic: %#v", diagnostic)
				}
			}
		})
	}
}
