-- 003: Least-privilege roles. Passwords are NOT in this file: scripts/setup_db.py
-- sets them from environment variables, so they never reach git.
--
--   etl_pipeline      reads etl_src views; reads and writes the analytics schema
--   dashboard_reader  reads the analytics schema only
-- Neither role can read or change the app's own tables.

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'etl_pipeline') then
        create role etl_pipeline login;
    end if;
    if not exists (select 1 from pg_roles where rolname = 'dashboard_reader') then
        create role dashboard_reader login;
    end if;
end $$;

-- Keep both roles out of the app's data, whatever defaults the database has.
revoke all on all tables in schema public from etl_pipeline, dashboard_reader;
revoke create on schema public from etl_pipeline, dashboard_reader;

-- Pipeline: read the safe views
grant usage on schema etl_src to etl_pipeline;
grant select on all tables in schema etl_src to etl_pipeline;

-- Pipeline: maintain the analytics tables (but not create or drop them)
grant usage on schema analytics to etl_pipeline;
grant select, insert, update, delete, truncate on all tables in schema analytics to etl_pipeline;
grant usage, select on all sequences in schema analytics to etl_pipeline;

-- Dashboard: read analytics only
grant usage on schema analytics to dashboard_reader;
grant select on all tables in schema analytics to dashboard_reader;

-- Safety limits
alter role etl_pipeline set statement_timeout = '120s';
alter role dashboard_reader set statement_timeout = '20s';
alter role dashboard_reader set default_transaction_read_only = on;
