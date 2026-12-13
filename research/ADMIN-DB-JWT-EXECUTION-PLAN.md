# Admin access: execution plan (database + JWT only)

Status: proposal for review. **Nothing here has been run.** Written 2026-12-13.
Implements Phase A and the Phase D database steps of [`ADMIN-PANEL-PLAN.md`](ADMIN-PANEL-PLAN.md).
Out of scope here: the admin panel pages, the overview/users/jobs/health endpoints,
bulk approve, and any frontend. Those come after this plan is done and verified.

## 1. Goal

1. Add the database objects for admins and for an access gate.
2. Make backend authorisation work from the verified JWT plus a database lookup.
3. Make **`workwithkumarabhay@gmail.com`** the first `super_admin` (and an `active` user).

## 2. State I verified today (read-only)

| Fact | Value |
| --- | --- |
| Neon `main` has migration `0002`? | **No.** `edit_jobs` still has only the `0001` columns. |
| Neon `dev` has migration `0002`? | Yes (`stage`, `attempt_count`, `worker_id`, `heartbeat_at` present). |
| Your row on `main` | One `app_users` row, id `625db6d4-9e5e-4322-8a4c-d33eba60fc96`, email verified, Google account, not banned, plan `free`, on the waiting list. |
| Your other account on `main` | `abhay.kumar.8789107291@gmail.com`, also Google-verified, `free`. |
| Users on `dev` | None. The `dev` tests must create their own. |
| Neon Auth email + password sign-up | **Enabled on `main`, with no email verification.** |
| JWT claims | `role` is always `"authenticated"`, and custom claims are not supported (Neon docs). `neon_auth.user.role` is `"user"` and is Neon's own field. |
| Public routes in `vercel.json` | The waiting list, `jobs` and `videos` are routed. No admin route yet. |

## 3. Design decisions (and why)

1. **Admin status is a database lookup, never a token claim.** The JWT cannot carry an
   admin flag, and a claim would stay valid for up to 15 minutes after a revoke.
   The backend verifies the JWT as today, then reads `app_admins` on every admin request,
   so a revoke takes effect on the next request.
2. **Two separate ideas:** *role* (`app_admins`) and *access state* (`app_users.access_status`).
   An admin also needs `active` to use the product.
3. **The first super admin is created by a one-off, hand-run SQL step, not by a migration
   and not by an endpoint.** A migration runs on every fresh branch; one that grants a
   specific email would hand admin to whoever holds that row on a new branch. An endpoint
   that can create the first admin is a privilege-escalation hole.
4. **Approving by email only activates a verified Google identity** (section 6). Because
   email + password sign-up is on and unverified, anyone could register a friend's email
   address. Without this rule, a pre-approved email would become a free account for the
   wrong person.
5. **Revoke, never delete,** admin rows and audit rows, so history survives.

## 4. Migration `0003_admin.sql` (generic, no personal data)

Numbering note: the pipeline chat owns `0002`. I am reserving **`0003`** for this. Tell
that chat before it writes another migration.

```sql
-- Who is an admin (a role). A plan or access state is not a role.
CREATE TABLE app_admins (
    user_id    uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE RESTRICT,
    role       text NOT NULL CHECK (role IN ('super_admin', 'admin')),
    granted_by uuid REFERENCES app_users(id) ON DELETE RESTRICT,  -- NULL for the bootstrap
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz                                         -- revoke by setting this
);
CREATE INDEX app_admins_active_idx ON app_admins (role) WHERE revoked_at IS NULL;

-- Append-only record of admin actions. No FK on target_user_id: it must outlive deletion.
CREATE TABLE admin_audit_log (
    id             bigserial PRIMARY KEY,
    admin_id       uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    action         text NOT NULL,
    target_user_id uuid,
    details        jsonb NOT NULL DEFAULT '{}'::jsonb,   -- never tokens, file keys or contents
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX admin_audit_log_created_idx ON admin_audit_log (created_at DESC);

-- Access gate. Everyone who exists today becomes 'waitlist' (correct for them).
ALTER TABLE app_users
    ADD COLUMN access_status text NOT NULL DEFAULT 'waitlist'
        CHECK (access_status IN ('waitlist', 'active', 'suspended')),
    ADD COLUMN access_changed_at timestamptz,
    ADD COLUMN access_changed_by uuid REFERENCES app_users(id) ON DELETE SET NULL;
CREATE INDEX app_users_access_idx ON app_users (access_status, created_at);

-- Pre-approval of friends who have not signed in yet.
ALTER TABLE waiting_list
    ADD COLUMN approved_at timestamptz,
    ADD COLUMN approved_by uuid REFERENCES app_users(id) ON DELETE SET NULL;
CREATE INDEX waiting_list_approved_idx ON waiting_list (approved_at) WHERE approved_at IS NOT NULL;

-- Guard rails in the database (the app also checks, but a bug must not lock you out).
CREATE FUNCTION app_admins_keep_a_super_admin() RETURNS trigger AS $$
BEGIN
    IF OLD.role = 'super_admin' AND OLD.revoked_at IS NULL
       AND (TG_OP = 'DELETE' OR NEW.revoked_at IS NOT NULL OR NEW.role <> 'super_admin')
       AND NOT EXISTS (SELECT 1 FROM app_admins
                       WHERE role = 'super_admin' AND revoked_at IS NULL AND user_id <> OLD.user_id)
    THEN
        RAISE EXCEPTION 'cannot remove the last active super admin';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$ LANGUAGE plpgsql;
CREATE TRIGGER app_admins_keep_a_super_admin
    BEFORE UPDATE OR DELETE ON app_admins FOR EACH ROW EXECUTE FUNCTION app_admins_keep_a_super_admin();

CREATE FUNCTION admin_audit_log_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'admin_audit_log is append-only'; END $$ LANGUAGE plpgsql;
CREATE TRIGGER admin_audit_log_append_only
    BEFORE UPDATE OR DELETE ON admin_audit_log FOR EACH ROW EXECUTE FUNCTION admin_audit_log_append_only();
```

Honest limits: the owner role can drop either trigger, so they stop bugs, not a hostile
database owner. Two revokes of two different super admins at the same instant could slip
past the "last super admin" trigger, so the app must lock the active super-admin rows
(`SELECT ... FOR UPDATE`) before revoking.

Backward compatible: the code live on production today only touches `app_users` and
`waiting_list`, and the new columns have defaults, so deploying `0003` before the new code is safe.

## 5. JWT and backend changes (Phase A scope)

Files: `backend/app/auth.py`, `backend/app/repository.py`, `backend/app/jobs.py`, one
new `backend/app/admin.py`, `backend/app/main.py`, `vercel.json`. No new dependency.

1. **`require_admin`** (FastAPI dependency): runs `get_current_user` first (signature,
   issuer, audience, expiry, `sub`), then one indexed query
   `SELECT role FROM app_admins WHERE user_id = %s AND revoked_at IS NULL`.
   Not an admin returns **404 with the same body as an unknown route**, so the routes cannot be discovered.
   Signed out or bad token still returns 401.
2. **`require_super_admin`**: same, but the role must be `super_admin`. Used by every future write.
3. **`GET /api/v1/admin/me`** returns `{role}` for admins (404 otherwise). Its own router and its own
   `vercel.json` rewrite (`/api/v1/admin/(.*)`), separate from user routes. Responses carry `Cache-Control: no-store`.
4. **Access gate in the job API.** `create_job` and `start_job` already lock the user's
   `app_users` row; add the check on that row, before any other work and with no extra query:
   `access_status != 'active'` returns `403 "You are on the waiting list."`.
   `suspended` gets the same status with a neutral message. Viewing, cancelling and downloading
   **your own** existing jobs and videos stay allowed (decision 2 below).
5. **`upsert_app_user` rules:** the conflict branch must never touch `access_status` (a re-login cannot
   change access). The insert branch sets `active` only when **all** are true: a `waiting_list` row for
   that email has `approved_at` set, the Neon Auth user has `emailVerified = true`, and a
   `neon_auth.account` row with `providerId = 'google'` exists. Otherwise `waitlist`. Those checks read the
   database, not the token, which is the source of truth and does not depend on a claim I have not seen on a
   real Google token.
6. **Audit helper** `log_admin_action(conn, admin_id, action, target, details)`, called inside the
   same transaction as the action it records.
7. **Not used on purpose:** the JWT `role` claim, `neon_auth.user.role`, and any email string in a token.
   Optional extra (your call): reject tokens whose `banned` claim is true; cheap, but we never set bans today.

## 6. Making you super admin (one-time, by hand, after `0003`)

Never a migration. Run on `dev` first, rehearse on a throwaway branch, then `main`, only with your approval.
It matches on the verified Google identity, and the last statement aborts the whole transaction if the result is not
exactly one super admin.

```sql
-- statement 1 (single transaction with the next two)
WITH target AS (
    SELECT au.id
    FROM app_users au
    JOIN neon_auth."user" nu ON nu.id = au.id
    WHERE lower(au.email) = 'workwithkumarabhay@gmail.com'
      AND nu."emailVerified" = true
      AND coalesce(nu.banned, false) = false
      AND EXISTS (SELECT 1 FROM neon_auth.account a
                  WHERE a."userId" = au.id AND a."providerId" = 'google')
), granted AS (
    INSERT INTO app_admins (user_id, role)
    SELECT id, 'super_admin' FROM target
    ON CONFLICT (user_id) DO NOTHING RETURNING user_id
), activated AS (
    UPDATE app_users SET access_status = 'active', access_changed_at = now()
    WHERE id IN (SELECT id FROM target) RETURNING id
)
INSERT INTO admin_audit_log (admin_id, action, target_user_id, details)
SELECT id, 'bootstrap_super_admin', id, '{"via":"manual_sql"}'::jsonb FROM target;

-- statement 2: abort unless exactly one active super admin exists
DO $$ BEGIN
  IF (SELECT count(*) FROM app_admins WHERE role = 'super_admin' AND revoked_at IS NULL) <> 1 THEN
    RAISE EXCEPTION 'bootstrap did not produce exactly one super admin';
  END IF;
END $$;
```

On `main` I also check, before and after, that the id is `625db6d4-9e5e-4322-8a4c-d33eba60fc96`. The same
statement is safe to run twice (`ON CONFLICT DO NOTHING`). On `dev` your row does not exist yet, so you sign in
there once first (or I create a throwaway user for the test).

## 7. Execution order

| # | Step | Where | Needs |
| --- | --- | --- | --- |
| 0 | Decisions in section 10 | n/a | you |
| 1 | **Rehearsal:** create a throwaway Neon branch from `main` (copy-on-write, includes your real rows), apply `0002`, `0003`, the bootstrap, run the checks in section 8, then delete the branch | new branch | your OK to delete the branch afterwards |
| 2 | Write `0003_admin.sql` and the code changes in git; apply `0003` to Neon `dev`; run the tests | `dev` | none |
| 3 | Commit in logical pieces, push `dev` | GitHub | none (you open the PR) |
| 4 | **Production database window:** on `main`, apply `0002`, then `0003`, then the bootstrap, all before any new code ships; verify with the queries in section 8 | `main` | **your explicit approval** |
| 5 | You merge the PR; Vercel deploys the code that has the gate and `/admin/me` | Vercel | you |
| 6 | Smoke test: you sign in as `workwithkumarabhay@gmail.com` and call `/api/v1/admin/me` (expect `super_admin`); a second account gets 404; a `waitlist` account gets 403 from job creation | production | you |

**Order matters:** the database goes first, and the bootstrap runs in the same window, so you are never an
unapproved user. If the gate code reached production before you were `active`, you would lock yourself out
of the job API.

## 8. Verification

After the bootstrap: exactly one active `super_admin`, it is your id; your `access_status` is `active`; the other
account is still `waitlist`; one audit row exists; `app_admins`' trigger blocks revoking the last super admin
(tested inside a transaction that ends in `ROLLBACK`); the audit table rejects `UPDATE` and `DELETE`.

Automated tests (using the existing `TEST_DATABASE_URL` pattern, each rolled back):
non-admin and revoked admin get 404; admin gets 200; signed-out gets 401; a revoke takes effect on the very next
request; `waitlist` and `suspended` users get 403 from create and start while `active` ones do not; a re-login never
changes `access_status`; an approved email becomes `active` only when the account is Google-verified (a password
account with that email stays `waitlist`); the bootstrap statement matches nothing for an unverified or non-Google
account and aborts; the last-super-admin and append-only triggers fire.

## 9. Rollback

Roll back the code first (it reads `access_status`), then the schema:
`DROP TRIGGER`s and functions, `DROP TABLE admin_audit_log, app_admins`, `DROP COLUMN` on `app_users` and
`waiting_list`. The migration is additive, so nothing existing is rewritten. This project keeps 6 hours of
database history, so Neon point-in-time restore is a backstop; I have not rehearsed a restore.

## 10. Decisions I need from you

1. **Disable email + password sign-up on Neon Auth** (`main` and `dev`)? The product is Google-only, the waiting
   list already requires Google, and today a password account with no email verification can still create an
   `app_users` row through the job API. My recommendation is yes. It is a production auth change, so I will only do it on your word.
2. **Suspended or waitlisted users:** block only *creating and starting* jobs, and still let them view, cancel and
   download their own existing data? (My default.)
3. **Your other account** (`abhay.kumar.8789107291@gmail.com`): leave as `waitlist`, or also make it `active`?
4. **Keep the database triggers** (last-super-admin guard, append-only audit)? My recommendation is yes.
5. **Roles:** keep `super_admin` plus a read-only `admin`, with only you as `super_admin` for now?
6. **Confirm** I may apply `0002` (already on `dev`, pending on `main`) together with `0003` in the production window.
7. **Reject Neon-banned tokens** in the verifier (`banned` claim)? Optional.
