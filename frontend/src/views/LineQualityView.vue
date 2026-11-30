<template>
  <div class="line-quality-view">
    <div class="page-head">
      <div>
        <h1 class="page-title">线网质量</h1>
        <p class="page-subtitle">评估公交线网绕行效率、站距分布、分时段运力覆盖及供给属性结构</p>
      </div>

      <div class="head-filter card">
        <label class="field inline-field">
          <span class="field-label">线路类型</span>
          <select v-model="selectedType" class="select" @change="onTypeChange">
            <option value="">全部类型</option>
            <option v-for="t in availableTypes" :key="t" :value="t">{{ t }}</option>
          </select>
        </label>
        <button class="btn btn-secondary" :disabled="globalLoading" @click="loadAll">
          <AppIcon name="refresh" :size="15" />
          刷新
        </button>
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

    <!-- 非直线系数 -->
    <section v-show="activeTab === 'detour'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">排序方式</span>
          <select v-model="detour.order" class="select">
            <option value="desc">绕行最高（降序）</option>
            <option value="asc">绕行最低（升序）</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">展示数量</span>
          <input v-model.number="detour.limit" class="input limit-input" type="number" min="5" max="100" />
        </label>
        <button class="btn btn-primary" :disabled="detour.loading" @click="loadDetour">
          <span v-if="detour.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div v-if="detour.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">平均非直线系数</span>
          <strong class="kpi-value">{{ detour.kpi.avgRatio }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">绕行偏高 (&gt; 1.4)</span>
          <strong class="kpi-value">{{ detour.kpi.highDetour }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">有效计算 / 筛选总数</span>
          <strong class="kpi-value">{{ detour.kpi.validRatio }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">已排除环线 / 短直距</span>
          <strong class="kpi-value">{{ detour.kpi.excluded }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="detour.state"
        :message="detour.message"
        :view="detour.view"
        @update:view="detour.view = $event"
      >
        <template #chart>
          <EChart v-if="detour.chartOption" :option="detour.chartOption" :height="detour.chartHeight" />
        </template>
        <template #table>
          <DataTable
            v-if="detour.rows.length"
            expandable
            row-key="group_key"
            :can-expand="canExpandGroup"
            :columns="detourColumns"
            :rows="detour.rows"
          >
            <template #cell-line_name="{ row }">
              <span class="line-name-cell">
                <button
                  v-if="row.direction_count === 1"
                  class="link-btn"
                  type="button"
                  @click.stop="openLine(row.directions[0].line_id)"
                >
                  {{ row.line_name }}
                </button>
                <template v-else>
                  <strong class="group-title">{{ row.line_name }}</strong>
                  <span class="badge badge-blue">{{ row.direction_count }} 个方向</span>
                </template>
              </span>
            </template>

            <template #expanded="{ row }">
              <table class="sub-table">
                <thead>
                  <tr>
                    <th>运行方向</th>
                    <th class="num-col">全程里程 (km)</th>
                    <th class="num-col">直线距离 (km)</th>
                    <th class="num-col">非直线系数</th>
                    <th class="num-col">站点数</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="dir in row.directions" :key="dir.line_id">
                    <td>
                      <button class="link-btn" type="button" @click.stop="openLine(dir.line_id)">
                        {{ formatDirectionLabel(dir) }}
                      </button>
                    </td>
                    <td class="num-col">{{ dir.distance_km }}</td>
                    <td class="num-col">{{ dir.straight_distance_km != null ? dir.straight_distance_km : '—' }}</td>
                    <td class="num-col">
                      {{ dir.non_linear_ratio != null ? dir.non_linear_ratio.toFixed(2) : (dir.loop_flag ? '环线不计' : '—') }}
                    </td>
                    <td class="num-col">{{ dir.stop_count }}</td>
                  </tr>
                </tbody>
              </table>
            </template>
          </DataTable>
        </template>
      </ResultPanel>
    </section>

    <!-- 平均站距 -->
    <section v-show="activeTab === 'spacing'" class="panel">
      <div class="control-bar card">
        <label class="field">
          <span class="field-label">排序方式</span>
          <select v-model="spacing.order" class="select">
            <option value="desc">站距最疏（降序）</option>
            <option value="asc">站距最密（升序）</option>
          </select>
        </label>
        <label class="field">
          <span class="field-label">展示数量</span>
          <input v-model.number="spacing.limit" class="input limit-input" type="number" min="5" max="100" />
        </label>
        <button class="btn btn-primary" :disabled="spacing.loading" @click="loadSpacing">
          <span v-if="spacing.loading" class="spinner spinner-light" />
          查询
        </button>
      </div>

      <div v-if="spacing.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">整体平均站距</span>
          <strong class="kpi-value">{{ spacing.kpi.avgSpacing }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">有效计算线路</span>
          <strong class="kpi-value">{{ spacing.kpi.validCount }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">当前榜单最大平均站距</span>
          <strong class="kpi-value">{{ spacing.kpi.maxAvg }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">当前榜单最小平均站距</span>
          <strong class="kpi-value">{{ spacing.kpi.minAvg }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="spacing.state"
        :message="spacing.message"
        :view="spacing.view"
        @update:view="spacing.view = $event"
      >
        <template #chart>
          <EChart v-if="spacing.chartOption" :option="spacing.chartOption" :height="spacing.chartHeight" />
        </template>
        <template #table>
          <DataTable
            v-if="spacing.rows.length"
            expandable
            row-key="group_key"
            :can-expand="canExpandGroup"
            :columns="spacingColumns"
            :rows="spacing.rows"
          >
            <template #cell-line_name="{ row }">
              <span class="line-name-cell">
                <button
                  v-if="row.direction_count === 1"
                  class="link-btn"
                  type="button"
                  @click.stop="openLine(row.directions[0].line_id)"
                >
                  {{ row.line_name }}
                </button>
                <template v-else>
                  <strong class="group-title">{{ row.line_name }}</strong>
                  <span class="badge badge-blue">{{ row.direction_count }} 个方向</span>
                </template>
              </span>
            </template>

            <template #expanded="{ row }">
              <table class="sub-table">
                <thead>
                  <tr>
                    <th>运行方向</th>
                    <th class="num-col">站点数</th>
                    <th class="num-col">全程里程 (km)</th>
                    <th class="num-col">平均站距 (m)</th>
                    <th class="num-col">最小相邻 (m)</th>
                    <th class="num-col">最大相邻 (m)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="dir in row.directions" :key="dir.line_id">
                    <td>
                      <button class="link-btn" type="button" @click.stop="openLine(dir.line_id)">
                        {{ formatDirectionLabel(dir) }}
                      </button>
                    </td>
                    <td class="num-col">{{ dir.stop_count }}</td>
                    <td class="num-col">{{ dir.distance_km }}</td>
                    <td class="num-col">{{ dir.avg_stop_spacing_m != null ? Math.round(dir.avg_stop_spacing_m) : '—' }}</td>
                    <td class="num-col">{{ dir.min_stop_spacing_m != null ? Math.round(dir.min_stop_spacing_m) : '—' }}</td>
                    <td class="num-col">{{ dir.max_stop_spacing_m != null ? Math.round(dir.max_stop_spacing_m) : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </template>
          </DataTable>
        </template>
      </ResultPanel>
    </section>

    <!-- 分时段运营覆盖 -->
    <section v-show="activeTab === 'coverage'" class="panel">
      <div v-if="coverage.notice" class="notice-bar card">
        <AppIcon name="info" :size="16" />
        <span>{{ coverage.notice }}</span>
      </div>

      <div v-if="coverage.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">峰值运营时段</span>
          <strong class="kpi-value">{{ coverage.kpi.peakHour }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">峰值运营线路</span>
          <strong class="kpi-value">{{ coverage.kpi.peakLines }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">夜间 (22:00-04:59) 覆线</span>
          <strong class="kpi-value">{{ coverage.kpi.nightLines }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">首末班完整率</span>
          <strong class="kpi-value">{{ coverage.kpi.completeness }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="coverage.state"
        :message="coverage.message"
        :view="coverage.view"
        @update:view="coverage.view = $event"
      >
        <template #chart>
          <EChart v-if="coverage.chartOption" :option="coverage.chartOption" :height="420" />
        </template>
        <template #table>
          <DataTable v-if="coverage.rows.length" :columns="coverageColumns" :rows="coverage.rows" />
        </template>
      </ResultPanel>
    </section>

    <!-- 基础属性分布 -->
    <section v-show="activeTab === 'attributes'" class="panel">
      <div v-if="attributes.state === 'ready'" class="kpi-strip">
        <div class="kpi-card card">
          <span class="kpi-label">筛选范围线路总数</span>
          <strong class="kpi-value">{{ attributes.kpi.totalLines }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">分段计价线路</span>
          <strong class="kpi-value">{{ attributes.kpi.tieredFare }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">环线占比</span>
          <strong class="kpi-value">{{ attributes.kpi.loopInfo }}</strong>
        </div>
        <div class="kpi-card card">
          <span class="kpi-label">主力运营公司</span>
          <strong class="kpi-value kpi-value-sm">{{ attributes.kpi.topCompany }}</strong>
        </div>
      </div>

      <ResultPanel
        :state="attributes.state"
        :message="attributes.message"
        :view="attributes.view"
        @update:view="attributes.view = $event"
      >
        <template #chart>
          <div class="attr-grid">
            <div class="attr-card">
              <h3 class="attr-title">线路类型分布</h3>
              <EChart v-if="attributes.charts.byType" :option="attributes.charts.byType" :height="280" />
            </div>
            <div class="attr-card">
              <h3 class="attr-title">票价结构分布</h3>
              <EChart v-if="attributes.charts.byFare" :option="attributes.charts.byFare" :height="280" />
            </div>
            <div class="attr-card">
              <h3 class="attr-title">全程里程区间</h3>
              <EChart v-if="attributes.charts.byDistance" :option="attributes.charts.byDistance" :height="300" />
            </div>
            <div class="attr-card">
              <h3 class="attr-title">运营公司 Top 10</h3>
              <EChart v-if="attributes.charts.byCompany" :option="attributes.charts.byCompany" :height="300" />
            </div>
          </div>
        </template>
        <template #table>
          <div class="attr-table-toolbar">
            <label class="field inline-field">
              <span class="field-label">统计维度</span>
              <select v-model="attributes.dimension" class="select">
                <option value="by_company">运营公司</option>
                <option value="by_fare_mode">票价结构</option>
                <option value="by_distance_bucket">全程里程区间</option>
                <option value="by_type">线路类型</option>
                <option value="by_loop_flag">是否环线</option>
              </select>
            </label>
          </div>
          <DataTable
            v-if="attributeTableRows.length"
            :columns="attributeColumns"
            :rows="attributeTableRows"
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
import DataTable from '../components/DataTable.vue';
import EChart from '../components/EChart.vue';
import LineDetailModal from '../components/LineDetailModal.vue';
import ResultPanel from '../components/ResultPanel.vue';
import StopDetailModal from '../components/StopDetailModal.vue';
import { apiRequest } from '../api/client';
import { formatDirectionLabel } from '../utils/lineGroups';

const BLUE = '#1f6fc4';
const BLUE_DARK = '#175a9f';
const GREEN = '#0e9f6e';
const AMBER = '#e67e22';
const RED = '#dc2626';
const GRID_LINE = '#eef1f5';
const PIE_COLORS = ['#1f6fc4', '#0e9f6e', '#e67e22', '#7c3aed', '#0891b2', '#64748b'];

export default {
  name: 'LineQualityView',
  components: {
    AppIcon,
    DataTable,
    EChart,
    LineDetailModal,
    ResultPanel,
    StopDetailModal
  },
  data() {
    return {
      activeTab: 'detour',
      selectedType: '普通公交',
      availableTypes: ['普通公交'],
      globalLoading: false,
      stopModal: { visible: false, id: null },
      lineModal: { visible: false, id: null },
      detour: {
        loading: false,
        state: 'idle',
        message: '正在加载…',
        view: 'chart',
        order: 'desc',
        limit: 20,
        rows: [],
        chartOption: null,
        chartHeight: 420,
        kpi: { avgRatio: '—', highDetour: '—', validRatio: '—', excluded: '—' }
      },
      spacing: {
        loading: false,
        state: 'idle',
        message: '正在加载…',
        view: 'chart',
        order: 'desc',
        limit: 20,
        rows: [],
        chartOption: null,
        chartHeight: 420,
        kpi: { avgSpacing: '—', validCount: '—', maxAvg: '—', minAvg: '—' }
      },
      coverage: {
        loading: false,
        state: 'idle',
        message: '正在加载…',
        view: 'chart',
        notice: '',
        rows: [],
        chartOption: null,
        kpi: { peakHour: '—', peakLines: '—', nightLines: '—', completeness: '—' }
      },
      attributes: {
        loading: false,
        state: 'idle',
        message: '正在加载…',
        view: 'chart',
        dimension: 'by_company',
        raw: null,
        charts: { byType: null, byFare: null, byDistance: null, byCompany: null },
        kpi: { totalLines: '—', tieredFare: '—', loopInfo: '—', topCompany: '—' }
      }
    };
  },
  computed: {
    tabs() {
      return [
        { key: 'detour', label: '非直线系数' },
        { key: 'spacing', label: '平均站距' },
        { key: 'coverage', label: '分时段运营覆盖' },
        { key: 'attributes', label: '基础属性分布' }
      ];
    },
    detourColumns() {
      return [
        { key: 'rank', label: '排名', width: '68px' },
        { key: 'line_name', label: '线路名称' },
        { key: 'avg_distance_km', label: '平均里程 (km)', align: 'right', mono: true },
        { key: 'avg_straight_distance_km', label: '平均直距 (km)', align: 'right', mono: true },
        { key: 'non_linear_ratio_label', label: '平均非直线系数', align: 'right', mono: true },
        { key: 'avg_stop_count', label: '平均站数', align: 'right', mono: true }
      ];
    },
    spacingColumns() {
      return [
        { key: 'rank', label: '排名', width: '68px' },
        { key: 'line_name', label: '线路名称' },
        { key: 'avg_stop_count', label: '平均站数', align: 'right', mono: true },
        { key: 'avg_distance_km', label: '平均里程 (km)', align: 'right', mono: true },
        { key: 'avg_spacing_label', label: '平均站距 (m)', align: 'right', mono: true },
        { key: 'min_spacing_label', label: '最小相邻 (m)', align: 'right', mono: true },
        { key: 'max_spacing_label', label: '最大相邻 (m)', align: 'right', mono: true }
      ];
    },
    coverageColumns() {
      return [
        { key: 'hour_label', label: '时段', mono: true },
        { key: 'operating_line_count', label: '运营线路数', align: 'right', mono: true },
        { key: 'operating_pct', label: '运营占比', align: 'right', mono: true },
        { key: 'covered_stop_count', label: '覆盖去重站点数', align: 'right', mono: true }
      ];
    },
    attributeColumns() {
      return [
        { key: 'label', label: '类别' },
        { key: 'count', label: '线路数', align: 'right', mono: true },
        { key: 'share_pct', label: '占比', align: 'right', mono: true }
      ];
    },
    attributeTableRows() {
      const raw = this.attributes.raw;
      if (!raw) return [];
      const list = raw[this.attributes.dimension] || [];
      return list.map((item) => ({
        ...item,
        share_pct: `${(item.share * 100).toFixed(1)}%`
      }));
    }
  },
  mounted() {
    this.loadAll();
  },
  methods: {
    formatDirectionLabel,
    canExpandGroup(row) {
      return Boolean(row && row.directions && row.directions.length > 1);
    },
    openLine(id) {
      this.lineModal = { visible: true, id };
    },
    openStop(id) {
      this.stopModal = { visible: true, id };
    },
    buildTypeParams(extra = {}) {
      const params = new URLSearchParams(extra);
      if (this.selectedType) params.set('amap_type', this.selectedType);
      return params;
    },
    async onTypeChange() {
      await this.loadAll();
    },
    async loadAll() {
      this.globalLoading = true;
      try {
        await Promise.all([
          this.loadDetour(),
          this.loadSpacing(),
          this.loadCoverage(),
          this.loadAttributes()
        ]);
        if (
          this.selectedType
          && this.availableTypes.length
          && !this.availableTypes.includes(this.selectedType)
        ) {
          this.selectedType = '';
          await Promise.all([
            this.loadDetour(),
            this.loadSpacing(),
            this.loadCoverage(),
            this.loadAttributes()
          ]);
        }
      } finally {
        this.globalLoading = false;
      }
    },
    async loadDetour() {
      const panel = this.detour;
      panel.loading = true;
      panel.state = 'loading';
      panel.message = '正在加载';
      try {
        const params = this.buildTypeParams({
          sort_by: 'non_linear_ratio',
          order: panel.order,
          limit: String(panel.limit || 20)
        });
        const data = await apiRequest(`/analytics/lines/quality?${params}`);
        const items = data.items || [];
        if (!items.length) {
          panel.state = 'empty';
          panel.message = '当前筛选下没有线路数据';
          panel.rows = [];
          panel.chartOption = null;
          return;
        }
        panel.kpi = {
          avgRatio: data.avg_non_linear_ratio != null ? data.avg_non_linear_ratio.toFixed(2) : '—',
          highDetour: `${data.high_detour_line_count} 条 (${(data.high_detour_share * 100).toFixed(1)}%)`,
          validRatio: `${data.valid_ratio_lines} / ${data.total_lines} 条 (${data.total_directions} 方向)`,
          excluded: `${data.excluded_loop_lines} 环线 / ${data.excluded_short_or_incomplete_lines} 其他`
        };
        panel.rows = items.map((item, idx) => {
          let ratioLabel = item.loop_flag ? '环线不计' : '—';
          if (item.non_linear_ratio != null) {
            ratioLabel = item.non_linear_ratio.toFixed(2);
            if (
              item.direction_count > 1
              && item.max_non_linear_ratio != null
              && item.max_non_linear_ratio !== item.non_linear_ratio
            ) {
              ratioLabel += ` (最高 ${item.max_non_linear_ratio.toFixed(2)})`;
            }
          }
          return {
            ...item,
            rank: idx + 1,
            avg_straight_distance_km: item.avg_straight_distance_km != null ? item.avg_straight_distance_km : '—',
            non_linear_ratio_label: ratioLabel
          };
        });

        const chartItems = items.filter((item) => item.non_linear_ratio != null);
        if (!chartItems.length) {
          panel.state = 'ready';
          panel.chartOption = null;
          return;
        }
        panel.state = 'ready';
        panel.chartHeight = Math.max(420, chartItems.length * 34 + 90);
        panel.chartOption = {
          grid: { top: 28, right: 76, bottom: 36, left: 24, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: (params) => {
              const row = chartItems[params[0].dataIndex];
              const maxLine = row.direction_count > 1 && row.max_non_linear_ratio != null
                ? `（最高方向 ${row.max_non_linear_ratio.toFixed(2)}）`
                : '';
              return `${row.line_name}（${row.direction_count} 个方向）<br>`
                + `平均非直线系数：<b>${row.non_linear_ratio.toFixed(2)}</b>${maxLine}<br>`
                + `平均里程：${row.avg_distance_km} km · 平均直距：${row.avg_straight_distance_km} km<br>`
                + `平均站数：${row.avg_stop_count}`;
            }
          },
          xAxis: {
            type: 'value',
            name: '非直线系数',
            nameTextStyle: { color: '#667085' },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } },
            splitLine: { lineStyle: { color: GRID_LINE } }
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: chartItems.map((item) => (
              item.direction_count > 1 ? `${item.line_name} (${item.direction_count}方向)` : item.line_name
            )),
            axisLabel: { width: 200, overflow: 'truncate', color: '#475467' },
            axisTick: { show: false },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          series: [{
            type: 'bar',
            barMaxWidth: 22,
            data: chartItems.map((item) => ({
              value: item.non_linear_ratio,
              itemStyle: {
                color: item.non_linear_ratio > 1.8
                  ? RED
                  : item.non_linear_ratio > 1.4
                    ? AMBER
                    : BLUE,
                borderRadius: [0, 3, 3, 0]
              }
            })),
            label: {
              show: true,
              position: 'right',
              color: '#475467',
              formatter: (p) => Number(p.value).toFixed(2)
            },
            markLine: {
              symbol: 'none',
              lineStyle: { type: 'dashed', color: AMBER, width: 1.5 },
              label: { formatter: '警戒线 1.4', position: 'insideEndTop', color: AMBER },
              data: [{ xAxis: 1.4 }]
            }
          }]
        };
      } catch (error) {
        panel.state = 'error';
        panel.message = '加载非直线系数失败';
      } finally {
        panel.loading = false;
      }
    },
    async loadSpacing() {
      const panel = this.spacing;
      panel.loading = true;
      panel.state = 'loading';
      panel.message = '正在加载';
      try {
        const params = this.buildTypeParams({
          sort_by: 'avg_stop_spacing_m',
          order: panel.order,
          limit: String(panel.limit || 20)
        });
        const data = await apiRequest(`/analytics/lines/quality?${params}`);
        const items = data.items || [];
        const chartItems = items.filter((item) => item.avg_stop_spacing_m != null);
        if (!chartItems.length) {
          panel.state = 'empty';
          panel.message = '当前筛选下没有可计算站距的线路';
          panel.rows = [];
          panel.chartOption = null;
          return;
        }
        const spacings = chartItems.map((item) => item.avg_stop_spacing_m);
        panel.kpi = {
          avgSpacing: data.avg_stop_spacing_m != null ? `${Math.round(data.avg_stop_spacing_m)} m` : '—',
          validCount: `${data.valid_spacing_lines} / ${data.total_lines} 条 (${data.total_directions} 方向)`,
          maxAvg: `${Math.round(Math.max(...spacings))} m`,
          minAvg: `${Math.round(Math.min(...spacings))} m`
        };
        panel.rows = items.map((item, idx) => ({
          ...item,
          rank: idx + 1,
          avg_spacing_label: item.avg_stop_spacing_m != null ? Math.round(item.avg_stop_spacing_m) : '—',
          min_spacing_label: item.min_stop_spacing_m != null ? Math.round(item.min_stop_spacing_m) : '—',
          max_spacing_label: item.max_stop_spacing_m != null ? Math.round(item.max_stop_spacing_m) : '—'
        }));
        panel.state = 'ready';
        panel.chartHeight = Math.max(420, chartItems.length * 34 + 90);
        panel.chartOption = {
          color: [BLUE],
          grid: { top: 24, right: 76, bottom: 36, left: 24, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: (params) => {
              const row = chartItems[params[0].dataIndex];
              return `${row.line_name}（${row.direction_count} 个方向）<br>`
                + `平均站距：<b>${Math.round(row.avg_stop_spacing_m)} m</b><br>`
                + `全方向最小 / 最大相邻：${Math.round(row.min_stop_spacing_m)} m / ${Math.round(row.max_stop_spacing_m)} m<br>`
                + `平均站数：${row.avg_stop_count} · 平均里程：${row.avg_distance_km} km`;
            }
          },
          xAxis: {
            type: 'value',
            name: '平均站距 (m)',
            nameTextStyle: { color: '#667085' },
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } },
            splitLine: { lineStyle: { color: GRID_LINE } }
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: chartItems.map((item) => (
              item.direction_count > 1 ? `${item.line_name} (${item.direction_count}方向)` : item.line_name
            )),
            axisLabel: { width: 200, overflow: 'truncate', color: '#475467' },
            axisTick: { show: false },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          series: [{
            type: 'bar',
            barMaxWidth: 22,
            data: chartItems.map((item) => Math.round(item.avg_stop_spacing_m)),
            itemStyle: { color: BLUE, borderRadius: [0, 3, 3, 0] },
            label: { show: true, position: 'right', color: '#475467', formatter: '{c} m' },
            emphasis: { itemStyle: { color: BLUE_DARK } }
          }]
        };
      } catch (error) {
        panel.state = 'error';
        panel.message = '加载平均站距失败';
      } finally {
        panel.loading = false;
      }
    },
    async loadCoverage() {
      const panel = this.coverage;
      panel.loading = true;
      panel.state = 'loading';
      panel.message = '正在加载';
      try {
        const params = this.buildTypeParams();
        const data = await apiRequest(`/analytics/lines/service-coverage?${params}`);
        panel.notice = `有效首末班样本：${data.valid_time_lines} / ${data.total_lines} 条物理线路`
          + `（共 ${data.total_directions} 个方向；缺失 ${data.missing_time_lines} 条未计入，跨午夜夜宵线 ${data.overnight_lines} 条）`;
        if (!data.valid_time_lines) {
          panel.state = 'empty';
          panel.message = '当前筛选下的线路均缺少首末班时间';
          panel.rows = [];
          panel.chartOption = null;
          return;
        }
        const pct = data.total_lines ? ((data.valid_time_lines / data.total_lines) * 100).toFixed(1) : '0.0';
        panel.kpi = {
          peakHour: data.peak_hour != null ? `${String(data.peak_hour).padStart(2, '0')}:00` : '—',
          peakLines: `${data.peak_line_count} 条`,
          nightLines: `${data.night_covered_lines} 条`,
          completeness: `${pct}%`
        };
        const items = data.items || [];
        panel.rows = items.map((item) => ({
          ...item,
          hour_label: `${String(item.hour).padStart(2, '0')}:00`,
          operating_pct: `${(item.operating_ratio * 100).toFixed(1)}%`
        }));
        panel.state = 'ready';
        panel.chartOption = {
          color: [BLUE, GREEN],
          grid: { top: 46, right: 64, bottom: 52, left: 58 },
          tooltip: {
            trigger: 'axis',
            formatter: (params) => {
              const row = panel.rows[params[0].dataIndex];
              return `${row.hour_label}<br>`
                + `运营线路：${row.operating_line_count} 条（占有效样本 ${row.operating_pct}）<br>`
                + `覆盖去重站点数：${row.covered_stop_count} 个`;
            }
          },
          legend: { top: 6, right: 24, textStyle: { color: '#475467' } },
          xAxis: {
            type: 'category',
            data: panel.rows.map((row) => row.hour_label),
            axisLabel: { color: '#667085' },
            axisLine: { lineStyle: { color: '#d0d5dd' } }
          },
          yAxis: [
            {
              type: 'value',
              minInterval: 1,
              name: '运营线路数',
              nameTextStyle: { color: '#667085' },
              axisLabel: { color: '#667085' },
              axisLine: { lineStyle: { color: '#d0d5dd' } },
              splitLine: { lineStyle: { color: GRID_LINE } }
            },
            {
              type: 'value',
              minInterval: 1,
              name: '覆盖站点数',
              nameTextStyle: { color: '#667085' },
              axisLabel: { color: '#667085' },
              axisLine: { lineStyle: { color: '#d0d5dd' } },
              splitLine: { show: false }
            }
          ],
          series: [
            {
              name: '运营中线路数',
              type: 'line',
              smooth: true,
              yAxisIndex: 0,
              data: panel.rows.map((row) => row.operating_line_count),
              lineStyle: { color: BLUE, width: 2.2 },
              areaStyle: { color: 'rgba(31, 111, 196, 0.1)' }
            },
            {
              name: '覆盖去重站点数',
              type: 'line',
              smooth: true,
              yAxisIndex: 1,
              data: panel.rows.map((row) => row.covered_stop_count),
              lineStyle: { color: GREEN, width: 2.2 }
            }
          ]
        };
      } catch (error) {
        panel.state = 'error';
        panel.message = '加载分时段运营覆盖失败';
      } finally {
        panel.loading = false;
      }
    },
    buildDonutOption(items) {
      return {
        color: PIE_COLORS,
        tooltip: {
          trigger: 'item',
          formatter: (p) => `${p.name}<br>线路数：${p.value} 条<br>占比：${p.percent}%`
        },
        legend: { bottom: 0, left: 'center', type: 'scroll', textStyle: { color: '#475467', fontSize: 11 } },
        series: [{
          type: 'pie',
          radius: ['40%', '66%'],
          center: ['50%', '43%'],
          itemStyle: { borderColor: '#fff', borderWidth: 2 },
          label: { formatter: '{b}: {c}', fontSize: 11, color: '#344054' },
          data: items.filter((item) => item.count > 0).map((item) => ({
            name: item.label,
            value: item.count
          }))
        }]
      };
    },
    buildVerticalBarOption(items) {
      return {
        color: [BLUE],
        grid: { top: 24, right: 20, bottom: 44, left: 44 },
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => {
            const item = items[params[0].dataIndex];
            return `${item.label}<br>线路数：${item.count} 条（${(item.share * 100).toFixed(1)}%）`;
          }
        },
        xAxis: {
          type: 'category',
          data: items.map((item) => item.label),
          axisLabel: { color: '#667085', fontSize: 11, interval: 0 },
          axisLine: { lineStyle: { color: '#d0d5dd' } }
        },
        yAxis: {
          type: 'value',
          minInterval: 1,
          axisLabel: { color: '#667085' },
          splitLine: { lineStyle: { color: GRID_LINE } }
        },
        series: [{
          type: 'bar',
          barMaxWidth: 32,
          data: items.map((item) => item.count),
          itemStyle: { color: BLUE, borderRadius: [3, 3, 0, 0] },
          label: { show: true, position: 'top', color: '#475467', fontSize: 11 }
        }]
      };
    },
    buildHorizontalBarOption(items) {
      return {
        color: [GREEN],
        grid: { top: 12, right: 48, bottom: 24, left: 16, containLabel: true },
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: (params) => {
            const item = items[params[0].dataIndex];
            return `${item.label}<br>线路数：${item.count} 条（${(item.share * 100).toFixed(1)}%）`;
          }
        },
        xAxis: {
          type: 'value',
          minInterval: 1,
          axisLabel: { color: '#667085' },
          splitLine: { lineStyle: { color: GRID_LINE } }
        },
        yAxis: {
          type: 'category',
          inverse: true,
          data: items.map((item) => item.label),
          axisLabel: { width: 130, overflow: 'truncate', color: '#475467', fontSize: 11 },
          axisTick: { show: false }
        },
        series: [{
          type: 'bar',
          barMaxWidth: 18,
          data: items.map((item) => item.count),
          itemStyle: { color: GREEN, borderRadius: [0, 3, 3, 0] },
          label: { show: true, position: 'right', color: '#475467', fontSize: 11 }
        }]
      };
    },
    async loadAttributes() {
      const panel = this.attributes;
      panel.loading = true;
      panel.state = 'loading';
      panel.message = '正在加载';
      try {
        const params = this.buildTypeParams();
        const data = await apiRequest(`/analytics/lines/attributes?${params}`);
        if (Array.isArray(data.available_types) && data.available_types.length) {
          this.availableTypes = data.available_types;
        }
        panel.raw = data;
        if (!data.total_lines) {
          panel.state = 'empty';
          panel.message = '当前筛选下没有线路数据';
          return;
        }
        const tiered = (data.by_fare_mode || []).find((i) => i.label === '分段计价');
        const loop = (data.by_loop_flag || []).find((i) => i.label === '环线');
        const namedCompany = (data.by_company || []).find(
          (i) => i.label !== '未标注' && i.label !== '其他公司'
        );
        panel.kpi = {
          totalLines: `${data.total_lines} 条 (${data.total_directions} 方向)`,
          tieredFare: tiered ? `${tiered.count} 条 (${(tiered.share * 100).toFixed(1)}%)` : '0 条',
          loopInfo: loop ? `${loop.count} 条 (${(loop.share * 100).toFixed(1)}%)` : '0 条',
          topCompany: namedCompany ? `${namedCompany.label} (${namedCompany.count})` : '—'
        };
        panel.charts = {
          byType: this.buildDonutOption(data.by_type || []),
          byFare: this.buildDonutOption(data.by_fare_mode || []),
          byDistance: this.buildVerticalBarOption(data.by_distance_bucket || []),
          byCompany: this.buildHorizontalBarOption(data.by_company || [])
        };
        panel.state = 'ready';
      } catch (error) {
        panel.state = 'error';
        panel.message = '加载基础属性分布失败';
      } finally {
        panel.loading = false;
      }
    }
  }
};
</script>

<style scoped>
.line-quality-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.head-filter {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 10px 14px;
}

.inline-field {
  min-width: 150px;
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
  font-size: 21px;
  font-weight: 600;
  color: var(--ink-900);
  font-variant-numeric: tabular-nums;
}

.kpi-value-sm {
  font-size: 15px;
  line-height: 1.4;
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

.attr-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
  gap: 16px;
}

.attr-card {
  padding: 14px 16px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-md);
  background: var(--ink-50);
}

.attr-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-800);
}

.attr-table-toolbar {
  display: flex;
  justify-content: flex-start;
  margin-bottom: 12px;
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

.line-name-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.group-title {
  font-weight: 600;
  color: var(--ink-900);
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

.spinner-light {
  border-color: rgba(255, 255, 255, 0.4);
  border-top-color: var(--white);
}
</style>
