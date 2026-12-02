# Real Social Analytics

An end-to-end **data pipeline and dashboard** for [Real Social](https://realsocial.co.in), a social app where people post only their real progress in physical, academic and social life.

Every 15 minutes, a Python pipeline **extracts** new activity from the app's production PostgreSQL database, **transforms** it with pandas into analytics tables, checks the data quality, and **loads** the results. A Streamlit dashboard reads those tables to show growth, content, engagement and retention, and a scikit-learn linear regression forecasts next week's active users and posts.

```mermaid
flowchart LR
    subgraph App["Real Social app (Django + PostgreSQL on Supabase)"]
        T[(App tables)] --> V["etl_src views<br/>safe columns only"]
    end
    subgraph GA["GitHub Actions · every 15 min"]
        E[Extract<br/>incremental] --> X[Transform<br/>pandas] --> M[Forecast<br/>scikit-learn] --> C{Data-quality<br/>checks} -->|pass| L[Load]
        C -->|fail| F[Run marked failed,<br/>last good data kept]
    end
    V -->|etl_pipeline role| E
    L --> A[("analytics schema<br/>raw · marts · snapshots · run log")]
    A -->|dashboard_reader role| D[Streamlit dashboard]
    T -. live counts view .-> D
```

## What the dashboard shows

| Page | Questions it answers |
|---|---|
| **Overview** | How many people are using it right now (live)? Is the user base growing? How active are people each day? |
| **Content** | What do people post about (physical / academic / social)? When during the week do they post? |
| **Engagement** | Do people react, ask "how did you do it?", answer and follow each other? |
| **Retention & funnel** | Do new users make a first post, a second, a habit? Do they come back in later weeks? |
| **Forecast** | How many active users and posts should we expect next week, how sure is that, and does the model beat a naive guess? |
| **Pipeline health** | Is the data fresh? Did recent runs pass their checks? |

## Design decisions

- **Incremental extract with a watermark.** Event tables only grow, so each run reads rows with an id above the highest one already loaded, plus a 1-hour overlap. The overlap catches rows whose transaction committed late; upserts make re-reading them harmless.
- **Deletions are reconciled.** When a user deletes their account, the app deletes their data. Each run removes raw rows that no longer exist in the source, so the marts never count deleted data.
- **History that cannot change.** Because deletions rewrite the past, a `daily_snapshots` table records each day's totals once, and past days are never updated.
- **Idempotent, all-or-nothing runs.** Extract, transform, checks and load share one transaction. A failed run changes nothing, and running twice gives the same result.
- **Data-quality gates.** Runs stop on duplicate ids, future timestamps, unexpected categories, rows pointing to users that don't exist, totals that don't add up, or a funnel that widens. The dashboard keeps showing the last good data.
- **Least privilege and data minimisation.** The pipeline never touches the app's tables directly. It reads `etl_src` views that expose only ids, timestamps, categories and flags: no names, emails, password hashes, post text or photos. Two database roles separate the pipeline (read views, write analytics) from the dashboard (read analytics only, read-only transactions).
- **"Live" without a streaming stack.** The charts update every 15 minutes through the pipeline. A small database view gives a few counts straight from the app, which the dashboard refreshes every 30 seconds.
- **Forecast that is honest about little data.** A scikit-learn `LinearRegression` fits a trend through the last 12 complete weeks (the week in progress is never used to fit) and predicts this week and next week, with an 80% prediction interval that widens further out. It only runs once there are 4 complete weeks. A walk-forward backtest refits on the weeks before each recent week, predicts it, and compares the error with "same as last week", so the dashboard says plainly whether the model is earning its keep. Weekly active users are counted as distinct people per week, not summed from daily counts. Forecasts go through the same data-quality gate (no negatives, prediction inside its interval).
- **Time zones.** The app's "day" is the Indian calendar day, so all timestamps are converted to `Asia/Kolkata` before grouping by day, week or hour.
- **Accessible charts.** One fixed colour per area across every chart, colour palettes checked for colour-blind separation and contrast, a hover tooltip on every mark, and a table view under each chart.

## Project layout

```
pipeline/        extract.py · transform.py · forecast.py · checks.py · load.py · run.py
sql/             001 source views · 002 analytics schema · 003 roles
dashboard/       Streamlit app (app.py + one file per page)
tests/           pytest tests for the transforms, forecast and checks
scripts/         setup_db.py (one-time database setup)
.github/workflows/pipeline.yml   the 15-minute schedule
```

## Running it

```bash
python -m venv .venv && .venv/Scripts/activate      # or source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # set ADMIN_DATABASE_URL
python scripts/setup_db.py  # creates the views, analytics schema and roles; fills in .env
pytest                      # transform tests, no database needed
python -m pipeline.run      # one pipeline run
streamlit run dashboard/app.py
```

In production, `PIPELINE_DATABASE_URL` is a GitHub Actions secret, and `DASHBOARD_DATABASE_URL` is a Streamlit Cloud secret. The admin URL is only used once, locally, by `setup_db.py`.

## Tech

Python · pandas · SQLAlchemy · PostgreSQL (Supabase) · GitHub Actions · Streamlit · Altair · pytest · scikit-learn
