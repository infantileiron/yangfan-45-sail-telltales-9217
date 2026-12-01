"""课节标注依赖核对。

以一次已完成的分派为对照，轮流撤掉一堂课的教练标注（这些片段改为未标注，
仍留在传播池参与传播），沿用对照计算单的置信度门槛，逐片段比较待分派结果
的航态与去向。撤标后任一航态的种子不足最低要求时，这堂课记为证据不足。
所有有标注课节都能比较且没有片段变化时，才判为稳定。
"""

from .algorithm import analyze
from .segments import STATES

MINIMUM_SEEDS = 3
COMPARED = "compared"
INSUFFICIENT = "insufficient_evidence"
UNAVAILABLE = "failed"

NOTES = [
    "逐课把该课节的教练标注转为未标注，片段仍留在传播池参与传播。",
    "沿用对照计算单的置信度门槛，比较待分派片段的航态与去向。",
    f"撤标后任一航态种子不足 {MINIMUM_SEEDS} 条的课节记为证据不足。",
    "所有有标注课节都能比较且航态与去向均无变化时，才判为稳定。",
]


def labeled_sessions(rows):
    """有教练标注、因而可以撤标对照的课节。"""
    return sorted({row["session"] for row in rows if row["split"] == "教练标注"})


def seed_counts(rows):
    counts = {state: 0 for state in STATES}
    for row in rows:
        label = row.get("coach_label")
        if row["split"] == "教练标注" and label in counts:
            counts[label] += 1
    return counts


def ablate(rows, session):
    """把那堂课的教练标注改为未标注，片段留在传播池；其余行保持不变。"""
    transformed = []
    for row in rows:
        item = dict(row)
        if item["split"] == "教练标注" and item["session"] == session:
            item["split"] = "未标注"
            item["coach_label"] = None
        transformed.append(item)
    return transformed


def progress_summary(done, pending):
    total = len(done) + len(pending)
    if pending:
        return f"正在逐个课节撤标比较，已完成 {len(done)}/{total} 个课节。"
    return f"已核对 {total} 个有标注课节。"


def initial_progress(reference_id, parameter, rows):
    sessions = labeled_sessions(rows)
    return dict(
        reference_run_id=reference_id,
        parameter=parameter,
        sessions=[],
        pending=sessions,
        changes=[],
        dependencies=[],
        insufficient=[],
        unavailable=[],
        stable=None,
        summary=progress_summary([], sessions),
        notes=NOTES,
    )


def compare_session(rows, baseline_rows, parameter, session):
    """撤掉一课标注后重算，与对照结果逐片段比较航态和去向。"""
    ablated = ablate(rows, session)
    seed = seed_counts(ablated)
    if any(count < MINIMUM_SEEDS for count in seed.values()):
        return dict(session=session, status=INSUFFICIENT, seeds=seed, changes=[], error=None)
    try:
        computed = analyze(ablated, parameter)
    except ValueError as exc:
        return dict(session=session, status=UNAVAILABLE, seeds=seed, changes=[], error=str(exc))
    except Exception as exc:  # 单课异常不阻断其余课节的对照
        return dict(session=session, status=UNAVAILABLE, seeds=seed, changes=[],
                    error=f"撤标重算失败：{exc}")
    baseline = {row["sample_id"]: row for row in baseline_rows}
    changes = []
    for row in computed["rows"]:
        before = baseline.get(row["sample_id"])
        if before is None:
            continue
        if before["sailing"] == row["sailing"] and before["decision"] == row["decision"]:
            continue
        changes.append(dict(
            sample_id=row["sample_id"], session=row["session"], start=row["start"],
            ablated_session=session,
            baseline_sailing=before["sailing"], baseline_decision=before["decision"],
            sailing=row["sailing"], decision=row["decision"], confidence=row["confidence"],
        ))
    return dict(session=session, status=COMPARED, seeds=seed, changes=changes, error=None)


def summarize(progress):
    """由已完成课节重算变化清单、依赖关系、稳定结论与摘要。"""
    done, pending = progress["sessions"], progress["pending"]
    changes = [change for session in done for change in session["changes"]]
    grouped = {}
    for change in changes:
        entry = grouped.setdefault(change["sample_id"], dict(
            sample_id=change["sample_id"], session=change["session"],
            baseline_sailing=change["baseline_sailing"], baseline_decision=change["baseline_decision"],
            depends_on=[],
        ))
        if change["ablated_session"] not in entry["depends_on"]:
            entry["depends_on"].append(change["ablated_session"])
    progress["changes"] = changes
    progress["dependencies"] = list(grouped.values())
    progress["insufficient"] = [item["session"] for item in done if item["status"] == INSUFFICIENT]
    progress["unavailable"] = [item["session"] for item in done if item["status"] == UNAVAILABLE]
    if pending:
        progress["stable"] = None
        progress["summary"] = progress_summary(done, pending)
        return progress
    comparable = bool(done) and all(item["status"] == COMPARED for item in done)
    progress["stable"] = comparable and not changes
    progress["summary"] = verdict_summary(progress)
    return progress


def verdict_summary(progress):
    total = len(progress["sessions"])
    if progress["stable"]:
        return f"{total} 个有标注课节撤标均可比较且航态与去向无变化，判为稳定。"
    parts = []
    if progress["insufficient"]:
        parts.append(f"{len(progress['insufficient'])} 个课节撤标后种子不足，记为证据不足")
    if progress["unavailable"]:
        parts.append(f"{len(progress['unavailable'])} 个课节无法比较")
    if progress["changes"]:
        parts.append(f"{len(progress['changes'])} 个片段航态或去向发生变化")
    detail = "；".join(parts) if parts else "存在无法核对的课节"
    return f"已核对 {total} 个有标注课节，{detail}，判为不稳定。"
