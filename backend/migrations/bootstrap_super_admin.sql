-- ONE-OFF, run by hand (never by a migration runner, never by an endpoint).
-- Grants super_admin + active access to the verified Google account below.
-- Replace the email, run in ONE transaction. Safe to run twice.
-- Aborts unless exactly one active super admin exists afterwards.
WITH target AS (
    SELECT au.id
    FROM app_users au
    JOIN neon_auth."user" nu ON nu.id = au.id
    WHERE lower(au.email) = lower('<SUPER_ADMIN_EMAIL>')
      AND nu."emailVerified" = true
      AND coalesce(nu.banned, false) = false
      AND EXISTS (SELECT 1 FROM neon_auth.account a
                  WHERE a."userId" = au.id AND a."providerId" = 'google')
), granted AS (
    INSERT INTO app_admins (user_id, role)
    SELECT id, 'super_admin' FROM target
    ON CONFLICT (user_id) DO NOTHING
    RETURNING user_id
), activated AS (
    UPDATE app_users
       SET access_status = 'active', access_changed_at = now()
     WHERE id IN (SELECT id FROM target)
    RETURNING id
)
INSERT INTO admin_audit_log (admin_id, action, target_user_id, details)
SELECT id, 'bootstrap_super_admin', id, '{"via":"manual_sql"}'::jsonb FROM target;

DO $$
BEGIN
    IF (SELECT count(*) FROM app_admins WHERE role = 'super_admin' AND revoked_at IS NULL) <> 1 THEN
        RAISE EXCEPTION 'bootstrap did not produce exactly one super admin';
    END IF;
END $$;
