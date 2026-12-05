-- Calls the backend reminder endpoint every minute. Supabase only (pg_cron + pg_net). Idempotent.
-- The URL and shared secret live in Supabase Vault, never in git. Set them once in the SQL editor:
--   select vault.create_secret('https://<backend host>/api/cron/reminders', 'reminder_url');
--   select vault.create_secret('<same value as CRON_SECRET on the backend>', 'cron_secret');
-- Until both exist the job does nothing.

create extension if not exists pg_cron;
create extension if not exists pg_net;

select cron.schedule('agewell-reminders', '* * * * *', $job$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'reminder_url'),
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'X-Cron-Secret', (select decrypted_secret from vault.decrypted_secrets where name = 'cron_secret')),
    body := '{}'::jsonb,
    timeout_milliseconds := 30000)
  where exists (select 1 from vault.decrypted_secrets where name = 'reminder_url')
    and exists (select 1 from vault.decrypted_secrets where name = 'cron_secret');
$job$);
