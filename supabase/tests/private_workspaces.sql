-- Optional smoke test for Supabase SQL editor AFTER the migration.
-- Everything, including the two temporary auth identities, rolls back.
begin;
insert into auth.users(id, email) values
 ('fe30ab17-fc75-4883-8712-d242f72df001', 'rls-test-a@example.invalid'),
 ('fe30ab17-fc75-4883-8712-d242f72df002', 'rls-test-b@example.invalid');
set local role authenticated;
select set_config('request.jwt.claims', '{"sub":"fe30ab17-fc75-4883-8712-d242f72df001","role":"authenticated"}', true);
insert into public.user_workspaces(watchlist) values (array['AAA']);
insert into public.saved_reports(title, snapshot) values ('A private report', '{"signals":[]}');
select set_config('request.jwt.claims', '{"sub":"fe30ab17-fc75-4883-8712-d242f72df002","role":"authenticated"}', true);
do $$
declare affected integer;
begin
  if exists(select 1 from public.user_workspaces) or exists(select 1 from public.saved_reports) then
    raise exception 'FAIL: user B can see user A data';
  end if;
  update public.user_workspaces set watchlist=array['STOLEN'] where user_id='fe30ab17-fc75-4883-8712-d242f72df001';
  get diagnostics affected = row_count;
  if affected <> 0 then raise exception 'FAIL: user B can update user A data'; end if;
  delete from public.saved_reports;
  get diagnostics affected = row_count;
  if affected <> 0 then raise exception 'FAIL: user B can delete user A reports'; end if;
  begin
    insert into public.saved_reports(user_id,title,snapshot) values ('fe30ab17-fc75-4883-8712-d242f72df001','Spoofed','{}');
    raise exception 'FAIL: user B can insert as user A';
  exception when insufficient_privilege then null;
  end;
end $$;
insert into public.user_workspaces(watchlist) values (array['BBB']);
reset role;
set local role anon;
do $$
begin
  begin
    perform * from public.user_workspaces;
    raise exception 'FAIL: anonymous can read workspaces';
  exception when insufficient_privilege then null;
  end;
end $$;
reset role;
rollback;
