-- 0004_review_room: store the clean video and the editable captions
-- (see research/REVIEW-ROOM-PLAN.md section 5 and research/R2-SETUP-AND-ACCESS-PLAN.md).

-- A video now exists after "prepare", before any export. The clean video (no captions burned in) is
-- kept separately; the finished file columns stay empty until the first export.
ALTER TABLE videos
    ADD COLUMN base_object_key text,
    ADD COLUMN title text,
    ALTER COLUMN object_key DROP NOT NULL,
    ALTER COLUMN content_type DROP NOT NULL,
    ALTER COLUMN size_bytes DROP NOT NULL;

ALTER TABLE videos ADD CONSTRAINT videos_title_length
    CHECK (title IS NULL OR char_length(title) BETWEEN 1 AND 120);
-- A ready video has a clean video or a finished file (older rows only have the finished file).
ALTER TABLE videos ADD CONSTRAINT videos_has_a_file
    CHECK (base_object_key IS NOT NULL OR object_key IS NOT NULL);
-- The finished-file fields come together.
ALTER TABLE videos ADD CONSTRAINT videos_output_fields_together
    CHECK ((object_key IS NULL) = (size_bytes IS NULL) AND (object_key IS NULL) = (content_type IS NULL));

-- One row per video: the words with their timings, the look, and two counters.
-- revision rises on every save (rejects an old tab); exported_revision is the revision last burned in.
CREATE TABLE video_captions (
    video_id          uuid PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
    user_id           uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    words             jsonb NOT NULL CHECK (jsonb_typeof(words) = 'array'),
    style             jsonb NOT NULL CHECK (jsonb_typeof(style) = 'object'),
    revision          integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    exported_revision integer CHECK (exported_revision IS NULL OR exported_revision >= 1),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX video_captions_user_idx ON video_captions (user_id);
