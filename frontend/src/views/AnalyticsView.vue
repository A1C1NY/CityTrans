<template>
  <div class="analytics-view">
    <div class="page-head">
      <div>
        <h1 class="page-title">访问统计</h1>
        <p class="page-subtitle">基于详情访问事件统计站点与线路热度，以及指定对象的时间分布</p>
      </div>
    </div>

    <div class="tabs">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="tab"
        :class="{ 'is-active': activeTab === tab.key }"
        type="button"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- 站点访问排行 -->
    <section v-show="activeTab === 'popularity'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="popularity.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="popularity.end" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">数量</span>
          <input v-model.number="popularity.limit" class="input limit-input" type="number" min="1" max="100" />
        </label>
        <button class="btn btn-primary" :disabled="popularity.loading" @click="loadPopularity">
          <span v-if="popularity.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <ResultPanel
        :state="popularity.state"
        :message="popularity.message"
        :view="popularity.view"
        @update:view="popularity.view = $event"
      >
        <template #chart>
          <EChart v-if="popularity.chartOption" :option="popularity.chartOption" :height="popularity.chartHeight" />
        </template>
        <template #table>
          <DataTable
            v-if="popularity.rows.length"
            :columns="rankingColumns('站点名称', '站点详情访问次数')"
            :rows="popularity.rows"
          />
        </template>
      </ResultPanel>
    </section>

    <!-- 线路访问排行 -->
    <section v-show="activeTab === 'linePopularity'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="linePopularity.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="linePopularity.end" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">数量</span>
          <input v-model.number="linePopularity.limit" class="input limit-input" type="number" min="1" max="100" />
        </label>
        <button class="btn btn-primary" :disabled="linePopularity.loading" @click="loadLinePopularity">
          <span v-if="linePopularity.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <ResultPanel
        :state="linePopularity.state"
        :message="linePopularity.message"
        :view="linePopularity.view"
        @update:view="linePopularity.view = $event"
      >
        <template #chart>
          <EChart
            v-if="linePopularity.chartOption"
            :option="linePopularity.chartOption"
            :height="linePopularity.chartHeight"
          />
        </template>
        <template #table>
          <DataTable
            v-if="linePopularity.rows.length"
            expandable
            row-key="group_key"
            :can-expand="canExpandDirections"
            :columns="lineRankingColumns"
            :rows="linePopularity.rows"
          >
            <template #cell-name="{ row }">
              <span class="line-name-cell">
                <button
                  v-if="row.direction_count <= 1"
                  class="link-btn"
                  type="button"
                  @click.stop="openLine(row.line_id)"
                >
                  {{ row.name }}
                </button>
                <template v-else>
                  <strong class="group-title">{{ row.name }}</strong>
                  <span class="badge badge-blue">{{ row.direction_count }} 个方向</span>
                </template>
              </span>
            </template>

            <template #expanded="{ row }">
              <table class="sub-table">
                <thead>
                  <tr>
                    <th>运行方向</th>
                    <th class="num-col">线路详情访问次数</th>
                    <th class="num-col">独立登录用户</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="dir in row.directions" :key="dir.line_id">
                    <td>
                      <button class="link-btn" type="button" @click.stop="openLine(dir.line_id)">
                        {{ formatDirectionLabel(dir) }}
                      </button>
                    </td>
                    <td class="num-col">{{ dir.detail_view_count }}</td>
                    <td class="num-col">{{ dir.unique_user_count }}</td>
                  </tr>
                </tbody>
              </table>
            </template>
          </DataTable>
        </template>
      </ResultPanel>
    </section>

    <!-- 访问时间分布 -->
    <section v-show="activeTab === 'distribution'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">对象类型</span>
          <select v-model="distribution.targetType" class="select">
            <option value="stop">车站名称</option>
            <option value="line">线路名称</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">名称</span>
          <input
            v-model.trim="distribution.targetName"
            class="input name-input"
            type="text"
            :placeholder="distribution.targetType === 'stop' ? '输入车站名称' : '输入线路名称'"
          />
        </label>
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="distribution.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="distribution.end" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">聚合粒度</span>
          <select v-model="distribution.bucket" class="select">
            <option value="hour">按小时</option>
            <option value="day">按日期</option>
            <option value="weekday_hour">按星期/小时</option>
          </select>
        </label>
        <button class="btn btn-primary" :disabled="distribution.loading" @click="loadDistribution">
          <span v-if="distribution.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div
        v-if="distribution.state === 'ready' && distribution.targetType === 'line' && distribution.directionCount > 1"
        class="notice-bar card"
      >
        <AppIcon name="info" :size="16" />
        <span>已合并统计「{{ distribution.resolvedName }}」全部 {{ distribution.directionCount }} 个方向的访问记录</span>
      </div>

      <ResultPanel
        :state="distribution.state"
        :message="distribution.message"
        :view="distribution.view"
        @update:view="distribution.view = $event"
      >
        <template #chart>
          <EChart
            v-if="distribution.chartOption"
            :option="distribution.chartOption"
            :height="distribution.chartHeight"
          />
        </template>
        <template #table>
          <DataTable
            v-if="distribution.rows.length"
            :columns="distributionColumns"
            :rows="distribution.rows"
          />
        </template>
      </ResultPanel>
    </section>

    <!-- 入口来源分布 -->
    <section v-show="activeTab === 'entryPoints'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">对象类型</span>
          <select v-model="entryPoints.targetType" class="select">
            <option value="stop">车站</option>
            <option value="line">线路</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">角色范围</span>
          <select v-model="entryPoints.actorScope" class="select">
            <option value="all">全部角色</option>
            <option value="passenger">仅普通乘客</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="entryPoints.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="entryPoints.end" class="input" type="datetime-local" />
        </label>
        <button class="btn btn-primary" :disabled="entryPoints.loading" @click="loadEntryPoints">
          <span v-if="entryPoints.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div v-if="entryPoints.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">区间总访问次数</span>
          <strong class="kpi-value">{{ entryPoints.totalViews }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">主要入口</span>
          <strong class="kpi-value">{{ entryPoints.topSource }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">主入口占比</span>
          <strong class="kpi-value">{{ entryPoints.topShare }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="entryPoints.state"
        :message="entryPoints.message"
        :view="entryPoints.view"
        @update:view="entryPoints.view = $event"
      >
        <template #chart>
          <EChart
            v-if="entryPoints.chartOption"
            :option="entryPoints.chartOption"
            :height="entryPoints.chartHeight"
          />
        </template>
        <template #table>
          <DataTable
            v-if="entryPoints.rows.length"
            :columns="entryPointColumns"
            :rows="entryPoints.rows"
          />
        </template>
      </ResultPanel>
    </section>

    <!-- 收藏转化率 -->
    <section v-show="activeTab === 'favoriteConversion'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">对象类型</span>
          <select v-model="favoriteConversion.targetType" class="select">
            <option value="stop">车站</option>
            <option value="line">线路</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">角色范围</span>
          <select v-model="favoriteConversion.actorScope" class="select">
            <option value="all">全部角色</option>
            <option value="passenger">仅普通乘客</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="favoriteConversion.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="favoriteConversion.end" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">最低访问量</span>
          <input
            v-model.number="favoriteConversion.minViews"
            class="input limit-input"
            type="number"
            min="1"
            max="10000"
          />
        </label>
        <label class="field">
          <span class="field-label">数量</span>
          <input
            v-model.number="favoriteConversion.limit"
            class="input limit-input"
            type="number"
            min="1"
            max="100"
          />
        </label>
        <button
          class="btn btn-primary"
          :disabled="favoriteConversion.loading"
          @click="loadFavoriteConversion"
        >
          <span v-if="favoriteConversion.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div v-if="favoriteConversion.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">区间总访问</span>
          <strong class="kpi-value">{{ favoriteConversion.totalViews }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">当前总收藏</span>
          <strong class="kpi-value">{{ favoriteConversion.totalFavorites }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">上榜最高转化率</span>
          <strong class="kpi-value">{{ favoriteConversion.topRate }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="favoriteConversion.state"
        :message="favoriteConversion.message"
        :view="favoriteConversion.view"
        @update:view="favoriteConversion.view = $event"
      >
        <template #chart>
          <EChart
            v-if="favoriteConversion.chartOption"
            :option="favoriteConversion.chartOption"
            :height="favoriteConversion.chartHeight"
          />
        </template>
        <template #table>
          <DataTable
            v-if="favoriteConversion.rows.length"
            :expandable="favoriteConversion.targetType === 'line'"
            row-key="group_key"
            :can-expand="canExpandDirections"
            :columns="favoriteConversionColumns"
            :rows="favoriteConversion.rows"
          >
            <template #cell-target_name="{ row }">
              <span class="line-name-cell">
                <button
                  v-if="favoriteConversion.targetType === 'stop'"
                  class="link-btn"
                  type="button"
                  @click.stop="openStop(row.target_id)"
                >
                  {{ row.target_name }}
                </button>
                <button
                  v-else-if="row.direction_count <= 1"
                  class="link-btn"
                  type="button"
                  @click.stop="openLine(row.target_id)"
                >
                  {{ row.target_name }}
                </button>
                <template v-else>
                  <strong class="group-title">{{ row.target_name }}</strong>
                  <span class="badge badge-blue">{{ row.direction_count }} 个方向</span>
                </template>
              </span>
            </template>

            <template #expanded="{ row }">
              <table class="sub-table">
                <thead>
                  <tr>
                    <th>运行方向</th>
                    <th class="num-col">访问次数</th>
                    <th class="num-col">独立登录访客</th>
                    <th class="num-col">已收藏访客</th>
                    <th class="num-col">总收藏数</th>
                    <th class="num-col">收藏转化率</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="dir in row.directions" :key="dir.line_id">
                    <td>
                      <button class="link-btn" type="button" @click.stop="openLine(dir.line_id)">
                        {{ formatDirectionLabel(dir) }}
                      </button>
                    </td>
                    <td class="num-col">{{ dir.detail_view_count }}</td>
                    <td class="num-col">{{ dir.unique_viewer_count }}</td>
                    <td class="num-col">{{ dir.favorited_viewer_count }}</td>
                    <td class="num-col">{{ dir.favorite_count }}</td>
                    <td class="num-col">{{ `${(dir.conversion_rate * 100).toFixed(1)}%` }}</td>
                  </tr>
                </tbody>
              </table>
            </template>
          </DataTable>
        </template>
      </ResultPanel>
    </section>

    <!-- 工作日 vs 周末对比 -->
    <section v-show="activeTab === 'weekdayWeekend'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">对象类型</span>
          <select v-model="weekdayWeekend.targetType" class="select">
            <option value="stop">车站</option>
            <option value="line">线路</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">名称（可选）</span>
          <input
            v-model.trim="weekdayWeekend.targetName"
            class="input name-input"
            type="text"
            :placeholder="weekdayWeekend.targetType === 'stop' ? '留空统计全部车站' : '留空统计全部线路'"
          />
        </label>
        <label class="field">
          <span class="field-label">角色范围</span>
          <select v-model="weekdayWeekend.actorScope" class="select">
            <option value="all">全部角色</option>
            <option value="passenger">仅普通乘客</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">开始时间</span>
          <input v-model="weekdayWeekend.start" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field-label">结束时间</span>
          <input v-model="weekdayWeekend.end" class="input" type="datetime-local" />
        </label>
        <button
          class="btn btn-primary"
          :disabled="weekdayWeekend.loading"
          @click="loadWeekdayWeekend"
        >
          <span v-if="weekdayWeekend.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div
        v-if="weekdayWeekend.state === 'ready' && weekdayWeekend.resolvedName && weekdayWeekend.matchedCount > 1"
        class="notice-bar card"
      >
        <AppIcon name="info" :size="16" />
        <span>
          已合并统计「{{ weekdayWeekend.resolvedName }}」全部 {{ weekdayWeekend.matchedCount }} 个{{ weekdayWeekend.resolvedType === 'line' ? '方向' : '站台' }}的访问记录
        </span>
      </div>

      <div v-if="weekdayWeekend.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">工作日日均（{{ weekdayWeekend.weekdayDays }} 天 / 共 {{ weekdayWeekend.weekdayTotal }} 次）</span>
          <strong class="kpi-value">{{ weekdayWeekend.weekdayDailyAvg }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">周末日均（{{ weekdayWeekend.weekendDays }} 天 / 共 {{ weekdayWeekend.weekendTotal }} 次）</span>
          <strong class="kpi-value">{{ weekdayWeekend.weekendDailyAvg }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">工作日 / 周末日均比</span>
          <strong class="kpi-value">{{ weekdayWeekend.ratioLabel }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="weekdayWeekend.state"
        :message="weekdayWeekend.message"
        :view="weekdayWeekend.view"
        @update:view="weekdayWeekend.view = $event"
      >
        <template #chart>
          <EChart
            v-if="weekdayWeekend.chartOption"
            :option="weekdayWeekend.chartOption"
            :height="weekdayWeekend.chartHeight"
          />
        </template>
        <template #table>
          <DataTable
            v-if="weekdayWeekend.rows.length"
            :columns="weekdayWeekendColumns"
            :rows="weekdayWeekend.rows"
          />
        </template>
      </ResultPanel>
    </section>

    <StopDetailModal
      :visible="stopModal.visible"
      :stop-id="stopModal.id"
      @close="stopModal.visible = false"
      @open-line="openLine"
    />
    <LineDetailModal
      :visible="lineModal.visible"
      :line-id="lineModal.id"
      @close="lineModal.visible = false"
      @open-stop="openStop"
    />
  </div>
</template>

<script>
import AppIcon from '../components/AppIcon.vue';
import EChart from '../components/EChart.vue';
import DataTable from '../components/DataTable.vue';
import LineDetailModal from '../components/LineDetailModal.vue';
import ResultPanel from '../components/ResultPanel.vue';
import StopDetailModal from '../components/StopDetailModal.vue';
import { apiRequest } from '../api/client';
import { formatDirectionLabel } from '../utils/lineGroups';
import { notify } from '../stores/toast';

const BLUE = '#1f6fc4';
const BLUE_DARK = '#175a9f';
const AMBER = '#e67e22';
const GRID_LINE = '#eef1f5';
const ENTRY_LABELS = {
  search: '名称搜索',
  line_map: '线路地图点击',
  favorite: '我的收藏',
  direct: '直接访问'
};
const ENTRY_COLORS = ['#1f6fc4', '#0e9f6e', '#e67e22', '#7c3aed'];

function formatLocalDateTime(date) {
  const pad = (value) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
    + `T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function defaultRange() {
  const now = new Date();
  const start = new Date(now);
  const originalDay = start.getDate();

  // Move to the target month first, then clamp dates such as March 31 to February 28/29.
  start.setDate(1);
  start.setMonth(start.getMonth() - 1);
  const lastDayOfTargetMonth = new Date(
    start.getFullYear(),
    start.getMonth() + 1,
    0
  ).getDate();
  start.setDate(Math.min(originalDay, lastDayOfTargetMonth));
  start.setHours(0, 0, 0, 0);

  return { start: formatLocalDateTime(start), end: formatLocalDateTime(now) };
}

function createPanelState(extra = {}) {
  return {
    loading: false,
    state: 'idle',
    message: '请设置查询条件后查询',
    view: 'chart',
    rows: [],
    chartOption: null,
    chartHeight: 420,
    ...extra
  };
}

export default {
  name: 'AnalyticsView',
  components: {
    AppIcon,
    EChart,
    DataTable,
    LineDetailModal,
    ResultPanel,
    StopDetailModal
  },
  data() {
    const range = defaultRange();
    return {
      activeTab: 'popularity',
      stopModal: { visible: false, id: null },
      lineModal: { visible: false, id: null },
      popularity: createPanelState({ start: range.start, end: range.end, limit: 20 }),
      linePopularity: createPanelState({ start: range.start, end: range.end, limit: 20 }),
      distribution: createPanelState({
        start: range.start,
        end: range.end,
        targetType: 'stop',
        targetName: '',
        resolvedName: '',
        directionCount: 1,
        bucket: 'hour'
      }),
      entryPoints: createPanelState({
        start: range.start,
        end: range.end,
        targetType: 'stop',
        actorScope: 'all',
        totalViews: 0,
        topSource: '—',
        topShare: '0%'
      }),
      favoriteConversion: createPanelState({
        start: range.start,
        end: range.end,
        targetType: 'stop',
        actorScope: 'all',
        minViews: 1,
        limit: 20,
        totalViews: 0,
        totalFavorites: 0,
        topRate: '0%'
      }),
      weekdayWeekend: createPanelState({
        start: range.start,
        end: range.end,
        targetType: 'stop',
        targetName: '',
        resolvedName: '',
        resolvedType: 'stop',
        matchedCount: null,
        actorScope: 'all',
        weekdayDays: 0,
        weekendDays: 0,
        weekdayTotal: 0,
        weekendTotal: 0,
        weekdayDailyAvg: 0,
        weekendDailyAvg: 0,
        ratioLabel: '—'
      })
    };
  },
  computed: {
    tabs() {
      return [
        { key: 'popularity', label: '站点访问排行' },
        { key: 'linePopularity', label: '线路访问排行' },
        { key: 'distribution', label: '访问时间分布' },
        { key: 'entryPoints', label: '入口来源分布' },
        { key: 'favoriteConversion', label: '收藏转化率' },
        { key: 'weekdayWeekend', label: '工作日 vs 周末' }
      ];
    },
    lineRankingColumns() {
      return [
        { key: 'rank', label: '排名', width: '72px' },
        { key: 'name', label: '线路名称' },
        { key: 'detail_view_count', label: '线路详情访问次数', align: 'right', mono: true },
        { key: 'unique_user_count', label: '独立登录用户', align: 'right', mono: true }
      ];
    },
    entryPointColumns() {
      return [
        { key: 'label', label: '入口来源' },
        { key: 'detail_view_count', label: '访问次数', align: 'right', mono: true },
        { key: 'unique_user_count', label: '独立登录用户', align: 'right', mono: true },
        { key: 'share_pct', label: '占比', align: 'right', mono: true }
      ];
    },
    favoriteConversionColumns() {
      return [
        { key: 'rank', label: '排名', width: '72px' },
        { key: 'target_name', label: '名称' },
        { key: 'detail_view_count', label: '访问次数', align: 'right', mono: true },
        { key: 'unique_viewer_count', label: '独立登录访客', align: 'right', mono: true },
        { key: 'favorited_viewer_count', label: '已收藏访客', align: 'right', mono: true },
        { key: 'favorite_count', label: '总收藏数', align: 'right', mono: true },
        { key: 'conversion_pct', label: '收藏转化率', align: 'right', mono: true }
      ];
    },
    weekdayWeekendColumns() {
      return [
        { key: 'hour_label', label: '时段', mono: true },
        { key: 'weekday_views', label: '工作日总访问', align: 'right', mono: true },
        { key: 'weekday_avg', label: '工作日日均', align: 'right', mono: true },
        { key: 'weekend_views', label: '周末总访问', align: 'right', mono: true },
        { key: 'weekend_avg', label: '周末日均', align: 'right', mono: true }
      ];
    },
    distributionColumns() {
      const bucketLabel = this.distribution.bucket === 'hour'
        ? '小时'
        : this.distribution.bucket === 'day'
          ? '日期'
          : '星期/小时';
      return [
        { key: 'bucket', label: bucketLabel },
        { key: 'detail_view_count', label: '访问次数', align: 'right' }
      ];
    }
  },
  methods: {
    formatDirectionLabel,
    canExpandDirections(row) {
      return Boolean(row && row.directions && row.directions.length > 1);
    },
    openLine(id) {
      this.stopModal.visible = false;
      this.lineModal = { visible: true, id };
    },
    openStop(id) {
      this.lineModal.visible = false;
      this.stopModal = { visible: true, id };
    },
    rankingColumns(nameLabel, countLabel) {
      return [
        { key: 'rank', label: '排名', width: '72px' },
        { key: 'name', label: nameLabel },
        { key: 'detail_view_count', label: countLabel, align: 'right', mono: true }
      ];
    },
    setLoading(panel) {
      panel.loading = true;
      panel.state = 'loading';
      panel.message = '正在加载';
    },
    setError(panel) {
      panel.state = 'error';
      panel.message = '加载失败';
      panel.rows = [];
      panel.chartOption = null;
    },
    setEmpty(panel) {
      panel.state = 'empty';
      panel.message = '暂无数据';
      panel.rows = [];
      panel.chartOption = null;
    },
    buildRankingOption(items, nameKey, countLabel) {
      const names = items.map((item) => item[nameKey]);
      const counts = items.map((item) => item.detail_view_count ?? 0);
      return {
        color: [BLUE],
        grid: { top: 24, right: 72, bottom: 36, left: 24, containLabel: true },
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => `${params[0].name}<br>${countLabel}：${params[0].value}`
        },
        xAxis: {
          type: 'value',
          minInterval: 1,
          name: '访问次数',
          nameTextStyle: { color: '#667085' },
          axisLabel: { color: '#667085' },
          axisLine: { lineStyle: { color: '#d0d5dd' } },
          splitLine: { lineStyle: { color: GRID_LINE } }
        },
        yAxis: {
          type: 'category',
          inverse: true,
          data: names,
          axisLabel: { width: 180, overflow: 'truncate', color: '#475467' },
          axisTick: { show: false },
          axisLine: { lineStyle: { color: '#d0d5dd' } }
        },
        series: [{
          type: 'bar',
          data: counts,
          barMaxWidth: 22,
          itemStyle: { color: BLUE, borderRadius: [0, 3, 3, 0] },
          label: { show: true, position: 'right', color: '#475467' },
          emphasis: { itemStyle: { color: BLUE_DARK } }
        }]
      };
    },
    renderRanking(panel, items, nameKey, countLabel) {
      if (!items.length) {
        this.setEmpty(panel);
        return;
      }
      panel.state = 'ready';
      panel.rows = items.map((item, index) => ({
        rank: index + 1,
        name: item[nameKey],
        detail_view_count: item.detail_view_count ?? 0
      }));
      panel.chartOption = this.buildRankingOption(items, nameKey, countLabel);
      panel.chartHeight = Math.max(420, items.length * 34 + 90);
    },
    async loadPopularity() {
      const panel = this.popularity;
      this.setLoading(panel);
      try {
        const params = new URLSearchParams({ limit: panel.limit || 20 });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        const data = await apiRequest(`/analytics/stops/popularity?${params}`);
        this.renderRanking(panel, data.items || [], 'stop_name', '站点详情访问次数');
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    },
    async loadLinePopularity() {
      const panel = this.linePopularity;
      this.setLoading(panel);
      try {
        const params = new URLSearchParams({ limit: panel.limit || 20 });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        const data = await apiRequest(`/analytics/lines/popularity?${params}`);
        const items = data.items || [];
        if (!items.length) {
          this.setEmpty(panel);
          return;
        }
        panel.state = 'ready';
        panel.rows = items.map((item, index) => ({
          ...item,
          rank: index + 1,
          name: item.line_name,
          group_key: item.group_key || String(item.line_id || index),
          direction_count: item.direction_count || 1,
          directions: item.directions || []
        }));
        const labels = items.map((item) => (
          (item.direction_count || 1) > 1
            ? `${item.line_name} (${item.direction_count}方向)`
            : item.line_name
        ));
        panel.chartHeight = Math.max(420, items.length * 34 + 90);
        panel.chartOption = {
          color: [BLUE],
          grid: { top: 24, right: 72, bottom: 36, left: 24, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: (params) => {
              const row = items[params[0].dataIndex];
              const dirInfo = (row.direction_count || 1) > 1 ? `（共 ${row.direction_count} 个方向）` : '';
              return `${row.line_name}${dirInfo}<br>`
                + `线路详情访问次数：${row.detail_view_count}<br>`
                + `独立登录用户：${row.unique_user_count}`;
            }
          },
          xAxis: {
            type: 'value',
            minInterval: 1,
            name: '访问次数',
            nameTextStyle: { color: '#667085' },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } },
            splitLine: { lineStyle: { color: GRID_LINE } }
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: labels,
            axisLabel: { width: 180, overflow: 'truncate', color: '#475467' },
            axisTick: { show: false },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          series: [{
            type: 'bar',
            data: items.map((item) => item.detail_view_count ?? 0),
            barMaxWidth: 22,
            itemStyle: { color: BLUE, borderRadius: [0, 3, 3, 0] },
            label: { show: true, position: 'right', color: '#475467' },
            emphasis: { itemStyle: { color: BLUE_DARK } }
          }]
        };
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    },
    async loadDistribution() {
      const panel = this.distribution;
      if (!panel.targetName) {
        notify(`请输入${panel.targetType === 'stop' ? '车站' : '线路'}名称`, 'error');
        return;
      }

      this.setLoading(panel);
      try {
        const params = new URLSearchParams({ bucket: panel.bucket });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        params.append('name', panel.targetName);
        if (panel.targetType === 'line') params.append('actor_scope', 'all');

        const endpoint = panel.targetType === 'stop'
          ? '/analytics/stops/view-distribution-by-name'
          : '/analytics/lines/view-distribution-by-name';
        const data = await apiRequest(`${endpoint}?${params}`);
        panel.resolvedName = data.line_name || data.stop_name || panel.targetName;
        panel.directionCount = data.direction_count || 1;
        this.renderDistribution(panel, data.items || [], panel.bucket);
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    },
    renderDistribution(panel, items, bucket) {
      if (!items.length) {
        this.setEmpty(panel);
        return;
      }

      panel.state = 'ready';
      panel.rows = items.map((item) => ({
        bucket: item.bucket ?? item.time_bucket ?? '',
        detail_view_count: item.detail_view_count ?? item.count ?? item.view_count ?? 0
      }));

      if (bucket === 'weekday_hour') {
        const weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
        const heatmapData = items.map((item) => {
          const [weekday, hour] = String(item.bucket).split('-').map(Number);
          return [hour, weekday, item.detail_view_count ?? 0];
        });
        const maxValue = Math.max(1, ...heatmapData.map((item) => item[2]));
        panel.chartOption = {
          tooltip: {
            formatter: (params) => `${weekdays[params.value[1]]} ${String(params.value[0]).padStart(2, '0')}:00<br>访问次数：${params.value[2]}`
          },
          grid: { top: 24, right: 42, bottom: 76, left: 64 },
          xAxis: {
            type: 'category',
            data: Array.from({ length: 24 }, (_, hour) => `${String(hour).padStart(2, '0')}:00`),
            splitArea: { show: true },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          yAxis: {
            type: 'category',
            data: weekdays,
            splitArea: { show: true },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          visualMap: {
            min: 0,
            max: maxValue,
            calculable: true,
            orient: 'horizontal',
            left: 'center',
            bottom: 8,
            inRange: { color: ['#edf5fd', '#78b4e8', BLUE] }
          },
          series: [{
            type: 'heatmap',
            data: heatmapData,
            emphasis: { itemStyle: { borderColor: '#333', borderWidth: 1 } }
          }]
        };
        panel.chartHeight = 420;
        return;
      }

      const labels = items.map((item) => bucket === 'hour'
        ? `${String(item.bucket).padStart(2, '0')}:00`
        : String(item.bucket));
      const counts = items.map((item) => item.detail_view_count ?? item.count ?? item.view_count ?? 0);

      panel.chartOption = {
        color: [BLUE],
        grid: { top: 30, right: 36, bottom: 62, left: 58 },
        tooltip: { trigger: 'axis' },
        xAxis: {
          type: 'category',
          data: labels,
          axisLabel: { rotate: bucket === 'day' ? 35 : 0, hideOverlap: true, color: '#667085' },
          axisLine: { lineStyle: { color: '#d0d5dd' } }
        },
        yAxis: {
          type: 'value',
          minInterval: 1,
          name: '访问次数',
          nameTextStyle: { color: '#667085' },
          axisLabel: { color: '#667085' },
          axisLine: { lineStyle: { color: '#d0d5dd' } },
          splitLine: { lineStyle: { color: GRID_LINE } }
        },
        series: [{
          type: 'line',
          data: counts,
          smooth: true,
          symbolSize: 7,
          itemStyle: { color: BLUE },
          lineStyle: { color: BLUE, width: 2 },
          areaStyle: { color: 'rgba(31, 111, 196, 0.12)' }
        }]
      };
      panel.chartHeight = 420;
    },
    async loadEntryPoints() {
      const panel = this.entryPoints;
      this.setLoading(panel);
      try {
        const params = new URLSearchParams({
          target_type: panel.targetType,
          actor_scope: panel.actorScope
        });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        const data = await apiRequest(`/analytics/entry-points?${params}`);
        const items = data.items || [];
        if (!data.total_views || !items.length) {
          this.setEmpty(panel);
          return;
        }
        panel.state = 'ready';
        panel.totalViews = data.total_views;
        const rows = items.map((item) => ({
          ...item,
          label: ENTRY_LABELS[item.entry_point] || item.entry_point,
          share_pct: `${(item.share * 100).toFixed(1)}%`
        }));
        panel.rows = rows;
        panel.topSource = rows[0]?.label || '—';
        panel.topShare = rows[0]?.share_pct || '0%';
        panel.chartHeight = 420;
        panel.chartOption = {
          color: ENTRY_COLORS,
          tooltip: {
            trigger: 'item',
            formatter: (param) => {
              const row = param.data.raw;
              return `${param.name}<br>访问次数：${row.detail_view_count}<br>`
                + `独立登录用户：${row.unique_user_count}<br>占比：${row.share_pct}`;
            }
          },
          legend: { bottom: 8, left: 'center', textStyle: { color: '#475467' } },
          series: [{
            name: '入口来源',
            type: 'pie',
            radius: ['42%', '70%'],
            center: ['50%', '45%'],
            itemStyle: { borderColor: '#fff', borderWidth: 2 },
            label: {
              formatter: '{b}\n{d}%',
              color: '#344054'
            },
            data: rows.map((row) => ({
              name: row.label,
              value: row.detail_view_count,
              raw: row
            }))
          }]
        };
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    },
    async loadFavoriteConversion() {
      const panel = this.favoriteConversion;
      this.setLoading(panel);
      try {
        const params = new URLSearchParams({
          target_type: panel.targetType,
          actor_scope: panel.actorScope,
          limit: String(panel.limit || 20),
          min_views: String(panel.minViews || 1)
        });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        const data = await apiRequest(`/analytics/favorite-conversion?${params}`);
        const items = data.items || [];
        if (!items.length) {
          this.setEmpty(panel);
          return;
        }
        panel.state = 'ready';
        panel.totalViews = data.total_views ?? 0;
        panel.totalFavorites = data.total_favorites ?? 0;
        const rows = items.map((item, index) => ({
          ...item,
          rank: index + 1,
          group_key: item.group_key || String(item.target_id || index),
          direction_count: item.direction_count || 1,
          directions: item.directions || [],
          conversion_pct: `${(item.conversion_rate * 100).toFixed(1)}%`
        }));
        panel.rows = rows;
        panel.topRate = rows[0]?.conversion_pct || '0%';
        panel.chartHeight = Math.max(420, rows.length * 34 + 90);
        panel.chartOption = {
          color: [BLUE],
          grid: { top: 24, right: 80, bottom: 36, left: 24, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: (params) => {
              const row = rows[params[0].dataIndex];
              const dirInfo = panel.targetType === 'line' && row.direction_count > 1
                ? `（共 ${row.direction_count} 个方向）`
                : '';
              return `${row.target_name}${dirInfo}<br>`
                + `收藏转化率：${row.conversion_pct}<br>`
                + `已收藏访客 / 独立登录访客：${row.favorited_viewer_count} / ${row.unique_viewer_count}<br>`
                + `总收藏数：${row.favorite_count} · 总访问次数：${row.detail_view_count}`;
            }
          },
          xAxis: {
            type: 'value',
            min: 0,
            max: 100,
            name: '转化率 (%)',
            nameTextStyle: { color: '#667085' },
            axisLabel: { color: '#667085', formatter: '{value}%' },
            axisLine: { lineStyle: { color: '#d0d5dd' } },
            splitLine: { lineStyle: { color: GRID_LINE } }
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: rows.map((row) => (
              panel.targetType === 'line' && row.direction_count > 1
                ? `${row.target_name} (${row.direction_count}方向)`
                : row.target_name
            )),
            axisLabel: { width: 180, overflow: 'truncate', color: '#475467' },
            axisTick: { show: false },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          series: [{
            type: 'bar',
            data: rows.map((row) => Number((row.conversion_rate * 100).toFixed(1))),
            barMaxWidth: 22,
            itemStyle: { color: BLUE, borderRadius: [0, 3, 3, 0] },
            label: { show: true, position: 'right', color: '#475467', formatter: '{c}%' },
            emphasis: { itemStyle: { color: BLUE_DARK } }
          }]
        };
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    },
    async loadWeekdayWeekend() {
      const panel = this.weekdayWeekend;
      this.setLoading(panel);
      try {
        const params = new URLSearchParams({
          target_type: panel.targetType,
          actor_scope: panel.actorScope
        });
        if (panel.start) params.append('start_at', panel.start);
        if (panel.end) params.append('end_at', panel.end);
        if (panel.targetName) params.append('name', panel.targetName);
        const data = await apiRequest(`/analytics/weekday-weekend?${params}`);
        const items = data.items || [];
        if (!items.length || ((data.weekday_total_views || 0) === 0 && (data.weekend_total_views || 0) === 0)) {
          this.setEmpty(panel);
          return;
        }
        panel.state = 'ready';
        panel.resolvedName = data.target_name || '';
        panel.resolvedType = data.target_type || panel.targetType;
        panel.matchedCount = data.matched_count ?? null;
        panel.weekdayDays = data.weekday_days ?? 0;
        panel.weekendDays = data.weekend_days ?? 0;
        panel.weekdayTotal = data.weekday_total_views ?? 0;
        panel.weekendTotal = data.weekend_total_views ?? 0;
        panel.weekdayDailyAvg = data.weekday_daily_avg ?? 0;
        panel.weekendDailyAvg = data.weekend_daily_avg ?? 0;
        panel.ratioLabel = panel.weekendDailyAvg > 0
          ? `${(panel.weekdayDailyAvg / panel.weekendDailyAvg).toFixed(2)}x`
          : '—';

        const rows = items.map((item) => ({
          ...item,
          hour_label: `${String(item.hour).padStart(2, '0')}:00`
        }));
        panel.rows = rows;
        panel.chartHeight = 420;
        panel.chartOption = {
          color: [BLUE, AMBER],
          grid: { top: 44, right: 36, bottom: 52, left: 58 },
          tooltip: {
            trigger: 'axis',
            formatter: (params) => {
              const row = rows[params[0].dataIndex];
              return `${row.hour_label}<br>`
                + `工作日日均：${row.weekday_avg}（总 ${row.weekday_views}）<br>`
                + `周末日均：${row.weekend_avg}（总 ${row.weekend_views}）`;
            }
          },
          legend: { top: 6, right: 24, textStyle: { color: '#475467' } },
          xAxis: {
            type: 'category',
            data: rows.map((row) => row.hour_label),
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          yAxis: {
            type: 'value',
            name: '日均访问次数',
            nameTextStyle: { color: '#667085' },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } },
            splitLine: { lineStyle: { color: GRID_LINE } }
          },
          series: [
            {
              name: '工作日日均',
              type: 'line',
              smooth: true,
              symbolSize: 6,
              data: rows.map((row) => row.weekday_avg),
              itemStyle: { color: BLUE },
              lineStyle: { color: BLUE, width: 2.2 },
              areaStyle: { color: 'rgba(31, 111, 196, 0.08)' }
            },
            {
              name: '周末日均',
              type: 'line',
              smooth: true,
              symbolSize: 6,
              data: rows.map((row) => row.weekend_avg),
              itemStyle: { color: AMBER },
              lineStyle: { color: AMBER, width: 2.2 },
              areaStyle: { color: 'rgba(230, 126, 34, 0.08)' }
            }
          ]
        };
      } catch (error) {
        this.setError(panel);
      } finally {
        panel.loading = false;
      }
    }
  }
};
</script>

<style scoped>
.analytics-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  align-self: flex-start;
  border-radius: var(--radius-sm);
  background: var(--ink-100);
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 12px;
}

.kpi-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 18px;
}

.kpi-label {
  font-size: 12px;
  color: var(--ink-500);
}

.kpi-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--ink-900);
  font-variant-numeric: tabular-nums;
}

.tab {
  height: 32px;
  padding: 0 15px;
  border: none;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--ink-600);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.tab.is-active {
  background: var(--white);
  color: var(--blue-700);
  box-shadow: var(--shadow-xs);
}

.panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.control-bar {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 18px;
}

.limit-input {
  width: 88px;
}

.name-input {
  width: 190px;
}

.spinner-light {
  border-color: rgba(255, 255, 255, 0.4);
  border-top-color: var(--white);
}

.notice-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  font-size: 13px;
  color: var(--ink-600);
  background: var(--blue-50);
  border-color: var(--blue-100);
}

.line-name-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.group-title {
  font-weight: 600;
  color: var(--ink-900);
}

.link-btn {
  padding: 0;
  border: none;
  background: transparent;
  color: var(--blue-700);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
}

.link-btn:hover {
  text-decoration: underline;
}

.sub-table {
  width: 100%;
  border-collapse: collapse;
  border: 1px solid var(--ink-200);
  border-left: 3px solid var(--blue-500);
  border-radius: var(--radius-xs);
  background: var(--white);
  font-size: 12.5px;
}

.sub-table th {
  padding: 7px 12px;
  text-align: left;
  font-size: 11px;
  font-weight: 600;
  color: var(--ink-500);
  background: var(--ink-50);
  border-bottom: 1px solid var(--ink-200);
}

.sub-table td {
  padding: 8px 12px;
  color: var(--ink-700);
  border-bottom: 1px solid var(--ink-100);
}

.sub-table tr:last-child td {
  border-bottom: none;
}

.sub-table .num-col {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
</style>
