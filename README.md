# nl-job-hunter

A daily job scout for the Netherlands that keeps only roles a non-Dutch speaker can
actually do. It collects vacancies, hard-filters Dutch-language requirements and
senior roles, scores what remains, stores everything in SQLite, and produces a
ranked shortlist as Markdown, HTML, email and/or Telegram.

Built for junior-to-medior **data**, **BI**, **data engineering**, **Oracle /
PL/SQL**, **retail systems**, **traineeship** and **data-entry/admin** roles around
Utrecht and Amsterdam.

---

## What it does

1. **Collects** from public APIs, Dutch job boards, ATS feeds (Greenhouse, Lever,
   Ashby, Workable, SmartRecruiters, Recruitee, Personio, Workday) and company
   career pages.
2. **Rejects** postings that explicitly require Dutch, postings written mainly in
   Dutch, Dutch-language data-entry roles, senior/lead/manager titles, 5+ year
   requirements, non-target locations and evergreen recruitment-agency adverts.
3. **Scores** each remaining job from 0–100 using configurable weights for role,
   skills, seniority, location, freshness, salary, English environment and
   sponsorship.
4. **Deduplicates** across sources using canonical URLs plus fuzzy company/title
   matching.
5. **Reports** the top 20–30 jobs grouped by category with match reasons and
   direct apply links.
6. **Tracks** every job with a status: `new`, `applied`, `ignored`, `interview` or
   `rejected`.

The default run is polite: HTTP caching, rate limiting, retries with backoff,
robots.txt checks and a realistic user agent. Sites that block automation are
skipped by policy rather than circumvented.

---

## Quick start

Requirements: Python 3.11+ (3.12 recommended), `pip` or [`uv`](https://docs.astral.sh/uv/).

```bash
git clone <your-repo> nl-job-hunter
cd nl-job-hunter
cp .env.example .env          # optional credentials and delivery settings

uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev]'

# optional: preview a run without writing to the database or sending reports
.venv/bin/jobhunter run --dry-run --no-notify

# real run: saves jobs, writes reports/, sends enabled notifications
.venv/bin/jobhunter run
```

Without `uv`:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/jobhunter run
```

The first run can take a few minutes because many sources are queried. Reports are
written to `reports/YYYY-MM-DD.md` and `reports/YYYY-MM-DD.html`.

### Try a single source

```bash
.venv/bin/jobhunter run --sources arbeitnow,jobbird,iamexpat --dry-run --no-notify
```

### Run the tests

```bash
.venv/bin/pytest
.venv/bin/ruff check src tests
```

---

## CLI

| Command | What it does |
|---|---|
| `jobhunter run` | Fetch, filter, score, store and report |
| `jobhunter run --dry-run` | Same pipeline without DB writes, reports or delivery |
| `jobhunter run --sources arbeitnow,jobbird` | Only run selected sources |
| `jobhunter run --no-notify` | Write reports but skip email/Telegram |
| `jobhunter list` | List stored jobs (default status `new`) |
| `jobhunter list --status all --limit 100` | All jobs |
| `jobhunter list --category oracle` | Filter by category |
| `jobhunter show 12` | Full details, reasons and description for one job |
| `jobhunter applied 12` | Mark as applied |
| `jobhunter ignore 12` | Mark as ignored |
| `jobhunter interview 12` | Mark as interview |
| `jobhunter reject 12` | Mark as rejected |
| `jobhunter reopen 12` | Move back to `new` |
| `jobhunter report --date 2026-11-30` | Regenerate a report from SQLite |
| `jobhunter sheet-sync` | Append every stored job that is missing from Google Sheets |
| `jobhunter sources` | Show all plugins and whether they are enabled |
| `jobhunter runs` | Recent run history and statistics |

Add `--json` to `run`, `list`, `show`, `sheet-sync`, `sources` or `runs` for
machine-readable output. Use `jobhunter --config /path/to/config.yaml ...` to
run another profile. Pass `--no-sheet` to a run to skip the spreadsheet append.

---

## How filtering works

Every listing passes through these gates, in order:

1. **Required fields** — title, company and URL must exist.
2. **Age** — postings older than `search.max_age_days` (default 7) are dropped.
3. **Adjacent titles** — `filters.exclude_title_terms` removes controllers,
   accountants, recruiters, warehouse staff, teachers, etc.
4. **Evergreen/agency adverts** — talent-pool and open-application posts are
   removed, especially when posted by a listed agency.
5. **Location** — Utrecht/Amsterdam are primary; Amersfoort, Hilversum,
   Almere, Amstelveen, Leiden, Delft and similar commute cities are acceptable;
   Rotterdam, The Hague and Breda are allowed but score lower; other Dutch cities
   and foreign locations are rejected. Remote roles are accepted only from known
   NL employers.
6. **Role category** — the title/description must match a configured category.
7. **Seniority** — senior/lead/principal/manager/architect/director/staff/VP
   titles are rejected, as are postings asking for more than
   `seniority.max_years` (default 4).
8. **Language** — explicit Dutch requirements are hard-rejected; postings written
   mainly in Dutch are rejected; "Dutch is a plus" is accepted but penalised;
   genuinely ambiguous postings are rejected unless the optional LLM fallback is
   enabled and resolves them.

### Language rules

The language filter is rules-first and deliberately conservative:

- 60+ English and Dutch requirement phrases, including negations
  ("Dutch is not required") and "plus" forms ("Nederlands is een pré").
- `langdetect` plus Dutch/English stopword heuristics determine whether the
  description is mainly Dutch.
- Data-entry/admin categories use a stricter Dutch threshold.
- Short ambiguous descriptions are dropped rather than guessed, unless
  `language.llm.enabled: true` and an API key is present.
- The LLM is called **only** for ambiguous cases, never to override a clear
  rule-based decision.

You can extend the phrase lists in `config.yaml`:

```yaml
language:
  extra_dutch_required_patterns:
    - "Dutch is our working language"
  extra_dutch_plus_patterns:
    - "Nederlands is mooi meegenomen"
```

---

## Scoring

Each component is scored 0–100 and combined with configurable weights:

```yaml
scoring:
  weights:
    role: 30
    skills: 20
    seniority: 12
    location: 15
    freshness: 10
    salary: 5
    language_environment: 4
    sponsorship: 4
```

- **Role** — priority of the matched category (Oracle 100, data engineering 90,
  data/BI 80, traineeship 70, data entry 60).
- **Skills** — how many of `profile.skills` appear in the posting.
- **Seniority** — highest for explicit junior/graduate/trainee titles.
- **Location** — primary 100, commutable 80, lower-priority city 55, other NL 30,
  remote from an NL employer 50.
- **Freshness** — decays with age; today's postings score highest.
- **Salary** — only an explicit salary field is used. If no salary is listed the
  component is neutral (50); it does not scan the whole description for numbers.
- **Language environment** — bonus for English-speaking/international signals;
  penalty when Dutch is "a plus".
- **Sponsorship** — only active when `profile.needs_sponsorship: true`; recognised
  IND sponsors get a bonus.

Final score = weighted average, rounded and capped to 0–100. Every reason is stored
with the job and shown in reports and `jobhunter show`.

To change the profile, edit `config.yaml`; no Python changes are needed.

---

## Sources

### Public APIs (enabled by default)

| Source | Notes |
|---|---|
| Arbeitnow | Free job-board API, NL listings |
| Himalayas | Remote jobs with NL restrictions |
| RemoteOK | Remote roles filtered for NL relevance |
| Jobicy | NL geo filter |
| Remotive | Remote roles filtered for NL relevance |
| We Work Remotely | RSS feeds |
| Adzuna | Requires `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` |
| Jooble | Requires `JOOBLE_API_KEY` |

Missing credentials produce a clean `skipped` status, not a crash.

### Dutch job boards (public pages)

| Source | Notes |
|---|---|
| Jobbird | Public search + JSON-LD detail pages |
| Nationale Vacaturebank | Skipped where robots.txt disallows the search path |
| Werkzoeken | Often protected by Cloudflare; skipped by policy |
| Monsterboard | Often returns 403; skipped by policy |
| IamExpat | English-language jobs, Next.js JSON-LD extraction |
| Dutch Startup Jobs | Disabled if the domain cannot be resolved |

### ATS feeds

`companies.yaml` ships with 150+ employers. About 25 have verified direct ATS
tokens; the rest point at public career pages and use `ats: auto` discovery.
Supported adapters live in `src/nl_job_hunter/sources/ats.py`:

`greenhouse`, `lever`, `ashby`, `workable`, `smartrecruiters`, `recruitee`,
`personio`, `workday`, and `auto`.

### Policy-blocked sites

Indeed, LinkedIn, Glassdoor, Otta, Wellfound, Welcome to the Jungle, Relocate and
recruiter portals are **disabled by default** because they block automated access.
Their modules raise a clear `SourceBlocked`/`SourceSkipped`; the project does not
attempt to bypass CAPTCHAs, login walls or anti-bot controls.

Use their official APIs or manual alerts instead, then add jobs to your shortlist
by hand if needed.

### Add a company

Append to `companies.yaml`:

```yaml
- name: Example BV
  country: NL
  ats: greenhouse      # or lever / ashby / workable / smartrecruiters / ...
  token: examplebv     # board token or slug
  careers_url: https://example.com/careers
```

For Workday include tenant, site and usually `wd`:

```yaml
- name: Example Bank
  country: NL
  ats: workday
  tenant: example
  site: Example_Careers
  wd: wd3
```

Use `enabled: false` to keep a company in the file without querying it.

### Add a new source

Create `src/nl_job_hunter/sources/example.py`:

```python
from ..models import RawJob, parse_datetime
from .base import JobSource, SourceContext


class ExampleSource(JobSource):
    name = "example"
    api = True

    def fetch(self, context: SourceContext) -> list[RawJob]:
        settings = context.settings(self.name)
        response = context.http.get(
            "https://api.example.com/jobs",
            params={"q": "data analyst"},
            check_robots=False,
        )
        response.raise_for_status()
        return [
            RawJob(
                source=self.name,
                source_job_id=str(item["id"]),
                url=item["url"],
                title=item["title"],
                company=item["company"],
                location=item.get("location", ""),
                description=item.get("description", ""),
                posted_at=parse_datetime(item.get("date")),
            )
            for item in response.json()["jobs"]
        ]
```

Register it in `sources/__init__.py`, then add settings under `sources.example`
in `config.yaml`:

```yaml
sources:
  example:
    enabled: true
```

Use `context.http.get(..., check_robots=True)` for ordinary pages; keep
`check_robots=False` only for documented public APIs. Raise `SourceSkipped` for
missing credentials and `SourceBlocked` when a site refuses automated access.

---

## Reports and delivery

Each run writes:

- `reports/YYYY-MM-DD.md` — Markdown shortlist with grouped jobs, reasons and
  apply links.
- `reports/YYYY-MM-DD.html` — self-contained responsive HTML (light/dark aware).
- `data/jobhunter.db` — jobs, statuses, dedupe fingerprints and run history.

Report selection is controlled by:

```yaml
report:
  top_n: 30
  min_score: 20
  min_strong_jobs: 10
```

### Google Sheets

The sheet is an append-only, editable shortlist. Each daily run adds jobs that
are not in it yet. Existing rows are never rewritten, so you can edit cells,
change statuses, reorder columns or add your own columns (notes, contact,
follow-up date) without the next run undoing anything.

Identity is the **Job Key** column, which is derived from the company, title and
location. The same vacancy is never added twice, while the same title at a
different company counts as a separate job. Do not delete or rename the
**Job Key** column; if it is missing the sync stops with a clear error instead
of risking duplicates.

#### One-time setup

1. In the [Google Cloud Console](https://console.cloud.google.com/), create (or
   pick) a project and enable the **Google Sheets API**.
2. Create a **service account** under *IAM & Admin → Service accounts*, then
   create a **JSON key** for it and download the file.
3. Create a Google Sheet, click **Share**, and add the service-account email
   (the `client_email` value in the JSON) as **Editor**.
4. Copy the sheet ID from its URL:
   `https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit`.
5. Put the credentials in `.env`:

```dotenv
GOOGLE_SHEET_ID=1AbC...your-sheet-id
# Local use: path to the downloaded JSON key
GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account.json
# GitHub Actions: paste the complete JSON as one secret instead
# GOOGLE_SERVICE_ACCOUNT_JSON={"type":"service_account",...}
```

6. Enable the destination in `config.yaml`:

```yaml
spreadsheet:
  enabled: true
  provider: google_sheets
  spreadsheet_id: ""
  spreadsheet_id_env: GOOGLE_SHEET_ID
  worksheet: Jobs
  service_account_json_env: GOOGLE_SERVICE_ACCOUNT_JSON
  service_account_file_env: GOOGLE_APPLICATION_CREDENTIALS
  service_account_file: ""
  sync_existing: true
```

7. Seed the sheet with jobs already in SQLite, then check it:

```bash
.venv/bin/jobhunter sheet-sync
open "https://docs.google.com/spreadsheets/d/$GOOGLE_SHEET_ID/edit"
```

After that, `jobhunter run` appends new jobs automatically. The `Jobs`
worksheet is created with headers on the first sync. If Google Sheets is
unreachable the run still succeeds and reports the error; the next run catches
up because the sheet is reconciled against SQLite each time.

The sheet is one-way. Editing `Status` in the sheet does not change SQLite — use
`jobhunter applied <id>` and friends for the CLI/report status, or keep the
sheet as your own working copy.

### Email

Set in `.env` and enable in `config.yaml`:

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=you@example.com
SMTP_PASSWORD=app-password
SMTP_FROM=you@example.com
REPORT_EMAIL_TO=you@example.com
```

```yaml
notifications:
  email:
    enabled: true
```

Port 465 uses implicit TLS; other ports use STARTTLS.

### Telegram

```dotenv
TELEGRAM_BOT_TOKEN=123:abc
TELEGRAM_CHAT_ID=123456789
```

```yaml
notifications:
  telegram:
    enabled: true
```

Telegram receives the top 12 jobs with links; the full list stays in the report.

---

## Scheduling

### cron

A ready-to-edit example is in `deploy/crontab.example`:

```cron
30 7 * * * cd /opt/nl-job-hunter && .venv/bin/jobhunter run >> data/cron.log 2>&1
```

Install with `crontab -e`. Make sure the timezone is correct for your host
(`CRON_TZ=Europe/Amsterdam` where supported).

### systemd timer

```bash
sudo cp deploy/nl-job-hunter.service deploy/nl-job-hunter.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now nl-job-hunter.timer
systemctl list-timers nl-job-hunter.timer
```

Edit `User=`, `WorkingDirectory=` and `ExecStart=` in the service first. Logs:
`journalctl -u nl-job-hunter.service`.

### GitHub Actions

`.github/workflows/daily.yml` runs every day and can be triggered manually. It:

1. installs Python 3.12 and the project,
2. restores the SQLite database from the Actions cache,
3. runs `jobhunter run`,
4. uploads Markdown/HTML reports as a workflow artifact,
5. saves the updated database cache.

Add repository secrets for any delivery or API credentials you use:
`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JOOBLE_API_KEY`, `GOOGLE_SHEET_ID`,
`GOOGLE_SERVICE_ACCOUNT_JSON`, `SMTP_*`, `REPORT_EMAIL_TO`,
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and optionally `OPENAI_API_KEY`.

For Google Sheets in Actions, put the whole service-account JSON file contents
into the `GOOGLE_SERVICE_ACCOUNT_JSON` secret and share the target sheet with
the service-account email. No file path is needed there.

The schedule is UTC. `30 6 * * *` is 07:30 in the Netherlands in winter and
08:30 in summer.

### Docker

```bash
docker build -t nl-job-hunter .
docker run --rm \
  -v "$PWD/data:/app/data" \
  -v "$PWD/reports:/app/reports" \
  --env-file .env \
  nl-job-hunter run
```

The image runs as a non-root user and stores state in mounted volumes so jobs,
statuses and dedupe history survive container restarts.

---

## Configuration tour

| Section | Purpose |
|---|---|
| `app` | Timezone, database, cache, report and log paths |
| `profile` | Skills, sponsorship flag, salary target, max years |
| `locations` | Primary/commutable/lower-priority cities and remote rules |
| `search` | Queries, age limit and role categories |
| `language` | Strict categories, extra phrases and optional LLM |
| `seniority` | Rejected title terms and maximum years |
| `filters` | Excluded titles, agencies and evergreen patterns |
| `scoring` | Weights, location/role scores, English signals |
| `sponsorship` | Recognised IND sponsors |
| `dedupe` | Fuzzy thresholds |
| `report` | Top-N, minimum score and title |
| `notifications` | Email and Telegram switches |
| `http` | User agent, timeout, retries, rate limit, cache TTL |
| `ats` | Company file and per-company limits |
| `sources` | Per-source enable flags and query limits |

Secrets always live in `.env` (or CI secrets), never in `config.yaml`.

For a second profile, copy `config.yaml`, adjust it, and pass
`jobhunter --config ~/configs/berlin.yaml run`.

---

## Project layout

```
config.yaml                 User profile, filters and scoring
companies.yaml              Employer ATS/career-page feeds
src/nl_job_hunter/
  cli.py                    argparse CLI
  pipeline.py               Fetch → filter → score → dedupe → persist → report
  config.py                 Pydantic settings and company loader
  db.py                     SQLite schema and queries
  http.py                   Cache, robots.txt, rate limit, retries
  models.py                 RawJob / NormalizedJob / decisions
  scoring.py                Category detection and weighted score
  dedupe.py                 URL canonicalisation and fuzzy matching
  llm.py                    Optional ambiguous-language classifier
  report.py                 Markdown + Jinja2 HTML reports
  sheets.py                 Append-only Google Sheets sync
  notify.py                 SMTP and Telegram delivery
  filters/                  Language, location, seniority and quality gates
  sources/                  All source plugins and ATS adapters
  templates/report.html.j2  HTML report template
tests/                      Filter, dedupe, scoring and report tests
deploy/                     cron and systemd examples
.github/workflows/          Daily run and CI
```

---

## Development

```bash
.venv/bin/pytest -q
.venv/bin/pytest --cov=nl_job_hunter --cov-report=term-missing
.venv/bin/ruff check src tests
```

Tests cover 30+ Dutch-requirement phrases, negation/plus cases, seniority titles
and year requirements, location tiers, dedupe behaviour, scoring components,
salary parsing and report generation.

When adding a filter, prefer a pure function in `filters/` with unit tests. When
adding a source, keep it defensive: one broken site must never abort the run.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Config file not found` | Run from the project root or set `NL_JOB_HUNTER_HOME` |
| `Unknown source` | Run `jobhunter sources` and use exact names |
| Adzuna/Jooble skipped | Add API credentials to `.env` |
| No new jobs | Widen `search.queries`, raise `max_age_days`, enable more ATS companies |
| All jobs filtered as language unclear | Postings are short; enable the LLM fallback or add phrases |
| Source returns 403/Cloudflare | Leave it disabled; do not bypass protections |
| Reports empty on GitHub Actions | Check the workflow artifact and the run log summary |
| Wrong times | GitHub schedules are UTC; systemd/cron use host timezone |
| Jobs not deduplicated | Check company/title normalisation thresholds in `dedupe` |

Logs are written to `data/jobhunter.log` and mirrored to the console.

---

## Legal and etiquette

This tool is for a personal job search. It respects `robots.txt`, rate-limits
requests, caches responses and identifies itself with a realistic user agent.
It does **not** bypass logins, CAPTCHAs, paywalls or anti-bot systems, and it
skips sites that prohibit automated access. Always verify a vacancy on the
original site before applying, and follow each site's terms of service.

Job data belongs to the respective employers and boards. Reports are personal
shortlists, not republished content.
