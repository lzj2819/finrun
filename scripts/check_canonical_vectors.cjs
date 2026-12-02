'use strict';
// Tri-language canonicalization vectors (附I #8): the browser's
// readerCanonical must produce the exact bytes pinned in the shared fixture.
// Run: node scripts/check_canonical_vectors.cjs

const fs = require('fs');
const path = require('path');

function readerCanonical(value) {
  if (Array.isArray(value)) return "[" + value.map(readerCanonical).join(",") + "]";
  if (value && typeof value === "object") return "{" + Object.keys(value).sort().map(k => JSON.stringify(k) + ":" + readerCanonical(value[k])).join(",") + "}";
  return JSON.stringify(value);
}

const fixture = JSON.parse(fs.readFileSync(
  path.join(__dirname, '..', 'contracts', 'fixtures', 'canonical-vectors.json'), 'utf8'));
let failures = 0;
for (const testCase of fixture.cases) {
  const bytes = new TextEncoder().encode(readerCanonical(testCase.value));
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  if (hex !== testCase.canonical_utf8_hex) {
    failures += 1;
    console.error(`FAIL ${testCase.name}: readerCanonical diverges from the pinned vector`);
  }
}
if (failures === 0) {
  console.log(`ok: ${fixture.cases.length} canonical vectors match`);
  process.exit(0);
}
process.exit(1);
