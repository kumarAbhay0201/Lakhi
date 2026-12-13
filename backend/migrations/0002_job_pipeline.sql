-- 0002_job_pipeline: columns and states for the upload -> queue -> worker flow
-- (see research/VIDEO-PIPELINE-PLAN.md, sections 5 and 6).

-- A job now exists before its files are uploaded.
ALTER TABLE edit_jobs DROP CONSTRAINT edit_jobs_status_check;
ALTER TABLE edit_jobs ADD CONSTRAINT edit_jobs_status_check CHECK (
    status IN ('awaiting_upload', 'queued', 'processing', 'succeeded', 'failed', 'cancelled')
);

-- Worker bookkeeping.
ALTER TABLE edit_jobs
    ADD COLUMN stage text,
    ADD COLUMN attempt_count smallint NOT NULL DEFAULT 0,
    ADD COLUMN worker_id text,
    ADD COLUMN heartbeat_at timestamptz;

CREATE INDEX edit_jobs_queue_idx
    ON edit_jobs (created_at) WHERE status = 'queued';
CREATE INDEX edit_jobs_stale_idx
    ON edit_jobs (heartbeat_at) WHERE status = 'processing';
-- Reaper: abandoned uploads, oldest first.
CREATE INDEX edit_jobs_awaiting_idx
    ON edit_jobs (created_at) WHERE status = 'awaiting_upload';
-- Per-user "open jobs" limit and in-flight quota reservation.
CREATE INDEX edit_jobs_open_by_user_idx
    ON edit_jobs (user_id)
    WHERE status IN ('awaiting_upload', 'queued', 'processing');

-- Inputs are registered after upload, before they are probed, so the duration
-- is only known once the worker has validated the file.
ALTER TABLE edit_job_inputs ALTER COLUMN duration_ms DROP NOT NULL;
ALTER TABLE edit_job_inputs ADD CONSTRAINT edit_job_inputs_duration_positive
    CHECK (duration_ms IS NULL OR duration_ms > 0);
ALTER TABLE edit_job_inputs ADD COLUMN validated_at timestamptz;
