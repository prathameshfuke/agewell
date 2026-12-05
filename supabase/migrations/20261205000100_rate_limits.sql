-- Rate limits that survive restarts and are shared by every backend instance. Idempotent.
-- Only the backend (service_role) calls rate_limit_hit(); clients cannot read or write the table.

create table if not exists public.rate_limit_events (
  key text not null,
  at  timestamptz not null default now()
);
create index if not exists rate_limit_events_key_at_idx on public.rate_limit_events (key, at);
alter table public.rate_limit_events enable row level security;  -- no policies: service_role only
revoke all on public.rate_limit_events from public, anon, authenticated;

-- Seconds the caller must wait (0 = allowed). When allowed and p_record, the hit is counted.
-- p_record = false only checks (used for "too many wrong pairing codes").
create or replace function public.rate_limit_hit(p_key text, p_limit int, p_window_seconds int, p_record boolean default true)
returns int
language plpgsql security definer set search_path = public
as $$
declare
  oldest timestamptz;
  hits int;
begin
  perform pg_advisory_xact_lock(hashtext(p_key));  -- concurrent requests for one key count one at a time
  delete from rate_limit_events where key = p_key and at < now() - make_interval(secs => p_window_seconds);
  if random() < 0.01 then
    delete from rate_limit_events where at < now() - interval '1 day';  -- ponytail: lazy sweep of dead keys
  end if;
  select count(*), min(at) into hits, oldest from rate_limit_events where key = p_key;
  if hits >= p_limit then
    return greatest(1, ceil(extract(epoch from oldest + make_interval(secs => p_window_seconds) - now()))::int);
  end if;
  if p_record then
    insert into rate_limit_events (key) values (p_key);
  end if;
  return 0;
end;
$$;

revoke execute on function public.rate_limit_hit(text, int, int, boolean) from public, anon, authenticated;
grant execute on function public.rate_limit_hit(text, int, int, boolean) to service_role;
