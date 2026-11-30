# 社区居家养老管理平台

社区管家、护理员和健康管理师共同管理老人档案、照护计划与上门服务，确保每一位老人在家就能获得定制化的日常照料。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 老人档案 | `elder` | 服务对象 | 姓名、身份证号、居住地址 |
| 健康档案 | `health_file` | 健康记录 | 基础疾病、过敏史、用药情况 |
| 照护计划 | `care_plan` | 照护方案 | 照护等级、服务项目、执行周期 |
| 上门探访 | `home_visit` | 探访记录 | 探访日期、精神状态、生活自理 |
| 助餐配送 | `meal_deliver` | 配送单 | 餐食类型、禁忌备注、配送地址 |
| 居家清洁 | `house_clean` | 清洁任务 | 清洁项目、服务时长、清洁用品 |
| 用药提醒 | `medicine_rem` | 提醒记录 | 药品名称、服用时间、用量 |
| 康复训练 | `rehab_train` | 训练计划 | 训练项目、训练频次、指导人员 |
| 定期体检 | `health_check` | 体检记录 | 体检日期、体检机构、主要发现 |
| 紧急救助 | `emer_rescue` | 救助记录 | 求助时间、求助方式、响应时长 |
| 志愿者调配 | `volunteer` | 志愿者 | 志愿者姓名、特长方向、可服务时段 |
| 文娱活动 | `activity_org` | 活动安排 | 活动主题、活动日期、参与人数 |
| 辅具管理 | `device_mgr` | 辅具设备 | 设备名称、设备型号、使用对象 |
| 心理关怀 | `mental_care` | 关怀记录 | 对象、评估工具、主要情绪 |
| 家属通知 | `family_notify` | 通知记录 | 通知事项、家属联系、通知方式 |
| 服务评价 | `service_eval` | 评价记录 | 评价对象、服务项、评分 |
| 机构对接 | `agency_link` | 对接记录 | 对接机构、对接事项、经办人员 |
| 经费使用 | `fund_use` | 支出记录 | 支出项目、金额、支出日期 |

### 转介补件清单（辅助业务）

机构转介的照护计划在材料不齐时不能开始首次探访。`referral_supplement` 是一份
**只含本机构尚需补材料的照护计划**的清单，按收件期限升序排列，可由经办人检索、
领取并交接纸件。它复用照护计划、机构对接的数据，不作为第 19 个可登记模块出现。

- **筛选**：`GET /api/referral/supplements`（关键字、清单状态、机构）；`GET /api/referral/care-plans?material_status=待补件|已补齐` 按转介材料状态检索本机构计划。其他机构为同一位老人建立的计划不会混入。
- **挂起规则**：`POST /api/referral/rescan` 重新扫描；已确认的材料不再计为待补，同一计划已有清单时不会重复挂起（`referral_material` / `referral_supplement`）。
- **领取**：`POST /api/referral/supplements/{id}/claim?claimer=` 生成补件单号并快照当时缺哪些材料；同一计划不能重复领取。
- **历史追溯**：`GET /api/referral/slips/{补件单号}` 补齐后仍可还原领取时缺口与当前生效渠道；`GET /api/referral/supplements/{id}/slip` 按清单取最近一次补件单。
- **交回纸件**：`POST /api/referral/slips/{补件单号}/return?materials=甲,乙&operator=`，只能交回单上材料；未取得的保留为「部分交回」，可再补交。
- **收件与生效**：`POST /api/referral/materials/receive?plan_id=&material_name=&channel=电子|纸件`。同一材料以最先确认的渠道为准：电子先到则纸件只作重复收件登记，反之亦然。
- **受理**：材料补齐后仍需机构对接确认。`POST /api/referral/supplements/{id}/accept`、`/slips/{补件单号}/accept`、`/care-plans/{计划编号}/accept` 均可受理；未补齐时拒绝。
- **首次探访前置**：`POST /api/business/schedule-home-visit` 对转介计划先校验「材料补齐 + 已受理」，未满足时返回 `first_visit_blocked` 与 `blockers`，并记录安排失败原因。`GET /api/referral/care-plans/{计划编号}/first-visit-check` 可单独核对。

前端新增「转介补件清单」页面（`frontend/src/views/ReferralSupplementsView.vue`），可从照护计划页进入。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

