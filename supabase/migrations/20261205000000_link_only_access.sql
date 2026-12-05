-- Access to an elder's data comes only from an active caregiver_links row. Idempotent.
--
-- Before: can_access_user() and current_linked_elderly_id() also trusted profiles.linked_elderly_id, which
-- was never cleared when a link was revoked, so a removed caregiver kept full access.
-- Now: profiles.linked_elderly_id is only "which elder the caregiver UI shows". It grants nothing, and it is
-- cleared (or moved to another active elder) when its link stops being active.
-- Clients can no longer insert or update caregiver_links; the backend (service_role) does that.
--
-- Run after 20261111000500_rls_hardening.sql. Caregivers whose only connection was linked_elderly_id (no
-- active link row) lose access: list them first with the audit query in that file.

create or replace function public.current_linked_elderly_id()
returns uuid
language sql stable security definer set search_path = public
as $$
  select cl.elder_id
  from public.caregiver_links cl
  where cl.caregiver_id = auth.uid() and cl.status = 'active'
  order by (cl.elder_id = (select p.linked_elderly_id from public.profiles p where p.id = auth.uid())) desc nulls last,
           cl.linked_at desc nulls last, cl.created_at desc
  limit 1;
$$;

create or replace function public.can_access_user(target_user_id uuid)
returns boolean
language sql stable security definer set search_path = public
as $$
  select target_user_id = auth.uid()
      or exists (select 1 from public.caregiver_links cl
                 where cl.caregiver_id = auth.uid() and cl.elder_id = target_user_id and cl.status = 'active');
$$;

-- When a link stops being active, point the caregiver at another active elder or at nobody.
create or replace function public.clear_revoked_link()
returns trigger
language plpgsql security definer set search_path = public
as $$
begin
  if old.status = 'active' and old.caregiver_id is not null
     and (tg_op = 'DELETE' or new.status <> 'active' or new.caregiver_id is distinct from old.caregiver_id) then
    update public.profiles p
    set linked_elderly_id = (
          select cl.elder_id from public.caregiver_links cl
          where cl.caregiver_id = old.caregiver_id and cl.status = 'active' and cl.id <> old.id
          order by cl.linked_at desc nulls last limit 1),
        updated_at = now()
    where p.id = old.caregiver_id and p.linked_elderly_id = old.elder_id;
  end if;
  return coalesce(new, old);
end;
$$;

drop trigger if exists clear_revoked_link on public.caregiver_links;
create trigger clear_revoked_link
  after update or delete on public.caregiver_links
  for each row execute function public.clear_revoked_link();

-- Clients only read links. Creating, joining and revoking go through /api/link (service_role).
drop policy if exists "Elders can create caregiver links" on public.caregiver_links;
drop policy if exists "Elders can update caregiver links" on public.caregiver_links;

-- Clear pointers that no active link backs (revoked before this migration, or legacy). Only the pointer
-- is cleared; no rows are deleted.
update public.profiles p
set linked_elderly_id = null, updated_at = now()
where p.linked_elderly_id is not null and not exists (
  select 1 from public.caregiver_links cl
  where cl.caregiver_id = p.id and cl.elder_id = p.linked_elderly_id and cl.status = 'active');

revoke execute on function public.clear_revoked_link() from public, anon, authenticated;

-- Medications: any active link, not only the elder the UI points at (caregivers can have several elders).
drop policy if exists "Caregivers can manage linked medications" on public.medications;
create policy "Caregivers can manage linked medications" on public.medications for all
  using (public.can_access_user(user_id));
