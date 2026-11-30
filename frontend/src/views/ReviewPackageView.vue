<template>
  <section class="page" data-module="review_package">
    <header class="page-head">
      <div>
        <h2>观测复核导出包</h2>
        <p class="page-desc">
          档案员按站点、封存批次和具体观测申请取包；制备期间发生勘误的包一律判冲突作废，
          只交付正文、记录编号与读数校验同批次的完整一版。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-apply" type="button" @click="openApply">申请取包</button>
        <button class="btn" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">导出包总数</span>
        <strong class="stat-value">{{ rows.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">制备中/封装冲突</span>
        <strong class="stat-value">{{ inFlightCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待复核凭据</span>
        <strong class="stat-value">{{ credentialPending }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已结清包</span>
        <strong class="stat-value">{{ settledCount }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <div class="filter-bar">
      <label class="filter-item">
        <span>站点代码</span>
        <input v-model="stationFilter" data-testid="filter-station" placeholder="按站点代码检索" />
      </label>
      <button class="btn" data-testid="query" type="button" @click="reload">查询</button>
      <button class="btn ghost" type="button" @click="stationFilter = ''; reload()">重置条件</button>
    </div>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in filteredRows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            {{ row.status }}
            <p v-if="row.冲突说明" class="error-text" style="font-size: 12px">{{ conflictText(row.冲突说明) }}</p>
          </td>
          <td class="row-actions">
            <template v-if="row.包状态 === '制备中'">
              <button class="link" type="button" :data-testid="`action-${row.id}-封装`" @click="doFinalize(row)">封装验包</button>
            </template>
            <template v-if="row.包状态 === '封装冲突'">
              <button class="link" type="button" @click="reapply(row)">重新申请</button>
            </template>
            <template v-if="row.包状态 === '待下载'">
              <button class="link" type="button" :data-testid="`action-${row.id}-下载`" @click="doDownload(row)">验包下载</button>
              <button class="link" type="button" @click="doExportMaterial(row)">导出材料CSV</button>
            </template>
            <template v-if="row.包状态 === '已下载' || row.包状态 === '待复核'">
              <button class="link" type="button" :data-testid="`action-${row.id}-复核`" @click="openReviewModal(row)">办理复核</button>
              <button class="link" type="button" @click="doExportMaterial(row)">导出材料CSV</button>
              <button class="link" type="button" @click="doVerify(row)">按编号查证</button>
            </template>
            <template v-if="row.包状态 === '待复核'">
              <button class="link" type="button" :data-testid="`action-${row.id}-提交`" @click="openSubmitModal(row)">提交复核结果</button>
            </template>
            <template v-if="row.包状态 === '已结清'">
              <button class="link" type="button" @click="doExportMaterial(row)">导出材料CSV</button>
              <button class="link" type="button" @click="doVerify(row)">按编号查证</button>
            </template>
          </td>
        </tr>
        <tr v-if="!filteredRows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">暂无复核导出包，可先按封存批次申请取包</td>
        </tr>
      </tbody>
    </table>

    <section class="credential-panel">
      <h3>情报归档 · 待复核凭据</h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>凭据编号</th><th>站点代码</th><th>封存批次</th><th>观测记录编号</th>
            <th>读数版本</th><th>凭据状态</th><th>登记时间</th><th>结清时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="cred in credentials" :key="String(cred.id)" :data-testid="`cred-${cred.id}`">
            <td>{{ cred.凭据编号 }}</td>
            <td>{{ cred.站点代码 }}</td>
            <td>{{ cred.封存批次 }}</td>
            <td>{{ cred.观测记录编号 }}</td>
            <td>{{ cred.读数版本 }}</td>
            <td :class="{ 'error-text': cred.凭据状态 === '待复核' }">{{ cred.凭据状态 }}</td>
            <td>{{ cred.登记时间 }}</td>
            <td>{{ cred.结清时间 || '—' }}</td>
          </tr>
          <tr v-if="!credentials.length">
            <td colspan="8" class="empty-state">暂无凭据，验包下载后自动登记</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- 申请取包 -->
    <div v-if="showApply" class="modal-backdrop" data-testid="apply-modal">
      <form class="modal" @submit.prevent="submitApply">
        <h3>申请观测复核导出包</h3>
        <label class="create-field">
          <span>站点代码</span>
          <div style="display: flex; gap: 8px">
            <input v-model="applyForm.station_code" data-testid="apply-station" required placeholder="如 S52" />
            <button class="btn" type="button" @click="loadSealedOptions(applyForm.station_code)">查封存观测</button>
          </div>
        </label>
        <label class="create-field">
          <span>封存批次</span>
          <input v-model="applyForm.seal_batch" data-testid="apply-batch" required placeholder="如 SEAL-S52-20261130-01" />
        </label>
        <div class="create-field">
          <span>具体观测（已封存，可多选；邻站记录不会出现在候选中）</span>
          <div class="pick-list">
            <label v-for="obs in sealedOptions" :key="obs.id" class="pick-item">
              <input v-model="applyForm.observation_ids" :value="Number(obs.id)" type="checkbox" />
              {{ obs.记录编号 }} · {{ obs.观测站点 }} · {{ obs.封存批次 }} · {{ obs.观测时间 }} ·
              能见度 {{ obs.能见度 }}（V{{ obs.当前读数版本 || 1 }}）
            </label>
            <p v-if="!sealedOptions.length" class="empty-state">该站点暂无可选的已封存观测</p>
          </div>
        </div>
        <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showApply = false">取消</button>
          <button class="btn primary" data-testid="submit-apply" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认申请' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 办理复核 -->
    <div v-if="showReview" class="modal-backdrop" data-testid="review-modal">
      <form class="modal" @submit.prevent="submitReview">
        <h3>办理原封存复核 · {{ activeRow?.包编号 }}</h3>
        <p class="page-desc">
          站点 {{ activeRow?.站点代码 }} ｜ 批次 {{ activeRow?.封存批次 }} ｜ 锁定版本 {{ activeRow?.封装版本 }}
        </p>
        <label class="create-field">
          <span>复核站点（与包站点不一致将无法办理）</span>
          <input v-model="reviewForm.station_code" data-testid="review-station" required />
        </label>
        <label class="create-field">
          <span>复核人</span>
          <input v-model="reviewForm.reviewer" data-testid="review-reviewer" required placeholder="值班员姓名" />
        </label>
        <label class="create-field">
          <span>待办事项</span>
          <input v-model="reviewForm.todo" data-testid="review-todo" required placeholder="本次复核要核查的读数与校验" />
        </label>
        <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showReview = false">取消</button>
          <button class="btn primary" data-testid="submit-review-open" type="submit" :disabled="submitting">受理复核</button>
        </div>
      </form>
    </div>

    <!-- 提交复核结果 -->
    <div v-if="showSubmit" class="modal-backdrop" data-testid="submit-modal">
      <form class="modal" @submit.prevent="submitResult">
        <h3>提交复核结果 · {{ activeRow?.包编号 }}</h3>
        <label class="create-field">
          <span>复核结论</span>
          <select v-model="submitForm.result" data-testid="submit-result" required>
            <option value="复核通过">复核通过</option>
            <option value="复核不通过">复核不通过</option>
          </select>
        </label>
        <label class="create-field">
          <span>复核说明</span>
          <input v-model="submitForm.conclusion" data-testid="submit-conclusion" required placeholder="读数与校验信息核对情况" />
        </label>
        <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showSubmit = false">取消</button>
          <button class="btn primary" data-testid="submit-review-result" type="submit" :disabled="submitting">
            提交并同步审核回执
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ rows.length }} 个导出包，待复核凭据 {{ credentialPending }} 条</span>
      <span v-if="infoMessage" class="info-text">{{ infoMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  applyReviewPackage,
  downloadReviewPackage,
  exportReviewPackageMaterial,
  fetchReviewCredentials,
  finalizeReviewPackage,
  listEntries,
  openReview,
  submitReview as submitReviewResult,
} from '@/api/backend-service'
import { request } from '@/api/client'
import { moduleMeta } from '@/data/modules'
import type { ReviewPackageRow } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('review_package')
const rows = ref<ReviewPackageRow[]>([])
const credentials = ref<EntryRow[]>([])
const credentialPending = ref(0)
const sealedOptions = ref<EntryRow[]>([])
const stationFilter = ref('')
const errorMessage = ref('')
const infoMessage = ref('')
const submitting = ref(false)

const showApply = ref(false)
const showReview = ref(false)
const showSubmit = ref(false)
const activeRow = ref<ReviewPackageRow | null>(null)

const applyForm = ref({ station_code: '', seal_batch: '', observation_ids: [] as number[] })
const reviewForm = ref({ station_code: '', reviewer: '', todo: '' })
const submitForm = ref({ result: '复核通过', conclusion: '' })

const filteredRows = computed(() =>
  stationFilter.value
    ? rows.value.filter((row) => row.站点代码.includes(stationFilter.value))
    : rows.value,
)
const inFlightCount = computed(
  () => rows.value.filter((row) => row.包状态 === '制备中' || row.包状态 === '封装冲突').length,
)
const settledCount = computed(() => rows.value.filter((row) => row.包状态 === '已结清').length)
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function conflictText(raw: string): string {
  try {
    const parsed = JSON.parse(raw) as Array<{ 原因?: string }>
    return parsed.map((item) => item.原因).filter(Boolean).join('；')
  } catch {
    return raw
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries('review_package', {})
    rows.value = payload.items as ReviewPackageRow[]
    const credPayload = await fetchReviewCredentials()
    credentials.value = credPayload.data
    credentialPending.value = credPayload.pending
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核导出包读取失败'
  }
}

async function loadSealedOptions(stationCode: string) {
  if (!stationCode) {
    sealedOptions.value = []
    return
  }
  const payload = await listEntries('observation', { 观测站点: stationCode, status: '已封存' })
  sealedOptions.value = payload.items
}

function openApply() {
  applyForm.value = { station_code: '', seal_batch: '', observation_ids: [] }
  sealedOptions.value = []
  errorMessage.value = ''
  showApply.value = true
}

async function submitApply() {
  submitting.value = true
  errorMessage.value = ''
  try {
    if (!applyForm.value.observation_ids.length) throw new Error('至少选择一条具体观测记录')
    await applyReviewPackage({ ...applyForm.value, applicant: '档案员' })
    showApply.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '申请取包失败'
  } finally {
    submitting.value = false
  }
}

async function doFinalize(row: ReviewPackageRow) {
  errorMessage.value = ''
  try {
    const result = await finalizeReviewPackage(Number(row.id))
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '封装失败'
    await reload()
  }
}

async function reapply(row: ReviewPackageRow) {
  errorMessage.value = ''
  try {
    const observationIds = (row as unknown as { 观测记录ID?: number[] }).观测记录ID || []
    if (!observationIds.length) throw new Error('原包观测清单缺失，无法重新申请')
    await applyReviewPackage({
      station_code: row.站点代码,
      seal_batch: row.封存批次,
      observation_ids: observationIds,
      applicant: '档案员',
    })
    infoMessage.value = '已按原站点/批次/观测重新申请取包'
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重新申请失败'
  }
}

async function doDownload(row: ReviewPackageRow) {
  errorMessage.value = ''
  try {
    const result = await downloadReviewPackage(Number(row.id))
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '验包下载失败'
  }
}

async function doExportMaterial(row: ReviewPackageRow) {
  errorMessage.value = ''
  try {
    await exportReviewPackageMaterial(Number(row.id))
    infoMessage.value = '复核材料 CSV 已导出，含记录编号、读数版本与读数校验码'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '材料导出失败'
  }
}

function openReviewModal(row: ReviewPackageRow) {
  activeRow.value = row
  reviewForm.value = { station_code: row.站点代码, reviewer: '', todo: '' }
  errorMessage.value = ''
  showReview.value = true
}

async function submitReview() {
  if (!activeRow.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await openReview(Number(activeRow.value.id), { ...reviewForm.value })
    infoMessage.value = result.message
    showReview.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核受理失败'
  } finally {
    submitting.value = false
  }
}

function openSubmitModal(row: ReviewPackageRow) {
  activeRow.value = row
  submitForm.value = { result: '复核通过', conclusion: '' }
  errorMessage.value = ''
  showSubmit.value = true
}

async function submitResult() {
  if (!activeRow.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await submitReviewResult(Number(activeRow.value.id), {
      result: submitForm.value.result,
      reviewer: activeRow.value.复核人 || undefined,
      conclusion: submitForm.value.conclusion,
    })
    infoMessage.value = result.message
    showSubmit.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核结果提交失败'
  } finally {
    submitting.value = false
  }
}

async function doVerify(row: ReviewPackageRow) {
  errorMessage.value = ''
  try {
    const response = await request(`/api/cross/review-package/${row.id}/verify`)
    const payload = (await response.json()) as { ok: boolean; message: string }
    infoMessage.value = payload.ok ? `查证通过：${payload.message}` : `查证未通过：${payload.message}`
  } catch {
    errorMessage.value = '查证请求失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.credential-panel {
  margin-top: 20px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
}
.credential-panel h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.pick-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 220px;
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px;
}
.pick-item {
  font-size: 13px;
  display: flex;
  gap: 6px;
  align-items: flex-start;
}
.info-text {
  color: #15803d;
}
select {
  width: 100%;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 8px;
}
</style>
