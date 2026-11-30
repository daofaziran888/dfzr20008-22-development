"""转介补件领域逻辑。

围绕机构转介照护计划，维护三类数据：

- ``referral_material``：计划要求提交的每份材料及其收件/生效状态。
- ``referral_supplement``：本机构当前仍待补材料的计划清单（可被经办人领取）。
- ``supplement_slip``：领取时生成的补件单快照。快照一旦生成不再改动，
  即使后续材料补齐，也能凭补件单号还原当时缺哪些材料。

业务约束：

1. 补件清单只展示本机构（``LOCAL_INSTITUTION``）尚需补材料的计划，
   同一老人在其他机构的计划不会混入。
2. 清单按收件期限升序排列，期限为空排在最后。
3. 已确认的材料不再计为待补；重复扫描/筛选不会为同一计划重复挂起清单。
4. 同一份材料以“最先确认生效”的渠道为准。经办人已领取纸件后电子件先到，
   电子件生效，之后交回的纸件登记为重复材料；反之纸件交回先确认则纸件生效。
5. 首次探访前必须已有明确受理结果且必需材料补齐；只有材料补齐不会自动受理，
   受理必须由对接人员通过补件清单确认。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from app.store import store

LOCAL_INSTITUTION = "朝阳社区养老服务中心"

MATERIAL_PENDING = "待接收"
MATERIAL_CONFIRMED = "已确认"

SUPPLEMENT_WAITING = "待领取"
SUPPLEMENT_CLAIMED = "已领取"
SUPPLEMENT_PARTIAL = "部分交回"
SUPPLEMENT_DONE = "已补齐"

SUPPLEMENT_ACTIVE = {SUPPLEMENT_WAITING, SUPPLEMENT_CLAIMED, SUPPLEMENT_PARTIAL}
SLIP_OPEN = {SUPPLEMENT_CLAIMED, SUPPLEMENT_PARTIAL}

ACCEPT_PENDING = "待受理"
ACCEPT_DONE = "已受理"

FIRST_VISIT_NONE = "未安排"
FIRST_VISIT_FAILED = "安排失败"
FIRST_VISIT_DONE = "已安排"


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _rows(module: str) -> list[dict[str, Any]]:
    return store.rows(module)


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in _rows(module)), default=0) + 1


def _plan(plan_id: int) -> dict[str, Any] | None:
    return store.find("care_plan", plan_id)


def _materials(plan_id: int) -> list[dict[str, Any]]:
    return [
        row for row in _rows("referral_material")
        if int(row.get("关联照护计划ID", 0)) == plan_id
    ]


def _required_materials(plan_id: int) -> list[dict[str, Any]]:
    return [row for row in _materials(plan_id) if row.get("是否必需", True)]


def missing_materials(plan_id: int) -> list[dict[str, Any]]:
    """尚未确认的必需材料；确认过的材料不再计为待补。"""
    return [
        row for row in _required_materials(plan_id)
        if row.get("状态") != MATERIAL_CONFIRMED
    ]


def _name_list(rows: Iterable[dict[str, Any]]) -> str:
    return "、".join(str(row.get("材料名称", "")) for row in rows if row.get("材料名称"))


def _earliest_due(rows: Iterable[dict[str, Any]]) -> str:
    dates = [str(row.get("收件期限") or "") for row in rows if row.get("收件期限")]
    return min(dates) if dates else ""


def _due_sort_key(value: str) -> tuple[int, str]:
    """空期限排最后——(0, 日期) 比 (1, "") 靠前。"""
    return (0, value) if value else (1, "")


def _is_referral_plan(plan: dict[str, Any]) -> bool:
    return bool(plan.get("转介批次") or plan.get("转介材料状态"))


def _is_local_plan(plan: dict[str, Any]) -> bool:
    """缺少所属机构的普通计划视为本机构办理。"""
    return str(plan.get("所属机构") or LOCAL_INSTITUTION) == LOCAL_INSTITUTION


is_local_plan = _is_local_plan


def _plan_by_no(plan_no: str) -> dict[str, Any] | None:
    value = str(plan_no or "").casefold()
    for plan in _rows("care_plan"):
        if str(plan.get("登记编号", "")).casefold() == value:
            return plan
    return None


def _active_supplement(plan_id: int) -> dict[str, Any] | None:
    for row in _rows("referral_supplement"):
        if int(row.get("关联照护计划ID", 0)) == plan_id and row.get("status") in SUPPLEMENT_ACTIVE:
            return row
    return None


def _active_slip(plan_id: int) -> dict[str, Any] | None:
    for row in _rows("supplement_slip"):
        if int(row.get("关联照护计划ID", 0)) == plan_id and row.get("status") in SLIP_OPEN:
            return row
    return None


def _slip_by_no(slip_no: str) -> dict[str, Any] | None:
    value = str(slip_no or "").casefold()
    for row in _rows("supplement_slip"):
        if str(row.get("补件单号", "")).casefold() == value:
            return row
    return None


# ---------------------------------------------------------------------------
# 状态同步与清单挂起
# ---------------------------------------------------------------------------

def sync_plan_material_status(plan_id: int) -> str:
    """按材料确认情况刷新计划材料状态，返回最新状态。"""
    plan = _plan(plan_id)
    if plan is None:
        return ""
    if not _materials(plan_id):
        return str(plan.get("转介材料状态") or "")
    status = "待补件" if missing_materials(plan_id) else "已补齐"
    plan["转介材料状态"] = status
    return status


def _close_supplement(row: dict[str, Any], reason: str = "材料已补齐") -> None:
    if row.get("status") in SUPPLEMENT_ACTIVE:
        row["status"] = SUPPLEMENT_DONE
        row["pending"] = False
        row["完成说明"] = reason
        row["完成时间"] = _now()


def _supplement_payload(row: dict[str, Any]) -> dict[str, Any]:
    plan_id = int(row.get("关联照护计划ID", 0))
    plan = _plan(plan_id) or {}
    missing = missing_materials(plan_id)
    latest_slip = next(
        (slip for slip in reversed(_rows("supplement_slip"))
         if int(slip.get("关联照护计划ID", 0)) == plan_id),
        None,
    )
    active_slip = latest_slip if (
        latest_slip is not None and latest_slip.get("status") in SLIP_OPEN
    ) else None
    accepted = plan.get("受理结果") == ACCEPT_DONE
    blockers: list[str] = []
    if missing:
        blockers.append(f"尚缺材料：{_name_list(missing)}")
    if not accepted:
        blockers.append("受理结果未明确（待受理）")
    payload = dict(row)
    payload.update({
        "计划编号": plan.get("登记编号", row.get("计划编号", "")),
        "老人姓名": row.get("老人姓名") or plan.get("关联老人姓名", ""),
        "所属机构": row.get("所属机构", plan.get("所属机构", "")),
        "转介批次": row.get("转介批次", plan.get("转介批次", "")),
        "待补材料": _name_list(missing) or "无",
        "收件期限": _earliest_due(missing) or row.get("收件期限", ""),
        "材料状态": sync_plan_material_status(plan_id),
        "受理结果": plan.get("受理结果", ACCEPT_PENDING),
        "首次探访状态": plan.get("首次探访状态", FIRST_VISIT_NONE),
        "可领取": row.get("status") == SUPPLEMENT_WAITING and bool(missing),
        "可交回": bool(active_slip),
        "可受理": not missing and not accepted,
        "可安排首次探访": not blockers,
        "待办阻断": blockers,
        # 补齐后清单不再挂起，但最近一次补件单仍要能按原编号回查
        "补件单号": (active_slip or latest_slip or {}).get("补件单号", ""),
        "补件单状态": (latest_slip or {}).get("status", ""),
        "历史补件单号": (latest_slip or {}).get("补件单号", ""),
        "清单ID": row.get("id"),
    })
    return payload


def ensure_supplement(plan_id: int) -> dict[str, Any] | None:
    """为一个转介计划确保最多挂起一条补件清单，重复调用不会重复挂起。"""
    plan = _plan(plan_id)
    if plan is None or not _is_referral_plan(plan):
        return None

    missing = missing_materials(plan_id)
    sync_plan_material_status(plan_id)
    active = _active_supplement(plan_id)

    if not missing:
        if active is not None:
            _close_supplement(active)
        return None

    if active is not None:
        # 清单还在手上：只刷新当前缺口，不新建第二条。
        active["待补材料"] = _name_list(missing)
        active["收件期限"] = _earliest_due(missing)
        return active

    new_id = _next_id("referral_supplement")
    row = {
        "id": new_id,
        "status": SUPPLEMENT_WAITING,
        "pending": True,
        "abnormal": False,
        "清单编号": f"SUPP-{new_id:04d}",
        "关联照护计划ID": plan_id,
        "计划编号": plan.get("登记编号", ""),
        "关联老人ID": plan.get("关联老人ID"),
        "老人姓名": plan.get("关联老人姓名", ""),
        "转介批次": plan.get("转介批次", ""),
        "所属机构": plan.get("所属机构", LOCAL_INSTITUTION),
        "待补材料": _name_list(missing),
        "收件期限": _earliest_due(missing),
        "补件单号": "",
        "领取人": "",
        "领取时间": "",
        "受理结果": plan.get("受理结果", ACCEPT_PENDING),
        "生效材料渠道": "",
        "登记编号": f"SUPP-{new_id:04d}",
        "负责人": plan.get("负责人", ""),
        "生效版本": "v1",
        "备注说明": f"转介批次 {plan.get('转介批次', '')} 待补件",
    }
    _rows("referral_supplement").append(row)
    return row


def rescan_referral_supplements() -> dict[str, Any]:
    """重新扫描待补件计划；已确认材料不挂起，已有清单不重复挂起。"""
    before = len(_rows("referral_supplement"))
    plan_ids = sorted({
        int(row.get("关联照护计划ID", 0))
        for row in _rows("referral_material")
    })
    for plan_id in plan_ids:
        ensure_supplement(plan_id)
    after = len(_rows("referral_supplement"))
    return {
        "ok": True,
        "message": "已重新扫描转介补件计划",
        "created": after - before,
        "total": after,
    }


# ---------------------------------------------------------------------------
# 清单查询
# ---------------------------------------------------------------------------

def list_supplements(
    *,
    institution: str | None = None,
    keyword: str | None = None,
    status: str | None = None,
    include_completed: bool = False,
    page: int = 1,
    size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    rescan_referral_supplements()
    target = institution or LOCAL_INSTITUTION
    rows = [
        row for row in _rows("referral_supplement")
        if str(row.get("所属机构", "")) == target
    ]
    if not include_completed:
        # 材料补齐后清单不再挂起；此时改从「已补齐」照护计划列表办理受理。
        rows = [
            row for row in rows
            if row.get("status") in SUPPLEMENT_ACTIVE
            and _plan(int(row.get("关联照护计划ID", 0)) or 0) is not None
            and sync_plan_material_status(int(row.get("关联照护计划ID", 0))) == "待补件"
        ]
    if status:
        rows = [row for row in rows if row.get("status") == status]

    if keyword:
        needle = keyword.casefold()

        def matches(row: dict[str, Any]) -> bool:
            plan = _plan(int(row.get("关联照护计划ID", 0))) or {}
            slip = _active_slip(int(row.get("关联照护计划ID", 0))) or {}
            haystack = " ".join(str(value) for value in (
                row.get("清单编号", ""), row.get("计划编号", ""),
                row.get("老人姓名", ""), row.get("转介批次", ""),
                row.get("待补材料", ""), row.get("补件单号", ""),
                slip.get("补件单号", ""), plan.get("登记编号", ""),
                plan.get("备注说明", ""), plan.get("负责人", ""),
            ))
            return needle in haystack.casefold()

        rows = [row for row in rows if matches(row)]

    rows.sort(key=lambda row: (_due_sort_key(str(row.get("收件期限") or "")),
                               int(row.get("id", 0))))
    total = len(rows)
    start = (page - 1) * size
    return [_supplement_payload(row) for row in rows[start:start + size]], total


def care_plans_by_material_status(
    *,
    material_status: str | None = None,
    institution: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    """按转介材料状态检索照护计划，并补出待补材料与收件期限。"""
    rescan_referral_supplements()
    target = institution or LOCAL_INSTITUTION
    rows = [
        plan for plan in _rows("care_plan")
        if _is_referral_plan(plan) and str(plan.get("所属机构", "")) == target
    ]
    if material_status:
        rows = [plan for plan in rows if plan.get("转介材料状态") == material_status]
    if keyword:
        needle = keyword.casefold()
        rows = [
            plan for plan in rows
            if needle in " ".join(str(plan.get(field, "")) for field in (
                "登记编号", "备注说明", "负责人", "转介批次", "关联老人姓名",
            )).casefold()
        ]
    enriched: list[dict[str, Any]] = []
    for plan in rows:
        plan_id = int(plan.get("id", 0))
        missing = missing_materials(plan_id)
        slip = _active_slip(plan_id)
        latest_slip = next(
            (row for row in reversed(_rows("supplement_slip"))
             if int(row.get("关联照护计划ID", 0)) == plan_id),
            None,
        )
        supplement = _active_supplement(plan_id) or next(
            (row for row in reversed(_rows("referral_supplement"))
             if int(row.get("关联照护计划ID", 0)) == plan_id),
            None,
        )
        item = dict(plan)
        item.update({
            "待补材料": _name_list(missing) or "无",
            "收件期限": _earliest_due(missing),
            "补件单号": (slip or latest_slip or {}).get("补件单号", ""),
            "最近补件单号": (latest_slip or {}).get("补件单号", ""),
            "补件单状态": (latest_slip or {}).get("status", ""),
            "清单编号": (supplement or {}).get("清单编号", ""),
            "清单ID": (supplement or {}).get("id"),
            "可领取": (supplement or {}).get("status") == SUPPLEMENT_WAITING and bool(missing),
            "可交回": bool(slip),
            "可受理": not missing and plan.get("受理结果") != ACCEPT_DONE,
            "可安排首次探访": (
                not missing and plan.get("受理结果") == ACCEPT_DONE
            ),
            "待办阻断": ([f"尚缺材料：{_name_list(missing)}"] if missing else [])
            + (["受理结果未明确（待受理）"]
               if plan.get("受理结果") != ACCEPT_DONE else []),
        })
        enriched.append(item)
    enriched.sort(key=lambda plan: (
        _due_sort_key(str(plan.get("收件期限") or "")),
        int(plan.get("id", 0)),
    ))
    total = len(enriched)
    start = (page - 1) * size
    return enriched[start:start + size], total


# ---------------------------------------------------------------------------
# 领取补件单
# ---------------------------------------------------------------------------

def claim_supplement(supplement_id: int, claimer: str) -> dict[str, Any]:
    supplement = store.find("referral_supplement", supplement_id)
    if supplement is None:
        return {"ok": False, "message": f"补件清单 {supplement_id} 不存在"}
    if str(supplement.get("所属机构", "")) != LOCAL_INSTITUTION:
        return {"ok": False, "message": "非本机构补件清单，不能领取"}

    plan_id = int(supplement.get("关联照护计划ID", 0))
    plan = _plan(plan_id)
    if plan is None:
        return {"ok": False, "message": "关联照护计划不存在"}
    if not str(claimer or "").strip():
        return {"ok": False, "message": "请填写领取人"}

    missing = missing_materials(plan_id)
    sync_plan_material_status(plan_id)
    if not missing:
        _close_supplement(supplement, "材料已补齐，无需领取")
        return {
            "ok": False,
            "message": "该计划材料已补齐，无需领取补件单",
            "plan_no": plan.get("登记编号", ""),
            "materials": [],
        }

    existing = _active_slip(plan_id)
    if existing is not None:
        return {
            "ok": False,
            "duplicate": True,
            "message": (
                f"该计划已由 {existing.get('领取人', '')} 领取补件单 "
                f"{existing.get('补件单号', '')}，不能重复领取"
            ),
            "slip_no": existing.get("补件单号", ""),
            "slip": existing,
            "plan_no": plan.get("登记编号", ""),
        }

    now = _now()
    slip_id = _next_id("supplement_slip")
    slip_no = f"SUPP-{datetime.now().year}-{slip_id:04d}"
    snapshot = [
        {
            "材料名称": row.get("材料名称", ""),
            "是否必需": row.get("是否必需", True),
            "收件期限": row.get("收件期限", ""),
            "领取时状态": row.get("状态", MATERIAL_PENDING),
        }
        for row in missing
    ]
    slip = {
        "id": slip_id,
        "status": SUPPLEMENT_CLAIMED,
        "pending": True,
        "abnormal": False,
        "补件单号": slip_no,
        "关联补件清单ID": supplement_id,
        "清单编号": supplement.get("清单编号", ""),
        "关联照护计划ID": plan_id,
        "计划编号": plan.get("登记编号", ""),
        "关联老人ID": plan.get("关联老人ID"),
        "老人姓名": supplement.get("老人姓名", ""),
        "所属机构": supplement.get("所属机构", LOCAL_INSTITUTION),
        "转介批次": supplement.get("转介批次", ""),
        "待补材料快照": _name_list(missing),
        "材料快照": snapshot,
        "收件期限": _earliest_due(missing),
        "领取人": claimer.strip(),
        "领取时间": now,
        "实际交回材料": "",
        "交回时间": "",
        "生效材料渠道": "",
        "受理结果": plan.get("受理结果", ACCEPT_PENDING),
        "备注说明": "领取补件清单时生成的纸件补件单",
    }
    _rows("supplement_slip").append(slip)

    supplement["status"] = SUPPLEMENT_CLAIMED
    supplement["补件单号"] = slip_no
    supplement["领取人"] = claimer.strip()
    supplement["领取时间"] = now
    supplement["待补材料"] = _name_list(missing)
    supplement["收件期限"] = _earliest_due(missing)

    return {
        "ok": True,
        "message": f"已领取补件单 {slip_no}，需补：{_name_list(missing)}",
        "slip_no": slip_no,
        "slip": slip,
        "plan_no": plan.get("登记编号", ""),
        "materials": snapshot,
    }


# ---------------------------------------------------------------------------
# 材料收件
# ---------------------------------------------------------------------------

def _record_receipt(
    *,
    plan_id: int,
    material: dict[str, Any],
    channel: str,
    operator: str,
    received_at: str,
    effective: bool,
    slip_no: str = "",
    note: str = "",
) -> dict[str, Any]:
    row = {
        "id": _next_id("referral_receipt"),
        "关联照护计划ID": plan_id,
        "计划编号": (_plan(plan_id) or {}).get("登记编号", ""),
        "材料名称": material.get("材料名称", ""),
        "收件渠道": channel,
        "收件时间": received_at,
        "经办人员": operator,
        "关联补件单号": slip_no,
        "是否生效": effective,
        "生效说明": note,
        "备注说明": "",
    }
    _rows("referral_receipt").append(row)
    return row


def _confirm_material(
    material: dict[str, Any],
    *,
    channel: str,
    operator: str,
    received_at: str,
    slip_no: str = "",
) -> None:
    material["状态"] = MATERIAL_CONFIRMED
    material["收件渠道"] = channel
    material["收件时间"] = received_at
    material["经办人员"] = operator
    material["生效渠道"] = channel
    material["生效时间"] = received_at
    material["关联补件单号"] = slip_no


def receive_material(
    *,
    plan_id: int,
    material_name: str,
    channel: str,
    operator: str,
    received_at: str = "",
    slip_no: str = "",
) -> dict[str, Any]:
    plan = _plan(plan_id)
    if plan is None:
        return {"ok": False, "message": "照护计划不存在"}
    if not _is_local_plan(plan):
        return {"ok": False, "message": "非本机构照护计划，不能在本机构登记收件"}
    material = next(
        (row for row in _materials(plan_id)
         if str(row.get("材料名称", "")) == str(material_name or "")),
        None,
    )
    if material is None:
        return {"ok": False, "message": f"计划 {plan.get('登记编号', '')} 不需要材料「{material_name}」"}

    at = received_at or _now()
    channel = str(channel or "电子")
    operator = str(operator or "机构对接")

    if material.get("状态") == MATERIAL_CONFIRMED:
        receipt = _record_receipt(
            plan_id=plan_id, material=material, channel=channel,
            operator=operator, received_at=at, effective=False, slip_no=slip_no,
            note=(
                f"重复材料：已由{material.get('生效渠道', '')}于"
                f"{material.get('生效时间', '')}生效"
            ),
        )
        return {
            "ok": True,
            "effective": False,
            "duplicate": True,
            "message": (
                f"材料「{material_name}」已于 {material.get('生效时间', '')} "
                f"由{material.get('生效渠道', '')}生效，本次登记为重复收件"
            ),
            "plan_no": plan.get("登记编号", ""),
            "material": dict(material),
            "receipt": receipt,
            "missing": _name_list(missing_materials(plan_id)),
            "plan_material_status": sync_plan_material_status(plan_id),
        }

    _confirm_material(
        material, channel=channel, operator=operator,
        received_at=at, slip_no=slip_no,
    )
    receipt = _record_receipt(
        plan_id=plan_id, material=material, channel=channel,
        operator=operator, received_at=at, effective=True, slip_no=slip_no,
        note=f"{channel}材料确认生效",
    )
    missing = missing_materials(plan_id)
    plan_status = sync_plan_material_status(plan_id)

    # 材料补齐后清单仍然保留，等待对接人员确认受理；受理后才关闭。
    slip = _active_slip(plan_id)
    return {
        "ok": True,
        "effective": True,
        "duplicate": False,
        "message": f"材料「{material_name}」已通过{channel}收件并生效",
        "plan_no": plan.get("登记编号", ""),
        "material": dict(material),
        "receipt": receipt,
        "missing": _name_list(missing),
        "plan_material_status": plan_status,
        "slip_still_open": slip.get("补件单号", "") if slip else "",
        "acceptance": plan.get("受理结果", ACCEPT_PENDING),
    }


def _parse_materials(materials: str | Iterable[str] | None) -> list[str]:
    if materials is None:
        return []
    if isinstance(materials, str):
        parts = materials.replace("，", ",").replace("、", ",").split(",")
        return [part.strip() for part in parts if part.strip()]
    return [str(part).strip() for part in materials if str(part).strip()]


parse_materials = _parse_materials


# ---------------------------------------------------------------------------
# 交回纸件
# ---------------------------------------------------------------------------

def return_slip_materials(
    slip_no: str,
    materials: str | Iterable[str] | None,
    operator: str,
    received_at: str = "",
) -> dict[str, Any]:
    """经办人交回自己实际取得的材料。

    只允许交回补件单快照内的材料；未取得的材料可以暂不交回，纸件单保持
    ``部分交回``，下次可继续补交。若同一材料已由电子件先确认生效，
    本次纸件只登记为重复收件，不覆盖实际生效渠道。
    """
    slip = _slip_by_no(slip_no)
    if slip is None:
        return {"ok": False, "message": f"补件单 {slip_no} 不存在"}
    if slip.get("status") == SUPPLEMENT_DONE:
        return {"ok": False, "message": f"补件单 {slip_no} 已全部交回，不能重复提交"}

    plan_id = int(slip.get("关联照护计划ID", 0))
    plan = _plan(plan_id)
    if plan is None:
        return {"ok": False, "message": "补件单关联的照护计划不存在"}

    requested = _parse_materials(materials)
    if not requested:
        return {"ok": False, "message": "请至少选择一份实际取得的材料"}

    snapshot_names = [
        str(item.get("材料名称", ""))
        for item in slip.get("材料快照", [])
    ]
    unknown = [name for name in requested if name not in snapshot_names]
    if unknown:
        return {
            "ok": False,
            "message": f"补件单 {slip_no} 未要求材料：{'、'.join(unknown)}，不能交回",
            "invalid_materials": unknown,
        }

    snapshot_confirmed = {
        str(item.get("材料名称", ""))
        for item in slip.get("材料快照", [])
        if item.get("领取时状态") == MATERIAL_CONFIRMED
    }
    already_submitted = set(_parse_materials(slip.get("实际交回材料", "")))
    resubmitted = [
        name for name in requested
        if name in snapshot_confirmed or name in already_submitted
    ]
    if resubmitted:
        return {
            "ok": False,
            "message": (
                f"补件单 {slip_no} 中以下材料在领取时已确认或已交回过，不能重复交回："
                f"{'、'.join(resubmitted)}"
            ),
            "duplicate_materials": resubmitted,
        }

    at = received_at or _now()
    operator = str(operator or slip.get("领取人", ""))
    newly_effective: list[str] = []
    re_registered: list[str] = []

    for name in requested:
        material = next(
            (row for row in _materials(plan_id)
             if str(row.get("材料名称", "")) == name),
            None,
        )
        if material is None:
            continue
        if material.get("状态") == MATERIAL_CONFIRMED:
            # 领取后其他渠道先生效（典型：电子补件先到），纸件仍如实登记收件，
            # 但只作为重复材料，不覆盖实际生效渠道。
            re_registered.append(name)
            _record_receipt(
                plan_id=plan_id, material=material, channel="纸件",
                operator=operator, received_at=at, effective=False, slip_no=slip_no,
                note=(
                    f"重复材料：已由{material.get('生效渠道', '')}于"
                    f"{material.get('生效时间', '')}生效"
                ),
            )
            continue
        _confirm_material(
            material, channel="纸件", operator=operator,
            received_at=at, slip_no=slip_no,
        )
        _record_receipt(
            plan_id=plan_id, material=material, channel="纸件",
            operator=operator, received_at=at, effective=True, slip_no=slip_no,
            note="纸件交回确认生效",
        )
        newly_effective.append(name)

    missing = missing_materials(plan_id)
    plan_status = sync_plan_material_status(plan_id)
    submitted_before = set(_parse_materials(slip.get("实际交回材料", "")))
    submitted_before.update(requested)
    slip["实际交回材料"] = "、".join(name for name in snapshot_names if name in submitted_before)
    slip["交回时间"] = at
    slip["交回人"] = operator
    slip["状态"] = SUPPLEMENT_DONE if not missing else SUPPLEMENT_PARTIAL
    slip["pending"] = bool(missing)
    snapshot_materials = [
        row for row in _materials(plan_id)
        if str(row.get("材料名称", "")) in snapshot_names
    ]
    effective_channels = {
        str(row.get("生效渠道", "")) for row in snapshot_materials
        if row.get("状态") == MATERIAL_CONFIRMED and row.get("生效渠道")
    }
    slip["生效材料渠道"] = "、".join(sorted(effective_channels))

    accepted = plan.get("受理结果") == ACCEPT_DONE
    blockers: list[str] = []
    if missing:
        blockers.append(f"尚缺材料：{_name_list(missing)}")
    if not accepted:
        blockers.append("受理结果未明确（待受理）")

    return {
        "ok": True,
        "message": (
            f"补件单 {slip_no} 已交回：{'、'.join(requested)}"
            + ("（其中部分材料已由其他渠道先生效，纸件仅登记备查）" if re_registered else "")
        ),
        "slip_no": slip_no,
        "slip": slip,
        "plan_no": plan.get("登记编号", ""),
        "newly_effective": newly_effective,
        "duplicates": re_registered,
        "missing": _name_list(missing),
        "plan_material_status": plan_status,
        "acceptance": plan.get("受理结果", ACCEPT_PENDING),
        "first_visit_ready": not blockers,
        "first_visit_blockers": blockers,
    }


# ---------------------------------------------------------------------------
# 受理
# ---------------------------------------------------------------------------

def accept_referral(
    *,
    supplement_id: int | None = None,
    slip_no: str | None = None,
    plan_no: str | None = None,
    accepted_by: str = "",
) -> dict[str, Any]:
    """机构对接通过补件清单/补件单检索原计划并确认受理。"""
    plan: dict[str, Any] | None = None
    source = ""

    if supplement_id is not None:
        supplement = store.find("referral_supplement", supplement_id)
        if supplement is None:
            return {"ok": False, "message": f"补件清单 {supplement_id} 不存在"}
        plan = _plan(int(supplement.get("关联照护计划ID", 0)))
        source = f"补件清单 {supplement.get('清单编号', supplement_id)}"
    elif slip_no:
        slip = _slip_by_no(slip_no)
        if slip is None:
            return {"ok": False, "message": f"补件单 {slip_no} 不存在"}
        plan = _plan(int(slip.get("关联照护计划ID", 0)))
        source = f"补件单 {slip_no}"
    elif plan_no:
        plan = _plan_by_no(plan_no)
        source = f"计划编号 {plan_no}"

    if plan is None:
        return {"ok": False, "message": "未找到关联的照护计划"}
    if not _is_local_plan(plan):
        return {
            "ok": False,
            "message": f"照护计划 {plan.get('登记编号', '')} 不属于本机构，不能在本机构受理",
            "plan_no": plan.get("登记编号", ""),
            "source": source,
        }

    plan_id = int(plan.get("id", 0))
    missing = missing_materials(plan_id)
    if missing:
        return {
            "ok": False,
            "message": f"材料未补齐，不能受理，尚缺：{_name_list(missing)}",
            "plan_no": plan.get("登记编号", ""),
            "missing": _name_list(missing),
            "source": source,
        }

    already = plan.get("受理结果") == ACCEPT_DONE
    if not already:
        plan["受理结果"] = ACCEPT_DONE
        plan["受理人"] = accepted_by or "机构对接"
        plan["受理时间"] = _now()
        plan["受理来源"] = source
        plan["转介材料状态"] = "已补齐"
        for row in _rows("referral_supplement"):
            if int(row.get("关联照护计划ID", 0)) == plan_id:
                row["受理结果"] = ACCEPT_DONE
                if row.get("status") in SUPPLEMENT_ACTIVE:
                    _close_supplement(row, f"经{source}受理后关闭清单")
        for row in _rows("supplement_slip"):
            if int(row.get("关联照护计划ID", 0)) == plan_id:
                row["受理结果"] = ACCEPT_DONE

    effective = [
        {
            "材料名称": row.get("材料名称", ""),
            "生效渠道": row.get("生效渠道", ""),
            "生效时间": row.get("生效时间", ""),
        }
        for row in _required_materials(plan_id)
        if row.get("状态") == MATERIAL_CONFIRMED
    ]
    return {
        "ok": True,
        "message": (
            f"照护计划 {plan.get('登记编号', '')} 已受理"
            if not already else f"照护计划 {plan.get('登记编号', '')} 已是受理状态"
        ),
        "plan_no": plan.get("登记编号", ""),
        "plan_id": plan_id,
        "source": source,
        "accepted_by": plan.get("受理人", ""),
        "accepted_at": plan.get("受理时间", ""),
        "materials": effective,
        "first_visit_ready": True,
        "first_visit_blockers": [],
    }


# ---------------------------------------------------------------------------
# 首次探访前置校验
# ---------------------------------------------------------------------------

def first_visit_blockers(plan: dict[str, Any]) -> list[dict[str, str]]:
    """返回首次探访前仍未完成的办理，空列表表示可以安排。"""
    if not _is_referral_plan(plan):
        return []
    if plan.get("首次探访状态") == FIRST_VISIT_DONE:
        return []
    plan_id = int(plan.get("id", 0))
    blockers: list[dict[str, str]] = []
    missing = missing_materials(plan_id)
    if missing:
        blockers.append({
            "code": "MATERIAL_MISSING",
            "message": f"转介材料未补齐：{_name_list(missing)}",
        })
    if plan.get("受理结果") != ACCEPT_DONE:
        blockers.append({
            "code": "ACCEPTANCE_PENDING",
            "message": "受理结果未明确，需机构对接先确认受理",
        })
    return blockers


def record_first_visit_failure(plan: dict[str, Any], blockers: list[dict[str, str]]) -> None:
    plan["首次探访状态"] = FIRST_VISIT_FAILED
    plan["首次探访失败原因"] = "；".join(item["message"] for item in blockers)
    plan["首次探访尝试时间"] = _now()


def record_first_visit_scheduled(plan: dict[str, Any], visit_id: int,
                                 visit_date: str, visitor: str) -> None:
    plan["首次探访状态"] = FIRST_VISIT_DONE
    plan["首次探访ID"] = visit_id
    plan["首次探访日期"] = visit_date
    plan["首次探访负责人"] = visitor
    plan["首次探访安排时间"] = _now()
    plan.pop("首次探访失败原因", None)


def material_snapshot_for_plan(plan_id: int) -> list[dict[str, Any]]:
    return [
        {
            "材料名称": row.get("材料名称", ""),
            "状态": row.get("状态", ""),
            "生效渠道": row.get("生效渠道", ""),
            "生效时间": row.get("生效时间", ""),
            "收件期限": row.get("收件期限", ""),
        }
        for row in _required_materials(plan_id)
    ]


def get_slip(slip_no: str) -> dict[str, Any] | None:
    """按补件单号精确还原单据；同一计划的多次领取互不串单。"""
    slip = _slip_by_no(slip_no)
    if slip is None:
        return None
    payload = dict(slip)
    plan_id = int(slip.get("关联照护计划ID", 0))
    plan = _plan(plan_id) or {}
    payload["计划编号"] = slip.get("计划编号") or plan.get("登记编号", "")
    payload["当前材料状态"] = material_snapshot_for_plan(plan_id)
    payload["当前受理结果"] = plan.get("受理结果", ACCEPT_PENDING)
    payload["当前首次探访状态"] = plan.get("首次探访状态", FIRST_VISIT_NONE)
    payload["历史待补材料"] = slip.get("待补材料快照", "")
    payload["所属计划材料"] = material_snapshot_for_plan(plan_id)
    return payload


def get_supplement_slip(supplement_id: int) -> dict[str, Any] | None:
    """按清单找到该计划最近一次领取的补件单（可能已补齐关闭）。"""
    supplement = store.find("referral_supplement", supplement_id)
    if supplement is None:
        return None
    plan_id = int(supplement.get("关联照护计划ID", 0))
    slip = next(
        (row for row in reversed(_rows("supplement_slip"))
         if int(row.get("关联照护计划ID", 0)) == plan_id),
        None,
    )
    return get_slip(str(slip.get("补件单号", ""))) if slip else None


def supplement_detail(supplement_id: int) -> dict[str, Any] | None:
    supplement = store.find("referral_supplement", supplement_id)
    if supplement is None:
        return None
    payload = _supplement_payload(supplement)
    plan_id = int(supplement.get("关联照护计划ID", 0))
    payload["材料明细"] = material_snapshot_for_plan(plan_id)
    slip = _active_slip(plan_id)
    payload["补件单"] = slip
    return payload
