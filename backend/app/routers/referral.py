"""转介补件接口：清单筛选、领取、交回、受理与首次探访前置核对。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import PageResult
from app.services import referral

router = APIRouter(prefix="/api/referral", tags=["转介补件"])


@router.get("/supplements", response_model=PageResult[dict])
def api_list_supplements(
    institution: str | None = Query(default=None, description="机构，默认本机构"),
    keyword: str | None = Query(default=None, description="按计划编号/老人/批次/材料检索"),
    status: str | None = Query(default=None, description="清单状态"),
    include_completed: bool = Query(default=False, description="是否包含已补齐清单"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=50, ge=1, le=200),
) -> PageResult[dict]:
    """本机构尚需补材料的照护计划清单，按收件期限升序。"""
    items, total = referral.list_supplements(
        institution=institution, keyword=keyword, status=status,
        include_completed=include_completed, page=page, size=size,
    )
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/supplements/{supplement_id}", response_model=dict)
def api_supplement_detail(supplement_id: int) -> dict[str, Any]:
    """补件清单详情：缺口材料、已领补件单和办理阻断项。"""
    payload = referral.supplement_detail(supplement_id)
    if payload is None:
        return {"found": False, "message": f"补件清单 {supplement_id} 不存在"}
    return {"found": True, **payload}


@router.get("/supplements/{supplement_id}/slip", response_model=dict)
def api_supplement_slip(supplement_id: int) -> dict[str, Any]:
    """按清单取该计划最近一次补件单，补齐关闭后仍可查。"""
    payload = referral.get_supplement_slip(supplement_id)
    if payload is None:
        return {"found": False, "message": "该清单尚无已领取的补件单"}
    return {"found": True, **payload}


@router.post("/supplements/{supplement_id}/claim", response_model=dict)
def api_claim_supplement(
    supplement_id: int,
    claimer: str = Query(description="领取人"),
) -> dict[str, Any]:
    """经办人领取补件清单，生成可追溯的补件单号。"""
    return referral.claim_supplement(supplement_id, claimer)


@router.post("/supplements/{supplement_id}/accept", response_model=dict)
def api_accept_by_supplement(
    supplement_id: int,
    accepted_by: str = Query(default="", description="受理人"),
) -> dict[str, Any]:
    """机构对接通过补件清单检索原计划并确认受理。"""
    return referral.accept_referral(supplement_id=supplement_id, accepted_by=accepted_by)


@router.post("/rescan", response_model=dict)
def api_rescan() -> dict[str, Any]:
    """重新扫描转介计划：已确认材料不挂起，已挂起清单不重复创建。"""
    return referral.rescan_referral_supplements()


@router.get("/care-plans", response_model=PageResult[dict])
def api_plans_by_material_status(
    material_status: str | None = Query(default=None, description="转介材料状态，如 待补件/已补齐"),
    institution: str | None = Query(default=None, description="机构，默认本机构"),
    keyword: str | None = Query(default=None, description="按计划编号/老人/批次检索"),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=50, ge=1, le=200),
) -> PageResult[dict]:
    """按转介材料状态筛选本机构照护计划。"""
    items, total = referral.care_plans_by_material_status(
        material_status=material_status, institution=institution,
        keyword=keyword, page=page, size=size,
    )
    return PageResult(items=items, total=total, page=page, size=size)


@router.post("/materials/receive", response_model=dict)
def api_receive_material(
    plan_id: int = Query(description="照护计划ID"),
    material_name: str = Query(description="材料名称"),
    channel: str = Query(default="电子", description="收件渠道：电子/纸件"),
    operator: str = Query(default="机构对接", description="收件人"),
    received_at: str = Query(default="", description="收件时间"),
    slip_no: str = Query(default="", description="关联补件单号"),
) -> dict[str, Any]:
    """机构对接接受理材料；重复材料只登记不覆盖生效渠道。"""
    return referral.receive_material(
        plan_id=plan_id, material_name=material_name, channel=channel,
        operator=operator, received_at=received_at, slip_no=slip_no,
    )


@router.get("/slips/{slip_no}", response_model=dict)
def api_get_slip(slip_no: str) -> dict[str, Any]:
    """凭补件单号还原领取时缺什么，以及当前材料生效情况。"""
    payload = referral.get_slip(slip_no)
    if payload is None:
        return {"found": False, "message": f"补件单 {slip_no} 不存在"}
    return {"found": True, **payload}


@router.post("/slips/{slip_no}/return", response_model=dict)
def api_return_slip_materials(
    slip_no: str,
    materials: str = Query(default="", description="实际取得的材料，逗号分隔；留空表示全部"),
    operator: str = Query(default="", description="交回人"),
    received_at: str = Query(default="", description="交回时间"),
) -> dict[str, Any]:
    """交回经办人实际取得的纸件，未取得的部分保留为部分交回。"""
    parsed = referral.parse_materials(materials)
    if not parsed:
        slip = referral.get_slip(slip_no)
        if slip is None:
            return {"ok": False, "message": f"补件单 {slip_no} 不存在"}
        parsed = [
            item.get("材料名称", "")
            for item in slip.get("材料快照", [])
        ]
    return referral.return_slip_materials(slip_no, parsed, operator, received_at)


@router.post("/slips/{slip_no}/accept", response_model=dict)
def api_accept_by_slip(
    slip_no: str,
    accepted_by: str = Query(default="", description="受理人"),
) -> dict[str, Any]:
    """机构对接凭补件单受理原计划。"""
    return referral.accept_referral(slip_no=slip_no, accepted_by=accepted_by)


@router.post("/care-plans/{plan_no}/accept", response_model=dict)
def api_accept_by_plan_no(
    plan_no: str,
    accepted_by: str = Query(default="", description="受理人"),
) -> dict[str, Any]:
    """机构对接凭原计划编号受理。"""
    return referral.accept_referral(plan_no=plan_no, accepted_by=accepted_by)


@router.get("/care-plans/{plan_no}/first-visit-check", response_model=dict)
def api_first_visit_check(plan_no: str) -> dict[str, Any]:
    """首次探访前置核对：列出尚未完成的办理。"""
    from app.store import store

    plan = next(
        (row for row in store.rows("care_plan")
         if str(row.get("登记编号", "")).casefold() == plan_no.casefold()),
        None,
    )
    if plan is None:
        return {"found": False, "message": f"照护计划 {plan_no} 不存在"}
    blockers = referral.first_visit_blockers(plan)
    return {
        "found": True,
        "plan_no": plan.get("登记编号", ""),
        "plan_id": plan.get("id"),
        "material_status": referral.sync_plan_material_status(int(plan.get("id", 0))),
        "acceptance": plan.get("受理结果", referral.ACCEPT_PENDING),
        "first_visit_status": plan.get("首次探访状态", referral.FIRST_VISIT_NONE),
        "ready": not blockers,
        "blockers": blockers,
        "materials": referral.material_snapshot_for_plan(int(plan.get("id", 0))),
    }
