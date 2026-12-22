// Package reference embeds source-backed classification identifiers. It does
// not contain a security whitelist or financial-risk thresholds.
package reference

import _ "embed"

//go:embed sec-sic-codes.json
var SECSIC []byte

//go:embed hk-industry-categories.json
var HKCategories []byte

//go:embed cn-industry-policy-v2.json
var CNIndustryPolicy []byte

//go:embed cn-industry-policy-v3.json
var CNIndustryPolicyV3 []byte

//go:embed cn-industry-policy-v4.json
var CNIndustryPolicyV4 []byte
