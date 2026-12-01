from fastapi import APIRouter, HTTPException

from src.config.settings import Session
from src.constants.workflow import Decision, Kind, Stage
from src.services.dependence import latest_for
from src.services.reviews import lookup
from src.services.runs import require
from .handoff import project_handoff

router = APIRouter()


@router.get("/domain/sailing-replay/{run_id}", summary="课节教练回看单")
def get_handoff(run_id: str):
    with Session() as db:
        run = require(db, run_id)
        if run.kind != Kind.PROPAGATION.value:
            raise HTTPException(422, "依赖核对不产生课节回看单。")
        if run.status != Stage.SUCCEEDED.value or run.result is None:
            raise HTTPException(409, "实算完成后才能查询业务交接单。")
        review = lookup(db, run_id)
        approved = set(review.samples) if review and review.decision == Decision.APPROVE.value else set()
        return {"run_id": run.id, **project_handoff(run.result, approved)}


@router.get("/domain/sailing-replay/{run_id}/dependence", summary="课节标注依赖核对")
def get_dependence(run_id: str):
    """以该计算单为对照，报告各课节撤标后是否影响航态与去向。"""
    with Session() as db:
        run = require(db, run_id)
        if run.kind != Kind.PROPAGATION.value:
            raise HTTPException(422, "只有片段分派计算单能作为撤标对照。")
    return latest_for(run_id)
