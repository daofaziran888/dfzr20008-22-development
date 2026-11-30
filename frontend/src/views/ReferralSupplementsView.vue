<template>
  <section class="page" data-module="referral_supplement">
    <header class="page-head">
      <div>
        <h2>转介补件清单</h2>
        <p class="page-desc">
          本机构尚未补齐转介材料的照护计划，按收件期限升序排列。其他机构为同一位老人建立的计划不在清单内。
        </p>
      </div>
      <div class="page-actions">
        <label class="filter-item slip-lookup">
          <span>按补件单号查询历史</span>
          <input v-model="slipLookup" data-testid="referral-slip-lookup" placeholder="SUPP-2026-0001" />
        </label>
        <button class="btn" data-testid="referral-slip-lookup-open" type="button" @click="openSlip(slipLookup)">
          查询补件单
        </button>
        <button class="btn" data-testid="referral-rescan" type="button" @click="reload">重新筛选</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">待补件计划</span>
        <strong class="stat-value" data-testid="referral-count">{{ rows.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已领取补件单</span>
        <strong class="stat-value">{{ claimedCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">受理结果待明确</span>
        <strong class="stat-value">{{ pendingAcceptCount }}</strong>
      </article>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>检索</span>
        <input v-model="keyword" data-testid="referral-keyword" placeholder="计划编号 / 老人 / 批次 / 材料 / 补件单号" />
      </label>
      <label class="filter-item">
        <span>清单状态</span>
        <select v-model="statusFilter" data-testid="referral-status" :disabled="Boolean(materialStatusFilter)">
          <option value="">全部</option>
          <option v-for="status in statusOptions" :key="status" :value="status">{{ status }}</option>
        </select>
      </label>
      <label class="filter-item">
        <span>转介材料状态（照护计划）</span>
        <select v-model="materialStatusFilter" data-testid="referral-material-status">
          <option value="">全部（补件清单）</option>
          <option value="待补件">待补件</option>
          <option value="已补齐">已补齐（办理受理）</option>
        </select>
      </label>
      <button class="btn primary" data-testid="referral-query" type="submit">筛选</button>
      <button class="btn ghost" type="button" @click="resetFilters">重置条件</button>
    </form>

    <p class="page-desc result-note">
      当前视图：{{ materialStatusFilter ? `照护计划 · 材料${materialStatusFilter}` : '待补件清单（按收件期限）' }}
    </p>

    <table class="data-table">
      <thead>
        <tr>
          <th>清单编号</th>
          <th>计划编号</th>
          <th>老人</th>
          <th>转介批次</th>
          <th>待补材料</th>
          <th>收件期限</th>
          <th>清单状态</th>
          <th>材料状态</th>
          <th>补件单号</th>
          <th>受理结果</th>
          <th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="String(row.id)"
          :data-testid="`referral-row-${row.id}`"
          :data-plan-no="row.计划编号"
        >
          <td>{{ row.清单编号 }}</td>
          <td>{{ row.计划编号 }}</td>
          <td>{{ row.老人姓名 }}</td>
          <td>{{ row.转介批次 }}</td>
          <td data-testid="referral-materials">{{ row.待补材料 }}</td>
          <td data-testid="referral-due">{{ row.收件期限 }}</td>
          <td :data-testid="`referral-status-${row.id}`">{{ row.status }}</td>
          <td>{{ row.材料状态 }}</td>
          <td>
            <button
              class="link"
              type="button"
              :data-testid="`referral-slip-${row.id}`"
              @click="openSlipForRow(row)"
            >
              {{ row.补件单号 || '查看补件单' }}
            </button>
          </td>
          <td>{{ row.受理结果 }}</td>
          <td class="row-actions">
            <button
              v-if="row.可领取"
              class="link"
              type="button"
              :data-testid="`referral-claim-${row.id}`"
              @click="claim(row)"
            >
              领取补件清单
            </button>
            <button
              v-if="row.可交回"
              class="link"
              type="button"
              :data-testid="`referral-return-${row.id}`"
              @click="openReturnModal(row)"
            >
              交回纸件
            </button>
            <button
              v-if="row.可受理"
              class="link"
              type="button"
              :data-testid="`referral-accept-${row.id}`"
              @click="accept(row)"
            >
              确认受理
            </button>
            <button
              v-if="row.可安排首次探访"
              class="link"
              type="button"
              :data-testid="`referral-visit-${row.id}`"
              @click="openVisit(row)"
            >
              安排首次探访
            </button>
            <span v-if="!row.可领取 && !row.可交回 && !row.可受理 && !row.可安排首次探访" class="muted">
              {{ (row.待办阻断 || []).join('；') || '—' }}
            </span>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="11" class="empty-state">本机构没有需要补材料的转介照护计划</td>
        </tr>
      </tbody>
    </table>

    <footer class="page-foot">
      <span>共 {{ total }} 条待补件清单</span>
      <span v-if="errorMessage" class="error-text" data-testid="referral-error">{{ errorMessage }}</span>
      <span v-if="message" class="ok-text" data-testid="referral-message">{{ message }}</span>
    </footer>

    <!-- 补件单详情：凭原编号还原当时缺什么 -->
    <div v-if="slip" class="modal-backdrop" data-testid="referral-slip-modal">
      <section class="modal">
        <h3>补件单 {{ slip.补件单号 }}</h3>
        <p class="page-desc">
          计划 {{ slip.计划编号 }} · 领取人 {{ slip.领取人 }} · 领取时间 {{ slip.领取时间 }}
        </p>
        <p>
          <strong>领取时缺：</strong>
          <span data-testid="referral-slip-snapshot">{{ slip.待补材料快照 || '无' }}</span>
        </p>
        <table class="data-table">
          <thead>
            <tr><th>材料</th><th>领取时状态</th><th>当前状态</th><th>生效渠道</th><th>生效时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in slipRows" :key="item.材料名称">
              <td>{{ item.材料名称 }}</td>
              <td>{{ item.领取时状态 }}</td>
              <td>{{ item.当前状态 }}</td>
              <td>{{ item.生效渠道 || '—' }}</td>
              <td>{{ item.生效时间 || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <p class="page-desc">
          补件单状态：{{ slip.status }} · 实际交回：{{ slip.实际交回材料 || '尚未交回' }} ·
          当前受理：{{ slip.当前受理结果 }} · 首次探访：{{ slip.当前首次探访状态 }}
        </p>
        <div class="page-actions">
          <button
            v-if="slipAcceptable"
            class="btn primary"
            data-testid="referral-slip-accept"
            type="button"
            @click="acceptBySlip(slip.补件单号)"
          >
            确认受理原计划
          </button>
          <button
            v-if="slip.status !== '已补齐'"
            class="btn"
            data-testid="referral-slip-return"
            type="button"
            @click="openReturnForSlip(slip)"
          >
            交回纸件
          </button>
          <button class="btn" type="button" @click="slip = null">关闭</button>
        </div>
      </section>
    </div>

    <!-- 交回纸件 -->
    <div v-if="returnTarget" class="modal-backdrop" data-testid="referral-return-modal">
      <form class="modal" @submit.prevent="submitReturn">
        <h3>交回纸件 {{ returnTarget.补件单号 }}</h3>
        <p class="page-desc">只勾选本次实际取得的材料，未取得的部分可留待下次补交；已生效材料会标出实际生效渠道。</p>
        <p v-if="returnError" class="error-text" data-testid="referral-return-error">{{ returnError }}</p>
        <label v-for="item in returnOptions" :key="item.材料名称" class="check-row">
          <input
            v-model="returnSelection"
            type="checkbox"
            :value="item.材料名称"
            :disabled="item.已交回"
            :data-testid="`referral-return-option-${item.材料名称}`"
          />
          <span>{{ item.材料名称 }}</span>
          <span v-if="item.已交回" class="muted">（已交回）</span>
          <span v-else-if="item.已生效" class="muted">（{{ item.生效渠道 }}已生效）</span>
        </label>
        <label class="create-field">
          <span>交回人</span>
          <input v-model="returnOperator" data-testid="referral-return-operator" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="returnTarget = null">取消</button>
          <button class="btn primary" data-testid="referral-return-submit" type="submit" :disabled="!returnSelection.length">
            确认交回
          </button>
        </div>
      </form>
    </div>

    <!-- 安排首次探访 -->
    <div v-if="visitTarget" class="modal-backdrop" data-testid="referral-visit-modal">
      <form class="modal" @submit.prevent="submitVisit">
        <h3>为 {{ visitTarget.计划编号 }} 安排首次探访</h3>
        <p class="page-desc">
          受理结果：{{ visitTarget.受理结果 }} · 待补材料：{{ visitTarget.待补材料 || '无' }}
        </p>
        <label class="create-field">
          <span>探访日期</span>
          <input v-model="visitDate" data-testid="referral-visit-date" required />
        </label>
        <label class="create-field">
          <span>护理员</span>
          <input v-model="visitVisitor" data-testid="referral-visit-visitor" required />
        </label>
        <p v-if="visitBlockers.length" class="error-text" data-testid="referral-visit-blockers">
          暂不能安排：{{ visitBlockers.map((item) => item.message).join('；') }}
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="visitTarget = null">取消</button>
          <button class="btn primary" data-testid="referral-visit-submit" type="submit" :disabled="visitBlockers.length > 0">
            确认安排
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptReferral,
  checkFirstVisit,
  claimSupplement,
  fetchSlip,
  fetchSupplementSlip,
  listCarePlansByMaterial,
  listReferralSupplements,
  returnSlipMaterials,
  scheduleFirstVisit,
} from '@/api/backend-service'
import type { ReferralSlip, ReferralSupplement } from '@/api/backend-service'

const rows = ref<ReferralSupplement[]>([])
const total = ref(0)
const keyword = ref('')
const statusFilter = ref('')
const materialStatusFilter = ref('')
const errorMessage = ref('')
const message = ref('')
const slip = ref<ReferralSlip | null>(null)
const returnTarget = ref<ReferralSupplement | null>(null)
const returnSelection = ref<string[]>([])
const returnOperator = ref('')
const returnError = ref('')
const visitTarget = ref<ReferralSupplement | null>(null)
const visitDate = ref('')
const visitVisitor = ref('')
const visitBlockers = ref<{ code: string; message: string }[]>([])
const slipLookup = ref('')
const statusOptions = ['待领取', '已领取', '部分交回']
const claimedCount = computed(() => rows.value.filter((row) => Boolean(row.补件单号)).length)
const pendingAcceptCount = computed(() => rows.value.filter((row) => row.受理结果 === '待受理').length)
const slipAcceptable = computed(
  () =>
    slip.value?.当前受理结果 === '待受理' &&
    (slip.value?.当前材料状态 ?? []).every((item) => item.状态 === '已确认'),
)

const slipRows = computed(() => {
  const current = new Map(
    (slip.value?.当前材料状态 ?? []).map((item) => [item.材料名称, item]),
  )
  return (slip.value?.材料快照 ?? []).map((item) => {
    const latest = current.get(item.材料名称)
    return {
      材料名称: item.材料名称,
      领取时状态: item.领取时状态,
      当前状态: latest?.状态 ?? item.领取时状态,
      生效渠道: latest?.生效渠道 ?? '',
      生效时间: latest?.生效时间 ?? '',
    }
  })
})

const returnOptions = computed(() => {
  const current = new Map(
    (returnTarget.value?.补件单?.当前材料状态 ?? []).map((item) => [item.材料名称, item]),
  )
  const submitted = String(returnTarget.value?.补件单?.实际交回材料 ?? '')
  return (returnTarget.value?.补件单?.材料快照 ?? []).map((item) => {
    const latest = current.get(item.材料名称)
    return {
      材料名称: item.材料名称,
      已交回: submitted.includes(item.材料名称),
      已生效: item.领取时状态 === '已确认',
      生效渠道: latest?.生效渠道 ?? '',
    }
  })
})

function selectableReturnMaterials(): string[] {
  return returnOptions.value
    .filter((item) => !item.已交回 && !item.已生效)
    .map((item) => item.材料名称)
}

function resetFilters() {
  keyword.value = ''
  statusFilter.value = ''
  materialStatusFilter.value = ''
  void reload()
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = materialStatusFilter.value
      ? await listCarePlansByMaterial({
          materialStatus: materialStatusFilter.value,
          keyword: keyword.value,
        })
      : await listReferralSupplements({
          keyword: keyword.value,
          status: statusFilter.value,
        })
    rows.value = payload.items as ReferralSupplement[]
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补件清单读取失败'
  }
}

async function claim(row: ReferralSupplement) {
  errorMessage.value = ''
  message.value = ''
  try {
    const supplementId = Number(row.清单ID ?? row.id)
    const result = await claimSupplement(supplementId, row.负责人 ? String(row.负责人) : '经办人')
    if (!result.ok) throw new Error(String(result.message))
    message.value = String(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '领取失败'
  }
}

async function accept(row: ReferralSupplement) {
  errorMessage.value = ''
  message.value = ''
  try {
    const supplementId = Number(row.清单ID ?? row.id)
    const result = await acceptReferral({ supplementId }, '机构对接')
    if (!result.ok) throw new Error(String(result.message))
    message.value = String(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理失败'
  }
}

async function openSlip(slipNo: string) {
  errorMessage.value = ''
  message.value = ''
  if (!slipNo) {
    errorMessage.value = '请填写补件单号'
    return
  }
  try {
    slip.value = await fetchSlip(slipNo)
    if (!slip.value) throw new Error(`补件单 ${slipNo} 不存在`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补件单读取失败'
  }
}

function supplementForPlan(planNo: string): ReferralSupplement | null {
  return rows.value.find((row) => String(row.计划编号) === planNo) ?? null
}

async function openSlipForRow(row: ReferralSupplement) {
  if (row.补件单号) {
    await openSlip(row.补件单号)
    return
  }
  errorMessage.value = ''
  message.value = ''
  try {
    slip.value = await fetchSupplementSlip(Number(row.清单ID ?? row.id))
    if (!slip.value) throw new Error('该清单尚无已领取的补件单')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补件单读取失败'
  }
}

function openReturnForSlip(current: ReferralSlip) {
  const row = supplementForPlan(current.计划编号)
  const base: ReferralSupplement = row ?? {
    id: Number(current.关联补件清单ID ?? 0),
    status: current.status,
    pending: false,
    abnormal: false,
    计划编号: current.计划编号,
    补件单号: current.补件单号,
  }
  returnTarget.value = { ...base, 补件单: current, 补件单号: current.补件单号 }
  returnError.value = ''
  returnSelection.value = selectableReturnMaterials()
  returnOperator.value = current.领取人 || '经办人'
}

async function acceptBySlip(slipNo: string) {
  errorMessage.value = ''
  message.value = ''
  try {
    const result = await acceptReferral({ slipNo }, '机构对接')
    if (!result.ok) throw new Error(String(result.message))
    message.value = String(result.message)
    slip.value = await fetchSlip(slipNo)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理失败'
  }
}

async function openReturnModal(row: ReferralSupplement) {
  const slipNo = String(row.补件单号 || row.历史补件单号 || '')
  if (!slipNo) return
  try {
    const current = await fetchSlip(slipNo)
    if (!current) throw new Error(`补件单 ${slipNo} 不存在`)
    openReturnForSlip(current)
  } catch (error) {
    returnError.value = ''
    errorMessage.value = error instanceof Error ? error.message : '补件单读取失败'
  }
}

async function submitReturn() {
  if (!returnTarget.value) return
  errorMessage.value = ''
  returnError.value = ''
  message.value = ''
  try {
    const slipNo = String(returnTarget.value.补件单号)
    const result = await returnSlipMaterials(slipNo, returnSelection.value, returnOperator.value)
    if (!result.ok) throw new Error(String(result.message))
    message.value = String(result.message)
    returnTarget.value = null
    slip.value = await fetchSlip(slipNo)
    await reload()
  } catch (error) {
    returnError.value = error instanceof Error ? error.message : '交回失败'
  }
}

async function openVisit(row: ReferralSupplement) {
  visitTarget.value = row
  visitDate.value = ''
  visitVisitor.value = '护理员'
  errorMessage.value = ''
  try {
    const check = await checkFirstVisit(String(row.计划编号))
    visitBlockers.value = check.blockers ?? []
  } catch (error) {
    visitBlockers.value = []
    errorMessage.value = error instanceof Error ? error.message : '首次探访前置核对失败'
  }
}

async function submitVisit() {
  const target = visitTarget.value
  if (!target) return
  errorMessage.value = ''
  message.value = ''
  try {
    const result = await scheduleFirstVisit(
      Number(target.关联照护计划ID ?? target.id),
      visitDate.value,
      visitVisitor.value,
    )
    if (!result.ok) throw new Error(String(result.message))
    message.value = `已为 ${target.计划编号} 安排首次探访：${result.visit_id ?? ''}`
    visitTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '首次探访安排失败'
    try {
      const check = await checkFirstVisit(String(target.计划编号))
      visitBlockers.value = check.blockers ?? []
    } catch {
      // 保留原错误提示
    }
  }
}

onMounted(reload)
</script>

<style scoped>
.check-row { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; font-size: 13px; }
.muted { color: var(--muted); font-size: 12px; }
.ok-text { color: #157347; }
select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.result-note { margin: 0 0 8px; }
.slip-lookup input { min-width: 200px; }
</style>
