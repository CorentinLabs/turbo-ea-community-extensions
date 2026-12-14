# Security pipeline

Every automated check in this repository: what it runs on, what it blocks and why. Numbers
live in [`tools/community/limits.py`](tools/community/limits.py).

## Overview

| Workflow | Trigger | Token | Secrets | Gates |
|---|---|---|---|---|
| Validate submission (`validate.yml`) | `pull_request` | read-only | none | yes |
| CI (`ci.yml`) | `pull_request`, push to `main`, weekly | read-only | none | yes |
| Security (`security.yml`) | `pull_request`, push to `main`, weekly | read-only | none | yes |
| CodeQL (`codeql.yml`) | `pull_request`, push to `main`, weekly | read; upload on `main` | none | yes |
| Scorecard (`scorecard.yml`) | weekly | read; SARIF upload | none | no (informational) |
| Auto-merge submissions (`automerge.yml`) | `workflow_run`, every 30 min | contents + pull-requests write | none | — |
| Publish index (`publish.yml`) | hourly, manual, push of `revoked.json` | contents write | `COMMUNITY_SIGNING_KEY` (environment `publish`, `main` only) | — |

Required checks (branch protection on `main`), by exact name:

`Submission rules`, `Submission scanners`, `Tests and lint`, `Secret scan`,
`Dependency audit`, `Workflow lint`, `CodeQL (python)`, `CodeQL (actions)`.

The auto-merge job requires the same list (`REQUIRED_CHECKS` in `limits.py`), and checks that
each was produced by the expected workflow file of this repository for a `pull_request` run
on the exact head commit.

Every action is pinned to a full commit SHA with its version in a comment. Every job has
`permissions:` (the workflow default is none), a timeout, and checkouts with
`persist-credentials: false`. Tools are installed from hash-pinned requirement files
(`--require-hashes --only-binary :all:`, so no package builds code at install time) or built
with `go install` at a pinned version, which the Go toolchain verifies against the public
checksum database (`tools/scanners/install-go-tools.sh`).

## Validate submission

Runs the validators from the **base** revision against the pull request's files, checked out
as data. Submitted code is never imported, installed, built or executed: wheels and bundles
are unzipped in memory and compared.

### Submission rules (`community.cli validate-pr`)

| Check | Blocks | Why |
|---|---|---|
| Changed paths (new and old names, from the pull request files API) | anything outside `extensions/<login>/<name>/**` and `publishers/<login>.json` when the pull request touches either; a file list over 300 entries or incomplete | Ownership. A login is compared as a whole path segment, so `a` never owns `a-b`. |
| Publisher record | a publisher listed in `revoked.json` (an invalid list refuses everyone); a missing record; `github_id` other than the author's id; a changed `github_id` or `login`; an author whose id differs from the recorded one | An extension belongs to one account for good; a renamed or re-registered login cannot update it. |
| Account | younger than 30 days; not a personal account | Throw-away accounts. |
| Rate | 3 merged pull requests by the author in the last 7 days; another open submission by the author | Spam. |
| Volume | more than 10 listings per publisher; a listing name another listing uses (NFKC, case-insensitive) | Spam, impersonation. |
| Versions | a changed extension whose version is not strictly higher than on `main`; a changed key; a deleted listing | A merged version is immutable. |
| Listing text | name over 80 characters or not plain ASCII, or changed by NFKC; description over 2000, summary over 160; any URL, web address, domain, e-mail, HTML or markdown link; control characters; bidirectional overrides, isolates, zero-width spaces and other format characters (the name refuses the joiners and directional marks too; text keeps them because Persian, Hindi, Arabic and Hebrew need them) | Advertising, phishing, spoofed names (Trojan Source). |
| Text files | links that are not `https://` in documents and content; bidirectional/format characters in any text file | Same. XML namespace names (`http://www.w3.org/…`) are identifiers, not links. |
| Tree | symbolic links (never followed), hidden files and folders, empty folders (a submodule), executable files, more than 500 files | Nothing can point outside the folder or steer a scanner. |
| Structure | key shape per tier; name part equals the folder; `teax lint`; non-empty `LICENSE`; `CHANGELOG.md` entry for the version; strict JSON (duplicate keys and NaN refused) | Two JSON parsers must not disagree about a manifest. |
| Data tier | Turbo EA's data-only rules (`community_problems` from the vendored `tools/teax.py`; fails closed if the function is missing); no `backend/`, `frontend/`, `dist/`; allowed sheets only; at most 5 MiB and 5000 content rows | What Turbo EA itself enforces on `community-*` bundles, checked before merge. |
| Author-signed tier | a publisher record without a key; `dist/<key>-<version>.teax` missing, over 5 MiB, or not verifying against the publisher's key; any bundle member that is not the committed file byte for byte; a committed file missing from the bundle; a signed manifest that differs from `extension.json` beyond what `teax pack` adds (`schema`, `files`, `key_id`, and the defaults for `entitlement_key` / `sdk_version`); `teax lint` problems including imports of Turbo EA internals other than the SDK; committed wheels or binaries (except the manifest's logo); an SVG with scripts, event handlers or links | The listed bundle is exactly the reviewed source. |
| Wheels (in the bundle) | a name that is not `*-py3-none-any.whl` (core's own rule); a `.pth` file, a `.data` section, a native or compiled file; a `RECORD` that does not match; in the extension's own wheel (named by `backend/pyproject.toml`): anything but wheel metadata and `.py` files byte-equal to `backend/` (or `backend/src/`); any other wheel must be pinned with its sha256 in `backend/requirements.txt` and be byte-equal to the file PyPI publishes under that name | Core installs extra pure-Python dependency wheels, so the author-signed tier may ship them; this proves where each came from. |
| Obfuscation (`.py`, `.js`, `.mjs`, `.cjs`, `.css`) | a line over 400 characters; average line length over 160 in a file of 2 KiB or more; a run of 256+ base64/hex characters; entropy above 5.6 bits/character in a file of 1 KiB or more; more than 20 `\x`/`\u` escapes on a line | Readable source is what makes signing by the author meaningful. There is no override. |
| Archives (`.teax`, wheels) | unreadable zip; data before the first member; more than 1000 members; path traversal, absolute or drive paths, backslashes, control characters; duplicate names (also by case); symbolic links or special files; encrypted members; a member over 16 MiB or more than 32 MiB unpacked; a compression ratio above 100:1 for members of 64 KiB or more; a member whose size or CRC does not match its header; nested archives (except `wheels/*.whl` in a bundle) | Zip slip, zip bombs, smuggled payloads. |

Nothing here checks which SDK features an author-signed extension uses: every grant,
outbound HTTP, secrets, jobs and agent tools are allowed (community contract §1a).

### Submission scanners (`tools/scanners/scan-submission.sh`)

Runs only after Submission rules passed, on a copy of `extensions/<author login>/`, so no
configuration of the pull request can steer a scanner. Any finding fails the job.

| Scanner | Threshold | Notes |
|---|---|---|
| gitleaks 8.30.1 | any finding | default rules plus `.gitleaks.toml` from the base revision; looks inside archives (`--max-archive-depth 3`); inline `gitleaks:allow` comments and ignore files are not honoured. |
| Bandit (hash-pinned) | any finding of the selected tests, `# nosec` ignored | Only dangerous-code tests: B102 exec, B307 eval, B301/B302/B506 unsafe deserialisation, B601–B607/B609 processes, B103 permissive chmod, B108/B306 insecure temporary files, B323/B501–B504 disabled TLS verification. Network access (B310, B113) is not tested. |
| Semgrep (hash-pinned, local rules in `.semgrep/`) | any finding, `nosemgrep` ignored, no default ignore list | Python: eval/exec/compile of non-literal strings, starting processes, ctypes/cffi, unsafe deserialisation, dynamic imports and `sys.path`/`sys.modules` changes, writing to absolute paths, `rmtree`, chmod/chown, changing the process environment. JavaScript: eval/`new Function`/string timers, dynamic `import()` of non-relative modules, script elements, `document.write`, WebAssembly, workers, `document.cookie`, `child_process`. Registry rule packs are not used: they are unpinned and flag ordinary network use. |
| OSV-Scanner 2.7.1 | any known vulnerability | Only when a dependency manifest is present (`package.json`, lockfiles, `requirements*.txt`, `pyproject.toml`, …). Run with an empty `--config`, so an `osv-scanner.toml` inside the submission cannot hide a finding. |
| ClamAV | any detection, including archive limits exceeded | Ubuntu package and current signatures (not pinned; see the TODO in `validate.yml`). |

## CI — Tests and lint

`ruff check` and `ruff format --check` (line length 100), `tools/check_teax_drift.py`
(the vendored `teax.py` is byte-for-byte the file recorded in `tools/core-ref.txt`), and
`pytest`. The weekly run also checks that core has that file at that commit and reports when
core's `main` has a newer one.

## Security — Secret scan, Dependency audit, Workflow lint

- **Secret scan**: gitleaks over the pull request's commits (base..head), or the whole
  history on `main`. Any finding fails.
- **Dependency audit**: `pip-audit --strict` on every `tools/requirements*.txt`; Bandit on
  `tools/` (medium severity and confidence and above); OSV-Scanner on `tools/`. Any finding
  fails, except those accepted in `tools/osv-scanner.toml`, each with a reason and an expiry
  date after which it fails again. Today that is six advisories in `mcp` and `wcmatch`, which
  semgrep 1.189.0 (the newest release) pins; the file explains why neither is reachable.
- **Workflow lint**: `actionlint` (with shellcheck), `zizmor` (offline, every severity) and
  shellcheck on `tools/scanners/*.sh`.
  The one suppressed zizmor finding is `dangerous-triggers` on the auto-merge workflow, with
  the reason in the file.

## CodeQL

`security-extended` queries for Python (the tooling and every submission's Python) and for
the workflows (`actions`). On a pull request the SARIF results gate through
`community.cli sarif-gate`: any result of level `error` or with a security severity of 4.0
or more fails. Upload happens on `main` and weekly; a pull request from a fork has no token
that could upload.

## Auto-merge

`tools/community/automerge.py`. A pull request is merged when it is open, not a draft,
targets `main`, changes only the author's own paths (so never a workflow, a tool, a document,
`revoked.json` or another account's folder), the author's id equals the recorded
`github_id`, and every required check succeeded on the head commit as described above. It is
merged by squash with `sha` set to that head commit, so a later push makes the merge fail.
The job installs nothing and checks out only `main`.

## Publish

`tools/community/publish.py`. For each extension on `main`:

1. The newest first-parent commit of `main` that touched the folder must be at least 72
   hours old by its **committer** date. GitHub sets the committer date when it squash-merges;
   an author date is whatever the submitter's git said (`git commit --date`), so it is never
   used. Following first parents only keeps the commits of any merged side branch, whose
   dates their author chose, out of the calculation.
2. The folder must pass every validator again, the name must not be taken by an earlier
   listing, and the publisher must be under the listing cap.
3. Nothing revoked (extension, version, or publisher) is published.
4. Data bundles are packed from an allow-listed copy of the folder and signed with the
   community key. The key goes from the environment straight to teax's `pack` in memory: it
   is removed from the process environment first and never written to disk or passed to a
   subprocess (stronger than the temporary key file the design asked for). The fresh bundle
   is verified before it is written.
5. Author-signed bundles are copied byte for byte after the validators re-verified them.
6. A bundle file on `dist` is never rewritten. For an author-signed bundle, different bytes
   under the same name skip that extension. A data bundle is not byte-reproducible (zip timestamps),
   so a rebuild is compared by its signed `files` map instead: different content under the
   same version skips that extension. Otherwise the existing file is kept as is.
7. When the newest version cannot be published yet, the entry already in the previous index
   is kept (its bundle is on `dist`), unless it is revoked.

Without `COMMUNITY_SIGNING_KEY` the run publishes author-signed entries and the revocation
lists, keeps data entries whose bundles are already on `dist`, and prints a notice for every
data bundle it did not build.

**Failures.** One extension that cannot be built (a bundle that does not verify, an immutable
file with new bytes, any exception while checking or building it) is skipped: it is listed
as a warning and in the run summary, keeps its previous entry if it has one, and every other
extension still publishes. A failure outside one extension (an invalid `revoked.json`, a
secret that does not match `tools/community-public-key.txt`, unreadable git history, an
index entry whose bundle is not on disk with the recorded hash and size) fails the run:
`index.json` is not written, the command exits non-zero, and the push step, which has no
`if:` override, does not run. Every file is written to a temporary file in the same folder
and moved into place with `os.replace`, bundles first and `index.json` (which carries the
revocation lists) last. The push step also does nothing when the publisher reports that the
index did not change (`--changed-flag`).

## Known gaps

- **Not pinned.** ClamAV is Ubuntu's package and its signature database is downloaded fresh
  on every run (`TODO(owner)` in `validate.yml`). The Scorecard job uses the scorecard CLI
  built with `go install` at a pinned version instead of `ossf/scorecard-action`, which has
  no pinned SHA available yet (`TODO(owner)` in `scorecard.yml`). The Go toolchain is the
  runner's own (the tools it builds are pinned and checked against Go's checksum database).
  Dependabot does not watch the Go-installed tools.
- **Heuristics, not proof.** The obfuscation and minified-code thresholds, the Semgrep rules
  and the Bandit tests reduce accidents and catch the obvious; they do not prove that code is
  safe. An author-signed extension can do whatever the SDK and its operator allow once its
  key is trusted.
- **Revocations are advisory on instances.** Turbo EA removes a revoked listing from the
  catalogue, refuses installs and updates, and flags an installed copy, but never disables
  or uninstalls it by itself.
- **Community key rotation needs a core release.** Instances on an older core keep trusting
  a retired community key until they upgrade.
