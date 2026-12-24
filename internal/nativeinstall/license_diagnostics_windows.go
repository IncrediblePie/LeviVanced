//go:build windows

// SPDX-License-Identifier: GPL-3.0-only
package nativeinstall

import (
	"fmt"
	"log"
)

// reportContentLicenseSatisfactionFailure logs only the service failure code,
// market, and public package content ID. It deliberately omits response text,
// account references, tickets, and license material.
func reportContentLicenseSatisfactionFailure(parsed contentLicenseResponse, contentID, market string) {
	if parsed.SatisfactionFailure == nil {
		return
	}
	code := fmt.Sprintf("0x%08X", uint32(parsed.SatisfactionFailure.Code))
	diagnostic := map[string]any{
		"license_satisfaction_failure_code": code,
		"license_market":                    market,
		"license_content_id":                contentID,
	}
	emit(diagnostic)
	log.Printf("LeviVanced: Microsoft content-license request denied (code=%s market=%s content_id=%s)", code, market, contentID)
}
