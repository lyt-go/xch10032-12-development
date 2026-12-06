/** 校准器材代管交接与应急演练备料的接口类型。 */

export type CustodyResult<T = Record<string, unknown>> = {
  ok: boolean
  message: string
  entry: (T & { id?: number; status?: string }) | null
}

export type CalibBrief = {
  校准记录id: number
  仪器名称: string
  仪器编号: string
  校准状态: string
  当前保管人: string
  保管班组: string
  合格凭据: string
  实物所在: string
  实物状态: string
  送检单号: string
  签返已核销: boolean
}

export type HandoverRow = {
  id: number
  status: string
  交接单号: string
  校准记录id: number
  仪器名称: string
  仪器编号: string
  送检单号: string
  实物领回凭据: string
  旧保管人: string
  旧保管班组: string
  新保管人: string
  新保管班组: string
  检定结论: string
  合格凭据: string
  实物所在: string
  提交时间: string
  处理时间: string
  处理人: string
  签返核销时间: string
  实际领回人: string
  接收回执单号: string
  备注说明: string
  校准档案?: CalibBrief | null
}

export type HandoverQueue = {
  items: HandoverRow[]
  待处理: number
  已领回: number
  已转接: number
}

export type EquipmentRow = CalibBrief & {
  可领用: boolean
  拦截原因: string
}

export type EquipmentView = {
  items: EquipmentRow[]
  可正式领用: string[]
  仍在检: string[]
  未合格: string[]
}

export type DrillRow = {
  id: number
  status: string
  备料单号: string
  演练方案: string
  申请器材: string
  校准记录id: number
  申请人: string
  申请班组: string
  来源窗口: string
  申请时间: string
  处理时间: string
  处理人: string
  实际领用人: string
  领用凭据: string
  退还时间: string
  退还人: string
  当前保管人: string
  合格凭据: string
  备注说明: string
}

export type ArchiveView = {
  校准档案: CalibBrief
  可被演练领用: boolean
  拦截原因: string
  送检原单: {
    交接单号: string
    送检单号: string
    实物领回凭据: string
    status: string
    提交时间: string
    签返核销时间: string
    接收回执单号: string
  }[]
  实际领回人: string
  演练备料记录: {
    备料单号: string
    status: string
    实际领用人: string
    领用凭据: string
    退还时间: string
  }[]
}

export type MaterialTrace = {
  备料单: DrillRow
  校准档案: CalibBrief
  送检记录: {
    送检单号: string
    校准单位: string
    校准人: string
    校准日期: string
    签返已核销: boolean
  }
}
