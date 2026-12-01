import json
import logging
import math
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from src.business import dependence
from src.business.algorithm import analyze
from src.business.profile import PROFILE
from src.config.settings import ARTIFACTS, Session
from src.constants.workflow import Kind, Stage
from src.models.base import new_id, utcnow
from src.models.dataset import Dataset
from src.models.run import Run
from src.services.audit import record
from src.services.exports import result_keys
from src.utils.csv_data import render_csv

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 3
BATCH = 1


def claim(batch=None):
    """领取一个到期的计算任务。

    从未开始的任务排在已让位任务之前，让位后重新排队的依赖核对不会长期占用队列。
    被中断（租约过期）的任务从检查点续跑，并计入一次重试。
    """
    expired = utcnow() - LEASE
    with Session.begin() as db:
        stale = and_(Run.status == Stage.RUNNING.value, Run.started_at < expired)
        exhausted = db.scalars(select(Run).where(stale, Run.attempts >= MAX_ATTEMPTS)
                               .with_for_update(skip_locked=True))
        for run in exhausted:
            run.status = Stage.FAILED.value
            run.error = "后台任务多次中断。请提交新的计算单。"
            run.finished_at = utcnow()
            record(db, "worker", "run_failed", run.id)
        run = db.scalar(
            select(Run).where(or_(Run.status == Stage.QUEUED.value, stale), Run.attempts < MAX_ATTEMPTS)
            .order_by(Run.started_at.asc().nulls_first(), Run.created_at, Run.id)
            .limit(1).with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        interrupted = run.status == Stage.RUNNING.value
        if run.started_at is None or interrupted:
            # 首次领取与中断续跑计入重试；让位后重新排队不重复计入。
            run.attempts += 1
        run.status = Stage.RUNNING.value
        run.lease = new_id()
        run.started_at = utcnow()
        dataset = db.get(Dataset, run.dataset_id)
        limit = batch if run.kind == Kind.DEPENDENCE.value else None
        return dict(id=run.id, lease=run.lease, parameter=run.parameter, rows=dataset.rows,
                    kind=run.kind, reference_run_id=run.reference_run_id, cursor=run.cursor,
                    progress=run.progress, batch=limit)


def _save(run_id, lease, terminal=None, **values):
    """持有租约时写入结果或检查点；返回是否仍持有任务。"""
    with Session.begin() as db:
        values.setdefault("started_at", utcnow())
        change = db.execute(update(Run).where(
            Run.id == run_id, Run.lease == lease, Run.status == Stage.RUNNING.value,
        ).values(**values))
        if change.rowcount and terminal:
            record(db, "worker", f"run_{terminal}", run_id)
        return change.rowcount


def execute(job, heartbeat=None, batch=None):
    if job["kind"] == Kind.DEPENDENCE.value:
        return _execute_dependence(job, heartbeat, batch or job["batch"] or BATCH)
    return _execute_propagation(job)


def _execute_propagation(job):
    run_id, lease, parameter, rows = job["id"], job["lease"], job["parameter"], job["rows"]
    artifact = None
    result = None
    error = None
    stage = Stage.SUCCEEDED.value
    try:
        result = verify_result(analyze(rows, parameter))
        artifact = f"{run_id}-{lease}.csv"
        path = ARTIFACTS / artifact
        temporary = path.with_suffix(".tmp")
        temporary.write_text("﻿" + render_csv(result["rows"], result_keys(), protect=True), encoding="utf-8")
        temporary.replace(path)
    except ValueError as exc:
        error = str(exc)
    except Exception:
        log.exception("Run %s failed", run_id)
        error = "计算或导出失败。请检查输入并重新提交。"
    if error:
        result = None
        stage = Stage.FAILED.value
    saved = _save(run_id, lease, terminal=stage, status=stage, result=result,
                  artifact=artifact if not error else None, error=error, finished_at=utcnow())
    if artifact and (error or not saved):
        (ARTIFACTS / artifact).unlink(missing_ok=True)


def verify_result(result):
    if not result["rows"]:
        raise ValueError("当前参数没有得到可交接的结果。请检查数据并调整参数。")
    samples = set()
    chart = PROFILE["chart"]["key"]
    for row in result["rows"]:
        if not set(result_keys()).issubset(row) or row["sample_id"] in samples:
            raise ValueError("算法结果包含重复样本或缺少导出列。")
        if not isinstance(row[chart], (float, int)) or not math.isfinite(row[chart]):
            raise ValueError("算法结果包含无效的图表数值。")
        samples.add(row["sample_id"])
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def _baseline_rows(reference_run_id):
    with Session() as db:
        run = db.get(Run, reference_run_id)
        result = run.result if run else None
    if result is None or not result.get("rows"):
        raise ValueError("对照计算单没有可比较的片段。")
    return result["rows"]


def _finish_dependence(run_id, lease, progress):
    result = dict(progress)
    result["metrics"] = [
        dict(label="有标注课节", value=len(progress["sessions"])),
        dict(label="变化片段", value=len(progress["changes"])),
        dict(label="证据不足课节", value=len(progress["insufficient"])),
    ]
    return _save(run_id, lease, terminal=Stage.SUCCEEDED.value, status=Stage.SUCCEEDED.value,
                 result=result, cursor=len(progress["sessions"]), progress=progress, error=None,
                 finished_at=utcnow())


def _execute_dependence(job, heartbeat, batch):
    """逐课撤标比较。每完成一课就落一次检查点，让接口随算随报。"""
    run_id, lease, parameter, rows = job["id"], job["lease"], job["parameter"], job["rows"]
    try:
        baseline = _baseline_rows(job["reference_run_id"])
    except ValueError as exc:
        _save(run_id, lease, terminal=Stage.FAILED.value, status=Stage.FAILED.value, error=str(exc),
              finished_at=utcnow())
        return "failed"
    progress = job["progress"] or dependence.initial_progress(job["reference_run_id"], parameter, rows)
    pending = progress["pending"]
    processed = 0
    while pending:
        session = pending.pop(0)
        progress["sessions"].append(dependence.compare_session(rows, baseline, parameter, session))
        processed += 1
        dependence.summarize(progress)
        if heartbeat is not None:
            heartbeat()
        if not pending:
            break
        if not _save(run_id, lease, result=dict(progress), cursor=len(progress["sessions"]), progress=progress):
            return "lost"
        if processed >= batch:
            # 算完手头课节就让位：保留检查点并回到排队，下一轮从剩余课节续跑。
            yield_deferred(run_id)
            return "deferred"
    dependence.summarize(progress)
    return "done" if _finish_dependence(run_id, lease, progress) else "lost"


def yield_deferred(run_id):
    """算完手头课节后让位：保留检查点并回到排队，下一轮从剩余课节续跑。"""
    with Session.begin() as db:
        run = db.get(Run, run_id)
        if run is not None and run.status == Stage.RUNNING.value:
            run.status = Stage.QUEUED.value
            run.lease = None
            run.started_at = utcnow()
