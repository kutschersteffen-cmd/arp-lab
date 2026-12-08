# StewardIQ slice 2: four-eyes approval rules in `arp/domains/stewardiq/rbac.py`

Date: 2026-11-28
Slug: stewardiq-four-eyes-rbac-design
Parent: [`2026-11-28-stewardiq-slicing-design.md`](2026-11-28-stewardiq-slicing-design.md) (slice 2 of 13)
Risk: this spec PR is `risk:low` (one docs file). The slice 2 PR it describes is `risk:high` (permissions).

Status: draft, waiting for the owner's approval.

## Summary

Slice 2 adds one small domain module, `backend/arp/domains/stewardiq/rbac.py`, that decides whether a person may
approve something another person wrote: the approver must be a human (not `model`, not blank), hold the `approver`
role, and differ from every author. It wires the module into the one outreach approval route,
`POST /api/stewardship/drafts/{draft_id}/approve`; policy activation keeps its own check (AC-24). Later slices (6 Selection
Workbench, 7 War-Room, 10a/10b Reporting) call the same module for selection ratification, VOICE L3+ validation and
report ratification; slice 1's CHECKs are the database's backstop for the same rules.

Source: PR #63's `backend/arp/stewardship/rbac.py` and `backend/arp/api/stewardship_rbac.py` (`d179f8d`), without
the tier and escalation parts (`requires_four_eyes_for_selection` used `tier == "bilateral"` and
`escalation_step >= 2`) and without its `HTTPException` import in the domain module.

## Why

- On `main`, any `analyst` can approve outreach as long as they did not write it, and a violation answers `422`
  like a typo would. Approving outreach is a permission decision: it should need the `approver` role and answer
  `403`.
- #63 spreads the same check over five routers with slightly different messages. One module with fixed messages
  gives every later slice the same behaviour, and one place to test it.
- Rule R1 ("the model never approves") is already enforced for the users file (`user id 'model' is reserved`) but
  not for the dev sign-in, where `ARP_DEV_USER=model` signs local same-site callers in as `model` with role
  `approver`.

## Goals

- G1: `rbac.py` exists under `arp/domains/stewardiq/`, is exported through `public.py`, imports nothing from
  `fastapi` or `arp.api`, and its three functions behave as D2 says (AC-1 to AC-10, AC-25).
- G2: Outreach approval answers `403` with the exact messages of D3, in the order of D4 (AC-11 to AC-17).
- G3: What works today keeps working: a second approver still approves, the existing `422`s stay, the draft
  store's own four-eyes check stays, nothing else changes (AC-18 to AC-24).

Anti-goals: tier- or escalation-based four-eyes (`requires_four_eyes_for_selection` is not ported); changing the
policy activation route (`POST /api/stewardship/policies/{id}/activate`, Policy Studio, removed feature: parent
rule 5); changing `current_user`, the users file or OIDC; any frontend change.

## Decisions

**D1. Placement.** `backend/arp/domains/stewardiq/rbac.py` holds pure functions and one exception class; it imports
only the standard library and `arp.core.auth` (`ROLE_RANK`). `public.py` adds `ApprovalRefused`,
`normalize_actor_id` and `check_approval` to its imports and `__all__`. The HTTP mapping (`ApprovalRefused` → `403`)
lives in `backend/arp/api/routers/stewardship.py`, the router that owns the route.

**D2. The module's interface.**

```python
class ApprovalRefused(Exception):
    """Raised with one of the D3 messages as its only argument."""

def normalize_actor_id(raw: str | None) -> str:
    """strip() + lower(); raises ApprovalRefused(MSG_BLANK) for "" / None / whitespace,
    ApprovalRefused(MSG_MODEL) for "model" in any case or padding."""

def check_approval(*, authors: Iterable[str], approver_id: str, approver_role: str, action: str) -> str:
    """Returns the approver's normalized id, or raises ApprovalRefused. Checks in D4 order."""
```

"Whitespace" is what `str.strip()` removes. `authors` that normalize to blank are ignored; an author named `model`
is ignored too (the check is about the approver). `approver_role` is ranked with `arp.core.auth.ROLE_RANK`; an
unknown role ranks below `viewer`.

**D3. Messages.** `{action}` is the `action` argument; the drafts route passes `outreach approval`.

| Constant | Text |
|---|---|
| `MSG_BLANK` | `Approval needs a signed-in person` |
| `MSG_MODEL` | `Rule R1: the reserved actor 'model' cannot approve` |
| `MSG_ROLE` | `Requires role 'approver' for {action}` |
| `MSG_SAME` | `Four-eyes rule: {action} needs an approver who is not an author` |

**D4. Order of checks.** In `check_approval`: (1) blank approver → `MSG_BLANK`; (2) `model` → `MSG_MODEL`; (3) role
below `approver` → `MSG_ROLE`; (4) normalized approver equals a normalized author → `MSG_SAME`.

For the drafts route, in this order:

0. Unchanged, before the route body runs: no or unknown token → `401` (`current_user`); then a role below `analyst`
   → `403`, `detail` = `Requires role 'analyst' or higher` (the router's `authorize` dependency in `main.py`).
1. `approve_draft` calls `_drafts(streams).get(draft_id)`; a `KeyError` gives `404 Unknown draft`, as today.
2. It calls `check_approval(authors=..., approver_id=principal.user_id, approver_role=principal.role,
   action="outreach approval")`, where the authors are the `by` field of every `history` entry of that dict whose
   `action` is `created` or `edited`. `ApprovalRefused` gives `403` with the exception's message as `detail`.
3. It calls `drafting.approve(_drafts(streams), draft_id, principal.user_id, body.note)` as today, which reads the
   draft again. `drafting.approve` gets `principal.user_id` unchanged; the normalized id from `check_approval` is
   only compared, never stored. Its `422`s (not a draft, style flags without a note) come after the `403`s.

The route's decorator gets `responses={403: {"description": "Not allowed to approve"}}`.

**D5. `drafting.approve` keeps its own four-eyes `ValueError`.** It becomes unreachable through the route but
stays, so the domain function stays safe when called directly, and `backend/tests/test_stewardship_drafting.py`
stays unchanged.

**D6. Dev sign-in as `model`.** Not changed in `current_user`. With `ARP_DEV_USER=model`, approval answers `403`
`MSG_MODEL` through D4 step 2. Other routes are out of scope (Non-goals).

## Files the slice 2 PR touches

- `backend/arp/domains/stewardiq/rbac.py` (new), `backend/arp/domains/stewardiq/public.py` (exports).
- `backend/arp/api/routers/stewardship.py`: `approve_draft` per D4, including its `responses`.
- `frontend/src/api/openapi.json` and `frontend/src/api/schema.gen.ts`, regenerated (the `403` response only).
- `backend/tests/test_stewardiq_rbac.py` (new): this spec's `unit` rows.
- No existing test changes.

## Acceptance

"Stack" is the app after `bash backend/scripts/e2e_stack.sh up` (`ARP_AUTH_MODE` unset, so `dev`, `dev_user` `dev`),
driven over HTTP from the same machine. "Users file" means `config/users.json` (repo root) holds exactly:

```json
{"users": [
  {"token": "tok-ana", "user_id": "ana", "name": "Ana", "role": "analyst"},
  {"token": "tok-bo",  "user_id": "bo",  "name": "Bo",  "role": "approver"},
  {"token": "tok-cy",  "user_id": "cy",  "name": "Cy",  "role": "approver"},
  {"token": "tok-dee", "user_id": "Dee", "name": "Dee", "role": "approver"},
  {"token": "tok-vi",  "user_id": "vi",  "name": "Vi",  "role": "viewer"}
]}
```

Afterwards the file is restored: written back with its earlier content, or deleted if it did not exist before. A
request "as X" sends `Origin: http://holdout.invalid` and `Authorization: Bearer tok-<x>` (X's token above), which
makes the dev sign-in step aside. "A draft by X" is created with `POST /api/stewardship/drafts` as X, for an
engagement issue created as X with `POST /api/engagement/records` `{"company_id":"<fresh id>","name":"S2"}` and
`POST /api/engagement/records/<id>/issues?name=S2` `{"theme":"climate_mitigation"}`, with the text
`"Dear Chair, please publish your transition plan."` (no blocklisted phrase) unless the row says otherwise.
"Approve as X" is `POST /api/stewardship/drafts/{draft_id}/approve` `{"note":""}` as X. A `403` row's Then names
the exact `detail`. Unit rows with a shell command (AC-1, AC-2, AC-17, AC-23, AC-25) run from the repo root; the
Python-call rows (AC-3 to AC-10, AC-16) run as pytest from `backend/`.

AC-2's command:

```bash
cd backend && python3 -c "
import ast, sys
tree = ast.parse(open('arp/domains/stewardiq/rbac.py').read())
mods = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
mods += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
bad = [m for m in mods if m == 'fastapi' or m.startswith('fastapi.') or m == 'arp.api' or m.startswith('arp.api.')]
sys.exit(1 if bad else 0)"
```

| ID | Given | When | Then (observable, exact) | Checked by |
|---|---|---|---|---|
| AC-1 | Slice 2 PR head | `cd backend && python3 -c "from arp.domains.stewardiq.public import ApprovalRefused, normalize_actor_id, check_approval"` | Exit 0 | unit |
| AC-2 | Slice 2 PR head | the AC-2 command above (every import in `rbac.py`, at any depth) | Exit 0 (no import of `fastapi` or `arp.api`) | unit |
| AC-3 | — | `normalize_actor_id("  Ana ")` | Returns `"ana"` | unit |
| AC-4 | — | `normalize_actor_id(x)` for `x` in `None`, `""`, `" \t"` | Each raises `ApprovalRefused("Approval needs a signed-in person")` | unit |
| AC-5 | — | `normalize_actor_id(x)` for `x` in `"model"`, `" MODEL "` | Each raises `ApprovalRefused("Rule R1: the reserved actor 'model' cannot approve")` | unit |
| AC-6 | — | `check_approval(authors=["ana"], approver_id=" Bo ", approver_role="approver", action="x")` | Returns `"bo"` | unit |
| AC-7 | — | `check_approval(authors=["ana"], approver_id="bo", approver_role=r, action="outreach approval")` for `r` in `"viewer"`, `"analyst"`, `"nobody"` | Each raises `ApprovalRefused("Requires role 'approver' for outreach approval")` | unit |
| AC-8 | — | `check_approval(authors=["Ana", "bo "], approver_id="BO", approver_role="approver", action="outreach approval")` | Raises `ApprovalRefused("Four-eyes rule: outreach approval needs an approver who is not an author")` | unit |
| AC-9 | — | `check_approval(authors=["ana"], approver_id="model", approver_role="viewer", action="x")` | Raises `ApprovalRefused("Rule R1: the reserved actor 'model' cannot approve")` (step 2 before step 3) | unit |
| AC-10 | — | `check_approval(authors=["", "model"], approver_id="bo", approver_role="approver", action="x")` | Returns `"bo"` (blank and `model` authors are ignored) | unit |
| AC-11 | Stack, users file; a draft by `ana` | approve as `vi` | `403`, `detail` = `Requires role 'analyst' or higher` (the router's `authorize`, unchanged) | holdout |
| AC-12 | Stack, users file; a draft by `ana` | approve as `ana` | `403`, `detail` = `Requires role 'approver' for outreach approval` (role is checked before four-eyes) | holdout |
| AC-13 | Stack, users file; a draft by `bo` | approve as `bo` | `403`, `detail` = `Four-eyes rule: outreach approval needs an approver who is not an author` | holdout |
| AC-14 | Stack, users file; a draft by `ana`, then `PUT /api/stewardship/drafts/{id}` `{"text":"Dear Chair, please publish a dated plan."}` as `cy` (passes `authorize` as approver) | approve as `cy` | `403`, the four-eyes `detail` of AC-13 (an editor counts as an author) | holdout |
| AC-15 | Stack, users file | `POST /api/stewardship/drafts/drf_doesnotexist/approve` `{"note":""}` as `ana` | `404`, `detail` = `Unknown draft` (404 comes before the role `403`) | holdout |
| AC-16 | Environment `ARP_AUTH_MODE=dev`, `ARP_DEV_USER=model`, `ARP_STEWARDSHIP_STREAMS_DIR=<tmp>`, then `get_settings.cache_clear()`; `TestClient(arp.api.main.app, client=("127.0.0.1", 5000))`; a draft written with `drafting.DraftStore(<tmp>).save({"draft_id": "drf_s2", "status": "draft", "style_flags": [], "created_at": "2026-11-28T00:00:00+00:00", "history": [{"at": "2026-11-28T00:00:00+00:00", "by": "ana", "action": "created"}]})` | `POST /api/stewardship/drafts/drf_s2/approve` `{"note":""}`, no `Authorization`, no `Origin` | `403`, `detail` = `Rule R1: the reserved actor 'model' cannot approve` | unit |
| AC-17 | Slice 2 PR head | `cd backend && python scripts/export_openapi.py`, then parse `frontend/src/api/openapi.json` (repo root) as JSON | It equals the merge base's `frontend/src/api/openapi.json` (parsed) once `paths["/api/stewardship/drafts/{draft_id}/approve"]["post"]["responses"]["403"]` is removed; that `responses` has exactly the keys `200`, `403`, `422`, and `403` is `{"description": "Not allowed to approve"}` | unit |
| AC-18 | Stack, users file; a draft by `ana` | approve as `bo` | `200`; body `status` = `approved`, `approved_by` = `bo` | holdout |
| AC-19 | Stack, users file; a draft by `ana` | approve as `Dee` | `200`; body `approved_by` = `Dee` and the last `history` entry has `by` = `Dee` (the stored id is not lowercased) | holdout |
| AC-20 | Stack, users file; a draft by `ana`, then approve as `bo` (`200`) | approve as `cy` | `422`, `detail` = `Only a draft can be approved (this one is approved)` | holdout |
| AC-21 | Stack, users file; a draft by `ana` with the text `"Dear Chair, please publish a Paris-aligned transition plan."` | approve as `bo` | `422`, `detail` = `1 style flags are open: rewrite, or approve with a note saying why they stay` | holdout |
| AC-22 | Stack, users file; a draft by `ana` | `POST /api/stewardship/drafts/{draft_id}/approve` `{"note":""}` with no `Origin` and no `Authorization` header (dev sign-in as `dev`, role `approver`) | `200`, `approved_by` = `dev` | holdout |
| AC-23 | Slice 2 PR head | `git diff --stat origin/main...HEAD -- backend/tests backend/arp/stewardship backend/arp/api/auth.py backend/arp/core frontend/src ':!backend/tests/test_stewardiq_rbac.py' ':!frontend/src/api/openapi.json' ':!frontend/src/api/schema.gen.ts'` | Prints nothing | unit |
| AC-24 | Stack, users file; `GET /api/stewardship/policies/phrase_blocklist` as `bo`, then `POST /api/stewardship/policies/phrase_blocklist/versions` `{"content": <that response's active content>, "note": "S2"}` as `bo`; `<v>` is that response's `version` | `POST /api/stewardship/policies/phrase_blocklist/activate` `{"version": <v>}` as `bo` | `422`, `detail` = `Four-eyes rule: a version must be activated by someone other than the person who saved it` (unchanged) | holdout |
| AC-25 | Slice 2 PR head | `cd backend && python3 -c "import arp.domains.stewardiq.rbac as r, sys; src = open(r.__file__).read().lower(); sys.exit(1 if hasattr(r, 'requires_four_eyes_for_selection') or 'tier' in src or 'escalation' in src else 0)"` | Exit 0 (no tier- or escalation-based logic is ported) | unit |

The saved but inactive version from AC-24 stays in the stack's store; the active version does not change.

Must not change: the router's `401`/`403` before the route (AC-11); second-approver success and the stored id
(AC-18, AC-19); the draft route's `422`s (AC-20, AC-21); dev sign-in approval (AC-22); `drafting`, `auth`, tests and
frontend (AC-23); policy activation (AC-24); every other route (AC-17). The parent spec's AC-1 to AC-14 apply to
this PR too.

## Non-goals

- Four-eyes for selection ratification, VOICE validation, lifecycle events or report runs: those routes arrive in
  slices 6, 7, 10a and 10b, which call `check_approval`.
- Tier- or escalation-based "is four-eyes required" logic (#63's `requires_four_eyes_for_selection`).
- Rejecting `model` at sign-in (`current_user`), OIDC, or a new role such as `internal_audit`.
- Disabling the Approve button for non-approvers in `frontend/src/pages/steward/drafting.tsx`; the page already
  shows the route's error text.
- Changing `POST /api/stewardship/policies/{id}/activate` or `drafts/{id}/sent`.
