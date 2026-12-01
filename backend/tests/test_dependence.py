import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.business import dependence
from src.business.algorithm import analyze
from src.business.demo import demo_rows


def baseline():
    return analyze(demo_rows(), 0.75)


def test_labeled_sessions_lists_all_seeded_courses():
    assert dependence.labeled_sessions(demo_rows()) == ["G-0", "G-1", "G-2"]


def test_ablation_moves_labels_into_the_pool():
    rows = demo_rows()
    ablated = dependence.ablate(rows, "G-0")
    moved = [row for row in ablated if row["session"] == "G-0" and row["split"] == "教练标注"]
    assert not moved
    assert dependence.seed_counts(ablated)["顺畅"] < dependence.seed_counts(rows)["顺畅"]
    pool_before = sum(row["split"] == "未标注" for row in rows)
    pool_after = sum(row["split"] == "未标注" for row in ablated)
    assert pool_after - pool_before == sum(row["split"] == "教练标注" and row["session"] == "G-0" for row in rows)


def test_comparison_uses_reference_threshold_and_reports_no_change():
    result = baseline()
    comparison = dependence.compare_session(demo_rows(), result["rows"], 0.75, "G-0")
    assert comparison["status"] == dependence.COMPARED
    assert comparison["changes"] == []


def test_missing_class_marks_course_insufficient():
    rows = [dict(row) for row in demo_rows()]
    for row in rows:
        if row["split"] == "教练标注" and row["coach_label"] == "换舷回稳" and row["session"] != "G-0":
            row["coach_label"] = "顺畅"
    result = analyze(rows, 0.75)
    comparison = dependence.compare_session(rows, result["rows"], 0.75, "G-0")
    assert comparison["status"] == dependence.INSUFFICIENT
    assert comparison["changes"] == []


def test_change_is_attributed_to_the_removed_course():
    rows = demo_rows()
    baseline_rows = baseline()["rows"]
    drift = {row["sample_id"]: dict(row) for row in baseline_rows}
    drift["FY-P01"] = {**drift["FY-P01"], "sailing": "迎风过紧"}
    comparison = dependence.compare_session(rows, list(drift.values()), 0.75, "G-0")
    assert comparison["status"] == dependence.COMPARED
    assert [change["sample_id"] for change in comparison["changes"]] == ["FY-P01"]
    assert comparison["changes"][0]["ablated_session"] == "G-0"
    assert comparison["changes"][0]["baseline_sailing"] == "迎风过紧"


def test_progress_reports_while_pending_and_concludes_stable():
    rows = demo_rows()
    baseline_rows = baseline()["rows"]
    progress = dependence.initial_progress("ref", 0.75, rows)
    assert progress["stable"] is None
    assert progress["pending"] == ["G-0", "G-1", "G-2"]
    progress["sessions"].append(dependence.compare_session(rows, baseline_rows, 0.75, "G-0"))
    progress["pending"].pop(0)
    dependence.summarize(progress)
    assert progress["stable"] is None
    assert "已完成 1/3" in progress["summary"]
    for session in ("G-1", "G-2"):
        progress["sessions"].append(dependence.compare_session(rows, baseline_rows, 0.75, session))
        progress["pending"].pop(0)
        dependence.summarize(progress)
    assert progress["stable"] is True
    assert progress["dependencies"] == []
    assert "判为稳定" in progress["summary"]


def test_insufficient_course_keeps_result_unstable():
    rows = [dict(row) for row in demo_rows()]
    for row in rows:
        if row["split"] == "教练标注" and row["coach_label"] == "换舷回稳" and row["session"] != "G-0":
            row["coach_label"] = "顺畅"
    baseline_rows = analyze(rows, 0.75)["rows"]
    progress = dependence.initial_progress("ref", 0.75, rows)
    while progress["pending"]:
        session = progress["pending"].pop(0)
        progress["sessions"].append(dependence.compare_session(rows, baseline_rows, 0.75, session))
        dependence.summarize(progress)
    assert progress["stable"] is False
    assert progress["insufficient"] == ["G-0"]
    assert "证据不足" in progress["summary"]
