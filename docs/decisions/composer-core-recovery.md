# Recover Composer's local engine from its own history

## Decision

Restore the implementations that lived in Composer before its generic engine
was extracted into `hugr-core`. Keep those implementations in their original
`engine.*` and `mcp_tools.*` modules, with the existing caller-facing names.
Composer must install without the unavailable Arsenal repository.

The recovery starts from `95f8c4d916e0b218310ad0d39890f603be04c2d4`.
That revision pins `hugr-core` to
`humangr-labs/HuGR-Arsenal@23b65fb339bb29d9362d638c8547a8f627ea45cc`,
subdirectory `hugr-core`; its lockfile identifies that dependency as 0.11.0.
The origin returned 404 during the investigation. The pinned commit is not
present in the Composer repository, and no `hugr-core` source tree exists in
its reachable branches/history. The repository has no GitHub release or Actions
artifact to supply that package, and its repository metadata reports no forks.

The recovered code is **not a recovered copy of `hugr-core` 0.11.0**. It is the
original Composer implementation, plus the explicitly listed compatibility
changes below. No substitute package claims the old package's identity or
version, and no dependency is bypassed with `--no-deps`.

## Source map

Each source revision is the predecessor of the corresponding extraction.
Sources are available through `git show <revision>:<path>` in this repository.

| Area | Source revision | Recovered paths |
| --- | --- | --- |
| Layout and audit helpers | `16f919f9329dd36f8ce73dc8b33a409572cdc991` | `engine/audit/contract_rules/_common.py` |
| Audit runner | `d2352cf00cfa9b314d20a4a84d46d77ec63aa778` | `engine/audit/contract_rules/_registry.py` |
| Catalog scanner and schemas | `94d5b40555d3768df707a77acaaeead4333cc02a` | `engine/index/manifest.py`, `engine/index/schemas.py` |
| Primitive and recipe retrieval | `306a792f0969d20398ae486b2491e5cc814b1cfb` | `engine/discovery/find_primitive.py`, `engine/discovery/compose.py` |
| Promotion analysis | `a90e25726e0deaa571ba66e2c4dca97bd15a7ae1` | `engine/promotion/state.py`, `classify.py`, `ledger.py`, `schemas.py`, `signals.py` |
| Promotion execution | `865508cb0b73a7a946dfeee63b8f485ed61d766f` | `engine/promotion/promote.py` |
| Domain dispatch | `bb60f7de2fc65182dad0aedd0bc795a0d98486ed` | Nine `mcp_tools/tree/*.py` domain modules; only `register_tree_tools()` in `mcp_tools/discovery.py` |
| Inventory | `dc25ddd308bb7e5831ecf4b12c06f160b2ca5144` | `engine/inventory.py` |

### Selected blob identities

| Source path | Blob |
| --- | --- |
| Audit `_common.py` | `713f33ba4a63aaf13c84c25af40bafa8993eb88a` |
| Audit `_registry.py` | `a43d8a2ed2b0e5c2af4a4395dd448cb5ae68f33c` |
| Scanner `manifest.py` | `74fe1403ac48c6d3e6e91c2e6cd8bbf517ae51a6` |
| Scanner `schemas.py` | `662e0f5bad94dd03563e487c67b0bab28ce0408b` |
| Discovery `find_primitive.py` | `26ed84d7b4e644e0c883939901bb846cbcb988cd` |
| Discovery `compose.py` | `c805e76166e7b8886adf646794445e96826ba4f2` |
| Promotion `state.py` | `c1bf636931d2f2d0c8203a61d3901a820d58b87d` |
| Promotion `classify.py` | `1d468f73f2352e7249fc0f77cbf63d1019a3c85e` |
| Promotion `ledger.py` | `23793bac43cc08c09a87fc802b4bc0e662cb57dc` |
| Promotion `schemas.py` | `f4180414e4e9fa75144b80e55eebce800998ad2a` |
| Promotion `signals.py` | `876615496fbaba8d777318fd07d101367f0c9b43` |
| Promotion `promote.py` | `fb18d48e409d91269c86762159275c72216824e8` |
| Inventory `inventory.py` | `b4041b11236895b16748b85c8d12f6da843d6da9` |

## Compatibility changes retained

### Layout and configuration

Audit's local anchors retain both the standalone layout and the historical
`skills/<skill>` layout. Catalog provenance keeps the standalone `REPO_ROOT`
correction from `7c7266683519b5325f6c2fa3158d64fe9777b47e`. Inventory keeps
`examples/` directly under the standalone root, together with root-relative
output, from `bb82a5d2a9c288c66afc77dae931783b98a9645a`. Promotion resolves
`CONTRACT.md` using the same standalone-aware condition as the current adapter.

The modules keep their established public functions and local test seams.
For example, scanning reads `TOOL_SCAN_ROOTS` at the time of a call,
inventory reads `SKILL_ROOT`, and promotion classification resolves its
`_adapter_exists` helper at call time. Registry data, domain tables, declared
tool inputs, and the canonical catalog remain owned by Composer.

The extraction-only `engine/promotion/config.py` adapter is removed after
confirming it has no remaining consumers. No replacement configuration API is
created for an absent dependency.

### Promotion and dispatch

Promotion retains the wheel-source harvest introduced by
`c1f1c2a053509abad41b53e34201d3f5708712b5`: `execute()` harvests after promotion
and its contract audit, never on a dry run. The harvest is now inside the same
rollback boundary. The executor keeps its approval checks and lite-tier
ratification.

Adversarial fixtures exposed an older rollback defect: adapter promotion had
not backed up the source and registry, but the shared rollback attempted to
restore both and could delete them. Before mutation, the executor now snapshots
the source, target parent, registry, generated catalog and flattened wheel
source. A nonzero or raised emission failure restores all those paths, including
prior wheel bytes. Backup failure starts no mutation; restoration errors are
reported individually and retain backups. Explicit redundant-item deletion also
snapshots its source and catalog. These are file transactions with rollback;
the executor does not create Git commits or claim instantaneous atomic writes.

The wheel emitter's `dry_run=True` path now returns before directory creation,
deletion or copying. It reports the proposed harvest without changing either an
existing wheel tree or an absent destination.

The original nine domain implementations preserve their domain-specific
differences: compliance has no installable bundle; observability uses the
`obs` primitive namespace and realtime uses `events`; the original
missing-output instructions remain domain-specific. Their shared
`mcp_tools/_tree_dispatch.py` retains the existing ToolInput conversion and
non-destructive primitive-copy behavior. Each of the seven domain dispatchers
that supports primitive copying now carries `params["dry_run"]` through to its
copy helper. A preview validates the source and reports whether it would skip
or overwrite the target, then returns before any write or deletion, including
when `force=True`. Deployment and testing retain their unsupported-primitive
responses. Tree registration uses the restored local registration loop.

The always-visible discovery allowlist uses the two registered retrieval names,
`fastapi_meta_search_primitive` and `fastapi_meta_search_composition`, so these
operations remain visible alongside the meta tools and nine domain entries.

Installed discovery exposed another pre-existing gap: the catalog listed 18
module tools outside the registration whitelist, one audit tool under `meta/`,
and five generators under canonical names while runtime registration used only
their legacy names. Registration now scans `modules/` and `meta/` along with the
existing generator roots. It maps each legacy name to the catalog's canonical
name using both source path and metadata name, registers both call names, and
keeps only the canonical name in bundle visibility. This restores the complete
catalog surface without removing entries or breaking existing call aliases.

A real MCP client then exposed that the original `ContextVar` activation did
not survive the synchronous tool request. Registration now wraps activation
in an async adapter, and the list middleware reads the same client scope.
Direct Python calls retain the existing context-local behavior.

Legacy MCP sessions use FastMCP's public `Context.get_state` / `set_state` API.
Each bundle has an independent JSON-serializable key, so concurrent activations
do not overwrite one another. This API alone does not persist activation under
the 2026 protocol: protocol sessions were deliberately removed. Both inspected
SDK pairs (FastMCP 4.0.3 / MCP 2.1.1 and FastMCP 4.2.7 / MCP 2.3.0) create a fresh
`Connection` for each modern request, including requests over stdio. The public
`Context.session_id` consequently changes between those requests.

For the supported stdio CLI and in-memory protocol tests, the modern stream
runner creates a single `NotifyOnlyOutbound` per stream. A narrow compatibility
adapter centralizes the sole access to `ServerSession._connection`, then accepts
its public `outbound` only when it is that type, the transport is `stdio` or
in-memory, and no HTTP request is present. A `WeakKeyDictionary` keyed by this
stream carrier stores only immutable bundle-name sets. A short lock protects
reads and unions; it never spans an await. Values retain no carrier reference,
so closing and releasing a client also permits its activation state to be
collected. A new stream starts empty and simultaneous clients remain isolated.
This private boundary is tied to the verified MCP SDK 2.x versions and must be
rechecked on dependency upgrades; installed library code is not patched.

Modern HTTP without explicit session identity is not presented as persistent.
The adapter rejects its shared no-channel sentinel and any HTTP carrier;
activation returns `backend-unavailable` rather than success, and `tools/list`
keeps the default surface. Adding authenticated `UserSession` or explicit
`SessionId` support would change the product contract and is outside this
stdio distribution repair. The framework explains this change in its
[session migration guidance](https://blog.gofastmcp.com/3mufbh2vcv22o), and the
SDK documents the modern request model in its
[deployment guide](https://py.sdk.modelcontextprotocol.io/run/deploy/).

### Inventory AST counting is reconstructed explicitly

The historical inventory counted the text `MCP_TOOL`. The lost core's 0.11.0
change replaced that with AST-based declaration counting, as recorded by
`88647ae7ab254fb8543f978e4af7850a51fc0bac`. Its implementation was not recovered.

This revision implements that requirement locally. A Python file counts once
when its module body assigns a literal dictionary to `MCP_TOOL` or
`MCP_TOOL_<name>`, including annotated assignments. Imports, comments, string
examples, nested function/class assignments, annotations without a value and
unparseable files do not count. Build output, caches, virtual environments and
the staged pool are excluded. The inventory wording now says files **define**
metadata. Tests exercise these cases and standalone example discovery.

## Source maintenance during recovery

The historical bodies predate the repository's current Ruff rules. Recovery
also splits long literals without changing their values and extracts focused
helpers for stemming, source scanning, import inference, inventory sections,
framework classification, dynamic registration and primitive dispatch. These
changes preserve the public functions and per-call configuration/patch points;
no global lint rules are relaxed. Intentional CLI output and the optional
module-import boundary have narrow, explained suppressions consistent with
their behavior.

## License provenance

The recovered historical revisions carry the HumanGR proprietary `LICENSE`
blob `abd3d69126e79b0e7156f0afc36f19fbf3af6382`. The current repository's
`LICENSE` is FSL-1.1-ALv2, blob
`cd7651af1ee7c1b56b7527e99a59b90e0ad607b8`, introduced by
`a12b8dc3aea3971a7b03a2c9b7390c7016192004`. This recovery records both histories
and does not replace the current license, erase historical notices or change
third-party terms in `LICENSES.md`.

## Standalone distribution

The distribution packages the complete source kit under
`hugr_composer/_kit`, preserving the relative paths used by templates,
primitive copy operations, catalogs and audits. The installed entry point
activates that private directory before loading the existing MCP modules.
Generic module and document names are not copied into the top level of
`site-packages`. A missing or incomplete installed kit is an error; only an
editable installation rooted beside this project's `pyproject.toml` uses the
checkout. The current working directory cannot supply a fallback kit.

The setuptools build command enumerates the same inputs in a checkout and an
sdist, including hidden templates. It clears only its prior private build
output before copying, so deleted resources cannot survive an incremental
build. It does not need Git or the unavailable external repository. Package
version metadata reads the existing `VERSION` file instead of retaining a
separate, contradictory version literal.

`install.sh` installs the current checkout as a regular package with runtime
dependencies in an isolated venv. It prints an absolute `hugr-composer` MCP
command, accepts an optional `INSTALL_DIR`, and requires Python 3.11 or newer.
It does not clone or update the former Arsenal layout. `pyproject.toml` owns
runtime dependencies; `requirements-mcp.txt` is a contributor compatibility
entry point. SDK bounds retain the verified FastMCP4 / MCP2 API generations.
No package registry release or tag is implied by this source repair.

The Linux distribution workflow builds an sdist and direct wheel, rebuilds a
second wheel from the sdist, compares resource bytes, and installs into fresh
environments outside the checkout on Python 3.11 and 3.12. The installed MCP
probe covers both the initialize-handshake protocol and the modern protocol,
all 207 canonical tool names, 225 visible names after bundle activation, client
isolation and reconnection to the 20-name initial surface. It also generates
Docker assets from real templates, checks idempotent replay, and proves that a
missing bundle cannot be masked by running beside the source checkout.

## Existing gate failures resolved

The full source gates exposed additional inconsistencies in the existing tree:

- The stale staged-primitive floor predated migration 890fcb0. Tests now compare
  the real registry/staging sources with the complete catalog, with a separate
  nonempty staging fixture and the existing registered-primitive floor.
- The Markdown location rule did not recognize 174 migrated primitive specs.
  Recognition now requires the restricted layout, adjacent module and matching
  contract identity. Fifteen narrative documents move under `docs/`, with their
  content retained and the maintenance index links updated. No new generic
  location exemption or grandfathered list was added.
- SKILL.md's license label and LICENSES.md's unsupported MIT/audit claims
  conflicted with the shipped FSL license. Metadata now points to the actual
  license; the header gate recognizes the official
  [FSL-1.1-ALv2 identifier](https://spdx.org/licenses/FSL-1.1-ALv2.html) and still
  rejects another version or future-license variant. Existing license terms
  and third-party notices are retained.
- `blast_radius(dry_run=True)` imported the target application before returning,
  creating bytecode and potentially executing import side effects. Planning
  now exits before route inspection and cache writes. Negative tests use an
  application with an observable import side effect and verify unchanged files.
- The generated dependency-audit CLI used nine `print()` calls, including raw
  subprocess output, contrary to the existing SEC-08 gate. It now uses configured
  logging for controlled diagnostics and retains detailed findings in the JSON
  report. Missing lockfiles, missing executables, execution errors and nonzero
  audit results remain explicit failures. The gate is unchanged; seven direct
  CLI regressions are included in the generated-output CI job.
- The golden generation fixture still described the output before the six
  `output_dir` corrections in base commit `95f8c4d`. An A/B reconstruction using
  `e6d8798fd342f4a4d913cd9817c81a2a15376213` and that base produced 111 versus 117
  project files. All 111 shared files were byte-identical. The six recovered
  outputs are `pre-commit-config.yaml`, `.github/dependabot.yml`, `trivy.yaml`,
  `scripts/audit_deps.py`, `provenance.json` and `LICENSES.md`. The 48-line audit
  script explains the historical Python count/LOC change from 79/5,789 to
  80/5,837. The logging repair adds six lines, yielding 117 files, 80 Python
  files and 5,843 Python lines. An independent reviewer recomputed the final
  tree: 25 routes, three models and three migrations are unchanged. The test
  still requires exact equality; no tolerance, exclusion or assertion changes.
- Ruff 0.17.6 identified nested async contexts in the installed smoke helper.
  They are combined structurally, preserving cancellation order and the outer
  timeout. No suppression or lint-policy change was added.
- Promotion classification assumed an existing staging directory even though
  Git does not retain empty directories. A missing pool now produces an empty
  classification. A path that is a file or cannot be read still raises its
  concrete error; tests distinguish all three conditions.
- Full-integration and HTTP smoke files each contain five tuple-returning
  runner cases plus five assertive pytest wrappers. The quality job now invokes
  each file's strict `main()` once, instead of collecting helpers and wrappers
  together. Both original five-case runners passed. A separate negative control
  returned `False` for the third case and verified that each runner still visited
  all five cases and exited with status 1. Their assertions remain unchanged.
- The classifier and Markdown-render performance cases wrote into the checkout,
  replacing the 41-entry historical ledger with the current empty staging pool.
  This contaminated the following contract audit's count check. Those two real
  CLIs now run in independent temporary source snapshots, with the original
  interpreter and dependencies. Copies are prepared outside the CPU measurement;
  every time bound and the complete source audit remain unchanged. Assertions
  verify that both original ledger files retain their bytes. Subprocess failures
  now include stdout diagnostics as well as stderr. Manifest verification uses
  its existing `--out` argument for a temporary catalog, retaining both real
  builds and the original time bound without rewriting catalog provenance.
- Two foreign-key regression cases read the first migration returned by an
  unordered directory glob. On CI that selected the deliberately empty chain
  root, `0001_initial.py`. They now read the generator's documented schema file,
  `0002_baseline_schema.py`, and require it to exist. All column-type, phantom-FK
  and multiword-FK assertions are retained. Both adversarial directory orders
  and the complete eight-case FK suite passed.

The independent source review closed with 991 passing engine/promotion cases
and 9 existing skips, plus ten MCP behavior cases passing on both inspected SDK
pairs. Broad source verification also covers the existing adapt, boot, chain
and property suites. The executable acceptance gate below remains necessary
for the final distribution; source tests alone are insufficient.

## Validation boundary

The acceptance gates cover local imports, discovery and dispatch contracts,
catalog generation, inventory semantics, promotion rules, wheel installation
and a real stdio MCP exchange from outside the checkout. Source recovery alone
does not establish a successful installation or a working generated service;
those results must come from the recorded acceptance run for this branch.
