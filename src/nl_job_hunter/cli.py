from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from typing import Any

from . import __version__
from .config import load_config
from .db import Database
from .logging_setup import setup_logging
from .pipeline import run_pipeline
from .report import generate_report
from .sources import ALL_SOURCES


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _status_line(job: dict[str, Any]) -> str:
    return (
        f"{job['id']:>5}  {job['score']:>5.1f}  {job['status']:<9}  "
        f"{job['title'][:52]:<52}  {job['company'][:28]:<28}  {job.get('location', '')}"
    )


def cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config)
    selected = None
    if args.sources:
        selected = [name.strip() for name in args.sources.split(",") if name.strip()]
        unknown = [name for name in selected if name not in ALL_SOURCES]
        if unknown:
            print(f"Unknown sources: {', '.join(unknown)}", file=sys.stderr)
            return 2
    stats = run_pipeline(
        config,
        selected_sources=selected,
        dry_run=args.dry_run,
        notify=not args.no_notify,
        sync_sheet=not args.no_sheet,
    )
    if args.json:
        _print_json(stats)
    else:
        print(
            f"Fetched {stats['fetched']} listings, found {stats['new']} new jobs, "
            f"merged {stats['duplicates']} duplicates in {stats['duration_seconds']}s."
        )
        for name, source in stats["sources"].items():
            note = source.get("error") or source.get("reason") or ""
            print(
                f"  {name:<22} {source['status']:<8} {source.get('fetched', 0):>4}"
                + (f"  {note}" if note else "")
            )
        if stats.get("rejections"):
            print("Filtered:", ", ".join(f"{key}={value}" for key, value in stats["rejections"].items()))
        paths = stats.get("report_paths") or {}
        if paths:
            print(f"Report: {paths['markdown']}")
            print(f"HTML:   {paths['html']}")
        if stats.get("notifications"):
            print("Delivery:", stats["notifications"])
        sheet = stats.get("spreadsheet") or {}
        if sheet:
            if sheet.get("status") == "ok":
                print(
                    f"Google Sheet: appended {sheet.get('appended', 0)} new row(s), "
                    f"{sheet.get('already_present', 0)} already present"
                )
                if sheet.get("url"):
                    print(f"Sheet: {sheet['url']}")
            elif sheet.get("status") == "error":
                print(f"Google Sheet: error — {sheet.get('error')}")
            else:
                print(f"Google Sheet: {sheet.get('status')}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    db = Database(config.database_path, config.app.timezone)
    status = None if args.status == "all" else args.status
    jobs = db.list_jobs(status=status, limit=args.limit, category=args.category)
    if args.json:
        _print_json(jobs)
        return 0
    if not jobs:
        print("No jobs found.")
        return 0
    print(f"{'ID':>5}  {'SCORE':>5}  {'STATUS':<9}  {'TITLE':<52}  {'COMPANY':<28}  LOCATION")
    for job in jobs:
        print(_status_line(job))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    db = Database(config.database_path, config.app.timezone)
    job = db.get_job(args.id)
    if not job:
        print(f"Job {args.id} not found.", file=sys.stderr)
        return 1
    if args.json:
        _print_json(job)
        return 0
    print(f"{job['title']} — {job['company']}")
    print(f"ID: {job['id']} | Score: {job['score']} | Status: {job['status']} | Category: {job['category']}")
    print(f"Location: {job['location']} | Posted: {job.get('date_posted')} | Seen: {job['date_first_seen']}")
    print(f"Source: {job['source']} | Sources: {', '.join(job.get('sources') or [])}")
    print(f"URL: {job['url']}")
    print("\nWhy it matched:")
    for reason in job.get("reasons") or []:
        print(f"  - {reason}")
    print(f"\nLanguage: {job.get('language_note')}")
    print("\nDescription:\n" + (job.get("description") or "")[:5000])
    return 0


def cmd_mark(status: str):
    def handler(args: argparse.Namespace) -> int:
        config = load_config(args.config)
        db = Database(config.database_path, config.app.timezone)
        if not db.mark_status(args.id, status):
            print(f"Job {args.id} not found.", file=sys.stderr)
            return 1
        print(f"Job {args.id} marked as {status}.")
        return 0

    return handler


def cmd_sources(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    rows = []
    for name in sorted(ALL_SOURCES):
        source = ALL_SOURCES[name]
        enabled = config.source_enabled(name)
        rows.append(
            {
                "name": name,
                "enabled": enabled,
                "kind": "api" if source.api else "scraper",
                "class": source.__class__.__name__,
            }
        )
    if args.json:
        _print_json(rows)
        return 0
    print(f"{'SOURCE':<24} {'ENABLED':<8} {'KIND':<8} CLASS")
    for row in rows:
        print(f"{row['name']:<24} {str(row['enabled']):<8} {row['kind']:<8} {row['class']}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config)
    db = Database(config.database_path, config.app.timezone)
    report_date = date.fromisoformat(args.date) if args.date else db.today()
    jobs = db.new_jobs_for_report(limit=max(100, config.report.top_n * 3), since=report_date)
    runs = db.recent_runs(1)
    stats = runs[0]["stats"] if runs else {"sources": {}, "new": len(jobs)}
    stats.setdefault("new", len(jobs))
    paths = generate_report(jobs, config, stats, report_date)
    print(f"Report: {paths['markdown']}")
    print(f"HTML:   {paths['html']}")
    return 0


def cmd_sheet_sync(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    setup_logging(config)
    if not config.spreadsheet.enabled:
        print(
            "Google Sheets output is disabled. Set spreadsheet.enabled: true in config.yaml.",
            file=sys.stderr,
        )
        return 2
    db = Database(config.database_path, config.app.timezone)
    jobs = db.list_jobs(status=None, limit=args.limit)
    if not jobs:
        print("No jobs in the database to export.")
        return 0
    from .sheets import sync_google_sheet

    try:
        stats = sync_google_sheet(config, jobs)
    except Exception as exc:
        print(f"Google Sheets sync failed: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(stats)
        return 0
    print(
        f"Appended {stats.get('appended', 0)} new row(s); "
        f"{stats.get('already_present', 0)} job(s) were already in the sheet."
    )
    if stats.get("url"):
        print(f"Sheet: {stats['url']}")
    return 0


def cmd_runs(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    db = Database(config.database_path, config.app.timezone)
    runs = db.recent_runs(args.limit)
    if args.json:
        _print_json(runs)
        return 0
    for run in runs:
        print(
            f"#{run['id']} {run['started_at']} {run['status']} "
            f"new={run['stats'].get('new', 0)} fetched={run['stats'].get('fetched', 0)}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobhunter", description="Daily no-Dutch-required job hunter")
    parser.add_argument("--config", help="Path to config.yaml (defaults to project root)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Fetch, filter, score, store and report")
    run.add_argument("--sources", help="Comma-separated source names (default: enabled sources)")
    run.add_argument("--dry-run", action="store_true", help="Fetch and score without writing DB/report")
    run.add_argument("--no-notify", action="store_true", help="Skip email/Telegram delivery")
    run.add_argument("--no-sheet", action="store_true", help="Skip Google Sheets append")
    run.add_argument("--json", action="store_true", help="Print run statistics as JSON")
    run.set_defaults(func=cmd_run)

    listing = sub.add_parser("list", help="List stored jobs")
    listing.add_argument("--status", default="new", choices=["new", "applied", "ignored", "interview", "rejected", "all"])
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--category")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="Show one job")
    show.add_argument("id", type=int)
    show.add_argument("--json", action="store_true")
    show.set_defaults(func=cmd_show)

    for name, status in (
        ("applied", "applied"),
        ("ignore", "ignored"),
        ("interview", "interview"),
        ("reject", "rejected"),
        ("reopen", "new"),
    ):
        command = sub.add_parser(name, help=f"Mark a job as {status}")
        command.add_argument("id", type=int)
        command.set_defaults(func=cmd_mark(status))

    sources = sub.add_parser("sources", help="List source plugins")
    sources.add_argument("--json", action="store_true")
    sources.set_defaults(func=cmd_sources)

    report = sub.add_parser("report", help="Regenerate a report from the database")
    report.add_argument("--date", help="YYYY-MM-DD (default: today)")
    report.set_defaults(func=cmd_report)

    sheet = sub.add_parser(
        "sheet-sync", help="Append any missing database jobs to the Google Sheet"
    )
    sheet.add_argument("--limit", type=int, default=100000)
    sheet.add_argument("--json", action="store_true")
    sheet.set_defaults(func=cmd_sheet_sync)

    runs = sub.add_parser("runs", help="Show recent run history")
    runs.add_argument("--limit", type=int, default=10)
    runs.add_argument("--json", action="store_true")
    runs.set_defaults(func=cmd_runs)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
