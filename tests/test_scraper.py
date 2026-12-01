import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup

import scraper
from models import Assignment, ChildProfile
from scraper import ManageBacClient, _clean_subject, _roll_back_years

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")


class TestParseGrades:
    def _parse_fixture(self, filename="past_tasks.html"):
        path = os.path.join(FIXTURES_DIR, filename)
        with open(path) as f:
            html = f.read()
        soup = BeautifulSoup(html, "lxml")
        client = ManageBacClient("https://example.com", "x", "x")
        return client._parse_tasks(soup, "TestChild", "past")

    def test_graded_tasks_have_grades(self):
        tasks = self._parse_fixture()
        graded = [t for t in tasks if t.grades]
        assert len(graded) >= 2  # at least the two criteria-scored tasks in fixture

    def test_grade_fields(self):
        tasks = self._parse_fixture()
        graded = [t for t in tasks if t.grades]
        g = graded[0].grades[0]
        assert "criteria" in g
        assert "criteria_name" in g
        assert "score" in g
        assert "max_score" in g
        assert isinstance(g["score"], int)
        assert isinstance(g["max_score"], int)

    def test_specific_grade_values(self):
        """Verify actual values from the fixture: U4 Reflection Journal 02 has D:4/8"""
        tasks = self._parse_fixture()
        journal02 = [t for t in tasks if "Reflection Journal 02" in t.title]
        assert len(journal02) == 1
        assert len(journal02[0].grades) == 1
        g = journal02[0].grades[0]
        assert g["criteria"] == "D"
        assert g["criteria_name"] == "D: Evaluating"
        assert g["score"] == 4
        assert g["max_score"] == 8

    def test_ungraded_tasks_have_empty_grades(self):
        tasks = self._parse_fixture()
        ungraded = [t for t in tasks if not t.grades]
        assert len(ungraded) > 0  # fixture has tasks without criteria scores

    def test_status_graded_for_criteria_tasks(self):
        tasks = self._parse_fixture()
        graded = [t for t in tasks if t.grades]
        for t in graded:
            assert t.status == "graded"


# Markup as served since late 2026: the title link also carries
# `f-truncate-item link-dark`, the same classes as the class link.
TASK_TILE = """
<div class="js-tasks">
  <div class="f-tile f-tile--inline">
    <a class="f-tile__title-link link-dark f-truncate-item"
       href="/parent/classes/100/tasks/200?child=1">Structure 1.2.10 IMF and Chromatography - Lab</a>
    {class_link}
  </div>
</div>
"""
CLASS_LINK = '<a class="f-truncate-item link-dark" href="/parent/classes/100">IB DP IB DP Chemistry  (Grade 11) B</a>'


def _parse_tile(class_link):
    soup = BeautifulSoup(TASK_TILE.format(class_link=class_link), "lxml")
    client = ManageBacClient("https://example.com", "x", "x")
    return client._parse_tasks(soup, "TestChild", "overdue")[0]


class TestParseSubject:
    def test_parse_tasks_title_link_shares_class_link_classes_subject_is_class_name(self):
        task = _parse_tile(CLASS_LINK)
        assert task.title == "Structure 1.2.10 IMF and Chromatography - Lab"
        assert task.subject == "Chemistry"

    def test_parse_tasks_tile_without_class_link_subject_is_empty_not_title(self):
        task = _parse_tile("")
        assert task.subject == ""

    @pytest.mark.parametrize("class_name, expected", [
        ("IB DP IB DP Chemistry  (Grade 11) B", "Chemistry"),
        ("IB DP  English A: Language and Literature (Grade 11) -1", "English A: Language and Literature"),
        ("IB DP Mathematics: Applications and Interpretation HL (Grade 11)",
         "Mathematics: Applications and Interpretation HL"),
        ("IB MYP IB MYP Sciences (Grade 9) A", "Sciences"),
        ("IB MYP Mathematics: Standard (Grade 9) Std", "Mathematics: Standard"),
        ("IB MYP Design (Grade 9)", "Design"),
    ])
    def test_clean_subject_ib_class_name_strips_programme_prefix_and_grade_suffix(self, class_name, expected):
        assert _clean_subject(class_name) == expected


def _fixed_today(year, month, day):
    class _FixedDate(date):
        @classmethod
        def today(cls):
            return cls(year, month, day)
    return _FixedDate


def _task_page(tiles, show_more):
    more = '<a class="btn btn-show-more" href="#">Show More</a>' if show_more else ""
    return f'<div class="js-tasks">{"".join(tiles)}</div>{more}'


def _tile(task_id, due):
    return (
        '<div class="f-tile f-tile--inline">'
        f'<a class="f-tile__title-link link-dark f-truncate-item" href="/parent/classes/1/tasks/{task_id}?child=1">'
        f'Task {task_id}</a><div class="f-tile__description"><span>{due}</span></div></div>'
    )


class _FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


class _FakeHttp:
    """Serves task pages keyed by (view, page) and records what was requested"""

    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, **kwargs):
        query = parse_qs(urlparse(url).query)
        key = (query["view"][0], int(query["page"][0]))
        self.requested.append(key)
        return _FakeResponse(self.pages.get(key, _task_page([], show_more=False)))


def _client_serving(pages):
    client = ManageBacClient("https://example.com", "x", "x")
    client._logged_in = True
    client._current_child_id = "1"
    client.client = _FakeHttp(pages)
    return client


class TestPagination:
    def test_get_assignments_overdue_spans_pages_returns_tasks_from_every_page(self, monkeypatch):
        monkeypatch.setattr(scraper, "date", _fixed_today(2026, 12, 1))
        client = _client_serving({
            ("overdue", 1): _task_page([_tile(3, "Nov 30, 12:50 PM"), _tile(2, "Nov 26, 12:50 PM")],
                                       show_more=True),
            ("overdue", 2): _task_page([_tile(1, "Aug 31, 8:30 AM")], show_more=False),
        })
        tasks = client.get_assignments(ChildProfile("Alice", "1"))
        assert [t.title for t in tasks] == ["Task 3", "Task 2", "Task 1"]
        assert client.client.requested == [("overdue", 1), ("overdue", 2), ("upcoming", 1)]

    def test_fetch_all_pages_show_more_on_every_page_stops_at_max_pages(self, monkeypatch):
        monkeypatch.setattr(scraper, "_MAX_PAGES", 3)
        endless = _task_page([_tile(1, "Nov 30, 12:50 PM")], show_more=True)
        client = _client_serving({("overdue", n): endless for n in range(1, 10)})
        tasks = client._fetch_all_pages("overdue", "Alice")
        assert len(tasks) == 3
        assert client.client.requested == [("overdue", 1), ("overdue", 2), ("overdue", 3)]


class TestDueDateYear:
    @staticmethod
    def _task(when):
        return Assignment("t", "Chemistry", when, "overdue", "Alice")

    def test_roll_back_years_list_crosses_year_boundary_dates_older_tasks_a_year_earlier(self):
        tasks = [self._task(datetime(2026, 1, 16, 23, 55)), self._task(datetime(2026, 11, 15, 12, 10)),
                 self._task(datetime(2026, 6, 14, 9, 0))]
        _roll_back_years(tasks)
        assert [t.due_date.date() for t in tasks] == [date(2026, 1, 16), date(2025, 11, 15), date(2025, 6, 14)]

    def test_roll_back_years_same_day_later_time_keeps_year(self):
        tasks = [self._task(datetime(2026, 11, 30, 10, 10)), self._task(datetime(2026, 11, 30, 12, 50))]
        _roll_back_years(tasks)
        assert [t.due_date.year for t in tasks] == [2026, 2026]

    def test_parse_due_date_upcoming_before_today_is_next_year(self, monkeypatch):
        monkeypatch.setattr(scraper, "date", _fixed_today(2026, 12, 28))
        client = ManageBacClient("https://example.com", "x", "x")
        assert client._parse_due_date("Jan 2, 8:30 AM", "upcoming") == datetime(2027, 1, 2, 8, 30)

    def test_parse_due_date_overdue_after_today_is_last_year(self, monkeypatch):
        monkeypatch.setattr(scraper, "date", _fixed_today(2026, 12, 1))
        client = ManageBacClient("https://example.com", "x", "x")
        assert client._parse_due_date("Dec 30, 11:55 PM", "overdue") == datetime(2025, 12, 30, 23, 55)
