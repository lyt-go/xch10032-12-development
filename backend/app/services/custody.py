"""校准器材代管交接与应急演练备料的领域服务。

业务规则（与「仪器校准」模块共用校准档案）：

1. 两班分别提交送检器材交接（交接窗口）与接收回执（接班窗口），同一张交接单只能被
   一个有资格的入口办结；另一个窗口重试时看得到「已领取/已转接」的原因。
2. 同一次检定的实物签返只能核销一次：核销后校准档案的「签返已核销」置真，重复提交
   实际领回时返回已核销与实际领回人。
3. 演练备料领取时同时展示当前保管人与合格凭据；仍在检的 C6 与已合格的备用设备都能
   看到，但未判合格（或实物不在库）的器材无法被应急演练正式领用。
4. 演练备料依据校准回执结清实际领用和退还；归还演练器材时可查出实际保管人与送检记录。
5. 重新打开校准档可同时查送检原单与实际领回人；未合格的备用件无法领用。

写操作涉及多个模块（交接单/备料单/校准档案），统一在单个 BEGIN IMMEDIATE 事务里
读改写，保证两个窗口并发提交时只有一个入口能够办结。
"""
from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime
from typing import Any

from app.store import store

CALIB_MODULE = "instrument_calib"
HANDOVER_MODULE = "calib_handover"
DRILL_MODULE = "drill_material"

# 交接单状态：待处理 → 已领回（实物签返核销）→ 已转接（新保管人签接收回执）
HANDOVER_STATUSES = ["待处理", "已领回", "已转接"]
# 备料单状态：待受理 → 已领取 → 已退还；不满足领用条件的申请转「已驳回」并保留原因
DRILL_STATUSES = ["待受理", "已领取", "已退还", "已驳回"]

# 只有该状态的校准档案才具备被应急演练正式领用的资格
QUALIFIED_STATUS = "合格"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class _Transaction:
    """跨模块读改写事务：进入时加写锁并读出全部相关模块，提交时统一写回。"""

    def __init__(self, modules: list[str]):
        self.modules = modules
        self.db = None
        self.records: dict[str, list[dict[str, Any]]] = {}

    def __enter__(self) -> "_Transaction":
        self.db = store.connect()
        self.db.execute("BEGIN IMMEDIATE")
        for module in self.modules:
            self.records[module] = store.read(self.db, module)
        return self

    def rows(self, module: str) -> list[dict[str, Any]]:
        return self.records[module]

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        return next((row for row in self.records[module] if row["id"] == entry_id), None)

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                for module in self.modules:
                    self.db.execute(
                        "UPDATE modules SET records=? WHERE name=?",
                        (json.dumps(self.records[module], ensure_ascii=False), module),
                    )
                self.db.commit()
            else:
                self.db.rollback()
        finally:
            self.db.close()


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _calib_brief(calib: dict[str, Any]) -> dict[str, Any]:
    """校准档案摘要：备料/交接窗口都要同时看到保管人与合格凭据。"""
    return {
        "校准记录id": calib["id"],
        "仪器名称": calib.get("仪器名称", ""),
        "仪器编号": calib.get("仪器编号", ""),
        "校准状态": calib.get("status", ""),
        "当前保管人": calib.get("当前保管人", ""),
        "保管班组": calib.get("保管班组", ""),
        "合格凭据": calib.get("合格凭据", ""),
        "实物所在": calib.get("实物所在", ""),
        "实物状态": calib.get("实物状态", ""),
        "送检单号": calib.get("送检单号", ""),
        "签返已核销": bool(calib.get("签返已核销")),
    }


class CalibHandoverService:
    """校准器材代管交接：交接窗口办实际领回，接班窗口签接收回执。"""

    MODULE = HANDOVER_MODULE
    ENTITY = "代管交接单"

    def list_handovers(self) -> list[dict[str, Any]]:
        return list(store.rows(HANDOVER_MODULE))

    def get_handover(self, handover_id: int) -> dict[str, Any] | None:
        return store.find(HANDOVER_MODULE, handover_id)

    def queue_snapshot(self) -> dict[str, Any]:
        """两个窗口共用的待办快照：待处理交接单及其校准档案状态。"""
        handovers = store.rows(HANDOVER_MODULE)
        calibs = {row["id"]: row for row in store.rows(CALIB_MODULE)}
        items = []
        for order in handovers:
            calib = calibs.get(order.get("校准记录id"))
            items.append({
                **order,
                "校准档案": _calib_brief(calib) if calib else None,
            })
        return {
            "items": items,
            "待处理": sum(1 for row in handovers if row.get("status") == "待处理"),
            "已领回": sum(1 for row in handovers if row.get("status") == "已领回"),
            "已转接": sum(1 for row in handovers if row.get("status") == "已转接"),
        }

    def submit_handover(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """交接窗口：旧保管人提交送检器材交接（交出请求）。"""
        calib_id = payload.get("calib_id")
        old_keeper = str(payload.get("old_keeper") or "").strip()
        try:
            calib_id = int(calib_id)
        except (TypeError, ValueError):
            return None, "缺少校准记录id，无法提交送检器材交接"
        if not old_keeper:
            return None, "缺少旧保管人，无法提交送检器材交接"

        with _Transaction([HANDOVER_MODULE, CALIB_MODULE]) as tx:
            calib = tx.find(CALIB_MODULE, calib_id)
            if calib is None:
                return None, f"校准记录 {calib_id} 不存在或已归档"
            if calib.get("当前保管人") != old_keeper:
                return None, (
                    f"器材当前保管人为「{calib.get('当前保管人') or '未登记'}」，"
                    f"旧保管人「{old_keeper}」无权提交交接"
                )
            rows = tx.rows(HANDOVER_MODULE)
            # 同一器材已有交接记录时，窗口重试直接返回最近一张单据与原因，
            # 无论它处于处理中、已领回还是已转接，都不重复开单。
            existing = next(
                (row for row in reversed(rows) if row.get("校准记录id") == calib_id),
                None,
            )
            if existing is not None:
                reason = {
                    "待处理": "已在窗口处理中",
                    "已领回": "实物签返已核销、实际领回已登记",
                    "已转接": "已签接收回执转接给新保管人",
                }.get(existing.get("status"), "已有交接记录")
                return existing, (
                    f"交接单 {existing['交接单号']} {reason}（状态：{existing['status']}），请勿重复提交"
                )
            order = {
                "id": _next_id(rows),
                "status": "待处理", "pending": True, "abnormal": False,
                "交接单号": f"HJ-{datetime.now().strftime('%Y%m%d')}-{_next_id(rows):03d}",
                "校准记录id": calib_id,
                "仪器名称": calib.get("仪器名称", ""),
                "仪器编号": calib.get("仪器编号", ""),
                "送检单号": calib.get("送检单号", ""),
                "实物领回凭据": str(payload.get("return_token") or "").strip(),
                "旧保管人": old_keeper,
                "旧保管班组": str(payload.get("old_shift") or calib.get("保管班组") or "").strip(),
                "新保管人": str(payload.get("new_keeper") or "").strip(),
                "新保管班组": str(payload.get("new_shift") or "").strip(),
                "检定结论": str(payload.get("verdict") or calib.get("校准结果") or "").strip(),
                "合格凭据": "",
                "实物所在": calib.get("实物所在", ""),
                "交接类型": "送检器材交接",
                "来源窗口": "交接窗口",
                "提交时间": _now(), "处理时间": "", "处理人": "",
                "签返核销时间": "", "实际领回人": "", "接收回执单号": "",
                "备注说明": str(payload.get("remark") or "").strip(),
            }
            rows.append(order)
            return order, f"送检器材交接已提交，交接单 {order['交接单号']} 进入待处理队列"

    def redeem_return(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """交接窗口：旧保管人凭其签署的实物领回凭据办理实际领回（核销实物签返，仅一次）。"""
        handover_id = payload.get("handover_id")
        keeper = str(payload.get("keeper") or "").strip()
        token = str(payload.get("return_token") or "").strip()
        try:
            handover_id = int(handover_id)
        except (TypeError, ValueError):
            return None, "缺少交接单id，无法办理实际领回"

        with _Transaction([HANDOVER_MODULE, CALIB_MODULE]) as tx:
            order = tx.find(HANDOVER_MODULE, handover_id)
            if order is None:
                return None, f"代管交接单 {handover_id} 不存在或已归档"
            calib = tx.find(CALIB_MODULE, int(order["校准记录id"]))
            if calib is None:
                return None, "关联校准档案缺失，无法核销实物签返"

            # 幂等：同一次检定的实物签返只能核销一次，重试时给出已领取原因。
            if calib.get("签返已核销"):
                return order, (
                    f"该次检定的实物签返已于 {order.get('签返核销时间')} 核销，"
                    f"实际领回人为「{order.get('实际领回人') or calib.get('当前保管人')}」，不能重复领回"
                )
            if order.get("status") == "已转接":
                return order, f"交接单 {order['交接单号']} 已转接给新保管人，无需再办理实际领回"
            if order.get("旧保管人") != keeper:
                return None, (
                    f"交接单登记的旧保管人为「{order.get('旧保管人')}」，"
                    f"「{keeper or '未署名'}」不是有资格的领回入口"
                )
            if not token:
                return None, "缺少实物领回凭据，无法核销实物签返"
            if order.get("实物领回凭据") and token != order["实物领回凭据"]:
                return None, (
                    f"实物领回凭据与交接单 {order['交接单号']} 登记的「{order['实物领回凭据']}」不一致"
                )

            stamp = _now()
            # 核销签返：校准档案记录实际领回人，实物回到本站、状态仍按检定结论流转。
            calib["签返已核销"] = True
            calib["实物状态"] = "在库"
            calib["实物所在"] = str(payload.get("storage_place") or "站仪器柜（待交接）").strip()
            calib["当前保管人"] = keeper
            calib["保管班组"] = order.get("旧保管班组") or calib.get("保管班组", "")
            verdict_text = f"{order.get('检定结论') or ''}{calib.get('校准结果') or ''}"
            if "合格" in verdict_text and calib.get("status") != QUALIFIED_STATUS:
                # 检定处已判合格、签返迟到：实际领回时校准档同步判为合格并补登合格凭据，
                # 未判合格（或未实际领回）的器材始终无法被应急演练正式领用。
                calib["status"] = QUALIFIED_STATUS
                calib["pending"] = False
            if not calib.get("合格凭据") and "合格" in verdict_text:
                # 检定处已判合格、签返迟到：领回时补登合格凭据，档案仍保留原校准状态流转。
                calib["合格凭据"] = f"HG-{calib.get('仪器编号')}-{datetime.now().strftime('%Y%m%d')}"
            order["实物领回凭据"] = token
            order["签返核销时间"] = stamp
            order["实际领回人"] = keeper
            order["处理时间"] = stamp
            order["处理人"] = keeper
            order["合格凭据"] = calib.get("合格凭据", "")
            order["实物所在"] = calib.get("实物所在", "")
            order["status"] = "已领回"
            order["pending"] = True
            return order, (
                f"实物签返已核销（仅一次），{order['仪器名称']} 由「{keeper}」实际领回，"
                f"交接单 {order['交接单号']} 状态为已领回，待接班窗口签接收回执"
            )

    def accept_receipt(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """接班窗口：新保管人签接收回执，把代管责任转接过来。"""
        handover_id = payload.get("handover_id")
        new_keeper = str(payload.get("new_keeper") or "").strip()
        try:
            handover_id = int(handover_id)
        except (TypeError, ValueError):
            return None, "缺少交接单id，无法签接收回执"

        with _Transaction([HANDOVER_MODULE, CALIB_MODULE]) as tx:
            order = tx.find(HANDOVER_MODULE, handover_id)
            if order is None:
                return None, f"代管交接单 {handover_id} 不存在或已归档"
            calib = tx.find(CALIB_MODULE, int(order["校准记录id"]))
            if calib is None:
                return None, "关联校准档案缺失，无法转接保管责任"

            if order.get("status") == "已转接":
                # 幂等：接班窗口重试时看得到已转接的原因与接收回执。
                return order, (
                    f"交接单 {order['交接单号']} 已转接：已由「{order.get('处理人')}」签接收回执"
                    f"（{order.get('接收回执单号')}），请勿重复接收"
                )
            if not new_keeper:
                return None, "缺少新保管人，无法签接收回执"
            if order.get("新保管人") and new_keeper != order["新保管人"]:
                return None, (
                    f"交接单指定的新保管人为「{order['新保管人']}」，"
                    f"「{new_keeper}」不是有资格的接收入口"
                )
            if not calib.get("签返已核销"):
                return None, (
                    f"实物签返尚未核销（{order['仪器名称']} 仍在检/未实际领回），"
                    "接班窗口不能先签接收回执"
                )

            stamp = _now()
            receipt_no = f"JS-{datetime.now().strftime('%Y%m%d')}-{order['id']:03d}"
            order["新保管人"] = new_keeper
            order["新保管班组"] = str(payload.get("new_shift") or order.get("新保管班组") or "").strip()
            order["接收回执单号"] = receipt_no
            order["处理时间"] = stamp
            order["处理人"] = new_keeper
            order["status"] = "已转接"
            order["pending"] = False
            # 保管责任正式转接：校准档案的当前保管人切换为新保管人。
            calib["当前保管人"] = new_keeper
            calib["保管班组"] = order["新保管班组"]
            return order, (
                f"新保管人「{new_keeper}」已签接收回执 {receipt_no}，"
                f"{order['仪器名称']} 保管责任已转接，交接单 {order['交接单号']} 办结"
            )


class DrillMaterialService:
    """应急演练备料：依据校准回执结清实际领用和退还。"""

    MODULE = DRILL_MODULE
    ENTITY = "演练备料单"

    def list_materials(self) -> list[dict[str, Any]]:
        return list(store.rows(DRILL_MODULE))

    def get_material(self, material_id: int) -> dict[str, Any] | None:
        return store.find(DRILL_MODULE, material_id)

    def eligible_equipment(self) -> dict[str, Any]:
        """备料领取视图：同时给出当前保管人、合格凭据，以及仍在检/未合格器材的拦截原因。"""
        calibs = store.rows(CALIB_MODULE)
        items = []
        for calib in calibs:
            eligible, reason = self._check_eligibility(calib)
            items.append({**_calib_brief(calib), "可领用": eligible, "拦截原因": reason})
        return {
            "items": items,
            "可正式领用": [item["仪器编号"] for item in items if item["可领用"]],
            "仍在检": [item["仪器编号"] for item in items if item["实物状态"] == "在检"],
            "未合格": [item["仪器编号"] for item in items if item["校准状态"] != QUALIFIED_STATUS],
        }

    @staticmethod
    def _check_eligibility(calib: dict[str, Any]) -> tuple[bool, str]:
        """只有判合格、实物在库且未被演练占用的器材才能被应急演练正式领用。"""
        if calib.get("status") != QUALIFIED_STATUS:
            return False, f"校准状态为「{calib.get('status')}」，未判合格，不能被应急演练正式领用"
        if calib.get("实物状态") == "在检":
            return False, "实物仍在检定处（在检），需先核销实物签返并实际领回"
        if calib.get("实物状态") == "停用":
            return False, "实物已停用，不能领用"
        if calib.get("实物状态") == "演练占用":
            return False, "实物已被应急演练领用占用、尚未退还"
        if not calib.get("合格凭据"):
            return False, "缺少合格凭据，无法核验"
        return True, ""

    def apply_material(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """接班窗口：新保管人收到演练备料申请并登记。"""
        calib_id = payload.get("calib_id")
        applicant = str(payload.get("applicant") or "").strip()
        try:
            calib_id = int(calib_id)
        except (TypeError, ValueError):
            return None, "缺少校准记录id，无法登记演练备料申请"
        if not applicant:
            return None, "缺少申请人，无法登记演练备料申请"

        with _Transaction([DRILL_MODULE, CALIB_MODULE]) as tx:
            calib = tx.find(CALIB_MODULE, calib_id)
            if calib is None:
                return None, f"校准记录 {calib_id} 不存在或已归档"
            rows = tx.rows(DRILL_MODULE)
            order = {
                "id": _next_id(rows),
                "status": "待受理", "pending": True, "abnormal": False,
                "备料单号": f"BL-{datetime.now().strftime('%Y%m%d')}-{_next_id(rows):03d}",
                "演练方案": str(payload.get("drill_plan") or "应急演练备料").strip(),
                "演练记录id": payload.get("drill_id") or "",
                "申请器材": f"{calib.get('仪器名称')}（{calib.get('仪器编号')}）",
                "校准记录id": calib_id,
                "申请人": applicant,
                "申请班组": str(payload.get("shift") or calib.get("保管班组") or "").strip(),
                "来源窗口": "接班窗口",
                "申请时间": _now(), "处理时间": "", "处理人": "",
                "实际领用人": "", "领用凭据": "", "退还时间": "", "退还人": "",
                "当前保管人": calib.get("当前保管人", ""),
                "合格凭据": calib.get("合格凭据", ""),
                "备注说明": str(payload.get("remark") or "").strip(),
            }
            rows.append(order)
            return order, f"演练备料申请 {order['备料单号']} 已登记，等待接班窗口受理"

    def issue_material(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """接班窗口受理备料申请：合格在库才正式领用，否则驳回并给出原因。"""
        material_id = payload.get("material_id")
        receiver = str(payload.get("receiver") or "").strip()
        try:
            material_id = int(material_id)
        except (TypeError, ValueError):
            return None, "缺少备料单id，无法受理领用"

        with _Transaction([DRILL_MODULE, CALIB_MODULE]) as tx:
            order = tx.find(DRILL_MODULE, material_id)
            if order is None:
                return None, f"演练备料单 {material_id} 不存在或已归档"
            calib = tx.find(CALIB_MODULE, int(order["校准记录id"]))
            if calib is None:
                return None, "关联校准档案缺失，无法受理备料申请"

            # 幂等：有资格的入口只能办结一次，另一个窗口重试看到已领取/已转接原因。
            if order.get("status") == "已领取":
                return order, (
                    f"备料单 {order['备料单号']} 已由「{order.get('实际领用人')}」凭 "
                    f"{order.get('领用凭据')} 领取，请勿重复领用"
                )
            if order.get("status") == "已退还":
                return order, f"备料单 {order['备料单号']} 已结清退还，不能再次领用"
            if order.get("status") == "已驳回":
                return order, f"备料单 {order['备料单号']} 已驳回：{order.get('备注说明')}"

            eligible, reason = self._check_eligibility(calib)
            stamp = _now()
            if not eligible:
                # 未判合格的 C6/备用件无法被应急演练正式领用：驳回并保留原因供重试查看。
                order["status"] = "已驳回"
                order["pending"] = False
                order["处理时间"] = stamp
                order["处理人"] = receiver or "接班窗口"
                order["备注说明"] = f"领用驳回：{reason}"
                return order, f"备料单 {order['备料单号']} 驳回：{reason}"

            if not receiver:
                return None, "缺少实际领用人，无法办理正式领用"
            voucher = f"LY-{datetime.now().strftime('%Y%m%d')}-{order['id']:03d}"
            order["status"] = "已领取"
            order["pending"] = True
            order["处理时间"] = stamp
            order["处理人"] = receiver
            order["实际领用人"] = receiver
            order["领用凭据"] = voucher
            order["当前保管人"] = calib.get("当前保管人", "")
            order["合格凭据"] = calib.get("合格凭据", "")
            # 实物被演练占用，防止同一器材被重复领用。
            calib["实物状态"] = "演练占用"
            return order, (
                f"备料单 {order['备料单号']} 已正式领用：{calib.get('仪器名称')} "
                f"凭合格凭据 {calib.get('合格凭据')} 由「{receiver}」领取（领用凭据 {voucher}）"
            )

    def return_material(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """归还演练器材：依据校准回执结清退还，并回填实际保管人与送检记录。"""
        material_id = payload.get("material_id")
        returner = str(payload.get("returner") or "").strip()
        try:
            material_id = int(material_id)
        except (TypeError, ValueError):
            return None, "缺少备料单id，无法办理退还"

        with _Transaction([DRILL_MODULE, CALIB_MODULE]) as tx:
            order = tx.find(DRILL_MODULE, material_id)
            if order is None:
                return None, f"演练备料单 {material_id} 不存在或已归档"
            calib = tx.find(CALIB_MODULE, int(order["校准记录id"]))
            if calib is None:
                return None, "关联校准档案缺失，无法结清退还"

            if order.get("status") == "已退还":
                return order, f"备料单 {order['备料单号']} 已于 {order.get('退还时间')} 结清退还，请勿重复归还"
            if order.get("status") != "已领取":
                return None, f"备料单 {order['备料单号']} 当前状态为「{order.get('status')}」，尚无实际领用可退还"

            stamp = _now()
            keeper = returner or str(calib.get("当前保管人") or "")
            order["status"] = "已退还"
            order["pending"] = False
            order["退还时间"] = stamp
            order["退还人"] = keeper
            order["处理人"] = keeper
            # 结清时同步实际保管人与送检记录，归还时可反向追溯。
            order["当前保管人"] = calib.get("当前保管人", "")
            order["合格凭据"] = calib.get("合格凭据", "")
            calib["实物状态"] = "在库"
            calib["实物所在"] = str(payload.get("storage_place") or calib.get("实物所在") or "站应急物资柜").strip()
            return order, (
                f"备料单 {order['备料单号']} 已结清退还：{calib.get('仪器名称')} 交还实际保管人"
                f"「{calib.get('当前保管人')}」，送检记录 {calib.get('送检单号') or '无'} 可在校准档查询"
            )

    def material_trace(self, material_id: int) -> dict[str, Any] | None:
        """归还视图：查出实际保管人、合格凭据与送检记录。"""
        order = store.find(DRILL_MODULE, material_id)
        if order is None:
            return None
        calib = store.find(CALIB_MODULE, int(order["校准记录id"]))
        return {
            "备料单": order,
            "校准档案": _calib_brief(calib) if calib else None,
            "送检记录": {
                "送检单号": calib.get("送检单号", "") if calib else "",
                "校准单位": calib.get("校准单位", "") if calib else "",
                "校准人": calib.get("校准人", "") if calib else "",
                "校准日期": calib.get("校准日期", "") if calib else "",
                "签返已核销": bool(calib.get("签返已核销")) if calib else False,
            },
        }


class CalibArchiveService:
    """校准档扩展查询：送检原单与实际领回人同屏可查。"""

    @staticmethod
    def custody_view(calib_id: int) -> dict[str, Any] | None:
        calib = store.find(CALIB_MODULE, calib_id)
        if calib is None:
            return None
        handovers = [
            row for row in store.rows(HANDOVER_MODULE)
            if row.get("校准记录id") == calib_id
        ]
        materials = [
            row for row in store.rows(DRILL_MODULE)
            if row.get("校准记录id") == calib_id
        ]
        eligible, reason = DrillMaterialService._check_eligibility(calib)
        return {
            "校准档案": _calib_brief(calib),
            "可被演练领用": eligible,
            "拦截原因": reason,
            "送检原单": [
                {
                    "交接单号": row.get("交接单号"),
                    "送检单号": row.get("送检单号"),
                    "实物领回凭据": row.get("实物领回凭据"),
                    "status": row.get("status"),
                    "提交时间": row.get("提交时间"),
                    "签返核销时间": row.get("签返核销时间"),
                    "接收回执单号": row.get("接收回执单号"),
                }
                for row in handovers
            ],
            "实际领回人": next(
                (row.get("实际领回人") for row in handovers if row.get("实际领回人")), ""
            ),
            "演练备料记录": [
                {
                    "备料单号": row.get("备料单号"),
                    "status": row.get("status"),
                    "实际领用人": row.get("实际领用人"),
                    "领用凭据": row.get("领用凭据"),
                    "退还时间": row.get("退还时间"),
                }
                for row in materials
            ],
        }
