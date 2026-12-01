import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from bs4 import BeautifulSoup

from scraper import ManageBacClient, _clean_subject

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
