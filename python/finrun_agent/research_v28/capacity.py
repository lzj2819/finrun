"""Versioned capacity profile; bytes and token allowances are separate."""
MAX_OUTPUT_TOKENS = 393216
REQUEST_BYTES = 512 * 1024
RESPONSE_BYTES = 2 * 1024 * 1024
EFFECT_INPUT_BYTES = 16 * 1024 * 1024
EFFECT_OUTPUT_BYTES = 32 * 1024 * 1024
MAX_TOOL_BATCHES = 32
MODEL_TIMEOUT_SECONDS = 180
CONTEXT_TOKEN_ALLOWANCE = 1_000_000  # Conservative interpretation of published 1M.

# Measured full frozen-data/192-atom boundary: agent-a23-capacity-20261023T073703Z-3207f5.
MAX_FACTS = 96
MAX_STATEMENTS = 192
MAX_REVIEW_TARGETS = 200
MAX_THEMES = 8
