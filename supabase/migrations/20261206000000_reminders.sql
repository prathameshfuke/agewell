-- Medication reminders that fire without the app being open. Idempotent.
--
-- reminder_tick() is called every minute (see 20261206000100_reminder_cron.sql -> backend /api/cron/reminders):
--   1. creates today's adherence_logs for doses that are due, in the elder's own timezone
--   2. marks doses due in the last 30 minutes as reminded, once, and returns them so the backend can push
--   3. marks doses still pending 30 minutes after their time as missed, adds an alert on the elder (caregiver
--      dashboards show the elder's alerts live) and returns them so the backend can push to the care team
-- Logs older than a day are marked missed quietly (no alert, no push), so an old backlog floods nobody.

alter table public.profiles add column if not exists timezone text not null default 'Asia/Kolkata';
alter table public.adherence_logs add column if not exists reminded_at timestamptz;
-- Used by the SOS button; older installs got these from loose scripts, fresh ones from here.
alter table public.profiles add column if not exists emergency_contact_name text;
alter table public.profiles add column if not exists emergency_contact_phone text;

-- Browser push subscriptions. Written only by the backend (service_role), so no client policies.
create table if not exists public.push_subscriptions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null references public.profiles(id) on delete cascade,
  endpoint   text not null unique,
  p256dh     text not null,
  auth       text not null,
  created_at timestamptz not null default now()
);
create index if not exists push_subscriptions_user_idx on public.push_subscriptions (user_id);
alter table public.push_subscriptions enable row level security;
revoke all on public.push_subscriptions from public, anon, authenticated;

-- A profile's timezone, or India time when it is empty or not a real zone (one bad row must not stop every reminder).
create or replace function public.safe_tz(p_tz text)
returns text
language sql stable set search_path = public
as $$
  select case when exists (select 1 from pg_timezone_names where name = p_tz) then p_tz else 'Asia/Kolkata' end;
$$;

create or replace function public.reminder_tick(p_now timestamptz default now(), p_grace interval default interval '30 minutes')
returns table (kind text, log_id uuid, elder_id uuid, medication_name text, dose_time text, recipients uuid[])
language plpgsql security definer set search_path = public
as $$
begin
  -- 1. Today's due doses. Only doses after the medicine was added, so a new medicine does not report
  --    this morning's dose as missed.
  insert into adherence_logs (medication_id, scheduled_time, status)
  select m.id, d.at, 'pending'
  from medications m
  join profiles p on p.id = m.user_id
  cross join lateral (select public.safe_tz(p.timezone) as tz) z
  cross join lateral unnest(m.schedule_times) as t(hhmm)
  cross join lateral (select ((p_now at time zone z.tz)::date + t.hhmm::time) at time zone z.tz as at) d
  where m.is_active is not false
    and t.hhmm ~ '^([01]?[0-9]|2[0-3]):[0-5][0-9]$'
    and d.at <= p_now
    and d.at >= m.created_at
  on conflict (medication_id, scheduled_time) do nothing;

  -- 2. Remind once, while the dose is within the grace window.
  return query
  with due as (
    update adherence_logs l set reminded_at = p_now
    from medications m
    where m.id = l.medication_id and l.status = 'pending' and l.reminded_at is null and m.is_active is not false
      and l.scheduled_time <= p_now and l.scheduled_time > p_now - p_grace
    returning l.id, m.user_id, m.name, l.scheduled_time
  )
  select 'due'::text, due.id, due.user_id, due.name,
         to_char(due.scheduled_time at time zone public.safe_tz(p.timezone), 'HH24:MI'),
         array[due.user_id]
  from due join profiles p on p.id = due.user_id;

  -- 3. Missed: still pending after the grace window. (A data-modifying WITH always runs, referenced or not.)
  return query
  with missed as (
    update adherence_logs l set status = 'missed'
    from medications m
    where m.id = l.medication_id and l.status = 'pending' and l.scheduled_time <= p_now - p_grace
      and m.is_active is not false  -- a stopped medicine neither reminds nor alerts
    returning l.id, m.user_id, m.name, l.scheduled_time
  ),
  recent as (
    select missed.id, missed.user_id, missed.name,
           to_char(missed.scheduled_time at time zone public.safe_tz(p.timezone), 'HH24:MI') as hhmm
    from missed join profiles p on p.id = missed.user_id
    where missed.scheduled_time > p_now - interval '1 day'
  ),
  alerted as (
    insert into alerts (user_id, alert_type, severity, title, message)
    select r.user_id, 'medication', 'medium', 'Missed dose: ' || r.name,
           r.name || ' was due at ' || r.hhmm || ' and was not marked as taken.'
    from recent r
  )
  select 'missed'::text, r.id, r.user_id, r.name, r.hhmm,
         array[r.user_id] || coalesce((select array_agg(cl.caregiver_id) from caregiver_links cl
                                       where cl.elder_id = r.user_id and cl.status = 'active'
                                         and cl.caregiver_id is not null), '{}')
  from recent r;
end;
$$;

revoke execute on function public.reminder_tick(timestamptz, interval) from public, anon, authenticated;
grant execute on function public.reminder_tick(timestamptz, interval) to service_role;
