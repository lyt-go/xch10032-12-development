/** 校准器材代管交接 / 应急演练备料 的接口封装。 */
import { fetchJson, request } from './client'
import type {
  ArchiveView,
  CustodyResult,
  DrillRow,
  EquipmentView,
  HandoverQueue,
  MaterialTrace,
} from '@/data/custody-types'

async function post<T = Record<string, unknown>>(
  path: string,
  data: Record<string, unknown>,
): Promise<CustodyResult<T>> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify({ data }),
  })
  if (!response.ok) throw new Error('接口请求失败')
  return await response.json()
}

// ---- 交接窗口 ----

export function fetchHandoverQueue(): Promise<HandoverQueue> {
  return fetchJson<HandoverQueue>('/api/custody/handover/queue')
}

export function submitHandover(data: {
  calib_id: number
  old_keeper: string
  old_shift?: string
  new_keeper?: string
  new_shift?: string
  return_token?: string
  verdict?: string
  remark?: string
}) {
  return post('/api/custody/handover/submit', data)
}

export function redeemReturn(data: { handover_id: number; keeper: string; return_token: string; storage_place?: string }) {
  return post('/api/custody/handover/redeem', data)
}

export function acceptReceipt(data: { handover_id: number; new_keeper: string; new_shift?: string }) {
  return post('/api/custody/handover/accept', data)
}

// ---- 接班窗口（演练备料） ----

export function fetchEquipment(): Promise<EquipmentView> {
  return fetchJson<EquipmentView>('/api/custody/drill/equipment')
}

export function fetchMaterials(): Promise<{ items: DrillRow[] }> {
  return fetchJson<{ items: DrillRow[] }>('/api/custody/drill/materials')
}

export function applyMaterial(data: {
  calib_id: number
  applicant: string
  shift?: string
  drill_plan?: string
  drill_id?: number
  remark?: string
}) {
  return post('/api/custody/drill/apply', data)
}

export function issueMaterial(data: { material_id: number; receiver: string }) {
  return post('/api/custody/drill/issue', data)
}

export function returnMaterial(data: { material_id: number; returner?: string; storage_place?: string }) {
  return post('/api/custody/drill/return', data)
}

export function fetchMaterialTrace(materialId: number): Promise<CustodyResult<MaterialTrace>> {
  return fetchJson<CustodyResult<MaterialTrace>>(`/api/custody/drill/materials/${materialId}`)
}

// ---- 校准档代管查询 ----

export function fetchCalibArchive(calibId: number): Promise<CustodyResult<ArchiveView>> {
  return fetchJson<CustodyResult<ArchiveView>>(`/api/custody/archive/${calibId}`)
}
