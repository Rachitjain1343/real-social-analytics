-- 002: The analytics schema: raw copies, marts and run history.
-- Re-runnable: every statement uses "if not exists".

create schema if not exists analytics;

-- ---------- Raw layer: copies of the source views, kept in sync by the pipeline
create table if not exists analytics.raw_users (
    id bigint primary key,
    date_joined timestamptz not null,
    last_login timestamptz,
    is_active boolean not null,
    is_staff boolean not null,
    signup_method text not null
);
create table if not exists analytics.raw_posts (
    id bigint primary key,
    author_id bigint not null,
    domain text not null,
    created_at timestamptz not null,
    has_photo boolean not null,
    has_chart boolean not null
);
create table if not exists analytics.raw_reactions (
    id bigint primary key, post_id bigint not null, user_id bigint not null,
    kind text not null, created_at timestamptz not null
);
create table if not exists analytics.raw_questions (
    id bigint primary key, post_id bigint not null, asker_id bigint not null,
    created_at timestamptz not null, answered_at timestamptz
);
create table if not exists analytics.raw_follows (
    id bigint primary key, follower_id bigint not null, following_id bigint not null,
    created_at timestamptz not null
);
create table if not exists analytics.raw_reports (
    id bigint primary key, post_id bigint not null, resolved boolean not null,
    created_at timestamptz not null
);

-- ---------- Marts: what the dashboard reads (rebuilt on every run)
create table if not exists analytics.daily_kpis (
    day date primary key,
    new_users int not null,
    new_users_google int not null,
    active_users int not null,          -- people who posted, reacted, asked or followed that day
    posts int not null,
    posts_physical int not null,
    posts_academic int not null,
    posts_social int not null,
    posters int not null,
    reactions int not null,
    questions int not null,
    answers int not null,
    follows int not null,
    reports int not null
);
create table if not exists analytics.weekly_kpis (
    week date primary key,              -- Monday of the week, India time
    active_users int not null,          -- distinct people active that week (not a sum of days)
    posts int not null,
    complete boolean not null           -- false for the week still in progress
);
create table if not exists analytics.weekly_forecast (
    metric text not null,               -- active_users / posts
    target_week date not null,          -- Monday of the week being predicted
    horizon int not null,               -- 1 = this week, 2 = next week
    predicted double precision not null,
    lower double precision not null,    -- 80% prediction interval
    upper double precision not null,
    weeks_used int not null,            -- complete weeks the model was fitted on
    slope double precision not null,    -- change per week
    mae double precision,               -- backtest: mean absolute error, one week ahead
    naive_mae double precision,         -- same, for "same as last week"
    model text not null,
    primary key (metric, target_week)
);
create table if not exists analytics.activity_heatmap (
    weekday int not null,               -- 0 = Monday
    hour int not null,                  -- 0-23, India time
    posts int not null,
    primary key (weekday, hour)
);
create table if not exists analytics.activation_funnel (
    step int primary key,
    label text not null,
    users int not null
);
create table if not exists analytics.weekly_retention (
    cohort_week date not null,          -- Monday of the sign-up week
    week_n int not null,                -- 0 = sign-up week
    cohort_size int not null,
    retained int not null,              -- active in week_n
    primary key (cohort_week, week_n)
);
create table if not exists analytics.totals (
    metric text primary key,
    value bigint not null
);

-- ---------- History that must not change when accounts are deleted
create table if not exists analytics.daily_snapshots (
    day date primary key,
    total_users int not null,
    total_posts int not null,
    total_follows int not null,
    taken_at timestamptz not null default now()
);

-- ---------- Pipeline run log (powers "data is N minutes old")
create table if not exists analytics.etl_runs (
    id bigserial primary key,
    started_at timestamptz not null,
    finished_at timestamptz,
    status text not null,               -- running / success / failed
    rows_extracted int,
    rows_deleted int,
    checks_failed text,
    error text
);

-- ---------- A few live counts straight from the app, for the "right now" panel.
-- Runs with its owner's rights, so the dashboard role can read this view
-- without any access to the app's tables.
create or replace view analytics.live_now as
select
    (select count(*) from public.social_post where created_at >= now() - interval '1 hour')  as posts_last_hour,
    (select count(*) from public.social_post where created_at >= date_trunc('day', now() at time zone 'Asia/Kolkata') at time zone 'Asia/Kolkata') as posts_today,
    (select count(*) from public.accounts_user where date_joined >= date_trunc('day', now() at time zone 'Asia/Kolkata') at time zone 'Asia/Kolkata') as signups_today,
    (select count(*) from public.accounts_user where is_active) as total_users,
    now() as checked_at;
