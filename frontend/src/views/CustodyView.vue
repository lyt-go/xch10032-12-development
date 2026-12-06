<template>
  <section class="page" data-module="calib_custody">
    <header class="page-head">
      <div>
        <h2>校准器材代管交接</h2>
        <p class="page-desc">
          交接窗口由旧保管人提交送检器材交接、凭实物领回凭据办实际领回；接班窗口由新保管人签接收回执并受理演练备料。
          同一次检定的实物签返只能核销一次，未判合格或仍在检的器材无法被应急演练正式领用。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload-all" type="button" @click="reloadAll">刷新两窗数据</button>
      </div>
    </header>

    <p v-if="message" class="page-message" :class="messageKind" data-testid="custody-message" role="status">
      {{ message }}
    </p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">待处理交接单</span>
        <strong class="stat-value">{{ queue.待处理 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">实物已领回（签返已核销）</span>
        <strong class="stat-value">{{ queue.已领回 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已转接新保管人</span>
        <strong class="stat-value">{{ queue.已转接 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">仍在检器材</span>
        <strong class="stat-value">{{ equipment.仍在检.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可正式领用</span>
        <strong class="stat-value">{{ equipment.可正式领用.length }}</strong>
      </article>
    </div>

    <div class="tab-row" role="tablist">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="btn"
        :class="{ primary: activeTab === tab.key }"
        data-testid="custody-tab"
        type="button"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- ============ 交接窗口：送检器材交接 + 实际领回 ============ -->
    <div v-if="activeTab === 'handover'" class="tab-panel" data-testid="panel-handover">
      <h3>交接窗口（旧保管人 · 白班/夜班交出口）</h3>

      <form class="action-form" @submit.prevent="onSubmitHandover">
        <h4>提交送检器材交接</h4>
        <div class="form-grid">
          <label><span>校准记录id</span>
            <input v-model.number="handoverForm.calib_id" data-testid="ho-calib-id" type="number" required />
          </label>
          <label><span>旧保管人</span>
            <input v-model="handoverForm.old_keeper" data-testid="ho-keeper" required />
          </label>
          <label><span>旧保管班组</span>
            <input v-model="handoverForm.old_shift" data-testid="ho-shift" placeholder="白班 / 夜班" />
          </label>
          <label><span>拟接新保管人</span>
            <input v-model="handoverForm.new_keeper" data-testid="ho-new-keeper" />
          </label>
          <label><span>新保管班组</span>
            <input v-model="handoverForm.new_shift" data-testid="ho-new-shift" />
          </label>
          <label><span>实物领回凭据</span>
            <input v-model="handoverForm.return_token" data-testid="ho-token" placeholder="如 LH-C6-001" />
          </label>
        </div>
        <div class="page-actions">
          <button class="btn primary" data-testid="ho-submit" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '提交交接' }}
          </button>
        </div>
      </form>

      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>交接单号</th><th>仪器/编号</th><th>送检单号</th><th>实物领回凭据</th>
            <th>旧→新保管人</th><th>实物所在/状态</th><th>合格凭据</th><th>签返核销</th>
            <th>单据状态</th><th>实际领回人</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in queue.items" :key="row.id" :data-testid="`ho-row-${row.id}`" :data-status="row.status">
            <td>{{ row.交接单号 }}</td>
            <td>{{ row.仪器名称 }}<br /><small>{{ row.仪器编号 }}</small></td>
            <td>{{ row.送检单号 || '—' }}</td>
            <td>{{ row.实物领回凭据 || '—' }}</td>
            <td>{{ row.旧保管人 }}{{ row.旧保管班组 ? `（${row.旧保管班组}）` : '' }}<br />
              <small>→ {{ row.新保管人 || '待接收' }}{{ row.新保管班组 ? `（${row.新保管班组}）` : '' }}</small>
            </td>
            <td>{{ row.校准档案?.实物所在 ?? row.实物所在 }}<br />
              <small>{{ row.校准档案?.实物状态 ?? '—' }}</small>
            </td>
            <td>{{ row.合格凭据 || row.校准档案?.合格凭据 || '—' }}</td>
            <td>
              <span v-if="row.签返核销时间" class="tag tag-ok">已核销 {{ row.签返核销时间 }}</span>
              <span v-else class="tag tag-warn">未核销</span>
            </td>
            <td><span class="tag" :class="statusTag(row.status)">{{ row.status }}</span></td>
            <td>{{ row.实际领回人 || '—' }}</td>
            <td class="row-actions">
              <button
                class="link" :data-testid="`ho-redeem-${row.id}`" type="button"
                :disabled="row.status === '已转接' || row.status === '已领回'"
                @click="openRedeem(row)"
              >实际领回（核销签返）</button>
            </td>
          </tr>
          <tr v-if="!queue.items.length">
            <td colspan="11" class="empty-state">暂无交接单</td>
          </tr>
        </tbody>
      </table></div>
    </div>

    <!-- ============ 接班窗口：接收回执 + 演练备料 ============ -->
    <div v-else-if="activeTab === 'drill'" class="tab-panel" data-testid="panel-drill">
      <h3>接班窗口（新保管人 · 接收回执与演练备料）</h3>

      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>交接单号</th><th>仪器/编号</th><th>当前保管人</th><th>签返核销</th>
            <th>单据状态</th><th>接收回执</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in queue.items" :key="`r-${row.id}`" :data-testid="`dr-row-${row.id}`">
            <td>{{ row.交接单号 }}</td>
            <td>{{ row.仪器名称 }}<br /><small>{{ row.仪器编号 }}</small></td>
            <td>{{ row.校准档案?.当前保管人 ?? '—' }}</td>
            <td>
              <span v-if="row.签返核销时间" class="tag tag-ok">已核销</span>
              <span v-else class="tag tag-warn">未核销</span>
            </td>
            <td><span class="tag" :class="statusTag(row.status)">{{ row.status }}</span></td>
            <td>{{ row.接收回执单号 || '—' }}</td>
            <td class="row-actions">
              <button
                class="link" :data-testid="`dr-accept-${row.id}`" type="button"
                :disabled="row.status === '已转接'"
                @click="openAccept(row)"
              >签接收回执（转接）</button>
            </td>
          </tr>
        </tbody>
      </table></div>

      <form class="action-form" @submit.prevent="onApplyMaterial">
        <h4>登记演练备料申请</h4>
        <div class="form-grid">
          <label><span>校准记录id</span>
            <input v-model.number="applyForm.calib_id" data-testid="dm-calib-id" type="number" required />
          </label>
          <label><span>申请人（新保管人）</span>
            <input v-model="applyForm.applicant" data-testid="dm-applicant" required />
          </label>
          <label><span>班组</span>
            <input v-model="applyForm.shift" data-testid="dm-shift" placeholder="白班 / 夜班" />
          </label>
          <label><span>演练方案</span>
            <input v-model="applyForm.drill_plan" data-testid="dm-plan" placeholder="如 松花江冰凌爆破演练" />
          </label>
        </div>
        <div class="page-actions">
          <button class="btn primary" data-testid="dm-apply" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '登记备料申请' }}
          </button>
        </div>
      </form>

      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>备料单号</th><th>申请器材</th><th>申请人/班组</th><th>当前保管人</th><th>合格凭据</th>
            <th>单据状态</th><th>实际领用人/凭据</th><th>退还</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in materials" :key="row.id" :data-testid="`dm-row-${row.id}`" :data-status="row.status">
            <td>{{ row.备料单号 }}</td>
            <td>{{ row.申请器材 }}</td>
            <td>{{ row.申请人 }}<br /><small>{{ row.申请班组 }}</small></td>
            <td>{{ row.当前保管人 || '—' }}</td>
            <td>{{ row.合格凭据 || '—' }}</td>
            <td><span class="tag" :class="statusTag(row.status)">{{ row.status }}</span>
              <small v-if="row.status === '已驳回'"><br />{{ row.备注说明 }}</small>
            </td>
            <td>{{ row.实际领用人 || '—' }}<br /><small>{{ row.领用凭据 || '' }}</small></td>
            <td>{{ row.退还时间 || '—' }}</td>
            <td class="row-actions">
              <button
                v-if="row.status === '待受理'" class="link" :data-testid="`dm-issue-${row.id}`"
                type="button" @click="onIssue(row)"
              >受理领用</button>
              <button
                v-if="row.status === '已领取'" class="link" :data-testid="`dm-return-${row.id}`"
                type="button" @click="onReturn(row)"
              >归还结清</button>
              <button class="link" :data-testid="`dm-trace-${row.id}`" type="button" @click="onTrace(row)">
                查保管人/送检记录
              </button>
            </td>
          </tr>
          <tr v-if="!materials.length">
            <td colspan="9" class="empty-state">暂无演练备料单</td>
          </tr>
        </tbody>
      </table></div>
    </div>

    <!-- ============ 备料设备视图：在检 C6 与合格备用设备同屏 ============ -->
    <div v-else class="tab-panel" data-testid="panel-equipment">
      <h3>演练备料设备视图（当前保管人 · 合格凭据 · 领用资格）</h3>
      <p class="page-desc">
        仍在检的 C6 与已合格的备用设备都会列出；未判合格、实物在检或已被占用的器材无法被应急演练正式领用，拦截原因直接显示。
      </p>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>仪器/编号</th><th>校准状态</th><th>当前保管人</th><th>合格凭据</th>
            <th>实物所在</th><th>实物状态</th><th>送检单号</th><th>签返核销</th><th>能否正式领用</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in equipment.items" :key="item.仪器编号" :data-testid="`eq-row-${item.仪器编号}`">
            <td>{{ item.仪器名称 }}<br /><small>{{ item.仪器编号 }}</small></td>
            <td>{{ item.校准状态 }}</td>
            <td>{{ item.当前保管人 }}<br /><small>{{ item.保管班组 }}</small></td>
            <td>{{ item.合格凭据 || '—' }}</td>
            <td>{{ item.实物所在 }}</td>
            <td>{{ item.实物状态 }}</td>
            <td>{{ item.送检单号 || '—' }}</td>
            <td>
              <span v-if="item.签返已核销" class="tag tag-ok">已核销</span>
              <span v-else class="tag tag-warn">未核销</span>
            </td>
            <td>
              <span v-if="item.可领用" class="tag tag-ok">可领用</span>
              <span v-else class="tag tag-danger">{{ item.拦截原因 }}</span>
            </td>
          </tr>
        </tbody>
      </table></div>
    </div>

    <!-- 实际领回弹窗 -->
    <div v-if="redeemTarget" class="modal-backdrop" data-testid="redeem-modal">
      <form class="modal" @submit.prevent="onRedeem">
        <h3>实际领回 · 核销实物签返（仅一次）</h3>
        <p class="page-desc">交接单 {{ redeemTarget.交接单号 }}｜{{ redeemTarget.仪器名称 }}｜送检单 {{ redeemTarget.送检单号 || '—' }}</p>
        <label class="create-field"><span>领回人（须为旧保管人 {{ redeemTarget.旧保管人 }}）</span>
          <input v-model="redeemForm.keeper" data-testid="redeem-keeper" required />
        </label>
        <label class="create-field"><span>实物领回凭据</span>
          <input v-model="redeemForm.return_token" data-testid="redeem-token" required />
        </label>
        <label class="create-field"><span>实物回库位置</span>
          <input v-model="redeemForm.storage_place" data-testid="redeem-place" placeholder="站仪器柜（待交接）" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="redeemTarget = null">取消</button>
          <button class="btn primary" data-testid="redeem-confirm" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认领回并核销' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 接收回执弹窗 -->
    <div v-if="acceptTarget" class="modal-backdrop" data-testid="accept-modal">
      <form class="modal" @submit.prevent="onAccept">
        <h3>签接收回执 · 转接保管责任</h3>
        <p class="page-desc">交接单 {{ acceptTarget.交接单号 }}｜{{ acceptTarget.仪器名称 }}</p>
        <label class="create-field"><span>新保管人{{ acceptTarget.新保管人 ? `（须为 ${acceptTarget.新保管人}）` : '' }}</span>
          <input v-model="acceptForm.new_keeper" data-testid="accept-keeper" required />
        </label>
        <label class="create-field"><span>接班班组</span>
          <input v-model="acceptForm.new_shift" data-testid="accept-shift" placeholder="夜班" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="acceptTarget = null">取消</button>
          <button class="btn primary" data-testid="accept-confirm" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认接收并转接' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 保管人/送检记录追溯弹窗 -->
    <div v-if="trace" class="modal-backdrop" data-testid="trace-modal">
      <div class="modal">
        <h3>实际保管人与送检记录追溯</h3>
        <template v-if="trace.entry">
          <p><strong>备料单：</strong>{{ trace.entry.备料单.备料单号 }}（{{ trace.entry.备料单.status }}）</p>
          <p><strong>实际保管人：</strong>{{ trace.entry.校准档案.当前保管人 }}（{{ trace.entry.校准档案.保管班组 }}）</p>
          <p><strong>合格凭据：</strong>{{ trace.entry.校准档案.合格凭据 || '—' }}</p>
          <p><strong>送检记录：</strong>
            单号 {{ trace.entry.送检记录.送检单号 || '—' }}｜{{ trace.entry.送检记录.校准单位 }}｜
            {{ trace.entry.送检记录.校准人 }}｜{{ trace.entry.送检记录.校准日期 }}
          </p>
          <p>
            <strong>签返核销：</strong>
            <span v-if="trace.entry.送检记录.签返已核销" class="tag tag-ok">已核销</span>
            <span v-else class="tag tag-warn">未核销</span>
          </p>
        </template>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="trace = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  acceptReceipt,
  applyMaterial,
  fetchEquipment,
  fetchHandoverQueue,
  fetchMaterialTrace,
  fetchMaterials,
  issueMaterial,
  redeemReturn,
  returnMaterial,
  submitHandover,
} from '@/api/custody-service'
import type {
  CustodyResult,
  DrillRow,
  EquipmentView,
  HandoverQueue,
  HandoverRow,
  MaterialTrace,
} from '@/data/custody-types'

const tabs = [
  { key: 'handover', label: '交接窗口（送检交接/实际领回）' },
  { key: 'drill', label: '接班窗口（接收回执/演练备料）' },
  { key: 'equipment', label: '备料设备视图' },
] as const

const activeTab = ref<(typeof tabs)[number]['key']>('handover')
const busy = ref(false)
const message = ref('')
const messageKind = ref<'ok' | 'err'>('ok')

const queue = ref<HandoverQueue>({ items: [], 待处理: 0, 已领回: 0, 已转接: 0 })
const materials = ref<DrillRow[]>([])
const equipment = ref<EquipmentView>({ items: [], 可正式领用: [], 仍在检: [], 未合格: [] })

const handoverForm = ref({
  calib_id: 9,
  old_keeper: '王淮河',
  old_shift: '白班',
  new_keeper: '赵海河',
  new_shift: '夜班',
  return_token: 'LH-C6-001',
})
const applyForm = ref({ calib_id: 9, applicant: '赵海河', shift: '夜班', drill_plan: '松花江冰凌爆破演练' })

const redeemTarget = ref<HandoverRow | null>(null)
const redeemForm = ref({ keeper: '', return_token: '', storage_place: '' })
const acceptTarget = ref<HandoverRow | null>(null)
const acceptForm = ref({ new_keeper: '', new_shift: '夜班' })
const trace = ref<CustodyResult<MaterialTrace> | null>(null)

function flash(text: string, ok = true) {
  message.value = text
  messageKind.value = ok ? 'ok' : 'err'
}

function statusTag(status: string): string {
  if (['已转接', '已退还', '已领回'].includes(status)) return 'tag-ok'
  if (['已驳回'].includes(status)) return 'tag-danger'
  if (['待处理', '待受理'].includes(status)) return 'tag-warn'
  return 'tag-info'
}

async function reloadAll() {
  try {
    const [q, m, e] = await Promise.all([fetchHandoverQueue(), fetchMaterials(), fetchEquipment()])
    queue.value = q
    materials.value = m.items
    equipment.value = e
  } catch {
    flash('代管交接数据读取失败', false)
  }
}

async function runWithReload(task: () => Promise<CustodyResult>) {
  busy.value = true
  try {
    const result = await task()
    flash(result.message, result.ok)
    await reloadAll()
  } catch (error) {
    flash(error instanceof Error ? error.message : '操作失败', false)
  } finally {
    busy.value = false
  }
}

function onSubmitHandover() {
  void runWithReload(() => submitHandover({ ...handoverForm.value }))
}

function openRedeem(row: HandoverRow) {
  redeemTarget.value = row
  redeemForm.value = { keeper: row.旧保管人, return_token: row.实物领回凭据, storage_place: '' }
}

function onRedeem() {
  if (!redeemTarget.value) return
  const target = redeemTarget.value
  void runWithReload(async () => {
    const result = await redeemReturn({ handover_id: target.id, ...redeemForm.value })
    redeemTarget.value = null
    return result
  })
}

function openAccept(row: HandoverRow) {
  acceptTarget.value = row
  acceptForm.value = { new_keeper: row.新保管人, new_shift: row.新保管班组 || '夜班' }
}

function onAccept() {
  if (!acceptTarget.value) return
  const target = acceptTarget.value
  void runWithReload(async () => {
    const result = await acceptReceipt({ handover_id: target.id, ...acceptForm.value })
    acceptTarget.value = null
    return result
  })
}

function onApplyMaterial() {
  void runWithReload(() => applyMaterial({ ...applyForm.value }))
}

function onIssue(row: DrillRow) {
  void runWithReload(() => issueMaterial({ material_id: row.id, receiver: row.申请人 }))
}

function onReturn(row: DrillRow) {
  void runWithReload(() => returnMaterial({ material_id: row.id, returner: row.实际领用人 }))
}

async function onTrace(row: DrillRow) {
  try {
    trace.value = await fetchMaterialTrace(row.id)
  } catch (error) {
    flash(error instanceof Error ? error.message : '追溯查询失败', false)
  }
}

onMounted(reloadAll)
</script>
