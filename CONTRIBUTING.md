# Submitting an extension

A submission is a pull request that changes only two things:

- `extensions/<your login>/<name>/` — your extension's folder;
- `publishers/<your login>.json` — your publisher record.

`<your login>` is your GitHub login in lower case. If every check passes, the pull request is
merged automatically, without waiting for anyone. Anything else (a fix to these documents, a
change to the tools) is welcome too, but it is not a submission: the owner reviews and merges
it by hand.

Want anything beyond what a data extension may hold (code, grants, calculations, surveys, a
logo)? Publish it **author-signed**: instances install it once their operator trusts your key.

## Before you start

- Your GitHub account must be at least 30 days old.
- You need Python 3.11 or later and the `cryptography` package for `teax`, Turbo EA's
  extension tool. A copy is in this repository: `tools/teax.py`.
- Every extension carries its own `LICENSE` file. By submitting, you confirm that you have
  the right to share everything in the folder under that licence. Choose any licence you
  like; for data, CC BY 4.0 and CC0 are common, for code MIT and Apache-2.0.

## Your publisher record

The first submission creates `publishers/<your login>.json`:

```json
{
  "github_id": 1234567,
  "login": "alice",
  "key": null
}
```

- `github_id` is your account's numeric id (`https://api.github.com/users/<login>` shows it as
  `id`). It is recorded for good: from then on, only the account with that id can change
  anything under `extensions/<your login>/`. If you rename your account, or someone
  registers your old login, the new owner of the login cannot touch your extensions.
- `login` is your login in lower case and equals the file name.
- `key` is your public signing key for author-signed extensions, or `null` if you only
  publish data extensions. Setting it for the first time (from `null`) is an ordinary
  submission and is merged automatically. `github_id` and `login` can only be changed by the
  owner.

### Rotating your key

Replacing a key that is already recorded is **never merged automatically**: the owner
reviews a rotation by hand, because a stolen GitHub account must not be able to swap in its
own key. The checks pass and leave a note; the pull request then waits for the owner. Ship
the rotation in its own pull request, with every extension re-signed under the new key.
After the merge, instances whose operator pinned your old key see a key mismatch for your
new versions until that operator updates the key they trust; tell them in your changelog.

## A data extension, step by step

1. Fork this repository and create a branch.
2. Create `extensions/<your login>/<name>/`. `<name>` is lower-case letters, digits and single
   hyphens, for example `iso27001-controls`. The whole key
   `community-<your login>--<name>` must be at most 64 characters.
3. Put these files in it (a complete example is in
   [`tests/fixtures/data-example/`](tests/fixtures/data-example/)):

   ```
   extension.json          the manifest
   content/*.json          the data (one or more files)
   CHANGELOG.md            with a "## [<version>]" entry
   LICENSE                 non-empty
   README.md               optional
   ```

   `extension.json`:

   ```json
   {
     "key": "community-alice--cloud-principles",
     "name": "Cloud architecture principles",
     "version": "1.0.0",
     "description": "Five architecture principles for cloud workloads, each with a rationale and its implications.",
     "core": { "min": "2.244.0" },
     "capabilities": ["content"],
     "content": ["content/principles.json"]
   }
   ```

   A content file maps Turbo EA's workspace sheet names to rows, in the shape Turbo EA's
   workspace export produces. Build the content on a test instance, export the workspace and
   copy the sheets you need. Allowed sheets: `CardTypeCategories`, `CardTypes`,
   `RelationTypes`, `StakeholderRoles`, `Principles`, `ComplianceRegs`, `ResourceTypes`,
   `TagGroups`, `Tags`, `Cards`, `CardTags`, `Relations`. `Relations` and `CardTags` may only
   point at cards the same pack ships, and `Tags` only at tag groups it ships. Extra card
   fields go in the manifest's `metamodel.field_sections`, with built-in field types only.
4. Check it: `python tools/teax.py lint extensions/<your login>/<name>`.
5. Add `publishers/<your login>.json` (first submission only).
6. Open the pull request against `main`. The checks report every problem at once in the
   job summary of **Submission rules**.
7. When all checks are green, the pull request is merged. 72 hours after the merge, the
   publishing job signs the bundle and lists it.

## An author-signed extension, step by step

1. Create a signing key once and keep the private half off GitHub:

   ```bash
   python tools/teax.py keygen
   ```

   Put the printed `TEAX_PUBLIC_KEY` value in `publishers/<your login>.json` as `key`.
2. Create `extensions/<your login>/<name>/` with the key `local-<your login>--<name>`. A
   complete example built from Turbo EA's `local-hello` sample is in
   [`tests/fixtures/code-example/`](tests/fixtures/code-example/), and a connector that uses
   several grants, a stored secret and an outbound API in
   [`tests/fixtures/code-connector/`](tests/fixtures/code-connector/). The authoring guide is
   [Building your own extension](https://github.com/vincentmakes/turbo-ea/blob/main/docs/admin/extension-authoring.md).

   ```
   extension.json
   CHANGELOG.md, LICENSE, README.md (optional), logo (optional, the manifest's "logo")
   backend/            Python source of your package (pyproject.toml + package)
   frontend/           UI source, readable (not minified)
   content/            optional content-pack data (every sheet Turbo EA allows)
   dist/<key>-<version>.teax   the bundle you signed
   ```
3. Build the wheel and the bundle **from exactly the committed files**:

   ```bash
   SRC=extensions/alice/hello
   pip wheel --no-deps -w build-wheels $SRC/backend
   mkdir -p /tmp/stage && cp -R $SRC /tmp/stage/hello && rm -rf /tmp/stage/hello/dist
   mkdir /tmp/stage/hello/wheels && cp build-wheels/*.whl /tmp/stage/hello/wheels/
   python tools/teax.py lint /tmp/stage/hello
   python tools/teax.py pack /tmp/stage/hello --key-file my-signing.key \
     --out $SRC/dist/local-alice--hello-1.0.0.teax
   ```

   Do not commit `wheels/`: the checks read your wheel from the signed bundle and compare
   every `.py` file in it with your committed `backend/` source.
4. Third-party Python packages: ship them as `py3-none-any` wheels in the bundle, pin each
   one with its hash in `backend/requirements.txt` (`name==version --hash=sha256:…`, as
   `pip-compile --generate-hashes` writes it), and use the exact file PyPI publishes. At
   most 20 dependency wheels per bundle. The checks compare every byte with PyPI and run
   OSV-Scanner on the pins; **they do not scan the code inside dependency wheels**: what is
   proven is that each wheel is the file PyPI serves for that pinned version and hash.
5. Open the pull request. When the checks pass it is merged, and the next hourly publishing
   run lists it (the 72-hour wait applies here too). Instances still install it only after
   their operator trusts your key.

A logo is a PNG, JPEG or WebP file (its first bytes must say so). **SVG files are not
accepted** anywhere in a submission, logo included: an SVG is a document that can carry
script. Turbo EA's `local-hello` sample ships an SVG logo; convert it before you submit.

What the checks look at for an author-signed extension is the artefact, never which SDK
features it uses: every grant, the network, secrets, jobs and agent tools are allowed. They
refuse a bundle that does not verify against your key, a bundle that differs from the
committed source, unsafe archives, minified or obfuscated code, imports of Turbo EA internals
other than the SDK, and what the scanners report (secrets, malware, known-vulnerable
dependencies, and genuinely dangerous code such as `eval` of dynamic strings, starting
processes, loading native code, unpickling data, dynamic imports). Semgrep runs in strict
mode: **a file it cannot fully parse fails the job**, whatever it contains, so keep your
source in syntax current Semgrep understands. Bandit scans every Python file, including
under folders such as `__pycache__` or `.tox` that it would normally skip.

## The rules every submission must pass

Ownership

- Only `extensions/<your login>/**` and `publishers/<your login>.json` change; a rename that
  moves files out of someone else's folder counts as touching it.
- Your account id equals the recorded `github_id`; you never change `github_id` or `login`.
- A listing cannot be deleted by a submission (open an issue instead).

Limits

- Account at least 30 days old; personal accounts only (no bots or organisations).
- At most 3 of your pull requests merged in any 7 days.
- One open submission pull request at a time.
- At most 10 listings per publisher.
- A listing name not already used by another listing (compared case-insensitively).

Listing text

- `name`: at most 80 characters of ASCII letters, digits, spaces and `. , : ; ( ) & ' + / ! ? # _ -`.
- `description`: at most 2000 characters; `summary` (if you set one in an author-signed
  manifest; otherwise the first line of the description is used): at most 160.
- No URL, web address, domain name, e-mail address, HTML or markdown link in any of them; no
  control characters; no bidirectional-override or zero-width characters.
- Inside content files and documents, every link is `https://`.

Structure and size

- The key has the right shape for its kind and its name part equals the folder name.
- `teax lint` passes; a data extension also passes Turbo EA's data-only rules.
- A non-empty `LICENSE`; a `CHANGELOG.md` entry `## [<version>]` for the version.
- Data extension: at most 5 MiB in total and 5000 content rows; no `backend/`, `frontend/`
  or `dist/`.
- Author-signed: the bundle is at most 5 MiB; each source or text file at most 512 KiB; at
  most 20 dependency wheels; no SVG files.
- No symbolic links, hidden files, empty folders or executable files.
- No control character in any path, folder name, key or version (a trailing newline
  included).

## Updates

Change the files, raise `version` (any change to a merged extension needs a strictly higher
version: a merged version is never changed), add the `CHANGELOG.md` entry, re-sign the
bundle for an author-signed extension, and open a pull request from the same account. The
previous version stays listed until the new one has waited its 72 hours.

## How a pull request is checked

The checks run on the **merge** of your pull request into the current `main`, with the
validators from `main` (never from your branch). A pull request that does not merge cleanly
fails; update your branch. A passed run is valid for 24 hours, and only until `main` changes
its tools, workflows, scanner rules or `revoked.json`: after that the auto-merge job asks
for a fresh run. To re-run the checks, push a commit or close and reopen the pull request.

## The 72-hour wait

A version is listed only when the last change to its folder on `main` is at least 72 hours
old. The time is the merge commit's committer date, which GitHub sets when it merges; it
gives the owner and other users a window to report and revoke a harmful listing before any
instance can see it. A revocation reaches the index at once (a change to `revoked.json`
starts the publisher); instances then stop offering the listing and flag installed copies,
and their administrators decide whether to disable or uninstall them.
