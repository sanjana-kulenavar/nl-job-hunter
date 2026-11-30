from __future__ import annotations

from collections import OrderedDict
from datetime import date
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import AppConfig


def _md(value: Any) -> str:
    text = str(value or "")
    return (
        text.replace("\\", "\\\\")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("|", "\\|")
        .replace("\n", " ")
        .strip()
    )


def _select_jobs(jobs: list[dict[str, Any]], config: AppConfig) -> list[dict[str, Any]]:
    eligible = [job for job in jobs if float(job.get("score") or 0) >= config.report.min_score]
    eligible.sort(
        key=lambda job: (
            float(job.get("score") or 0),
            str(job.get("date_posted") or ""),
        ),
        reverse=True,
    )
    return eligible[: config.report.top_n]


def _group_jobs(
    jobs: list[dict[str, Any]], config: AppConfig
) -> list[dict[str, Any]]:
    groups: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for key, role in config.search.ordered_categories:
        groups[key] = {"key": key, "label": role.label, "jobs": []}
    for job in jobs:
        key = str(job.get("category") or "")
        if key not in groups:
            groups[key] = {"key": key, "label": key.replace("_", " ").title(), "jobs": []}
        groups[key]["jobs"].append(job)
    return [group for group in groups.values() if group["jobs"]]


def _markdown(
    groups: list[dict[str, Any]],
    stats: dict[str, Any],
    config: AppConfig,
    report_date: date,
    total: int,
) -> str:
    lines = [
        f"# {config.report.title} — {report_date.isoformat()}",
        "",
        f"**{total} new jobs** · {stats.get('fetched', 0)} listings fetched · "
        f"{stats.get('duplicates', 0)} duplicates merged · no-Dutch-required filter active",
        "",
        "> Only roles whose postings are in English (or explicitly say Dutch is not required) "
        "are included. Always verify the original posting before applying.",
        "",
    ]
    if not groups:
        lines.extend(
            [
                "No new matching jobs today. Try widening `search.queries`, increasing "
                "`search.max_age_days`, or enabling more ATS companies.",
                "",
            ]
        )
    for group in groups:
        lines.extend([f"## {group['label']} ({len(group['jobs'])})", ""])
        for job in group["jobs"]:
            title = _md(job.get("title"))
            url = str(job.get("url") or "")
            lines.append(f"### [{title}]({url})")
            meta = f"**{_md(job.get('company'))}**"
            if job.get("location"):
                meta += f" · {_md(job.get('location'))}"
            meta += f" · **Score {float(job.get('score') or 0):.1f}/100**"
            if job.get("date_posted"):
                meta += f" · posted {job.get('date_posted')}"
            lines.extend([meta, ""])
            for reason in job.get("reasons") or []:
                lines.append(f"- {_md(reason)}")
            lines.extend([f"- **Apply:** [original posting]({url})", ""])
    lines.extend(["---", "", "## Run summary", ""])
    lines.extend(["| Source | Status | Fetched | Note |", "|---|---|---:|---|"])
    for name, source in (stats.get("sources") or {}).items():
        note = source.get("reason") or source.get("error") or ""
        lines.append(
            f"| {_md(name)} | {_md(source.get('status'))} | {source.get('fetched', 0)} | {_md(note)} |"
        )
    if stats.get("errors"):
        lines.extend(["", "**Errors:** " + "; ".join(_md(error) for error in stats["errors"])])
    if stats.get("rejections"):
        lines.extend(
            [
                "",
                "**Filtered out:** "
                + ", ".join(
                    f"{_md(reason)}={count}" for reason, count in stats["rejections"].items()
                ),
            ]
        )
    lines.append("")
    return "\n".join(lines)


def generate_report(
    jobs: list[dict[str, Any]],
    config: AppConfig,
    stats: dict[str, Any],
    report_date: date,
) -> dict[str, Path]:
    selected = _select_jobs(jobs, config)
    groups = _group_jobs(selected, config)
    reports_dir = config.reports_path
    reports_dir.mkdir(parents=True, exist_ok=True)

    markdown_path = reports_dir / f"{report_date.isoformat()}.md"
    html_path = reports_dir / f"{report_date.isoformat()}.html"
    markdown_path.write_text(
        _markdown(groups, stats, config, report_date, len(selected)), encoding="utf-8"
    )

    template_dir = Path(__file__).parent / "templates"
    env = Environment(
        loader=FileSystemLoader(template_dir),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("report.html.j2")
    rendered = template.render(
        title=config.report.title,
        report_date=report_date.isoformat(),
        groups=groups,
        total=len(selected),
        stats=stats,
        sources=stats.get("sources") or {},
        source_count=len(stats.get("sources") or {}),
    )
    html_path.write_text(rendered, encoding="utf-8")
    return {"markdown": markdown_path, "html": html_path}
