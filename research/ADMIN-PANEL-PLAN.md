# Admin panel: plan for review

Status: proposal. Nothing here is built. Written 2026-12-13.
Builds on [`VIDEO-PIPELINE-PLAN.md`](VIDEO-PIPELINE-PLAN.md) (jobs, quotas, retention) and
[`DB-understadning.md`](DB-understadning.md) (schema rules).

## 1. Goal

One private page, `/admin`, where the owner can:

1. see **every user** with their plan and **this month's quota usage** (used / limit / remaining);
2. see **all activity**: jobs created, started, succeeded, failed, cancelled, videos saved and removed;
3. check **system health**: queue depth, stuck jobs, leftover storage, retention backlog;
4. prove the **free plan** limits work on production (section 8);
5. **move people from the waiting list to real users** (approve them), so you and your friends can test (section 5a).

Version 1 is **read-only except for one write action: approve / suspend access** (section 5a). Every other
write (change plan, cancel a job, add quota) comes later, each audited, because a read-only panel cannot
damage production data and a write panel can. Approve/suspend is safe to ship early: it only flips one access flag,
it is reversible, and every use is logged.

## 2. What must be true first (honest prerequisites)

- **Migration `0002` must be on `main`.** The panel reads `edit_jobs.stage`, `attempt_count` and so on. I could not
  check production from this session (the read was blocked), so please confirm it was applied, or approve me running
  `0002` on `main`.
- **Testing the free plan end to end needs more than the panel.** Today a job can be created, uploaded and queued,
  but nothing processes it and there is no upload page. The panel will show quota and activity for real
  users, but producing "5 successful jobs" needs the worker and the upload UI (Pipeline phase 2). Until then, the panel
  proves quota only through jobs that sit `queued`, and those also count toward the limit (in-flight jobs are
  reserved). See section 8 for a safe way to test sooner.
- **Object storage must be configured** (bucket plus `S3_*` variables) or job creation answers 503.

## 3. Who is an admin (data model)

Do **not** reuse `plan_code` for this; the DB doc says a plan is not a role. Add two small tables
(migration `0003_admin.sql`, applied to `dev` first):

```sql
CREATE TABLE app_admins (
    user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE RESTRICT,
    role text NOT NULL CHECK (role IN ('super_admin', 'admin')),
    granted_by uuid REFERENCES app_users(id),   -- NULL for the first, hand-inserted super admin
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz                        -- revoke by setting this, never delete: keeps history
);

CREATE TABLE admin_audit_log (
    id bigserial PRIMARY KEY,
    admin_id uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    action text NOT NULL,                         -- e.g. 'view_user', 'plan_change'
    target_user_id uuid,                          -- no FK: the log must outlive account deletion
    details jsonb NOT NULL DEFAULT '{}'::jsonb,   -- never raw tokens, emails of others, or file contents
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX admin_audit_log_created_idx ON admin_audit_log (created_at DESC);
```

Why a table and not an env var: you asked for one, and it also gives revocation, a second admin later, and an
audit trail. Why `super_admin` vs `admin`: only a super admin can grant or revoke admins and run future
write actions; plain `admin` stays read-only. For now only you are `super_admin`.

**Granting yourself (one-time, by hand, never through an API).** Sign in once so your `app_users` row exists, then
I give you one SQL statement to run on `main` (with your approval):
`INSERT INTO app_admins (user_id, role) SELECT id, 'super_admin' FROM app_users WHERE lower(email) = '<your email>';`
There is deliberately **no endpoint that can create the first admin**, so nobody can promote themselves.

### 3a. Who is an "actual user" (access gate)

Today **any** Google account that signs in can create jobs, because nothing separates a waiting-list
registrant from a real user. That is also a cost leak (storage, CPU). Fix it with one column
(also in `0003_admin.sql`):

```sql
ALTER TABLE app_users
    ADD COLUMN access_status text NOT NULL DEFAULT 'waitlist'
        CHECK (access_status IN ('waitlist', 'active', 'suspended')),
    ADD COLUMN access_changed_at timestamptz,
    ADD COLUMN access_changed_by uuid REFERENCES app_users(id);
CREATE INDEX app_users_access_idx ON app_users (access_status, created_at);
```

- `waitlist` (default for everyone who signs up): can sign in and be on the list, **cannot create jobs**.
- `active`: a real user; gets their plan's quota (`plan_code`, default `free`).
- `suspended`: blocked from jobs; kept for abuse cases. Their existing data stays.
- **Existing production users become `waitlist` when the migration runs** (that is the correct state for them).
  You become `active` in the same one-time step that makes you super admin.
- The job API (`POST /api/v1/jobs`) gets one new check, before any other work: not `active` -> `403 "You are on the waiting list."`
  Cheap, and it stops unapproved accounts from using storage or the worker.
- This is separate from `app_admins` on purpose: being admin is a role, being active is an access state. An admin also needs `active` to use the product.
- **Friends who have not signed up yet:** admin can **pre-approve by email**. The panel stores the email as an approved
  waiting-list entry (`waiting_list.approved_at`, `approved_by` columns, also in `0003`). When that person later signs
  in with that Google email, the existing profile upsert sets `access_status = 'active'` automatically. No email is
  sent (no mail service exists yet); you tell your friends to sign in. If you prefer, v1 can skip pre-approval and only approve
  people already on the list.

## 4. Access control (the part that matters)

- **The backend is the only gatekeeper.** A `require_admin` dependency verifies the JWT as today, then looks the user up in
  `app_admins` (`revoked_at IS NULL`) **on every request**. It never trusts a claim in the token or anything the browser sends,
  so revoking an admin takes effect immediately (the JWT lives 15 minutes, the lookup does not).
- **Non-admins get `404`, not `403`**, so the routes are not discoverable.
- **The frontend check is only for experience.** `/admin` asks `GET /api/v1/admin/me`; on 404 it shows the normal not-found page and
  never renders admin code or data. Hiding a link is never treated as security.
- Admin routes live in their own router and their own `vercel.json` rewrite (`/api/v1/admin/(.*)`), separate from user routes.
- Rate limit admin routes, cap page size (max 100), no free-form SQL or filters passed through; only allow-listed sort columns and filters.
- **Audit log:** record every admin session start and every view of a single user's detail (who looked at whom, when).
  List pages are not logged per row, to avoid noise. All future write actions are logged with before/after values.
- **Privacy:** the panel shows email, plan and counts. It does **not** show or download users' videos, file contents or
  object keys in v1. If support later needs that, it is a separate, logged, super-admin-only action.

## 5. Backend API (all `GET`, all behind `require_admin`)

| Route | Returns |
| --- | --- |
| `GET /api/v1/admin/me` | role, so the UI knows what to show (404 if not an admin) |
| `GET /api/v1/admin/overview` | totals: users, plan split, jobs today/this month by status, success rate, waiting list size, ready videos, storage bytes held |
| `GET /api/v1/admin/users?q=&plan=&sort=&page=` | one row per user: email, plan, joined, last activity, **used / limit this month** per feature, open jobs, ready videos |
| `GET /api/v1/admin/users/{id}` | that user's quota, recent jobs (status, stage, error code, attempts, timings), their saved videos (metadata only); writes an audit entry |
| `GET /api/v1/admin/jobs?status=&feature=&user=&from=&to=&page=` | activity list, newest first, with duration and error code |
| `GET /api/v1/admin/activity?cursor=` | merged feed: signups, waiting-list joins, jobs, videos, ordered by time |
| `GET /api/v1/admin/health` | queued count and oldest queued age, processing with stale heartbeat, `deleting` videos, abandoned uploads, last maintenance run |
| `GET /api/v1/admin/audit?page=` | the audit log (super admin only) |
| `GET /api/v1/admin/waiting-list?status=&q=&page=` | everyone on the list: email, name, signed up, access state, approved by/when, whether they already have jobs |

### 5a. Approving users (the one write action in v1, super admin only)

| Route | Effect |
| --- | --- |
| `POST /api/v1/admin/users/{id}/access` body `{status: 'active' \| 'waitlist' \| 'suspended'}` | change one user's access; optional `plan_code` (`free` by default) set at approval |
| `POST /api/v1/admin/users/access/bulk` body `{user_ids: [...], status}` | approve several at once (max 50 per call) |
| `POST /api/v1/admin/waiting-list/pre-approve` body `{email}` | approve an email that has not signed in yet |

Rules: only `super_admin`; the target must exist; changing to the current value is a no-op; an admin cannot suspend
themselves or the last super admin; every call writes an `admin_audit_log` row (before -> after, plus the plan); one transaction per call.
Going back to `waitlist` or `suspended` does **not** delete anything: open jobs are left to finish or be cancelled by you from the jobs list,
and their data follows normal retention. Granting `pro` for testing is allowed here but is a **plan change**, so I would
keep it out of v1 unless you want it (decision 8).

Quota numbers come from the same code the job API uses (`plans.monthly_quota` and `repository.count_quota_used`), so the
panel can never disagree with what the API enforces. Period = UTC calendar month; the UI shows the reset date.
List queries use one grouped SQL per page (not a query per user) and the indexes from `0001`/`0002`;
add `edit_jobs (created_at DESC)` if the jobs list is slow.

**Where "activity" comes from.** v1 derives it from existing rows (`app_users.created_at`, `waiting_list.created_at`,
`edit_jobs` timestamps and status, `videos.created_at`). That adds no writes and no new storage. Its limit: it shows the
*current* state of a job, not every transition. If you want a full event history (queued at, claimed at, retried at), add an
`activity_events` table later; I would not add it before the worker exists.
Sign-in times are **not** in our tables; Neon Auth keeps sessions in its own schema. I will check whether
`neon_auth.session` gives a reliable "last seen" before promising that column.

## 6. Frontend

Next.js 15 App Router, same stack and plain CSS as the rest of the site (no new UI library).

- `frontend/app/admin/layout.tsx`: checks `/admin/me`; shows 404 for non-admins; side nav: Overview, Users, Jobs & activity, Health, Audit.
- Pages: `admin/page.tsx` (cards + small charts of jobs per day), `admin/users` (searchable, sortable table with a
  quota bar per row), `admin/users/[id]`, `admin/jobs`, `admin/health`, `admin/audit`, and
  **`admin/waiting-list`**: a table of registrants with a status filter (waiting / active / suspended), a checkbox
  column, an **Approve** button per row and **Approve selected** (confirm dialog listing the emails), an
  "Approve email" box for friends who have not signed up, and a clear badge on each row. Approve/suspend
  buttons only render for `super_admin`, and the server enforces it again.
- Data loading from the browser with the existing `getBackendToken()`; the token is never put in a URL or log.
- Quota cell: `3 / 5`, a bar that turns amber at 80% and red at 100%, and the reset date on hover.
- Auto-refresh the health page every 30 s; everything else refreshes on demand to avoid hammering Neon (polling keeps compute awake).
- Empty, loading and error states for every table; mobile-friendly tables (horizontal scroll), since you may check it on a phone.
- `robots` noindex on `/admin`; not linked from the public site.

## 7. Build phases

| Phase | Scope | Size |
| --- | --- | --- |
| A | Migration `0003` (admin tables + `access_status`) on `dev`, `require_admin`, `/admin/me`, audit helper, the `active` check in the job API, tests for 404 / revoked / allowed / waitlist blocked | about 1 day |
| B | Overview, users list and detail, jobs list, health, waiting-list list, **approve / bulk / pre-approve** endpoints + SQL + tests | about 1.5 days |
| C | Frontend: layout/guard, users, user detail, jobs, health, audit, **waiting-list page with approve** | about 2 days |
| D | Apply `0003` to `main` (with your approval), you grant yourself super admin + active, smoke test on production, then approve your test account and friends | an hour |
| E (later) | More write actions: change plan, cancel a job, quota bonus ledger, revoke/grant admin, CSV export, invite emails | separate plan |

Tests: a `waitlist` or `suspended` user gets 403 from `POST /jobs` and an `active` one does not; approve is
idempotent, rejects non-super-admins, cannot suspend yourself, writes one audit row, and bulk approve is all-or-nothing;
pre-approved email becomes `active` on first sign-in; non-admin and signed-out get 404/401 on every admin route; a revoked admin loses access immediately; page-size cap
and sort allow-list; quota numbers equal the job API's numbers; audit row written on user detail view; no admin response
contains object keys, tokens or other users' emails outside the users list.

## 8. Testing the free plan on production

Free plan = **5 `auto_caption` jobs per UTC month**; in-flight jobs are reserved, failed and cancelled jobs do not count; at most 2 open jobs at a time and
10 created per hour per user.

Safest order (access gate first: new accounts start on the waiting list, so **approve the test account in the panel before it can create a job**):
1. **Do the first pass on `dev`** (separate Neon branch, own users). Create a throwaway test user, run jobs through, watch the panel. Nothing on production is touched.
2. **On production**, test with your own account first, after the worker and upload page exist, then approve friends one at a time from the waiting-list page. The panel shows each person's `used / 5`; suspend anyone who misuses it.
3. If you need to repeat the test, **do not edit production rows by hand**. Phase E adds a logged "quota bonus/reset" action for super admin, or use a separate test account.

Please decide whether you want the quota-reset action in Phase E, or prefer testing with fresh test accounts.

## 9. Decisions I need from you

1. **Roles:** keep `super_admin` + read-only `admin`, or just one role for now?
2. **Panel scope in v1:** read-only as described, or do you want any write action now (e.g. change a user's plan)?
3. **Activity detail:** is the derived feed enough, or do you want a full event history table from the start?
4. **Sensitive data:** OK that admins see emails but never videos or file keys in v1?
5. **Production migration:** confirm `0002` is on `main`, and approve `0003` on `main` when phase D comes.
6. **Which email** becomes the first super admin (it must be the Google account you sign in with)?
7. **Nav/branding:** plain functional style matching the site, or a separate dark "console" look?
8. **Approval details:** (a) approve people already on the list only, or also pre-approve emails that have not signed in?
   (b) approved users always start on `free`, or may you pick `pro` at approval for testing?
   (c) should the panel have a "waitlist" notice on the product page for unapproved users, or is the 403 message enough for now?
   (d) a global switch "open sign-ups" (everyone becomes active automatically) for the later public launch?

## 10. Risks

- **The access gate changes behaviour for existing users:** after `0003`, everyone except you is `waitlist` and gets 403 on jobs until approved. That is intended, but
  it means do not deploy the job-API check before you have approved yourself (phase D order matters).
- **Approving is a trust decision:** an `active` account consumes storage and CPU. Limits per user (2 open jobs, 10 per hour, plan quota) still apply to approved friends.
- Admin pages put real user emails in the browser: keep the guard on the server, keep responses minimal, no caching of admin responses (`Cache-Control: no-store`).
- A list page that counts quota per user can get slow with many users: one grouped query per page, indexes, hard page cap.
- Panel polling can keep the Neon database awake and cost compute hours: refresh manually except the health page.
- If the worker is not built, "activity" shows jobs that stay `queued`; the panel will make that obvious rather than hide it.

## 11. Build notes (added 2026-12-14, after Phase A shipped)

**Status.** Phase A and the database half of Phase D are done and live on production: migrations `0002` and `0003`
are on Neon `main`, `workwithkumarabhay@gmail.com` is `super_admin` and `active`, `require_admin` /
`require_super_admin` and `GET /api/v1/admin/me` are deployed, and job creation needs `access_status = 'active'`.
This **supersedes section 2** (the `0002` and "who is admin" prerequisites). Do not re-run
`backend/migrations/bootstrap_super_admin.sql`; it is a one-off. The next free migration number is **`0004`**.
Details: [`ADMIN-DB-JWT-EXECUTION-PLAN.md`](ADMIN-DB-JWT-EXECUTION-PLAN.md).

**Gaps to close in Phase B (approve endpoints)**
1. **Activating an existing user.** On first sign-in, `upsert_app_user` only sets `active` for a *new* row. So a
   pre-approved email whose account **already exists** stays `waitlist`. The pre-approve endpoint must also
   `UPDATE app_users SET access_status='active'` for a matching user, under the same rule as the sign-in path:
   verified email **and** a Google row in `neon_auth.account`. Do not activate on email text alone.
2. **Every approve/suspend call** sets `access_changed_at` and `access_changed_by`, writes one `admin_audit_log` row
   (before and after) in the **same transaction**, and treats "already in that state" as a no-op.
3. **Plan choice at approval** (`free`/`pro`) is a plan change; the plan lists it as decision 8b. Decide before building.
4. `require_super_admin` exists but has no caller yet. It answers **404** to a plain `admin`, so the UI must use
   `/admin/me` to hide write buttons; do not rely on the 404 to explain itself.
5. **Block self-suspension** and suspending the last super admin in the endpoint, with a clear 409, even though the
   database trigger also stops the last-super-admin case.

**Data facts the queries need**
- Join users to Neon Auth on `neon_auth."user".id = app_users.id`: `"emailVerified"`, `banned`, and the sign-in
  method from `neon_auth.account."providerId"` (`google` or `credential`).
- **Email + password sign-up is still enabled** on Neon Auth. Show the provider and a verified badge in the users and
  waiting-list tables so a password-only account is obvious, and never approve one by default.
- Quota numbers must come from `plans.monthly_quota` and `repository.count_quota_used` (the same code the job API
  uses). The monthly period is UTC; `jobs._period_start()` is the helper.
- "Last seen": check `neon_auth.session` before promising it; verify the columns on a real row first.
- Admin responses carry `Cache-Control: no-store` (done for `/me`; copy the pattern).

**Security checklist for the new endpoints**
- Every route depends on `require_admin` (reads) or `require_super_admin` (writes). No route trusts a role from the
  token or the browser. A test must prove a revoked admin gets 404 on the next request (see `tests/test_admin.py`).
- Audit a super admin's view of a single user (`view_user`), per the plan; list pages are not logged.
- Cap page size at 100, allow-list sort and filter columns, and never pass free text into SQL (parameters only).
- Admin responses must not include object keys, signed URLs or other users' emails outside the users list.
- Add rate limiting to admin routes (none exists yet) and consider asking a super admin to have signed in recently
  before a write.
- The `/admin` pages are only a convenience; the 404 from the backend is the real gate.

**Frontend**
- Use the existing `getBackendToken()` (it fetches an uncached session; a cached one returns an opaque token and the
  backend answers 401). Keep the token out of URLs and logs.
- The browser reaches the backend through the `/api/v1/admin/(.*)` rewrite already in `vercel.json`. The Next.js route
  `/admin` is separate; a new backend path under `/api/v1/admin/` needs no new rewrite.
- Set `noindex`, do not link `/admin` from the public site, and render nothing admin-related until `/admin/me` succeeds.

**Testing and workflow**
- Database tests skip unless `TEST_DATABASE_URL` points at a **non-production** branch (Neon `dev`); run them there.
  The last-super-admin trigger test skips automatically if that branch already has a super admin.
- Schema changes: add `backend/migrations/0004_*.sql`, apply to `dev`, test (end any hand-run SQL batch with `ROLLBACK`),
  then ask before touching `main`. Bring database problems back to the database chat.
- Do not edit production rows by hand to "reset" a quota; the plan's Phase E adds a logged action for that.

**Questions still open**
- Should super admins be exempt from monthly quota for testing, or should they test with a separate account?
- Turn off email + password sign-up on Neon Auth now, or after the panel ships?
- Should "approve" also send an email? (No mail service exists; today you tell people to sign in.)

## 12. Build status (2026-12-14, Phases B and C)

Built on `dev`, not yet merged: all read endpoints, approve / bulk approve / pre-approve, a storage monitor, and the
`/admin` pages (overview, users, user detail, waiting list, jobs and activity, health and storage, audit).

- **Storage capacity.** Neon's S3 API cannot report plan capacity. The panel measures the bucket by listing it (cached
  5 minutes; a forced refresh is limited to once per 30 s), cross-checks the database's own totals, and compares both
  with `STORAGE_CAPACITY_BYTES` (default 5 GiB, the Neon Free figure). **Set it to your plan's allowance.** Neon
  soft-deletes objects, so the billed figure may be higher than the panel shows.
- **Auto refresh.** Off / 30 s / 1 min (default) / 5 min, remembered in the browser, paused while the tab is hidden.
- **Rate limits** are per process (a brake, not a hard cap on serverless).
- **Verified:** 129 backend tests pass; 43 database tests only run with `TEST_DATABASE_URL` on a non-production branch
  and have **not** been run yet. The approval, pre-approve, waiting-list and audit SQL was run on `dev` in a rolled-back transaction.
- **Smoke test:** `python scripts/smoke_admin.py <site url>` (add `ADMIN_TOKEN` / `NONADMIN_TOKEN` env for signed-in checks).
- Not built: quota reset, plan changes, invite emails (Phase E).
