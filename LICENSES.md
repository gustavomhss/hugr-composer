# Licenses and third-party notices

## Composer

The repository's license is **FSL-1.1-ALv2**, as recorded in [LICENSE](LICENSE)
and the package metadata in [pyproject.toml](pyproject.toml). The LICENSE file
contains the applicable terms and the future-license provision.

## Dependencies and copied components

Third-party components retain their own licenses. The dependency declarations
are in [pyproject.toml](pyproject.toml); [uv.lock](uv.lock) records the resolved
environment used by the locked development setup. A regular package install
resolves versions within the declared bounds.

Primitive provenance is recorded alongside the source in `_provenance.json`
files under [core/venous](core/venous/) and [primitives](primitives/). Preserve
those notices and the source's license information when redistributing copied
components.

For an installed dependency, consult its distribution metadata and included
license files. Version and license metadata must be evaluated for the actual
distribution being used; this document does not assert that every transitive
dependency has passed a compatibility review.

## Verification scope

The current CI checks installation, package resources, behavior and the kit's
contract. It does not provide a dependency-license compatibility certification.
