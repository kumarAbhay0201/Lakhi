-- 0003_admin: admin roles, an audit log and an access gate
-- (design notes: research/ADMIN-DB-JWT-EXECUTION-PLAN.md in git history). Contains no personal data:
-- the first super admin is granted by a separate, hand-run statement.

-- Who is an admin. A role, not a plan.
CREATE TABLE app_admins (
    user_id    uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE RESTRICT,
    role       text NOT NULL CHECK (role IN ('super_admin', 'admin')),
    granted_by uuid REFERENCES app_users(id) ON DELETE RESTRICT, -- NULL for the bootstrap
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz -- revoke by setting this; never delete
);
CREATE INDEX app_admins_active_idx ON app_admins (role) WHERE revoked_at IS NULL;

-- Append-only record of admin actions. No FK on target_user_id so it outlives deletion.
CREATE TABLE admin_audit_log (
    id             bigserial PRIMARY KEY,
    admin_id       uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    action         text NOT NULL,
    target_user_id uuid,
    details        jsonb NOT NULL DEFAULT '{}'::jsonb, -- never tokens, file keys or contents
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX admin_audit_log_created_idx ON admin_audit_log (created_at DESC);

-- Access gate. Everyone who exists today becomes 'waitlist'.
ALTER TABLE app_users
    ADD COLUMN access_status text NOT NULL DEFAULT 'waitlist'
        CHECK (access_status IN ('waitlist', 'active', 'suspended')),
    ADD COLUMN access_changed_at timestamptz,
    ADD COLUMN access_changed_by uuid REFERENCES app_users(id) ON DELETE SET NULL;
CREATE INDEX app_users_access_idx ON app_users (access_status, created_at);

-- Pre-approval of people who have not signed in yet.
ALTER TABLE waiting_list
    ADD COLUMN approved_at timestamptz,
    ADD COLUMN approved_by uuid REFERENCES app_users(id) ON DELETE SET NULL;
CREATE INDEX waiting_list_approved_idx ON waiting_list (approved_at) WHERE approved_at IS NOT NULL;

-- Guard rails: a bug must not remove the last super admin or rewrite the audit trail.
CREATE FUNCTION app_admins_keep_a_super_admin() RETURNS trigger AS $$
BEGIN
    IF OLD.role = 'super_admin' AND OLD.revoked_at IS NULL
       AND (TG_OP = 'DELETE' OR NEW.revoked_at IS NOT NULL OR NEW.role <> 'super_admin')
       AND NOT EXISTS (SELECT 1 FROM app_admins
                       WHERE role = 'super_admin' AND revoked_at IS NULL AND user_id <> OLD.user_id)
    THEN
        RAISE EXCEPTION 'cannot remove the last active super admin';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER app_admins_keep_a_super_admin
    BEFORE UPDATE OR DELETE ON app_admins
    FOR EACH ROW EXECUTE FUNCTION app_admins_keep_a_super_admin();

CREATE FUNCTION admin_audit_log_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'admin_audit_log is append-only';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER admin_audit_log_append_only
    BEFORE UPDATE OR DELETE ON admin_audit_log
    FOR EACH ROW EXECUTE FUNCTION admin_audit_log_append_only();
