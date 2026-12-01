"""Format assignments into Telegram HTML message, grouped by subject"""

from collections import defaultdict
from datetime import date, datetime

from ignored import load_ignored
from models import Assignment, ChildProfile

WEEKDAY_MAP = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}

# Overdue tasks listed per subject; older ones are summarised in one line
MAX_OVERDUE_PER_SUBJECT = 3

# Single button under the daily report
MANAGE_BUTTON = {"inline_keyboard": [[{
    "text": "Manage Ignore List",
    "callback_data": "manage",
}]]}


def _relative_due_label(a: Assignment, today: date) -> str:
    """Return a relative label like '明天' or '後天' for due-soon items"""
    if a.due_date is None:
        return ""
    delta = (a.due_date.date() - today).days
    if delta == 0:
        return "今天"
    elif delta == 1:
        return "明天"
    elif delta == 2:
        return "後天"
    return ""


def group_by_subject(assignments: list[Assignment]) -> dict[str, list[Assignment]]:
    by_subject = defaultdict(list)
    for a in assignments:
        by_subject[a.subject or "Other"].append(a)
    return by_subject


def split_overdue(overdue: list[Assignment], per_subject: int = MAX_OVERDUE_PER_SUBJECT):
    """Split overdue tasks into the newest `per_subject` of each subject and the older rest."""
    shown, older = [], []
    kept = defaultdict(int)
    for a in sorted(overdue, key=lambda a: a.due_date or datetime.min, reverse=True):
        subject = a.subject or "Other"
        if kept[subject] < per_subject:
            kept[subject] += 1
            shown.append(a)
        else:
            older.append(a)
    return shown, older


def older_overdue_note(older: list[Assignment]) -> str:
    dates = [a.due_date for a in older if a.due_date]
    earliest = f"（最早 {min(dates):%-m/%-d}）" if dates else ""
    return f"另 {len(older)} 份較早的逾期{earliest}"


def _format_urgent_summary(children: list[ChildProfile], today: date,
                           overdue_since: date | None = None) -> list[str]:
    """Build the urgent summary block: overdue + due within 48 hours"""
    items = []
    total = 0
    for child in children:
        overdue = [a for a in child.assignments if a.is_overdue(today, since=overdue_since)]
        shown, older = split_overdue(overdue)
        due_soon = [a for a in child.assignments if a.is_due_soon(today)]
        total += len(overdue) + len(due_soon)

        child_short = child.name.split("(")[0].strip()
        for a in shown:
            pin = "\U0001f4cc " if "Summative" in a.tags else ""
            items.append(f"  • [{child_short}] [逾期] {pin}{a.subject}: {a.title} ({a.due_date_str})")
        if older:
            items.append(f"  • [{child_short}] [逾期] {older_overdue_note(older)}")
        for a in due_soon:
            label = _relative_due_label(a, today)
            pin = "\U0001f4cc " if "Summative" in a.tags else ""
            items.append(f"  • [{child_short}] [{label}] {pin}{a.subject}: {a.title} ({a.due_date_str})")

    if not items:
        return []

    lines = [f"\n\u26a0\ufe0f <b>需要注意 ({total})</b>"]
    lines.extend(items)
    lines.append("\n─────────────────")
    return lines


def format_report(children: list[ChildProfile], today: date | None = None,
                   upcoming_days: int = 3, overdue_since: date | None = None) -> str:
    today = today or date.today()
    weekday = WEEKDAY_MAP[today.weekday()]
    date_str = today.strftime(f"%Y-%m-%d ({weekday})")

    lines = [
        f"<b>ManageBac Assignment Report</b>",
        f"<b>{date_str}</b>",
    ]

    # Urgent summary at the top
    lines.extend(_format_urgent_summary(children, today, overdue_since))

    for child in children:
        overdue = [a for a in child.assignments if a.is_overdue(today, since=overdue_since)]
        upcoming = [a for a in child.assignments if a.is_upcoming(today, upcoming_days)]

        lines.append(f"\n<b>{child.name}</b>")

        if not overdue and not upcoming:
            lines.append("No overdue or upcoming assignments.")
            continue

        if overdue:
            lines.append(f"\n<b>Overdue ({len(overdue)}):</b>")
            lines.extend(_format_by_subject(*split_overdue(overdue)))

        if upcoming:
            lines.append(f"\n<b>Upcoming ({len(upcoming)}):</b>")
            lines.extend(_format_by_subject(upcoming))

    return "\n".join(lines)


def build_manage_keyboard(children: list[ChildProfile], today: date | None = None,
                          upcoming_days: int = 3, overdue_since: date | None = None):
    """Build the interactive 'manage' message with toggle buttons per task.

    Returns (text, reply_markup) tuple.
    Tasks already in ignored.json show a checkmark.
    """
    today = today or date.today()
    ignored = load_ignored()
    buttons = []

    for child in children:
        overdue = [a for a in child.assignments if a.is_overdue(today, since=overdue_since)]
        shown, _ = split_overdue(overdue)
        all_tasks = shown + [a for a in child.assignments if a.is_upcoming(today, upcoming_days)]
        if not all_tasks:
            continue

        child_short = child.name.split("(")[0].strip()
        # Add a section header as a disabled-looking button
        buttons.append([{
            "text": f"--- {child_short} ---",
            "callback_data": "noop",
        }])

        for a in all_tasks:
            if not a.task_id:
                continue
            is_ignored = a.task_id in ignored
            prefix = "✓ " if is_ignored else "    "
            label = f"{prefix}{a.subject[:10]}: {a.title[:28]}"
            buttons.append([{
                "text": label,
                "callback_data": f"ign:{a.task_id}",
            }])

    # Close button
    buttons.append([{"text": "Done", "callback_data": "done"}])

    text = (
        "<b>Manage Ignore List</b>\n\n"
        "Tap a task to toggle ignore.\n"
        "✓ = ignored (won't appear in daily report)"
    )
    return text, {"inline_keyboard": buttons}


def format_report_plain(children: list[ChildProfile], today: date | None = None,
                        upcoming_days: int = 3, overdue_since: date | None = None) -> str:
    """Format report as plain text (for LINE)"""
    today = today or date.today()
    weekday = WEEKDAY_MAP[today.weekday()]
    date_str = today.strftime(f"%Y-%m-%d ({weekday})")

    lines = [
        "ManageBac Assignment Report",
        date_str,
    ]

    for child in children:
        overdue = [a for a in child.assignments if a.is_overdue(today, since=overdue_since)]
        upcoming = [a for a in child.assignments if a.is_upcoming(today, upcoming_days)]

        lines.append(f"\n{child.name}")

        if not overdue and not upcoming:
            lines.append("No overdue or upcoming assignments.")
            continue

        if overdue:
            lines.append(f"\nOverdue ({len(overdue)}):")
            lines.extend(_format_by_subject_plain(*split_overdue(overdue)))

        if upcoming:
            lines.append(f"\nUpcoming ({len(upcoming)}):")
            lines.extend(_format_by_subject_plain(upcoming))

    return "\n".join(lines)


def _format_by_subject_plain(assignments: list[Assignment],
                             older: list[Assignment] = ()) -> list[str]:
    """Group assignments by subject and format as plain text"""
    older_by_subject = group_by_subject(older)
    lines = []
    for subject, tasks in group_by_subject(assignments).items():
        lines.append(f"  [{subject}]")
        for a in tasks:
            # Only show first tag (Summative/Formative) for brevity
            tag = f" [{a.tags[0]}]" if a.tags else ""
            pin = "\U0001f4cc " if "Summative" in a.tags else ""
            lines.append(f"    • {pin}{a.title}{tag} ({a.due_date_str})")
        if subject in older_by_subject:
            lines.append(f"    … {older_overdue_note(older_by_subject[subject])}")
    return lines


def format_low_grade_alert(children: list[ChildProfile], threshold=3) -> str:
    """Format low grade alert for Telegram (HTML). Returns empty string if no alerts."""
    lines = []
    for child in children:
        child_lines = []
        for a in child.assignments:
            for g in a.low_grades(threshold):
                score_str = f"<b>{g['score']}</b>/{g['max_score']}"
                child_lines.append(
                    f"  \u2022 {g['criteria_name']} \u2014 {score_str}\n"
                    f"    {a.subject}: {a.title}"
                    + (f" (due {a.due_date_str})" if a.due_date else "")
                )
        if child_lines:
            lines.append(f"\n<b>{child.name}</b>")
            lines.extend(child_lines)

    if not lines:
        return ""

    header = f"\U0001f4c9 <b>Low Grade Alert</b> (score \u2264 {threshold})"
    return header + "\n" + "\n".join(lines)


def _format_by_subject(assignments: list[Assignment],
                       older: list[Assignment] = ()) -> list[str]:
    """Group assignments by subject and format each group"""
    older_by_subject = group_by_subject(older)
    lines = []
    for subject, tasks in group_by_subject(assignments).items():
        lines.append(f"  <b>{subject}</b>")
        for a in tasks:
            pin = "\U0001f4cc " if "Summative" in a.tags else ""
            title = f'<a href="{a.url}">{a.title}</a>' if a.url else a.title
            tags = f" {a.tags_str}" if a.tags_str else ""
            lines.append(f"    • {pin}{title}{tags} (due {a.due_date_str})")
        if subject in older_by_subject:
            lines.append(f"    … {older_overdue_note(older_by_subject[subject])}")
    return lines
