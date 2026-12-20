-- 0006_job_progress: how far a job is, 0 to 100, reported by the worker so the studio can show a real percentage.
ALTER TABLE edit_jobs ADD COLUMN progress smallint CHECK (progress IS NULL OR progress BETWEEN 0 AND 100);
