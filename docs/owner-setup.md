# Owner setup

What the repository owner configures on GitHub, once, before the library takes submissions.
None of it is done by the workflows; until it is done, the automation is not safe to rely on.

## 1. Before making the repository public

1. **Generate the community signing key** on a trusted machine, with Turbo EA's `teax`:

   ```bash
   python tools/teax.py keygen
   ```

   It prints `TEAX_PRIVATE_KEY` and `TEAX_PUBLIC_KEY` (base64, raw Ed25519).
   - Put `TEAX_PUBLIC_KEY` on the first non-comment line of
     `tools/community-public-key.txt` (through a pull request).
   - Give the same public key to Turbo EA's `DEFAULT_COMMUNITY_PUBLIC_KEYS`
     (`backend/app/core/extension_signing.py` in core) under key id `community-1`. Instances
     trust data bundles only once they run a core release that carries it.
   - Keep the private key offline as well as in the secret below; nothing in this repository
     can recover it.
2. **Create the environment `publish`** (Settings → Environments):
   - Deployment branches and tags: **Selected branches**, only `main`.
   - Environment secret `COMMUNITY_SIGNING_KEY` = `TEAX_PRIVATE_KEY`.
   - No required reviewers (the job runs every hour); do not allow administrators to bypass
     the branch rule.
   - Never add this secret at repository or organisation level.
3. **Actions** (Settings → Actions → General):
   - Actions permissions: **Allow owner, and select non-owner, actions and reusable workflows**,
     with "Require actions to be pinned to a full-length commit SHA" on, and allow exactly:
     `actions/checkout@*`, `actions/setup-python@*`, `github/codeql-action/*`.
   - Fork pull request workflows from outside collaborators: **Require approval for
     first-time contributors who are new to GitHub**.
   - Workflow permissions: **Read repository contents and packages permissions**;
     "Allow GitHub Actions to create and approve pull requests" **off**.
   - Fork pull request workflows in private repositories: leave off.
4. **Code security** (Settings → Advanced Security):
   - Secret scanning **on**, push protection **on**.
   - Private vulnerability reporting **on** (the issue form and `SECURITY.md` link to it).
   - Dependabot alerts and security updates **on**.
   - CodeQL: **default setup off**. `codeql.yml` is the advanced setup; with both on, the
     uploads conflict.
5. **Make the repository public** (Settings → General → Danger zone). Submissions need forks,
   and the index is read from the public `dist` branch.
6. **Labels**: create a label `report` (the issue form applies it).
7. **Collaborators**: nobody but the owner has write access. The ruleset below has no
   required review, so anybody with write access could merge to `main` by hand.

## 2. Ruleset on `main`

Settings → Rules → Rulesets → New branch ruleset, **Active**, target: the default branch.
Bypass list: empty (the owner too goes through pull requests; the owner may add themself as
"bypass: pull requests only" only for emergency revocations — see §4).

- Restrict deletions: **on**.
- Block force pushes: **on**.
- Require linear history: **on**.
- Require a pull request before merging: **on**, required approvals **0**, allowed merge
  methods: **Squash** only. (Also untick merge commits and rebase merging under Settings →
  General → Pull Requests, and turn off "Allow auto-merge" there; the bot merges by itself.)
- Require status checks to pass: **on**, "Require branches to be up to date" **off**,
  source **GitHub Actions** for each, exactly these names:

  ```
  Submission rules
  Submission scanners
  Tests and lint
  Secret scan
  Dependency audit
  Workflow lint
  CodeQL (python)
  CodeQL (actions)
  ```

  The auto-merge job requires the same list itself (`REQUIRED_CHECKS` in
  `tools/community/limits.py`); change both together.
- Do not enable "Require deployments to succeed" or code scanning merge protection: the
  CodeQL jobs already gate pull requests through their SARIF results.

## 3. Ruleset on `dist`

A second branch ruleset, target `dist` (create it after the first publish run, or include it
by name): restrict deletions **on**, block force pushes **on**, bypass list empty. The
publisher only ever adds commits, so it never needs either. Turbo EA instances read the index
from `https://raw.githubusercontent.com/vincentmakes/turbo-ea-community-extensions/dist/index.json`.

## 4. Revoking and blocking

- **Revoke a version or a whole extension**: add an entry to `revoked.json` in a pull
  request and merge it (the owner merges it; it is never eligible for auto-merge). A push to
  `main` that touches `revoked.json` starts the publisher at once; the index drops the
  entries and lists the key in `revoked`. On each instance that reads the index:
  the entry leaves the catalogue, installing and updating it are refused, an installed
  copy is flagged on the Installed tab with the reason, and administrators get one
  notification from the daily check. Turbo EA never disables, uninstalls or quarantines an
  extension because of a revocation (a hostile list must not be able to switch extensions
  off): the operator decides whether to disable or uninstall it.

  ```json
  {
    "extensions": [
      {"key": "community-alice--cloud-principles", "versions": ["1.2.0"],
       "reason": "Contains a link farm in row descriptions.",
       "revoked_at": "2026-12-14T10:00:00Z"},
      {"key": "local-bob--hello", "versions": null, "reason": "Malware.",
       "revoked_at": "2026-12-14T10:00:00Z"}
    ],
    "publishers": [
      {"publisher": "mallory", "reason": "Spam.", "revoked_at": "2026-12-14T10:00:00Z"}
    ]
  }
  ```

  `"versions": null` revokes every version. Every field is required; an invalid file stops
  the publisher and every submission until it is fixed (fail closed). The bundle files stay
  on `dist` (they are never rewritten); only the index stops pointing to them.
- **Block a publisher**: add them to `publishers` (this removes every listing of theirs from
  the index and refuses their submissions; the extension folders keep the recorded
  `github_id`, so a new account under that login cannot update them either) and block the
  account (Settings → Moderation options → Blocked users) so they cannot open pull requests
  or issues.
- **Compromised community key**: generate a new key (§1.1) with a new key id. Core has no
  revocation list for key ids; the fix is a core release whose `DEFAULT_COMMUNITY_PUBLIC_KEYS`
  drops the old key id and adds the new one. An instance on that release refuses bundles
  signed with the old key at install and, at its next boot, marks packs already installed
  with it as failed (their files and data are kept) until a re-signed version is installed.
  **Instances on older core releases keep trusting the old key until they upgrade**; nothing
  in this repository can change that. Then replace the secret and
  `tools/community-public-key.txt`, and bump every data extension's version so the next run
  re-signs them under new file names (published files are never rewritten).
- **A bad merge you need to undo quickly**: revoke first (above), then revert in a pull
  request. Never rewrite `main` or `dist`.

## 5. Checking it

- Open a test pull request from a second account that changes a workflow: Submission rules
  must fail and the auto-merge job must report it as not eligible.
- Run "Publish index" by hand once the key is in place: the summary must not show the
  "skipped data bundles" notice.
- Scorecard runs weekly and does not gate; read its results under Security → Code scanning.
