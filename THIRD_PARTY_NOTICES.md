# Third-party implementation notices

Financial source adapters in `python/finrun_data/sources.py` and the experimental
`scripts/probe_sources.py` adapt endpoint/field discovery from
[AKShare](https://github.com/akfamily/akshare), pinned source commit
`fe10d1decb705e5f43cc8ca3339ca39e580fb8f4`. The corresponding MIT license is
preserved in [LICENSES/AKShare-MIT.txt](LICENSES/AKShare-MIT.txt).

The project supplies its own bounded async transport, source evidence model,
report selection, normalization, operation lifecycle and Go artifact/control
code. The legacy six-field path does not require AKShare. The new independent
history worker uses the pinned SDK dependencies listed above. Its software license
does not describe the terms of third-party financial data providers.

Go dependencies and Python service dependencies are version locked in `go.mod`,
`go.sum`, `deploy/requirements-data.lock`, `deploy/requirements-agent.lock`,
`deploy/requirements-history-agent.lock`, and
`deploy/requirements-history-sdk-linux-py312.lock`. Their upstream license files
remain in their distributions. Source/reuse boundaries are documented in
[docs/OPEN_SOURCE_REUSE.md](docs/OPEN_SOURCE_REUSE.md).
# Independent history-data SDKs (2026-10-20)

The independent history worker invokes AKShare 1.19.1 and EdgarTools 5.62.0
as installed dependencies, rather than copying their financial SDK functions.
AKShare upstream: https://github.com/akfamily/akshare (MIT; existing notice).
EdgarTools upstream: https://github.com/dgunning/edgartools (MIT),
Copyright (c) 2022-present Dwight Gunning. Its license is preserved in
`LICENSES/EdgarTools-MIT.txt`. Dependency code licenses do not grant additional
rights to upstream financial data. Raw public source responses are retained for
local reproducibility; private SEC identification is not part of report data.

## IBM Plex fonts

The workbench self-hosts IBM Plex Sans 400/500/600 and IBM Plex Mono 400 from
Fontsource packages `@fontsource/ibm-plex-sans` / `@fontsource/ibm-plex-mono`
5.3.0. Copyright © 2017 IBM Corp., Reserved Font Name "Plex". The SIL Open Font
License 1.1 is preserved at `internal/runtimeapp/web/fonts/OFL.txt` and served at
`/fonts/OFL.txt`. Fonts are local immutable assets; no third-party font page is
contacted by the running application.


