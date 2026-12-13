-- 0001_init: application schema for Sublimer (see research/DB-understadning.md).
-- app_users.id is the Neon Auth user id (neon_auth."user".id, uuid). It is an
-- application-level link, deliberately not a foreign key, so this schema does
-- not depend on the neon_auth schema's internals.

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE app_users (
    id uuid PRIMARY KEY, -- Neon Auth user id
    email text NOT NULL,
    display_name text,
    plan_code text NOT NULL DEFAULT 'free'
        CHECK (plan_code IN ('free', 'pro', 'editors_pro')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX app_users_email_lower_uq
    ON app_users (lower(email));

CREATE TRIGGER app_users_set_updated_at
    BEFORE UPDATE ON app_users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE waiting_list (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid REFERENCES app_users(id) ON DELETE SET NULL,
    email text NOT NULL,
    name text,
    provider text NOT NULL DEFAULT 'google',
    provider_subject text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX waiting_list_email_lower_uq
    ON waiting_list (lower(email));

CREATE UNIQUE INDEX waiting_list_provider_subject_uq
    ON waiting_list (provider, provider_subject)
    WHERE provider_subject IS NOT NULL;

CREATE TABLE edit_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    feature_code text NOT NULL, -- e.g. 'auto_caption'; add codes as features ship
    status text NOT NULL CHECK (
        status IN ('queued', 'processing', 'succeeded', 'failed', 'cancelled')
    ),
    options jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_code text, -- stable, non-sensitive code; do not store raw secrets/logs
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    UNIQUE (id, user_id)
);

CREATE INDEX edit_jobs_user_created_idx
    ON edit_jobs (user_id, created_at DESC);

CREATE INDEX edit_jobs_successful_usage_idx
    ON edit_jobs (user_id, feature_code, finished_at)
    WHERE status = 'succeeded';

CREATE TABLE edit_job_inputs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    edit_job_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    input_type text NOT NULL CHECK (
        input_type IN ('clip', 'inspiration')
    ),
    clip_number smallint,
    bucket_name text NOT NULL,
    object_key text NOT NULL,
    filename text NOT NULL, -- sanitized display name, never a local path
    content_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    duration_ms integer NOT NULL CHECK (duration_ms > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (edit_job_id, user_id)
        REFERENCES edit_jobs (id, user_id) ON DELETE RESTRICT,
    CHECK (
        (input_type = 'clip' AND clip_number IS NOT NULL
            AND clip_number BETWEEN 1 AND 10)
        OR (input_type = 'inspiration' AND clip_number IS NULL)
    ),
    UNIQUE (bucket_name, object_key)
);

CREATE UNIQUE INDEX edit_job_inputs_clip_number_uq
    ON edit_job_inputs (edit_job_id, clip_number)
    WHERE input_type = 'clip';

CREATE UNIQUE INDEX edit_job_inputs_one_inspiration_uq
    ON edit_job_inputs (edit_job_id)
    WHERE input_type = 'inspiration';

CREATE TABLE videos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    edit_job_id uuid NOT NULL UNIQUE,
    bucket_name text NOT NULL,
    object_key text NOT NULL,
    status text NOT NULL DEFAULT 'ready' CHECK (
        status IN ('ready', 'deleting')
    ),
    filename text NOT NULL, -- sanitized display name, never a local path
    content_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    duration_ms integer CHECK (duration_ms IS NULL OR duration_ms > 0),
    width integer CHECK (width IS NULL OR width > 0),
    height integer CHECK (height IS NULL OR height > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (edit_job_id, user_id)
        REFERENCES edit_jobs (id, user_id) ON DELETE RESTRICT,
    UNIQUE (bucket_name, object_key)
);

CREATE INDEX videos_ready_by_user_newest_idx
    ON videos (user_id, created_at DESC, id DESC)
    WHERE status = 'ready';

CREATE INDEX videos_deleting_idx
    ON videos (created_at)
    WHERE status = 'deleting';
