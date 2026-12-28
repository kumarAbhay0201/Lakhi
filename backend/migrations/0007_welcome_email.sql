-- 0007_welcome_email: remember who has had the welcome email, so it is sent once.
ALTER TABLE app_users ADD COLUMN welcome_email_sent_at timestamptz;
-- People who are already active are not new: do not email them now.
UPDATE app_users SET welcome_email_sent_at = now() WHERE access_status = 'active';
