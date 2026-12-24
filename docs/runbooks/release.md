# Cutting a release

Development happens on the maintainer's GitLab (`origin` in a workstation's
clone); GitHub (`github`) keeps the public source, the releases and the images.
A release is made on GitLab and then pushed to GitHub, where
[`release.yml`](../../.github/workflows/release.yml) builds the amd64 and arm64
images, pushes them to GHCR and creates the GitHub Release from the CHANGELOG
section for the tag ([ADR-008](../adr/ADR-008-dev-tooling-cicd.md), amendment of
2026-12-16).

Versions come from the tag (hatch-vcs): nothing in the code is edited by hand.

## 1. The release merge request (GitLab)

On a branch `chore/release-X.Y.Z`, one signed commit:

- `CHANGELOG.md`: `[Unreleased]` becomes `[X.Y.Z]` with a short prose summary
  above its entries (the GitHub Release shows it), a fresh empty `[Unreleased]`
  above it, and the compare links at the bottom updated
  (`[X.Y.Z]: https://github.com/astrocyte-project/astrocyte/compare/vA.B.C...vX.Y.Z`).
- `deploy/coach/.env.example`: both image pins move to `X.Y.Z` (a test holds them to
  the changelog's newest release).

Title `chore(release): X.Y.Z`, labels from `pm mr-labels`. It merges like any
other merge request: green pipeline, the very commit fast-forwarded.

## 2. The tag

On a workstation, once the merge request is on `main` and `main`'s pipeline is
green:

```bash
git fetch origin && git switch main && git merge --ff-only origin/main
git log -1 --format='%h %G? %s'          # the release commit, G (good signature)
git tag -s vX.Y.Z -m "astrocyte X.Y.Z"   # signed, annotated
git tag -v vX.Y.Z
git push origin vX.Y.Z                   # GitLab keeps the tag too
```

## 3. Publish to GitHub

A clone made from GitLab has no `github` remote; add it once:
`git remote add github git@github.com:astrocyte-project/astrocyte.git`.

```bash
git fetch github
git merge-base --is-ancestor github/main main && echo "fast-forward: ok"
git push github main                     # GitHub's main catches up with GitLab's
git push github vX.Y.Z                   # starts release.yml
gh run watch --repo astrocyte-project/astrocyte \
  "$(gh run list --repo astrocyte-project/astrocyte --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```

- **`main` first, then the tag.** The push of `main` also runs `ci.yml` on
  GitHub's runners: a second check of what GitLab's pipeline passed.
- **The push is a fast-forward, always.** GitHub's ruleset lets a repository
  admin push `main` directly (no pull request), and nothing else ever lands on
  GitHub's `main`. If the ancestor check fails, something was committed on
  GitHub: stop and bring it across to GitLab first. **Never force-push**
  GitHub's `main`; the admin bypass would allow it.
- A pull request opened on GitHub is never merged there: its change is brought
  across to GitLab by hand, and the pull request closed with a note.

When the workflow is green, check:

- the GitHub Release `vX.Y.Z` exists, with the CHANGELOG section as its notes;
- `ghcr.io/astrocyte-project/astrocyte:X.Y.Z` and `astrocyte-caddy:X.Y.Z` each
  list `linux/amd64` and `linux/arm64`
  (`docker buildx imagetools inspect ghcr.io/astrocyte-project/astrocyte:X.Y.Z`).

## 4. Deploy

The coach installs a release from GitHub at its tag and runs the GHCR images:
the version is pinned in the deployment's own configuration (for the reference
coach, `astrocyte_node_version` in the maintainer's infrastructure repository),
and applying it is that repository's step. See
[coach-node-provisioning.md](coach-node-provisioning.md) for the node itself.
