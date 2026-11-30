"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.referral import is_local_plan


class CarePlanService(BaseModuleService):
    MODULE = "care_plan"
    ENTITY = "照护方案"
    OPERATION_TERM = "排定计划"
    LIST_FIELDS = ["照护等级", "服务项目", "执行周期", "责任人", "登记编号", "负责人", "生效版本", "备注说明",
                   "转介材料状态", "转介批次", "所属机构"]
    REQUIRED_FIELDS = ["照护等级", "服务项目", "执行周期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"排定计划": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def scoped_rows(self, filters: dict[str, str] | None = None):
        """按转介材料状态 / 机构检索时只看本机构计划，其他机构的同老人计划不受影响。"""
        rows = list(super().scoped_rows(filters))
        conditional = filters or {}
        if "转介材料状态" in conditional or "所属机构" in conditional:
            rows = [
                row for row in rows
                if (row.get("转介材料状态") or not row.get("转介批次"))
                and is_local_plan(row)
            ]
        return rows
