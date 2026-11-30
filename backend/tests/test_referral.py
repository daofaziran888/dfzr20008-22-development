"""转介补件业务规则测试：筛选、领取、交回、受理与首次探访前置校验。"""
from __future__ import annotations


class TestSupplementList:
    """补件清单筛选。"""

    def test_only_local_institution_plans(self, client, seed_store):
        data = client.get("/api/referral/supplements").json()
        plan_nos = {item["计划编号"] for item in data["items"]}
        assert "CARE-0011" in plan_nos
        assert "CARE-0014" in plan_nos
        # 其他机构为同一位老人（1）建立的计划不能混入
        assert "CARE-0013" not in plan_nos
        for item in data["items"]:
            assert item["所属机构"] == "朝阳社区养老服务中心"

    def test_sorted_by_due_date_ascending(self, client, seed_store):
        data = client.get("/api/referral/supplements").json()
        due_dates = [item["收件期限"] for item in data["items"]]
        assert due_dates == sorted(due_dates)
        assert due_dates[0] == "2026-12-01"

    def test_two_plans_in_same_batch(self, client, seed_store):
        plans = client.get("/api/referral/care-plans?keyword=REF-2026-0001").json()
        assert {item["登记编号"] for item in plans["items"]} == {"CARE-0011", "CARE-0012"}
        # 乙计划材料齐全，不出现在待补清单；甲计划只缺最后一份材料
        supplements = client.get("/api/referral/supplements").json()["items"]
        assert "CARE-0012" not in {item["计划编号"] for item in supplements}
        jia = next(item for item in supplements if item["计划编号"] == "CARE-0011")
        assert jia["待补材料"] == "出院小结"

    def test_confirmed_materials_not_counted(self, client, seed_store):
        plans = client.get("/api/referral/care-plans?material_status=待补件").json()
        plan_nos = {item["登记编号"] for item in plans["items"]}
        assert "CARE-0011" in plan_nos
        assert "CARE-0014" in plan_nos
        jia = next(item for item in plans["items"] if item["登记编号"] == "CARE-0011")
        assert jia["待补材料"] == "出院小结"
        # 乙计划两份必需材料都已确认，不再计为待补
        assert "CARE-0012" not in plan_nos

    def test_rescan_does_not_duplicate(self, client, seed_store):
        first = client.get("/api/referral/supplements").json()["total"]
        for _ in range(3):
            client.post("/api/referral/rescan")
        second = client.get("/api/referral/supplements").json()["total"]
        assert first == second == 3

    def test_keyword_search(self, client, seed_store):
        data = client.get("/api/referral/supplements?keyword=CARE-0011").json()
        assert [item["计划编号"] for item in data["items"]] == ["CARE-0011"]
        data = client.get("/api/referral/supplements?keyword=黄天佑").json()
        assert [item["计划编号"] for item in data["items"]] == ["CARE-0014"]


class TestClaimAndTrace:
    """领取补件单与历史还原。"""

    def test_claim_creates_snapshot_and_blocks_duplicate(self, client, seed_store):
        first = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        assert first["ok"] is True
        assert first["slip_no"].startswith("SUPP-")
        assert [m["材料名称"] for m in first["materials"]] == ["出院小结"]

        second = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        assert second["ok"] is False
        assert second.get("duplicate") is True
        assert second["slip_no"] == first["slip_no"]

    def test_slip_restores_history_after_completion(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")
        history = client.get(f"/api/referral/slips/{slip_no}").json()
        assert history["found"] is True
        # 补齐后仍能还原领取时缺的是「出院小结」
        assert history["待补材料快照"] == "出院小结"
        assert any(m["材料名称"] == "出院小结" and m["状态"] == "已确认" for m in history["当前材料状态"])

    def test_completed_plan_leaves_list_but_slip_queryable(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")
        remaining = client.get("/api/referral/supplements").json()["items"]
        assert "CARE-0011" not in {item["计划编号"] for item in remaining}
        assert client.get(f"/api/referral/slips/{slip_no}").json()["found"] is True
        # 材料补齐但未受理前，清单仍可被机构对接检索到，用于确认受理
        all_plans = client.get("/api/referral/care-plans?material_status=已补齐").json()["items"]
        assert "CARE-0011" in {item["登记编号"] for item in all_plans}

    def test_acceptance_closes_list_and_keeps_slip(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")
        client.post("/api/referral/slips/" + slip_no + "/accept?accepted_by=机构对接-李")

        detail = client.get("/api/referral/supplements/1").json()
        assert detail["status"] == "已补齐"
        assert detail["受理结果"] == "已受理"
        # 原补件单仍可按编号还原当时缺什么
        history = client.get(f"/api/referral/slips/{slip_no}").json()
        assert history["待补材料快照"] == "出院小结"
        assert history["当前受理结果"] == "已受理"


class TestPaperReturnAndEffectiveSource:
    """纸件交回与生效渠道判定。"""

    def test_return_only_what_was_actually_obtained(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        bad = client.post(
            f"/api/referral/slips/{slip_no}/return?operator=赵管家&materials=身份证复印件",
        ).json()
        assert bad["ok"] is False

    def test_electronic_arrives_first_paper_is_duplicate(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]

        electronic = client.post(
            "/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子",
        ).json()
        assert electronic["effective"] is True
        assert electronic["slip_still_open"] == slip_no

        paper = client.post(
            f"/api/referral/slips/{slip_no}/return?operator=赵管家&materials=出院小结",
        ).json()
        assert paper["ok"] is True
        assert paper["duplicates"] == ["出院小结"]
        assert paper["newly_effective"] == []

        history = client.get(f"/api/referral/slips/{slip_no}").json()
        material = next(m for m in history["当前材料状态"] if m["材料名称"] == "出院小结")
        assert material["生效渠道"] == "电子"

    def test_paper_first_then_electronic_is_duplicate(self, client, seed_store):
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        paper = client.post(
            f"/api/referral/slips/{slip_no}/return?operator=赵管家&materials=出院小结",
        ).json()
        assert paper["newly_effective"] == ["出院小结"]
        electronic = client.post(
            "/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子",
        ).json()
        assert electronic["effective"] is False
        assert electronic["duplicate"] is True
        material = next(
            m for m in electronic["material"].items() if m[0] == "生效渠道"
        )
        assert material[1] == "纸件"


class TestAcceptanceAndFirstVisit:
    """受理与首次探访前置条件。"""

    def test_full_story_electronic_waits_acceptance(self, client, seed_store):
        # 1. 经办人已领取纸件并出发，电子补件先到
        claim = client.post("/api/referral/supplements/1/claim?claimer=赵管家").json()
        slip_no = claim["slip_no"]
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")

        # 2. 排班员此时发起首次探访：材料已齐，但受理结果未明确
        visit = client.post(
            "/api/business/schedule-home-visit?care_plan_id=11&visit_date=2026-12-05&visitor=护理员-周",
        ).json()
        assert visit["ok"] is False
        assert visit["first_visit_blocked"] is True
        assert [b["code"] for b in visit["blockers"]] == ["ACCEPTANCE_PENDING"]
        assert "受理" in visit["message"]

        # 3. 从原清单确认受理后，首次探访可以安排
        accepted = client.post(
            "/api/referral/supplements/1/accept?accepted_by=机构对接-李",
        ).json()
        assert accepted["ok"] is True
        assert accepted["plan_no"] == "CARE-0011"
        visit_ok = client.post(
            "/api/business/schedule-home-visit?care_plan_id=11&visit_date=2026-12-05&visitor=护理员-周",
        ).json()
        assert visit_ok["ok"] is True

    def test_accept_requires_materials(self, client, seed_store):
        result = client.post("/api/referral/supplements/1/accept?accepted_by=机构对接-李").json()
        assert result["ok"] is False
        assert "出院小结" in result["missing"]

    def test_accept_by_plan_no(self, client, seed_store):
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")
        result = client.post(
            "/api/referral/care-plans/CARE-0011/accept?accepted_by=机构对接-李",
        ).json()
        assert result["ok"] is True
        assert result["plan_no"] == "CARE-0011"

    def test_first_visit_check_lists_what_waits(self, client, seed_store):
        check = client.get("/api/referral/care-plans/CARE-0011/first-visit-check").json()
        assert check["ready"] is False
        assert {b["code"] for b in check["blockers"]} == {
            "MATERIAL_MISSING", "ACCEPTANCE_PENDING",
        }

    def test_unrelated_plan_not_blocked(self, client, seed_store):
        # 普通照护计划不走转介前置校验
        visit = client.post(
            "/api/business/schedule-home-visit?care_plan_id=1&visit_date=2026-12-05&visitor=护理员-张",
        ).json()
        assert visit["ok"] is True

    def test_care_plan_resource_filter_is_institution_scoped(self, client, seed_store):
        data = client.get("/api/care_plan", params={"转介材料状态": "待补件"}).json()
        plan_nos = {item["登记编号"] for item in data["items"]}
        # 通用资源路由按材料状态检索时，也不能带出其他机构同老人的计划
        assert "CARE-0011" in plan_nos
        assert "CARE-0013" not in plan_nos
        # 不按机构/材料筛选的普通检索仍能看到全部计划
        assert client.get("/api/care_plan").json()["total"] == 15

    def test_other_institution_plan_untouched(self, client, seed_store):
        # 受理甲计划不会影响其他机构同一位老人的计划
        client.post("/api/referral/materials/receive?plan_id=11&material_name=出院小结&channel=电子")
        client.post("/api/referral/supplements/1/accept?accepted_by=机构对接-李")
        other = client.get("/api/care_plan/13").json()
        assert other["受理结果"] == "待受理"
        assert other["转介材料状态"] == "待补件"

    def test_cannot_receive_for_other_institution(self, client, seed_store):
        result = client.post(
            "/api/referral/materials/receive?plan_id=13&material_name=出院小结&channel=电子",
        ).json()
        assert result["ok"] is False
        assert "非本机构" in result["message"]

    def test_cannot_accept_other_institution_by_plan_no(self, client, seed_store):
        result = client.post(
            "/api/referral/care-plans/CARE-0013/accept?accepted_by=机构对接-李",
        ).json()
        assert result["ok"] is False
        assert "不属于本机构" in result["message"]
