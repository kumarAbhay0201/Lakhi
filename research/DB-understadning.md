# Database understanding for Sublimer

## What this project needs today

Sublimer is an AI-powered video editing product: users upload clips, generate
captioned or otherwise edited videos, and download the finished files. The
pricing page also describes monthly feature quotas and a waiting list.

The current repository is an early foundation, not a persistent video-editing
backend:

- `POST /api/v1/videos/validate` checks an uploaded file with FFprobe, writes it
  to a temporary local file, and deletes that file after validation. It does
  not save uploads, edits, or output videos to a database or object store.
- Google sign-in uses Neon Auth, and the waiting-list flow writes to Neon
  Postgres (`app_users`, `waiting_list`). Supabase is no longer used.
- There is no video-job processing or billing implementation yet.

So the schema below is a recommended starting point for the product as it is
built out. It is not a description of tables that already exist in Neon.

## Recommended architecture

Use the services for different kinds of data:

| Service | Store this there |
| --- | --- |
| Neon Postgres | User profile references, waiting-list entries, edit-job state, and video metadata |
| Neon Object Storage | The actual source and rendered video files |
| Neon Auth | Google sign-in and identity verification (JWT verified by the backend) |

Neon Object Storage is S3-compatible and can store video files. Postgres should
store a video's metadata and its private object key, **not the video bytes**.
The object-storage credentials and the Neon database connection string must
only be used on the backend. The browser should receive short-lived
presigned URLs, not storage credentials or permanent public URLs.

Authentication moved to Neon Auth (managed Better Auth), so users, sessions and
application data now live in the same Neon database. The browser gets a
short-lived JWT; the backend verifies it against the auth service's JWKS and
uses its `sub` (the Neon Auth user UUID) as `app_users.id`. That link is
application-level on purpose: there is no foreign key to the `neon_auth`
schema, so this schema does not depend on its internals.

## How many tables?

Start with **four application tables**:

1. `app_users` — the profile and stable owner ID for application data.
2. `edit_jobs` — every submitted editing task, including failures, for status,
   retries, and future usage accounting.
3. `edit_job_inputs` — the ordered source clips and optional inspiration video
   submitted for each job.
4. `videos` — metadata and object keys for successfully rendered outputs.

Keep a fifth table, `waiting_list`, while the pre-launch waiting-list feature
is active. The current backend already expects this data. It can be retired
after the waiting-list process is no longer needed; do not create a second
copy of the same users just for the list.

Do **not** make a table for every UI screen or add monthly counter columns
before billing is implemented. An effective `plan_code` on `app_users` is
useful from the start; keep its quota limits in application configuration
initially. When real subscriptions are added, add the minimum
subscription/payment records required by the chosen billing provider.

## Suggested schema

This is a starting point for a Neon SQL migration, not something applied by
this document. Use lowercase snake_case table and column names.

```sql
CREATE TABLE app_users (
    id uuid PRIMARY KEY, -- UUID from the current auth provider
    email text NOT NULL,
    display_name text,
    plan_code text NOT NULL DEFAULT 'free'
        CHECK (plan_code IN ('free', 'pro', 'editors_pro')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX app_users_email_lower_uq
    ON app_users (lower(email));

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
```

### Why these relationships?

- A user has many edit jobs and many saved output videos.
- A job can have one to ten ordered source clips and zero or one inspiration
  video. Store each uploaded input in `edit_job_inputs`; do not store video
  bytes in Postgres.
- A job records the work and its outcome. Keep job history even when an old
  output file is removed; this is useful for support and measuring monthly
  feature usage.
- `plan_code` stores the user's effective product plan. The backend maps it to
  entitlements; it is not an authorization role. If admin/support roles are
  needed, model those separately (for example, `user` and `admin`) and do not
  use a plan name as a role.
- A successful job has one final output in this initial model. The output's
  `bucket_name` and `object_key` point to the object; the database does not
  contain the file itself.
- `edit_job_inputs` records temporary uploaded source clips and the optional
  inspiration video. Delete these objects after editing unless a later product
  decision explicitly promises source retention.
- Require one to ten source clips, and ask users to rename them in sequence
  from `1` to `10` (for example, `1.mp4`, `2.mp4`) so the intended order is
  clear. Validate that filenames match their assigned clip numbers. Reject an
  11th source clip and reject a batch when the combined duration of its source
  clips exceeds 180 seconds (three minutes). The optional inspiration video's
  duration does not count toward that source-clip limit. Enforce these batch
  rules in the backend before processing; SQL row constraints alone cannot
  enforce the clip count, filename mapping, or combined duration.
- Ask whether the user has an inspiration video and make that upload section
  optional and skippable by default. A job may have no inspiration video; when
  provided, store it as the single `inspiration` input, separate from the
  numbered clips.
- `waiting_list.user_id` connects a signed-in registrant to an app profile.
  Keep email unique case-insensitively and keep the provider subject unique
  when present. The existing waiting-list endpoint will need to upsert
  `app_users` before inserting into this target schema.
- `updated_at` is not automatically changed by this SQL; set it in the
  application or add a shared update trigger when implementing the migration.

The `videos` index helps list a user's newest saved outputs. A normal SQL
`CHECK` constraint cannot safely enforce “at most five rows per user” because
that rule depends on other rows. Enforce retention in the backend using a
transaction and per-user serialization.

## Plans, quotas, and future loyalty rewards

Use `app_users.plan_code` as the current effective tier, defaulting every new
user to `free`. The supported codes match the pricing page: `free`, `pro`, and
`editors_pro`. Keep each tier's limits in backend configuration for now. Plan
updates must come from trusted backend logic; when subscriptions are added,
update the effective plan from verified billing-provider events, never from a
client-submitted value.

The pricing page has different quotas for different features (for example,
auto-caption and v2 editing), so one `project_counter` cannot enforce them.
Count successful, quota-consuming jobs by `user_id`, `feature_code`, and the
applicable quota period. Use the user's subscription period for paid plans and
a clearly defined calendar period for free plans. Failed, cancelled, and
retried jobs must not accidentally consume multiple units. Keep the completed
job records even when their output video is removed.

Do not reset a single counter at five or one hundred. First define what one
"completed project" means: if one project can have multiple edit jobs, count
distinct projects, not every retry or output. The current schema has no
separate projects table, so either define one successful job as one project
for the initial implementation or add a project identity when the product
needs multiple jobs per project.

The future loyalty idea can award five bonus edits each time a user's count
reaches another 100 completed projects. Keep the lifetime completion history
intact and record each milestone award in a credit/loyalty ledger with a
unique `(user_id, milestone_number)` key. Consume bonus credits separately
from the plan's monthly quotas. This makes awards auditable and prevents
duplicate rewards if a job is retried or concurrent completions cross a
milestone together. Do not add a `project_counter` or loyalty table until this
feature is actually being built; the completed job/project history is the
source of truth.

## Keep the latest five edited videos

Treat “five videos” as **five successfully rendered output videos per user**.
Do not count failed jobs or temporary source uploads as saved videos.

Recommended completion and cleanup flow:

1. Authenticate the user and create an `edit_jobs` row.
2. Upload one to ten source clips named in sequence from `1` to `10` and, if
   provided, the optional inspiration video to a private staging location in
   Neon Object Storage. Reject an 11th clip and enforce a combined
   source-clip duration of at most 180 seconds (three minutes) before starting
   expensive work. The optional inspiration video is not included in that
   duration total.
3. Process the job and upload the finished output under a unique, opaque key,
   for example `users/<user-uuid>/videos/<video-uuid>.mp4`.
4. In one Postgres transaction, lock that user's `app_users` row with
   `SELECT ... FOR UPDATE`, mark the job succeeded, insert the new `videos`
   row, then mark every ready video after position five (ordered by
   `created_at DESC, id DESC`) as `deleting`. Commit the transaction.
5. Delete the marked objects from Object Storage. Delete each corresponding
   `videos` row only after Object Storage confirms the delete. If deletion
   fails, leave the row as `deleting` and retry it with a background cleanup
   task. The user's video list should return only `status = 'ready'`.
6. Delete all temporary input objects (clips and any inspiration video) after
   processing. Also run periodic reconciliation for abandoned staging uploads
   and objects that were uploaded successfully but never recorded in Postgres.

The per-user row lock prevents two concurrent edit completions for the same
user from both deciding that the user is still below the five-video limit.
Keep the object key in the database until the object delete succeeds so a
failed cleanup is recoverable. Since Postgres and Object Storage do not share
one transaction, a `deleting` state and retry are safer than deleting the
database row first.

This favors not losing a newly completed video: the old object is deleted
after the new output is safely stored. There can therefore be a short cleanup
window in which storage contains more than five objects, especially if a
delete is temporarily failing. The UI should still show at most five ready
videos, and retries should bring physical storage back to the intended limit.

Only generate a presigned download URL after checking that the authenticated
user owns the requested `videos` row and that it is `ready`. Use a short
expiry. Never trust a client-supplied object key as authorization.

## Storage and cost notes

The five-output rule controls retained output count; it does not impose a
fixed storage cost. A useful rough estimate is:

```text
retained output storage ~= active users x 5 x average output size
```

For example, the same five-file cap is much more expensive if each output is
several gigabytes than if each is a compact social-media export. Set and
measure output-size limits, choose sensible export quality, and monitor
Object Storage usage and download/egress costs. The current API validates an
individual upload up to 500 MiB and 180 seconds, but it does not yet accept or
track a multi-clip batch, enforce the combined three-minute source-clip limit,
enforce a separate rendered-output limit, or persist uploaded or rendered
files.

As of 2026-12-12, Neon's pricing documentation lists 5 GB of Object Storage per
project on Free and $0.023/GB-month on Launch and Scale. For illustration,
1,000 users retaining five 150 MB outputs each is about 750 GB, or roughly
$17.25/month at that listed storage rate, before transfer, request, and other
charges. Treat this as a planning estimate only; check current pricing and
metering before launch.

Neon's Object Storage uses an S3-compatible API, but it is not every feature of
AWS S3. Check current Neon region, plan, limits, and supported operations
before deciding on upload size, browser upload strategy, lifecycle cleanup, or
production availability. Use multipart/resumable uploads for large videos
rather than loading an entire file into application memory. Keep buckets
private and narrow the allowed CORS origins when browsers upload/download
directly with presigned URLs.

Neon's current S3 compatibility documentation describes `DeleteObject` as a
soft delete on the current branch. Therefore, a successful delete request and
removing a `videos` row do not by themselves prove that storage is physically
reclaimed or billing immediately drops. Verify how soft-deleted objects and
retained branches affect storage metering and permanent erasure before relying
on the five-video rule as a hard storage-cost cap. Neon branches also inherit
the parent's objects when created, so use isolated non-production storage and
do not give preview environments access to production user media.

## Security and operations

- Never put a Neon database URL, Neon storage secret, or service credential in
  a `NEXT_PUBLIC_*` environment variable or in client-side code.
- Prefer backend-mediated or short-lived presigned access. Authenticate every
  database operation and scope it by `user_id`.
- Store normalized email addresses; do not store passwords or duplicate
  authentication credentials in `app_users`.
- Keep database migrations in version control and apply them to development
  before production. Use separate Neon branches/projects or credentials for
  local, preview, and production work.
- Add retention cleanup monitoring: count rows stuck in `deleting`, failed
  object deletions, staging objects, and database/object-store mismatches.
- Define account deletion as an explicit workflow: delete the user's objects,
  then their videos/jobs/profile, and retry any storage failure. A SQL cascade
  alone cannot delete external objects.

## Changes needed from the current implementation

1. ~~Replace Supabase waiting-list access with Neon queries~~ **Done:**
   `backend/app/waiting_list.py` verifies the Neon Auth JWT, upserts
   `app_users`, then inserts/finds `waiting_list`, with parameterized SQL.
2. ~~Migrate existing Supabase rows~~ **Skipped:** there were no real signups.
3. ~~Add a Neon Postgres driver/repository layer~~ **Done** (`db.py`,
   `repository.py`, `DATABASE_URL`). Configuration for the
   connection string: Use the provider's recommended pooled connection string
   for serverless deployments, and keep it backend-only.
4. Replace the validation-only upload flow with explicit job, multi-input
   staging-upload, processing, output-upload, and retention steps. Accept one
   to ten clips named sequentially from `1` to `10`, with a combined duration
   of at most three minutes; reject an 11th clip or a longer batch. Ask whether
   the user has an inspiration video, but make that upload optional. Do not
   describe the current endpoint as storing videos: it only validates and
   removes a temporary file.
5. Add Neon Object Storage credentials/configuration to the backend only.
   (Supabase credentials and client code have already been removed.)
6. Add tests for ownership checks, clip numbering and the ten-clip maximum,
   rejecting batches over three minutes, optional inspiration inputs, a sixth
   successful output replacing the oldest, concurrent finalizations, failed
   object deletion/retry, and cleanup of temporary input files.

## Official Neon references

- [Neon Object Storage overview](https://neon.com/docs/storage/overview)
- [Neon S3 compatibility](https://neon.com/docs/storage/s3-compatibility)
- [Neon Object Storage authentication](https://neon.com/docs/storage/authentication)
- [Neon object uploads and downloads](https://neon.com/docs/storage/objects)
- [Neon plans and pricing](https://neon.com/docs/introduction/plans#object-storage)
