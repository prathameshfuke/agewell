-- Refill reminders. Idempotent.
-- medications.pills_remaining is optional (null = not tracked). Marking a dose taken decrements it; once fewer
-- than 3 days of doses are left, refill_tick() (called by /api/cron/reminders) returns the medicine once so the
-- backend can push to the elder and their linked caregivers. Raising the count re-arms the reminder.

alter table public.medications add column if not exists pills_remaining integer check (pills_remaining >= 0);
alter table public.medications add column if not exists refill_notified_at timestamptz;

create or replace function public.take_pill()
returns trigger
language plpgsql security definer set search_path = public
as $$
begin
  if new.status = 'taken' and (tg_op = 'INSERT' or old.status is distinct from 'taken') then
    update medications set pills_remaining = greatest(pills_remaining - 1, 0)
    where id = new.medication_id and pills_remaining is not null;
  end if;
  return new;
end;
$$;

drop trigger if exists adherence_take_pill on public.adherence_logs;
create trigger adherence_take_pill after insert or update of status on public.adherence_logs
  for each row execute function public.take_pill();

create or replace function public.rearm_refill()
returns trigger
language plpgsql set search_path = public
as $$
begin
  if new.pills_remaining >= 3 * coalesce(array_length(new.schedule_times, 1), 1) then
    new.refill_notified_at := null;
  end if;
  return new;
end;
$$;

drop trigger if exists medications_rearm_refill on public.medications;
create trigger medications_rearm_refill before update of pills_remaining on public.medications
  for each row execute function public.rearm_refill();

-- Low-stock medicines not yet announced: marks them announced and returns who to tell.
create or replace function public.refill_tick()
returns table (medication_id uuid, elder_id uuid, medication_name text, pills_remaining integer, recipients uuid[])
language sql security definer set search_path = public
as $$
  with low as (
    update medications m set refill_notified_at = now()
    where m.is_active is not false and m.refill_notified_at is null and m.pills_remaining is not null
      and m.pills_remaining < 3 * coalesce(array_length(m.schedule_times, 1), 1)
    returning m.id, m.user_id, m.name, m.pills_remaining
  )
  select low.id, low.user_id, low.name, low.pills_remaining,
         array[low.user_id] || coalesce((select array_agg(cl.caregiver_id) from caregiver_links cl
                                         where cl.elder_id = low.user_id and cl.status = 'active'
                                           and cl.caregiver_id is not null), '{}')
  from low;
$$;

revoke execute on function public.refill_tick() from public, anon, authenticated;
grant execute on function public.refill_tick() to service_role;
