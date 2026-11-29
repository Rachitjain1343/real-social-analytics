-- 001: Safe source views for the pipeline.
--
-- The pipeline never reads the app's tables directly. It reads these views,
-- which expose only IDs, dates, categories and flags: no names, emails,
-- password hashes, post text or photos. The views run with their owner's
-- rights, so a role that may read the views still cannot read the tables.

create schema if not exists etl_src;

create or replace view etl_src.users as
select id,
       date_joined,
       last_login,
       is_active,
       is_staff,
       case when password like '!%' then 'google' else 'email' end as signup_method
from public.accounts_user;

create or replace view etl_src.posts as
select id,
       author_id,
       domain,
       created_at,
       (photo_before_id <> '' or photo_after_id <> '') as has_photo,
       (progress is not null)                          as has_chart
from public.social_post;

create or replace view etl_src.reactions as
select id, post_id, user_id, kind, created_at
from public.social_reaction;

create or replace view etl_src.questions as
select id, post_id, asker_id, created_at, answered_at
from public.social_question;

create or replace view etl_src.follows as
select id, follower_id, following_id, created_at
from public.accounts_follow;

create or replace view etl_src.reports as
select id, post_id, resolved, created_at
from public.social_report;
