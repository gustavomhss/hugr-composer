# HuGR Composer

HuGR Composer is an MCP server for building FastAPI projects from reusable
primitives, generators and domain tools. The install includes the engine,
catalog, templates and primitive documentation in one package.

- [PRODUCT.md](PRODUCT.md) — product brief
- [ROADMAP.md](ROADMAP.md) — roadmap
- [CONTRACT.md](CONTRACT.md) — binding contract + audit rules

## Current status

- Primitives: 124 (registered, framework-free)
- Staged: 0 (in `_staging/`, +0 quarantined)
- 18 FastAPI adapters (production-wired; +1 Redis, +1 Stripe)
- 135 adapt tools (105 extend + 30 other)
- 66 generators · 28 modules · 20 examples · 124 specs
- Contract: 47 rules; run `python -m engine.audit.contract_check` to verify.

## Install and connect

Requires Python 3.11+ and Git. Install from the Composer repository:

```bash
git clone https://github.com/gustavomhss/hugr-composer.git
cd hugr-composer
bash install.sh
```

The installer creates `.venv`, installs the complete package with its
runtime dependencies, and prints an MCP configuration with the absolute
`hugr-composer` executable path. Add that server to your client and restart
it. `INSTALL_DIR=/absolute/path/to/venv bash install.sh` selects another venv.
No external `hugr-core` repository or `PYTHONPATH` setting is required.

Start with `fastapi_meta_home`, then `fastapi_meta_search` and
`fastapi_meta_describe`. Domain tools such as `fastapi_deployment` expose
`action="list"` before generation; pass an absolute `output_dir` when writing.
See [the recovery decision](docs/decisions/composer-core-recovery.md) for
implementation provenance and the installation checks.

## Repository layout

```
skill root/             # SKILL-001 FastAPI production
## 3. generators/ — 66 tools
# 66 macro scaffold helpers
├── adapt/               # 135 tools (105 extend + 30 other)
├── core/venous/         # 124 primitives + 18 FastAPI adapters (+ Redis/Stripe)
│   ├── _staging/        # 0 staged (+0 quarantined)
│   └── _adapters/fastapi/
├── modules/             # 28 feature packages
├── mcp_tools/           # tier-1 meta + tree dispatchers
├── engine/              # audit, inventory, promotion, verify
├── specs/               # 124 formal specs
└── benchmarks/          # FinHealth + blind A/B harness
```

## Development

```bash
uv sync --extra dev --locked
uv run python -m engine.audit.contract_check
uv run pytest engine/tests engine/promotion/tests
```

[CONTRIBUTING.md](CONTRIBUTING.md) covers generated-app dependencies and the
full source suites. CI checks a clean Linux installation on Python 3.11 and
3.12, including a wheel rebuilt from the source distribution and MCP calls
from outside the checkout. Generated apps have their own dependencies.

## License

[FSL-1.1-ALv2](LICENSE) (Functional Source License): free to use, modify and run for any purpose, including in production, except to offer a competing commercial product or service. Each version becomes Apache-2.0 two years after its release. Third-party components keep their own licenses (see [LICENSES.md](LICENSES.md)).
