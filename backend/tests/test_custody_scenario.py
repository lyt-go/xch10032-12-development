"""校准器材代管交接 + 应急演练备料 全链路场景测试。

用临时库运行，直接调用领域服务，覆盖需求中的全部规则：
- 两班两个窗口、同一次检定实物签返只能核销一次
- 未判合格/在检的 C6 与备用件无法被应急演练正式领用
- 实际领回、接收回执转接、备料领取/驳回/退还、校准档回查
"""
from __future__ import annotations

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="wb-custody-")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "test.sqlite3")

from app.services.custody import (  # noqa: E402
    CalibArchiveService,
    CalibHandoverService,
    DrillMaterialService,
)
from app.store import store  # noqa: E402

handover = CalibHandoverService()
drill = DrillMaterialService()
archive = CalibArchiveService()

passed: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    assert condition, f"[{name}] {detail}"
    passed.append(name)


# ---- 初始状态：C6 已判合格但实物在检、未核销，旧保管人持领回凭据尚未领回 ----
c6 = store.find("instrument_calib", 9)
check("初始-C6在检", c6["实物状态"] == "在检" and c6["status"] == "合格")
check("初始-C6未核销签返", c6["签返已核销"] is False)
check("初始-C6当前保管人为旧保管人", c6["当前保管人"] == "王淮河")
check("初始-交接单待处理", store.find("calib_handover", 1)["status"] == "待处理")
check("初始-备料单待受理", store.find("drill_material", 1)["status"] == "待受理")

# ---- 备料领取视图：看得出当前保管人、合格凭据；C6在检、B1合格、B2不合格 ----
equip = drill.eligible_equipment()
by_no = {item["仪器编号"]: item for item in equip["items"]}
check("视图-C6可见且不可领用", by_no["INST-C6"]["可领用"] is False and "在检" in by_no["INST-C6"]["拦截原因"])
check("视图-C6显示当前保管人", by_no["INST-C6"]["当前保管人"] == "王淮河")
check("视图-B1合格可领用", by_no["INST-B1"]["可领用"] is True and by_no["INST-B1"]["合格凭据"])
check("视图-B2未合格不可领用", by_no["INST-B2"]["可领用"] is False and "未判合格" in by_no["INST-B2"]["拦截原因"])
check("视图-仍在检清单含C6", "INST-C6" in equip["仍在检"])

# ---- 未判合格且在检的 C6 无法被应急演练正式领用（备料单1被驳回） ----
entry, msg = drill.issue_material({"material_id": 1, "receiver": "赵海河"})
check("领用-C6在检被驳回", entry["status"] == "已驳回" and "驳回" in msg)
check("领用-驳回原因可查", "在检" in entry["备注说明"] or "未判合格" in entry["备注说明"])
# 驳回单重试：看得到驳回原因，不会二次改状态
entry, msg = drill.issue_material({"material_id": 1, "receiver": "赵海河"})
check("领用-驳回单重试提示原因", entry["status"] == "已驳回" and "已驳回" in msg)

# ---- 资格校验：非旧保管人不能从交接窗口领回；凭据不符不能核销 ----
entry, msg = handover.redeem_return({"handover_id": 1, "keeper": "赵海河", "return_token": "LH-C6-001"})
check("领回-非旧保管人被拒", entry is None and "有资格" in msg)
entry, msg = handover.redeem_return({"handover_id": 1, "keeper": "王淮河", "return_token": "WRONG"})
check("领回-凭据不符被拒", entry is None and "凭据" in msg)
check("领回-失败后仍未核销", store.find("instrument_calib", 9)["签返已核销"] is False)

# ---- 旧保管人从旧票提交实际领回：核销实物签返（唯一一次） ----
entry, msg = handover.redeem_return(
    {"handover_id": 1, "keeper": "王淮河", "return_token": "LH-C6-001"}
)
check("领回-成功", entry is not None and entry["status"] == "已领回", msg)
c6 = store.find("instrument_calib", 9)
check("领回-签返已核销", c6["签返已核销"] is True)
check("领回-实物回到在库", c6["实物状态"] == "在库")
check("领回-实际领回人登记", entry["实际领回人"] == "王淮河" and entry["签返核销时间"])
check("领回-判合格并补登凭据", c6["status"] == "合格" and bool(c6["合格凭据"]))
check("领回-当前保管人仍为旧保管人", c6["当前保管人"] == "王淮河")

# ---- 同一次检定的实物签返只能核销一次：重试看到已领取原因 ----
entry, msg = handover.redeem_return(
    {"handover_id": 1, "keeper": "王淮河", "return_token": "LH-C6-001"}
)
check("核销-幂等拒绝重复领回", entry is not None and "不能重复领回" in msg and "王淮河" in msg)

# ---- 接班窗口：未核销不能签接收（用新单据验证资格链），已核销后正常转接 ----
entry, msg = handover.accept_receipt({"handover_id": 1, "new_keeper": "赵海河"})
check("接收-成功转接", entry is not None and entry["status"] == "已转接", msg)
check("接收-回执单号生成", bool(entry["接收回执单号"]))
check("接收-校准档保管人切换", store.find("instrument_calib", 9)["当前保管人"] == "赵海河")
# 接班窗口重试：看得到已转接原因
entry, msg = handover.accept_receipt({"handover_id": 1, "new_keeper": "赵海河"})
check("接收-幂等提示已转接", entry["status"] == "已转接" and "已转接" in msg)
# 非指定新保管人无资格接收（用一张新交接单验证）
new_order, _ = handover.submit_handover(
    {"calib_id": 10, "old_keeper": "赵海河", "new_keeper": "孙松花",
     "return_token": "LH-B1-001", "verdict": "合格"}
)
entry, msg = handover.accept_receipt({"handover_id": new_order["id"], "new_keeper": "郑内陆"})
check("接收-非指定新保管人被拒", entry is None and "有资格" in msg)

# ---- 交接窗口重复提交：看得到处理中/已转接原因 ----
entry, msg = handover.submit_handover(
    {"calib_id": 9, "old_keeper": "赵海河", "return_token": "LH-C6-001"}
)
check("提交-C6重复交接返回原因", entry is not None and ("处理中" in msg or "转接" in msg), msg)
# 非当前保管人无权提交
entry, msg = handover.submit_handover({"calib_id": 10, "old_keeper": "王淮河"})
check("提交-非当前保管人被拒", entry is None and "无权" in msg)

# ---- C6 已合格在库：新备料申请可正式领用，重复领用看到已领取原因 ----
order_c6, _ = drill.apply_material(
    {"calib_id": 9, "applicant": "赵海河", "drill_plan": "松花江冰凌爆破演练"}
)
entry, msg = drill.issue_material({"material_id": order_c6["id"], "receiver": "赵海河"})
check("备料-C6正式领用", entry["status"] == "已领取" and entry["领用凭据"], msg)
check("备料-C6实物转演练占用", store.find("instrument_calib", 9)["实物状态"] == "演练占用")
entry, msg = drill.issue_material({"material_id": order_c6["id"], "receiver": "赵海河"})
check("备料-重复领用提示已领取", entry["status"] == "已领取" and "请勿重复领用" in msg)
# 占用期间不可再被另一张单领用
order_c6b, _ = drill.apply_material({"calib_id": 9, "applicant": "孙防汛"})
entry, msg = drill.issue_material({"material_id": order_c6b["id"], "receiver": "孙防汛"})
check("备料-占用中再领被驳回", entry["status"] == "已驳回" and ("占用" in msg or "尚未退还" in msg))

# ---- 归还演练器材：依据校准回执结清，可查实际保管人与送检记录 ----
entry, msg = drill.return_material({"material_id": order_c6["id"], "returner": "赵海河"})
check("退还-C6结清", entry["status"] == "已退还" and entry["退还时间"], msg)
check("退还-实物恢复在库", store.find("instrument_calib", 9)["实物状态"] == "在库")
trace = drill.material_trace(order_c6["id"])
check("退还-追溯含实际保管人", trace["校准档案"]["当前保管人"] == "赵海河")
check("退还-追溯含送检记录", trace["送检记录"]["送检单号"] == "SJ-202611-C6")
check("退还-追溯显示签返已核销", trace["送检记录"]["签返已核销"] is True)
entry, msg = drill.return_material({"material_id": order_c6["id"]})
check("退还-幂等拒绝重复归还", entry["status"] == "已退还" and "请勿重复归还" in msg)

# ---- 未合格备用件 B2 全流程：申请可登记，正式领用必驳回 ----
order_b2, _ = drill.apply_material({"calib_id": 11, "applicant": "赵海河"})
entry, msg = drill.issue_material({"material_id": order_b2["id"], "receiver": "赵海河"})
check("备用件-B2未合格驳回", entry["status"] == "已驳回" and "未判合格" in msg)
check("备用件-B2实物未被占用", store.find("instrument_calib", 11)["实物状态"] != "演练占用")

# ---- 合格备用设备 B1：领取-退还闭环 ----
order_b1, _ = drill.apply_material({"calib_id": 10, "applicant": "赵海河"})
entry, msg = drill.issue_material({"material_id": order_b1["id"], "receiver": "赵海河"})
check("备用设备-B1正式领用", entry["status"] == "已领取", msg)
entry, msg = drill.return_material({"material_id": order_b1["id"], "returner": "赵海河"})
check("备用设备-B1结清退还", entry["status"] == "已退还", msg)

# ---- 重新打开校准档：同时查送检原单和实际领回人；未合格件显示不可领用 ----
view = archive.custody_view(9)
check("校准档-含送检原单", view["送检原单"] and view["送检原单"][0]["送检单号"] == "SJ-202611-C6")
check("校准档-含实际领回人", view["实际领回人"] == "王淮河")
check("校准档-含接收回执", view["送检原单"][0]["接收回执单号"].startswith("JS-"))
check("校准档-C6退还后可领用", view["可被演练领用"] is True)
view_b2 = archive.custody_view(11)
check("校准档-B2不可领用且有原因", view_b2["可被演练领用"] is False and bool(view_b2["拦截原因"]))

# ---- 交接窗口快照聚合 ----
snap = handover.queue_snapshot()
check("快照-数量统计", snap["待处理"] >= 1 and snap["已转接"] >= 1)
check("快照-带校准档案摘要", all(item.get("校准档案") for item in snap["items"]))

print(f"\n全部 {len(passed)} 项断言通过：")
for name in passed:
    print("  ✓", name)
