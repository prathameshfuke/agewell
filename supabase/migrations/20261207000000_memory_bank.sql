-- Memory bank: short facts about an elder (people, places, routines, stories) that the elder or a linked
-- caregiver saves, and that the voice assistant reads to answer "who is ...", "where did I keep ...".
-- Idempotent.

create table if not exists public.memories (
  id uuid primary key default gen_random_uuid(),
  elder_id uuid not null references public.profiles(id) on delete cascade,
  created_by uuid references public.profiles(id) on delete set null,
  category text not null default 'note' check (category in ('person', 'place', 'routine', 'health', 'story', 'note')),
  content text not null check (char_length(btrim(content)) between 1 and 1000),
  source text not null default 'typed' check (source in ('typed', 'assistant')),
  created_at timestamptz not null default now()
);
create index if not exists memories_elder_created_idx on public.memories (elder_id, created_at desc);

alter table public.memories enable row level security;

-- The elder and their active caregivers (can_access_user) share one memory bank.
drop policy if exists memories_select on public.memories;
drop policy if exists memories_insert on public.memories;
drop policy if exists memories_update on public.memories;
drop policy if exists memories_delete on public.memories;
create policy memories_select on public.memories for select using (public.can_access_user(elder_id));
create policy memories_insert on public.memories for insert
  with check (created_by = auth.uid() and public.can_access_user(elder_id));
create policy memories_update on public.memories for update
  using (public.can_access_user(elder_id)) with check (public.can_access_user(elder_id));
create policy memories_delete on public.memories for delete using (public.can_access_user(elder_id));

revoke all on public.memories from anon;
grant select, insert, update, delete on public.memories to authenticated;
