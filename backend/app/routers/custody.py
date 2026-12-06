"""校准器材代管交接与应急演练备料接口。

两个窗口对应两个班组入口：
- 交接窗口（/api/custody/handover-*）：旧保管人提交送检器材交接、凭实物领回凭据办实际领回；
- 接班窗口（/api/custody/drill-*）：新保管人签接收回执、受理演练备料申请/领用/退还。

所有业务判断都在 app/services/custody.py 中，路由层只做参数转发。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.custody import (
    CalibArchiveService,
    CalibHandoverService,
    DrillMaterialService,
)

router = APIRouter(prefix="/api/custody", tags=["校准器材代管交接"])

handover_service = CalibHandoverService()
drill_service = DrillMaterialService()
archive_service = CalibArchiveService()


class CustodyPayload(BaseModel):
    # 窗口操作统一走自由字段，服务层按动作各自取参。
    data: dict[str, Any] = Field(default_factory=dict)


def _result(entry: dict[str, Any] | None, message: str) -> dict[str, Any]:
    return {"ok": entry is not None, "message": message, "entry": entry}


# ---- 交接窗口：送检器材交接 / 实物领回（核销签返，仅一次） ----

@router.get("/handover/queue")
def handover_queue() -> dict[str, Any]:
    """交接窗口待办：交接单队列及关联校准档案（当前保管人、合格凭据、实物所在）。"""
    return handover_service.queue_snapshot()


@router.post("/handover/submit")
def submit_handover(payload: CustodyPayload) -> dict[str, Any]:
    """交接窗口：旧保管人提交送检器材交接（两班之一的交出入口）。"""
    entry, message = handover_service.submit_handover(payload.data)
    return _result(entry, message)


@router.post("/handover/redeem")
def redeem_return(payload: CustodyPayload) -> dict[str, Any]:
    """交接窗口：从旧票提交实际领回，核销同次检定的实物签返（只能核销一次）。"""
    entry, message = handover_service.redeem_return(payload.data)
    return _result(entry, message)


# ---- 接班窗口：接收回执 / 演练备料申请、领用、退还 ----

@router.post("/handover/accept")
def accept_receipt(payload: CustodyPayload) -> dict[str, Any]:
    """接班窗口：新保管人签接收回执，转接保管责任。"""
    entry, message = handover_service.accept_receipt(payload.data)
    return _result(entry, message)


@router.get("/drill/equipment")
def drill_equipment() -> dict[str, Any]:
    """演练备料领取视图：看得到仍在检的 C6 与已合格备用设备，并标注拦截原因。"""
    return drill_service.eligible_equipment()


@router.get("/drill/materials")
def drill_materials() -> dict[str, Any]:
    """接班窗口备料单队列。"""
    return {"items": drill_service.list_materials()}


@router.post("/drill/apply")
def apply_material(payload: CustodyPayload) -> dict[str, Any]:
    """接班窗口：登记新保管人收到的演练备料申请。"""
    entry, message = drill_service.apply_material(payload.data)
    return _result(entry, message)


@router.post("/drill/issue")
def issue_material(payload: CustodyPayload) -> dict[str, Any]:
    """接班窗口受理领用：合格在库才正式领用；未判合格/在检器材驳回并给出原因。"""
    entry, message = drill_service.issue_material(payload.data)
    return _result(entry, message)


@router.post("/drill/return")
def return_material(payload: CustodyPayload) -> dict[str, Any]:
    """归还演练器材：依据校准回执结清实际领用和退还。"""
    entry, message = drill_service.return_material(payload.data)
    return _result(entry, message)


@router.get("/drill/materials/{material_id}")
def material_trace(material_id: int) -> dict[str, Any]:
    """归还查询：实际保管人、合格凭据与送检记录。"""
    trace = drill_service.material_trace(material_id)
    if trace is None:
        return {"ok": False, "message": f"演练备料单 {material_id} 不存在或已归档", "entry": None}
    return {"ok": True, "message": "备料追溯查询成功", "entry": trace}


# ---- 校准档：重新打开可同时查送检原单和实际领回人 ----

@router.get("/archive/{calib_id}")
def calib_archive(calib_id: int) -> dict[str, Any]:
    view = archive_service.custody_view(calib_id)
    if view is None:
        return {"ok": False, "message": f"校准记录 {calib_id} 不存在或已归档", "entry": None}
    return {"ok": True, "message": "校准档代管信息查询成功", "entry": view}
