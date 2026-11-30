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

// ---- 观测复核导出包链路 -------------------------------------------------------

async function postJson<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  const payload = (await response.json()) as T & { ok: boolean; message: string; detail?: string }
  if (!response.ok || !payload.ok) {
    throw new Error(payload.detail || payload.message || '操作失败')
  }
  return payload
}

export type ReviewPackageRow = EntryRow & {
  包编号: string
  站点代码: string
  封存批次: string
  观测记录编号: string
  封装版本: string
  申请人员: string
  申请时间: string
  包状态: string
  复核人: string
  待办事项: string
  冲突说明?: string
}

export type ApiMessage<T> = { ok: boolean; message: string; data: T }

export function applyReviewPackage(input: {
  station_code: string
  seal_batch: string
  observation_ids: number[]
  applicant?: string
}): Promise<ApiMessage<ReviewPackageRow>> {
  return postJson('/api/cross/review-package/apply', input)
}

export function finalizeReviewPackage(id: number): Promise<ApiMessage<ReviewPackageRow>> {
  return postJson(`/api/cross/review-package/${id}/finalize`)
}

export function downloadReviewPackage(id: number): Promise<ApiMessage<ReviewPackageRow>> {
  return postJson(`/api/cross/review-package/${id}/download`)
}

export function openReview(
  id: number,
  input: { station_code: string; reviewer: string; todo: string },
): Promise<ApiMessage<ReviewPackageRow>> {
  return postJson(`/api/cross/review-package/${id}/open-review`, input)
}

export function submitReview(
  id: number,
  input: { result: string; reviewer?: string; conclusion: string },
): Promise<ApiMessage<ReviewPackageRow>> {
  return postJson(`/api/cross/review-package/${id}/submit-review`, input)
}

export function correctObservationReading(
  entryId: number,
  input: { field_name: string; new_value: string; reason: string; operator?: string },
): Promise<ApiMessage<EntryRow>> {
  return postJson(`/api/cross/observation/${entryId}/correct-reading`, input)
}

export async function exportReviewPackageMaterial(id: number): Promise<void> {
  const response = await request(`/api/cross/review-package/${id}/export`)
  if (!response.ok) throw new Error('复核材料导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `review-package-${id}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function fetchReviewCredentials(
  stationCode?: string,
): Promise<{ total: number; pending: number; data: EntryRow[] }> {
  const query = stationCode ? `?station_code=${encodeURIComponent(stationCode)}` : ''
  const response = await request(`/api/cross/archive/review-credentials${query}`)
  if (!response.ok) throw new Error('待复核凭据读取失败')
  return await response.json()
}
