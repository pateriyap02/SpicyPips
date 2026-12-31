-- Run in your own Supabase project's SQL editor before enabling customer login.
-- User identities belong to Supabase Auth; owner/admin access is separate.
begin;
create table if not exists public.user_workspaces (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  watchlist text[] not null default '{}',
  preferences jsonb not null default '{"sort":"recent"}'::jsonb,
  updated_at timestamptz not null default now(),
  constraint watchlist_size check (cardinality(watchlist) <= 1000),
  constraint preferences_object check (jsonb_typeof(preferences) = 'object')
);
create table if not exists public.saved_reports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title text not null check (char_length(title) between 1 and 160),
  snapshot jsonb not null check (jsonb_typeof(snapshot) = 'object'),
  created_at timestamptz not null default now()
);
create index if not exists saved_reports_owner_created on public.saved_reports(user_id, created_at desc);
alter table public.user_workspaces enable row level security;
alter table public.user_workspaces force row level security;
alter table public.saved_reports enable row level security;
alter table public.saved_reports force row level security;
revoke all on public.user_workspaces, public.saved_reports from public, anon;
grant select, insert, update, delete on public.user_workspaces, public.saved_reports to authenticated;
drop policy if exists workspace_owner on public.user_workspaces;
create policy workspace_owner on public.user_workspaces for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
drop policy if exists report_owner on public.saved_reports;
create policy report_owner on public.saved_reports for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
commit;
