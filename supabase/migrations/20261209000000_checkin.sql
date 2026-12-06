-- Daily "I'm okay" check-in. checkin_time (elder's local time) is opt-in: null = no check-in expected.
-- The backend sweep (/api/cron/checkin-sweep) alerts caregivers once per day when it passes unconfirmed.
alter table public.profiles
  add column if not exists last_checkin_at timestamptz,
  add column if not exists checkin_time time,
  add column if not exists checkin_alerted_on date;

-- Same schedule as agewell-reminders, but every 15 minutes. Needs vault secret 'checkin_url'
-- (https://<backend host>/api/cron/checkin-sweep); reuses 'cron_secret'. Idempotent.
select cron.schedule('agewell-checkin-sweep', '*/15 * * * *', $job$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'checkin_url'),
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'X-Cron-Secret', (select decrypted_secret from vault.decrypted_secrets where name = 'cron_secret')),
    body := '{}'::jsonb,
    timeout_milliseconds := 30000)
  where exists (select 1 from vault.decrypted_secrets where name = 'checkin_url')
    and exists (select 1 from vault.decrypted_secrets where name = 'cron_secret');
$job$);
