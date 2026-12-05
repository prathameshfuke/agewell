-- Cache for paid AI calls (Sarvam/Bhashini speech, assistant replies), so the same request is paid for once.
-- Written and read only by the backend (service_role). Expired rows are pruned by the backend. Idempotent.

create table if not exists public.ai_cache (
  key text primary key,
  value text not null,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);
create index if not exists ai_cache_expires_idx on public.ai_cache (expires_at);

alter table public.ai_cache enable row level security;
revoke all on public.ai_cache from public, anon, authenticated;
grant select, insert, update, delete on public.ai_cache to service_role;
