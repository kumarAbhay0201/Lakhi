-- 0005_base_size: size of the clean video, so admin storage totals count both files per video.
ALTER TABLE videos ADD COLUMN base_size_bytes bigint CHECK (base_size_bytes IS NULL OR base_size_bytes > 0);
