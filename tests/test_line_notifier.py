from datetime import datetime

from line_notifier import _build_child_bubble, _build_summary_bubble
from models import Assignment, ChildProfile


def _child_with_overdue(days):
    return ChildProfile("Alice", "1", [
        Assignment(f"Chemistry task {d}", "Chemistry", datetime(2026, 2, d, 8, 0), "overdue", "Alice")
        for d in days
    ])


def _texts(component):
    """Every text value in a Flex component tree, in order"""
    if isinstance(component, list):
        return [t for item in component for t in _texts(item)]
    if not isinstance(component, dict):
        return []
    found = [component["text"]] if component.get("type") == "text" else []
    for value in component.values():
        found.extend(_texts(value))
    return found


class TestOverdueLimit:
    def test_build_child_bubble_subject_over_limit_lists_newest_and_notes_rest(self, today):
        texts = _texts(_build_child_bubble(_child_with_overdue([1, 2, 3, 4, 5]), today))
        assert "Overdue (5)" in texts
        assert [t for t in texts if t.startswith("Chemistry task")] == [
            "Chemistry task 5", "Chemistry task 4", "Chemistry task 3"]
        assert "… 另 2 份較早的逾期（最早 2/1）" in texts

    def test_build_summary_bubble_subject_over_limit_counts_all_without_empty_text(self, today):
        texts = _texts(_build_summary_bubble([_child_with_overdue([1, 2, 3, 4, 5])], today))
        assert "\u26a0\ufe0f 需要注意 (5)" in texts
        assert "另 2 份較早的逾期（最早 2/1）" in texts
        assert all(texts)
