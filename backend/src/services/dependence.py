from fastapi import HTTPException
from sqlalchemy import select

from src.business import dependence
from src.config.settings import Session
from src.constants.workflow import Kind, Stage
from src.models.dataset import Dataset
from src.models.run import Run
from src.schemas.resources import run_view, utc
from src.services.audit import record
from src.services.runs import require, wake


def reference(db, run_id):
    """读取可作为对照的已完成传播计算单。"""
    run = require(db, run_id)
    if run.kind != Kind.PROPAGATION.value:
        raise HTTPException(422, "对照校准应引用已完成的片段分派计算单。")
    if run.status != Stage.SUCCEEDED.value or run.result is None:
        raise HTTPException(409, "对照计算单尚未成功完成，无法校准。")
    return run


def list_checks():
    with Session() as db:
        return [run_view(run) for run in db.scalars(
            select(Run).where(Run.kind == Kind.DEPENDENCE.value)
            .order_by(Run.created_at.desc(), Run.id.desc())
        )]


def read(check_id):
    with Session() as db:
        run = require(db, check_id)
        if run.kind != Kind.DEPENDENCE.value:
            raise HTTPException(404, "依赖核对计算单不存在。")
        return _view(run)


def latest_for(reference_id):
    """以某张片段分派计算单为对照的最近一次依赖核对。"""
    with Session() as db:
        run = db.scalar(
            select(Run).where(Run.kind == Kind.DEPENDENCE.value, Run.reference_run_id == reference_id)
            .order_by(Run.created_at.desc(), Run.id.desc())
        )
        if run is None:
            raise HTTPException(404, "该计算单尚未登记依赖核对。")
        return _view(run)


def _view(run):
    """随算随报：未完成时给出已比较课节与已发现变化，完成后给出稳定结论。"""
    if run.progress is None:
        raise HTTPException(409, "依赖核对尚未开始或暂无结果。")
    result = run.result or run.progress
    return {
        "id": run.id, "reference_run_id": run.reference_run_id,
        "status": run.status, "error": run.error, "finished_at": utc(run.finished_at),
        **result,
    }


def submit(body, actor):
    """登记依赖核对计算单。同一对照已有可复用的核对时直接返回，不重复排队。"""
    with Session.begin() as db:
        baseline = reference(db, body.run_id)
        dataset = db.get(Dataset, baseline.dataset_id)
        existing = db.scalar(
            select(Run).where(
                Run.kind == Kind.DEPENDENCE.value,
                Run.reference_run_id == baseline.id,
                Run.status.in_([Stage.QUEUED.value, Stage.RUNNING.value, Stage.SUCCEEDED.value]),
            ).order_by(Run.created_at.desc())
        )
        if existing is not None:
            return run_view(existing)
        run = Run(
            dataset_id=baseline.dataset_id, kind=Kind.DEPENDENCE.value,
            reference_run_id=baseline.id, label=body.label, parameter=baseline.parameter,
            progress=dependence.initial_progress(baseline.id, baseline.parameter, dataset.rows),
            actor=actor,
        )
        db.add(run)
        db.flush()
        record(db, actor, "dependence_queued", run.id)
        response = run_view(run)
    wake(run.id)
    return response
