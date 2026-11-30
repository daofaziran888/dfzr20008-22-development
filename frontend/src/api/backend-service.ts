import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---------------------------------------------------------------------------
// 转介补件：清单筛选、领取、交回、受理
// ---------------------------------------------------------------------------

export type ReferralSupplement = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  清单编号?: string
  清单ID?: number
  计划编号?: string
  关联照护计划ID?: number
  关联老人ID?: number
  老人姓名?: string
  转介批次?: string
  所属机构?: string
  待补材料?: string
  收件期限?: string
  补件单号?: string
  历史补件单号?: string
  补件单状态?: string
  补件单?: ReferralSlip | null
  领取人?: string
  领取时间?: string
  受理结果?: string
  首次探访状态?: string
  材料状态?: string
  负责人?: string
  可领取?: boolean
  可交回?: boolean
  可受理?: boolean
  可安排首次探访?: boolean
  待办阻断?: string[]
}

export type ReferralMaterial = {
  材料名称: string
  状态: string
  生效渠道: string
  生效时间: string
  收件期限: string
}

export type ReferralSlip = {
  id?: number
  status: string
  补件单号: string
  关联补件清单ID?: number
  计划编号: string
  待补材料快照: string
  材料快照: { 材料名称: string; 是否必需: boolean; 收件期限: string; 领取时状态: string }[]
  实际交回材料: string
  领取人: string
  领取时间: string
  当前材料状态?: ReferralMaterial[]
  当前受理结果?: string
  当前首次探访状态?: string
  [field: string]: unknown
}

export type FirstVisitCheck = {
  found: boolean
  plan_no?: string
  plan_id?: number
  ready?: boolean
  acceptance?: string
  first_visit_status?: string
  blockers?: { code: string; message: string }[]
  materials?: ReferralMaterial[]
}

function queryOf(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') search.set(key, String(value))
  })
  return search.toString()
}

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

export async function listReferralSupplements(params: {
  keyword?: string
  status?: string
  institution?: string
  includeCompleted?: boolean
} = {}): Promise<PageResult & { items: ReferralSupplement[] }> {
  const query = queryOf({
    keyword: params.keyword,
    status: params.status,
    institution: params.institution,
    include_completed: params.includeCompleted ?? false,
  })
  return readJson(`/api/referral/supplements?${query}`)
}

export async function listCarePlansByMaterial(params: {
  materialStatus?: string
  keyword?: string
} = {}): Promise<PageResult & { items: ReferralSupplement[] }> {
  const query = queryOf({
    material_status: params.materialStatus,
    keyword: params.keyword,
  })
  return readJson(`/api/referral/care-plans?${query}`)
}

export async function claimSupplement(
  supplementId: number,
  claimer: string,
): Promise<Record<string, unknown>> {
  return readJson(`/api/referral/supplements/${supplementId}/claim?${queryOf({ claimer })}`, {
    method: 'POST',
  })
}

export async function fetchSlip(slipNo: string): Promise<ReferralSlip | null> {
  const payload = await readJson<{ found: boolean } & ReferralSlip>(
    `/api/referral/slips/${encodeURIComponent(slipNo)}`,
  )
  return payload.found ? payload : null
}

export async function fetchSupplementSlip(supplementId: number): Promise<ReferralSlip | null> {
  const payload = await readJson<{ found: boolean } & ReferralSlip>(
    `/api/referral/supplements/${supplementId}/slip`,
  )
  return payload.found ? payload : null
}

export async function returnSlipMaterials(
  slipNo: string,
  materials: string[],
  operator: string,
): Promise<Record<string, unknown>> {
  return readJson(
    `/api/referral/slips/${encodeURIComponent(slipNo)}/return?${queryOf({
      materials: materials.join(','),
      operator,
    })}`,
    { method: 'POST' },
  )
}

export async function acceptReferral(
  target: { supplementId?: number; slipNo?: string },
  acceptedBy: string,
): Promise<Record<string, unknown>> {
  if (target.supplementId !== undefined) {
    return readJson(
      `/api/referral/supplements/${target.supplementId}/accept?${queryOf({ accepted_by: acceptedBy })}`,
      { method: 'POST' },
    )
  }
  return readJson(
    `/api/referral/slips/${encodeURIComponent(target.slipNo ?? '')}/accept?${queryOf({
      accepted_by: acceptedBy,
    })}`,
    { method: 'POST' },
  )
}

export async function receiveMaterial(payload: {
  planId: number
  materialName: string
  channel?: string
  operator?: string
  slipNo?: string
}): Promise<Record<string, unknown>> {
  return readJson(
    `/api/referral/materials/receive?${queryOf({
      plan_id: payload.planId,
      material_name: payload.materialName,
      channel: payload.channel ?? '电子',
      operator: payload.operator ?? '机构对接',
      slip_no: payload.slipNo,
    })}`,
    { method: 'POST' },
  )
}

export async function checkFirstVisit(planNo: string): Promise<FirstVisitCheck> {
  return readJson(`/api/referral/care-plans/${encodeURIComponent(planNo)}/first-visit-check`)
}

export async function scheduleFirstVisit(
  planId: number,
  visitDate: string,
  visitor: string,
): Promise<Record<string, unknown>> {
  return readJson(
    `/api/business/schedule-home-visit?${queryOf({
      care_plan_id: planId,
      visit_date: visitDate,
      visitor,
    })}`,
    { method: 'POST' },
  )
}
