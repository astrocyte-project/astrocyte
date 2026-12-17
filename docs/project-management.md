# Project Management

Astrocyte's day-to-day development happens on the maintainer's GitLab, and its
planning follows the **GitLab edition** of pm-framework (the maintainer's
project-management framework, `mkzsystems/pm-framework` there): a declarative spec in the repository, reconciled by the
framework's tools. This document is the one place that describes the whole thing:
the kinds of work, labels, milestones, the board, triage, and the sync.

The desired state lives in [`.gitlab/project.yml`](../.gitlab/project.yml). Until
2026-12 the project ran the same model on GitHub (issue types, sub-issues and an
org Project board); [ADR-009](adr/ADR-009-project-management.md) records both.

GitHub keeps the public source and the releases. Issues filed there are welcome
and are moved to GitLab by hand when they lead to work.

## Kinds of work

GitLab Community Edition has no issue types, so the kind of work is a label.
Pick exactly one per issue:

| Label | Use for |
|-------|---------|
| **`epic`** | A large, multi-issue initiative; its children are the issues linked to it |
| **`type:feature`** | A request, idea, or new functionality |
| **`type:task`** | A specific, well-scoped piece of work (incl. docs/chore) |
| **`type:spike`** | A time-boxed investigation that informs follow-on work |
| **`type:bug`** | An unexpected problem or incorrect behavior |

The issue templates in [`.gitlab/issue_templates/`](../.gitlab/issue_templates/)
set the kind with a `/label` line, so filing from a template is enough. The ADR
template files a `type:task` with the `architecture` label.

## Labels

[`.gitlab/project.yml`](../.gitlab/project.yml) is the canonical list.

- **`component:*`**: which part of the codebase (`api`, `cli`, `core`, `agent`,
  `mcp`, `rvc`, `ha`, `web`, `docker`, `ci`, `docs`, `devx`, `rag`, `backup`,
  `network`). This repository's own labels. A merge request gets them at
  creation from the path rules in [`.gitlab/labeler.yml`](../.gitlab/labeler.yml)
  (`pm mr-labels`, below); on issues they're set during triage.
- **`phase-0..3`**: the roadmap phase a piece of work belongs to (thematic).
- **This repository's meta labels**: `architecture` and `rv-deployment` (the RV
  reference-deployment initiative, ADR-010).
- **The group's shared labels** (the `astrocyte-project` group, from the
  framework): the kinds above, `workflow:in-progress`, `effort:XS` … `effort:XL`,
  the RFC workflow, and `backlog`, `needs-triage`, `needs-info`,
  `needs-decision`, `blocked`, `no-changelog` and `release`.

## Milestones

Milestones are **release-versioned**: they answer *when*, while phase labels
answer *what*. They are currently undated.

| Milestone | Roadmap phase | Theme |
|-----------|---------------|-------|
| **v0.2 — Foundation & DX** | phase-0 | Governance, CI, developer experience |
| **v0.3 — RV coach node: telemetry & safe control** | `rv-deployment` | RV-C bridge, HA integration, actuation policy, multi-node deploy ([ADR-010](adr/ADR-010-rv-reference-deployment.md)) |
| **v0.4 — Service entries & sign-in** | phase-1 | One entry per service drives its address, sign-in, tunnels, backup and health check; one sign-in ([ADR-017](adr/ADR-017-sign-in.md)) |
| **v0.5 — Backups proven by restore** | phase-3 | The reference deployment's backups run on Astrocyte, and a restore passes |
| **v0.6 — Ops Agent** | phase-1 | Propose, approve, apply, check, undo; the `aios` CLI and web UI |
| **v0.7 — Unified search** | phase-2 | One question answered from several services |
| **v1.0 — Clean install & polish** | all | Astrocyte on an empty machine, with nothing from the reference deployment |

[ADR-010](adr/ADR-010-rv-reference-deployment.md) made the RV coach the 1.0
reference deployment and added v0.3.
[ADR-016](adr/ADR-016-direction-and-graduation.md) re-ordered everything from
v0.4 on, and says what each milestone waits for. The phase labels kept their
meaning, so their numbers no longer follow the order of work.

## The board

The project board **astrocyte v1** has one column per state:

| Column | An issue is there when |
|--------|------------------------|
| Open (Todo) | it is open and has no `workflow:` label |
| `workflow:in-progress` | someone is working on it |
| Closed (Done) | it is closed |

- **Effort** is an `effort:` label (`XS` … `XL`), set when the issue enters
  active planning.
- **Order** is the cards' manual order: drag on the board, or "Manual" sort in
  the issue list.
- **Target date** is the issue's due date.

## Epics

An epic's children are the issues **linked** to it (Linked items → relates to).
`pm epics` writes each open epic's children into its description as a
checklist, between `<!-- pm:children:start -->` and `<!-- pm:children:end -->`,
and closes an epic whose children are all closed. Run it after a planning
session.

## Triage

Every new issue starts as `needs-triage`. Triaging it means setting:

1. Its **kind** label (`epic` or a `type:` label)
2. A **milestone** (or the `backlog` label if unscheduled)
3. One or more **`component:*`** labels
4. The **phase** label if applicable
5. A link to its **parent epic**, where relevant
6. **`effort:`** once it enters active planning

The per-issue checklist also lives in
[CONTRIBUTING.md](../CONTRIBUTING.md#issue-triage-checklist).

## Merge requests

- The title is a Conventional Commit (`type(scope): summary`), checked by the
  `mr-title` job; the `changelog` job asks for a `CHANGELOG.md` entry unless the
  `no-changelog` label is set. Both come from the framework's `ci/policy.yml`,
  included by [`.gitlab-ci.yml`](../.gitlab-ci.yml).
- Component labels at creation:
  `glab mr create --label "$(uv run <pm-framework>/scripts/gitlab/pm.py mr-labels)" …`
- **One signed commit per merge request.** The project merges by fast-forward
  with squash, and its squash message is the commit's own, so the commit that was
  pushed is the one `main` carries, signature and all. A branch that has fallen
  behind is rebased on a workstation and pushed again (GitLab's Rebase button
  rewrites the commit without its signature).

## Decision records

Significant **architectural** decisions are captured as ADRs in
[`docs/adr/`](adr/), Astrocyte's decision-record format. The way the project is
managed is itself recorded as [ADR-009](adr/ADR-009-project-management.md).

A heavier, public **RFC** process is deferred to post-1.0; until then, ADRs
cover architectural decisions.

## Declarative sync

`.gitlab/project.yml` is the single source of truth for labels, milestones and
the board. The framework's tools reconcile it **non-destructively** (nothing
absent from the spec is deleted). From a checkout of this repository, with a
`glab` session on the GitLab instance (`GITLAB_HOST` set to it):

| Command | What it does |
|---------|--------------|
| `pm sync --project astrocyte-project/astrocyte [--dry-run]` | Labels, milestones and the board from `.gitlab/project.yml` |
| `pm epics --project astrocyte-project/astrocyte [--dry-run]` | Each open epic's children list; closes finished epics |
| `pm mr-labels` | The component labels for the current branch's changes |
| `pm state --project astrocyte-project/astrocyte --issue <n> <state>` | Moves an open issue to a board state |

`pm` is `uv run <pm-framework>/scripts/gitlab/pm.py`. The `astrocyte-project`
group's shared labels are listed in this repository's spec verbatim from the
framework; another repository in the group copies them unchanged.

## Deferred / follow-on work

Under the governance epic (#41):

- **DCO sign-off** on commits (#42).
- **REUSE/SPDX** license headers (#43).
- A formal **RFC process**, post-1.0 (#44).
- Board automation (#57): written for GitHub's board; on GitLab the board's
  columns are labels and needs no automation, so it is to be closed or reworded.
