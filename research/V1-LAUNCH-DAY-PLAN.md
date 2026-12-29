# V1 launch day: 2 January 2027

Written 2026-12-29. Status: **planned, nothing below is applied yet.**

Goal: remove the countdown and the waiting list. Anyone who signs in with Google goes straight into the studio.

## 1. Must be true before 2 January

Opening sign-up without these gives people a studio that cannot make videos.

| # | Task | Why |
| --- | --- | --- |
| P1 | **Run the caption worker in production** (see `WORKER-HOSTING-OPTIONS.md`; no host chosen yet) | Without it every job stays `queued` and still uses one of the 5 monthly videos |
| P2 | **Test the whole flow on dev**: upload, Make captions, edit, Export, Download | Never recorded as done |
| P3 | **Apply migration `0007` to production**, then merge `dev` into `main` | The welcome email column is missing on production; the code needs it |
| P4 | Set the **ZeptoMail token** in Vercel Production (not checked) | No token, no welcome email |
| P5 | **Turn off email and password sign-up** and `localhost` sign-in on production Neon Auth | Open sign-up should be Google only |
| P6 | Add **your own Google sign-in credentials** in Neon Auth | It uses Neon's shared ones today |

One worker handles about 10 new videos an hour (estimate from `WORKER-HOSTING-OPTIONS.md`). More sign-ups mean a longer queue.

## 2. Code changes (build on `dev` before the day, merge on 2 January)

| File | Change |
| --- | --- |
| `frontend/app/components/WaitingListButton.tsx` | Remove the popup and countdown. The button starts Google sign-in directly. Label "Sign in with Google". Rename to `SignInButton.tsx` |
| `frontend/app/components/CtaButton.tsx`, `SiteNav.tsx` | Use the renamed button |
| `frontend/lib/auth/flow.ts`, `frontend/app/auth/callback/page.tsx` | Drop the "waiting list" outcome; signed in means `/studio` (suspended accounts still see their message) |
| `frontend/app/studio/page.tsx`, `components/AccountChip.tsx` | Remove the waiting list screen and label |
| `backend/app/repository.py` (`upsert_app_user`) | New users start `active` if they have a verified Google account. Never change an existing `suspended` user |
| `backend/app/waiting_list.py` | Keep the endpoint (it creates the profile). Reword its messages |
| `backend/tests/test_admin.py`, `test_admin_api.py` | Update the tests that expect new users to be `waitlist` |

The admin panel's waiting list page can stay; it just stops filling with pending people.

## 3. Database change (run on 2 January, after the deploy)

People already waiting must be let in. Run on `dev` first, then `main` with approval.

```sql
-- 0008_open_access: let in everyone waiting who has a verified Google account.
UPDATE app_users u
SET access_status = 'active', access_changed_at = now()
WHERE u.access_status = 'waitlist'
  AND EXISTS (SELECT 1 FROM neon_auth."user" nu WHERE nu.id = u.id AND nu."emailVerified")
  AND EXISTS (SELECT 1 FROM neon_auth.account a WHERE a."userId" = u.id AND a."providerId" = 'google');
```

These people get the welcome email the first time they open the studio.

## 4. Order on the day

1. Merge the code from section 2 into `main` and wait for the deployment.
2. Run the SQL in section 3 on production.
3. Check on `sublimer.app`: a new Google account lands in the studio; a previously waiting account does too; one video goes through to Download.

**If something breaks:** roll back the deployment in Vercel. The database change does not need undoing.

## 5. Also decide

- **Pricing copy:** the Free plan lists "3 v2 feature videos / month" and Pro cannot be bought, yet its button leads to the free sign-up.
