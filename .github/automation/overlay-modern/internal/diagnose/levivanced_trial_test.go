package diagnose

import (
	"context"
	"testing"
)

func TestLeviVancedTrialDiagnostics(t *testing.T) {
	env := fakeEnv()
	env.Licenses = func(context.Context, string) (string, string) { return "trial", "not_entitled" }
	for _, tc := range []struct{ channel, want string }{
		{"release", StatusInfo},
		{"preview", StatusFail},
		{"", StatusWarn},
	} {
		check := checkLicense(context.Background(), env, Request{Channel: tc.channel}, nil)
		if check.Status != tc.want || check.Params["release"] != "trial" || check.Params["preview"] != "not_entitled" {
			t.Errorf("channel %q: got %+v, want %s with original license states", tc.channel, check, tc.want)
		}
	}
}
