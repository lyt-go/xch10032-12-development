"""仪器校准领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

代管交接扩展字段（当前保管人/合格凭据/实物所在/签返核销）随清单一并返回，
演练备料与代管交接窗口据此判断器材能否被正式领用、实物签返是否已经核销。
"""
from __future__ import annotations

from app.services.base import BaseModuleService

# 代管交接相关的扩展字段，交接窗口和演练备料窗口都要读取。
CUSTODY_FIELDS = [
    "当前保管人", "保管班组", "合格凭据", "实物所在", "实物状态", "送检单号", "签返已核销",
]


class InstrumentCalibService(BaseModuleService):
    MODULE = "instrument_calib"
    ENTITY = "校准记录"
    OPERATION_TERM = "送检校准"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "仪器名称", "仪器编号", "校准参数", "校准结果", "校准单位", "校准人", "校准日期",
        "备注说明", *CUSTODY_FIELDS,
    ]
    REQUIRED_FIELDS = ["仪器名称", "仪器编号", "校准参数"]
    STATUS_ORDER = ["待校准", "已校准", "合格", "不合格", "已停用"]
    ACTION_RULES = {"送检校准": "已校准", "记录结果": "合格", "判定合格": "不合格", "判定不合格": "已停用"}
    NEGATIVE_ACTIONS = []
