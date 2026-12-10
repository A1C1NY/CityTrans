<template>
  <div class="trip-view">
    <div class="page-head">
      <div>
        <h1 class="page-title">出行助手</h1>
        <p class="page-subtitle">查询周边步行半径内的公交站点与线路覆盖，辅助日常出行决策</p>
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

    <!-- 周边半径站点查询 -->
    <div v-show="activeTab === 'nearby'" class="nearby-layout">
      <section class="left-col card">
        <div class="control-section">
          <div class="anchor-row">
            <div class="search-input-wrap">
              <AppIcon name="search" :size="16" class="search-input-icon" />
              <input
                v-model.trim="stopQuery"
                class="input search-input"
                type="text"
                placeholder="输入站点名定心，或直接点击右侧地图"
                @keyup.enter="searchAnchorStop"
              />
            </div>
            <button
              class="btn btn-secondary"
              type="button"
              :disabled="searchingAnchor"
              @click="searchAnchorStop"
            >
              <span v-if="searchingAnchor" class="spinner" />
              定位站点
            </button>
          </div>

          <div v-if="anchorCandidates.length > 1" class="candidate-list">
            <span class="candidate-label">选择定心站点：</span>
            <button
              v-for="cand in anchorCandidates"
              :key="cand.id"
              class="candidate-pill"
              type="button"
              @click="selectAnchorStop(cand)"
            >
              {{ cand.stop_name }}
            </button>
          </div>

          <div class="radius-bar">
            <span class="field-label">覆盖半径</span>
            <div class="radius-pills">
              <button
                v-for="r in radiusOptions"
                :key="r"
                class="radius-pill"
                :class="{ 'is-active': radiusM === r }"
                type="button"
                @click="setRadius(r)"
              >
                {{ r >= 1000 ? `${r / 1000} km` : `${r} m` }}
              </button>
            </div>
            <label class="city-wrap">
              <span class="field-label">城市</span>
              <input v-model.trim="cityCode" class="input city-input" type="text" placeholder="021" />
            </label>
          </div>

          <div class="center-meta">
            <span class="center-badge">
              <AppIcon name="pin" :size="13" />
              <strong>{{ centerLabel }}</strong>
            </span>
            <span class="coord-text">
              WGS84: {{ centerCoords[0].toFixed(5) }}, {{ centerCoords[1].toFixed(5) }}
            </span>
            <button class="btn btn-primary btn-sm" type="button" :disabled="loading" @click="fetchNearby">
              <span v-if="loading" class="spinner spinner-light" />
              查询周边
            </button>
          </div>
        </div>

        <div v-if="queried && !loading" class="summary-strip">
          <div class="summary-cell">
            <span class="summary-label">圈内站点</span>
            <strong class="summary-value">{{ totalStops }} 个</strong>
          </div>
          <div class="summary-cell">
            <span class="summary-label">覆盖去重线路</span>
            <strong class="summary-value">{{ distinctLineCount }} 条</strong>
          </div>
          <div class="summary-cell">
            <span class="summary-label">查询半径</span>
            <strong class="summary-value">{{ radiusM }} m</strong>
          </div>
        </div>

        <div class="result-body scroll-area">
          <div v-if="loading" class="loading-row">
            <span class="spinner" />
            正在检索周边站点…
          </div>

          <div v-else-if="!nearbyItems.length" class="empty-state">
            <AppIcon name="info" :size="26" />
            <strong>该范围内暂无已入库站点</strong>
            <span>可尝试调大半径、点击地图其他区域，或先在「站点搜索」补全该区域数据</span>
          </div>

          <ul v-else class="nearby-list">
            <li
              v-for="item in nearbyItems"
              :key="item.stop.id"
              class="nearby-item"
              @click="openStop(item.stop.id)"
            >
              <div class="nearby-head">
                <span class="nearby-name">{{ item.stop.stop_name }}</span>
                <span class="distance-badge">{{ formatDistance(item.distance_m) }}</span>
              </div>
              <p class="nearby-meta">
                <span>经纬 {{ item.stop.longitude }}, {{ item.stop.latitude }}</span>
                <span>·</span>
                <span>途经 {{ item.physical_line_count }} 条线路</span>
              </p>
              <div v-if="groupedStopLines(item.lines).length" class="line-chips">
                <button
                  v-for="lineGroup in groupedStopLines(item.lines)"
                  :key="lineGroup.key"
                  class="line-chip"
                  type="button"
                  @click.stop="openLine(lineGroup.repId)"
                >
                  {{ lineGroup.label }}
                </button>
              </div>
              <div class="nearby-actions">
                <button
                  class="mini-action-btn"
                  type="button"
                  @click.stop="useAsOrigin(item.stop)"
                >
                  设为起点
                </button>
                <button
                  class="mini-action-btn"
                  type="button"
                  @click.stop="useAsDestination(item.stop)"
                >
                  设为终点
                </button>
              </div>
            </li>
          </ul>
        </div>
      </section>

      <section class="map-panel card">
        <MapCanvas ref="mapCanvas" :center="centerCoords" :zoom="15" @ready="onMapReady" />
        <div class="map-tip">
          <AppIcon name="info" :size="14" />
          <span>点击地图任意位置重新定心；点击蓝色站点圆点查看详情</span>
        </div>
      </section>
    </div>

    <!-- 直达与换乘规划 -->
    <div v-show="activeTab === 'planner'" class="nearby-layout">
      <section class="left-col card">
        <div class="control-section">
          <div class="planner-inputs">
            <div class="planner-field-stack">
              <div class="planner-input-row">
                <span class="dot dot-origin" />
                <input
                  v-model.trim="planner.originQuery"
                  class="input"
                  type="text"
                  placeholder="输入起点站名，如：人民广场"
                  @input="planner.originStopId = null"
                  @keyup.enter="planTrip"
                />
              </div>
              <div class="planner-input-row">
                <span class="dot dot-dest" />
                <input
                  v-model.trim="planner.destinationQuery"
                  class="input"
                  type="text"
                  placeholder="输入终点站名，如：徐家汇"
                  @input="planner.destinationStopId = null"
                  @keyup.enter="planTrip"
                />
              </div>
            </div>
            <button
              class="swap-btn"
              type="button"
              title="互换起终点"
              @click="swapTerminals"
            >
              ⇅
            </button>
          </div>

          <div class="planner-options">
            <label class="option-field">
              <span class="field-label">排序</span>
              <select v-model="planner.sortBy" class="select option-select" @change="replanIfSearched">
                <option value="recommended">综合推荐</option>
                <option value="min_transfers">最少换乘</option>
                <option value="min_stops">最少站数</option>
              </select>
            </label>
            <label class="option-field">
              <span class="field-label">换乘步行</span>
              <select v-model.number="planner.maxWalkM" class="select option-select" @change="replanIfSearched">
                <option :value="0">仅同站/同名</option>
                <option :value="250">250 m 内</option>
                <option :value="500">500 m 内</option>
              </select>
            </label>
            <label class="city-wrap">
              <span class="field-label">城市</span>
              <input v-model.trim="planner.cityCode" class="input city-input" type="text" placeholder="021" />
            </label>
            <button
              class="btn btn-primary btn-sm"
              type="button"
              :disabled="planner.loading"
              @click="planTrip"
            >
              <span v-if="planner.loading" class="spinner spinner-light" />
              查询方案
            </button>
          </div>

          <p class="planner-hint">
            基于本地已入库线网规划（支持同站、同名多站台与步行换乘）；若线路缺失可先在「站点搜索」补全。
          </p>
        </div>

        <div v-if="planner.searched && !planner.loading && planner.plans.length" class="summary-strip">
          <div class="summary-cell">
            <span class="summary-label">可选方案</span>
            <strong class="summary-value">{{ planner.totalPlans }} 条</strong>
          </div>
          <div class="summary-cell">
            <span class="summary-label">匹配起点站</span>
            <strong class="summary-value">{{ planner.matchedOriginCount }} 个</strong>
          </div>
          <div class="summary-cell">
            <span class="summary-label">匹配终点站</span>
            <strong class="summary-value">{{ planner.matchedDestCount }} 个</strong>
          </div>
        </div>

        <div class="result-body scroll-area">
          <div v-if="planner.loading" class="loading-row">
            <span class="spinner" />
            正在规划直达与换乘方案…
          </div>

          <div v-else-if="!planner.searched" class="empty-state">
            <AppIcon name="route" :size="26" />
            <strong>输入起终点开始规划</strong>
            <span>也可在「周边半径站点」中点击任意站点直接设为起点或终点</span>
          </div>

          <div v-else-if="!planner.plans.length" class="empty-state">
            <AppIcon name="info" :size="26" />
            <strong>暂未找到直达或 1 次换乘方案</strong>
            <span>
              本地匹配起点 {{ planner.matchedOriginCount }} 站、终点 {{ planner.matchedDestCount }} 站；
              可尝试调大换乘步行距离，或前往「站点搜索」补全两地途经线路
            </span>
          </div>

          <ul v-else class="plan-list">
            <li
              v-for="plan in planner.plans"
              :key="plan.plan_id"
              class="plan-card"
              :class="{ 'is-selected': planner.selectedPlanId === plan.plan_id }"
              @click="selectPlan(plan)"
            >
              <div class="plan-head">
                <div class="plan-badges">
                  <span
                    class="plan-type-badge"
                    :class="plan.transfer_count === 0 ? 'is-direct' : 'is-transfer'"
                  >
                    {{ plan.transfer_count === 0 ? '直达' : '换乘 1 次' }}
                  </span>
                  <span class="plan-stat">共 {{ plan.total_ride_stops }} 站</span>
                  <span v-if="plan.total_walk_m > 0" class="plan-stat">
                    · 步行 {{ Math.round(plan.total_walk_m) }} m
                  </span>
                  <span v-if="plan.estimated_fare != null" class="plan-stat">
                    · ¥{{ plan.estimated_fare }}
                  </span>
                </div>
                <span v-if="!plan.all_operating" class="closed-tag">含当前停运时段</span>
              </div>

              <div class="plan-segments">
                <div class="segment-row">
                  <button
                    class="seg-line-pill"
                    type="button"
                    :style="segmentPillStyle(plan, 0)"
                    :title="plan.segments[0].amap_name"
                    @click.stop="openLine(plan.segments[0].line_id)"
                  >
                    {{ plan.segments[0].line_name }}
                  </button>
                  <span class="seg-stops">
                    {{ plan.segments[0].board_stop.stop_name }} → {{ plan.segments[0].alight_stop.stop_name }}
                  </span>
                  <span class="seg-count">{{ plan.segments[0].ride_stop_count }} 站</span>
                </div>

                <div v-if="plan.transfer" class="transfer-row">
                  <span class="transfer-dot" />
                  <span>{{ formatTransferText(plan.transfer) }}</span>
                </div>

                <div v-if="plan.segments.length > 1" class="segment-row">
                  <button
                    class="seg-line-pill"
                    type="button"
                    :style="segmentPillStyle(plan, 1)"
                    :title="plan.segments[1].amap_name"
                    @click.stop="openLine(plan.segments[1].line_id)"
                  >
                    {{ plan.segments[1].line_name }}
                  </button>
                  <span class="seg-stops">
                    {{ plan.segments[1].board_stop.stop_name }} → {{ plan.segments[1].alight_stop.stop_name }}
                  </span>
                  <span class="seg-count">{{ plan.segments[1].ride_stop_count }} 站</span>
                </div>
              </div>
            </li>
          </ul>
        </div>
      </section>

      <section class="map-panel card">
        <MapCanvas ref="plannerMapCanvas" :center="centerCoords" :zoom="12" @ready="onPlannerMapReady" />
        <div v-if="selectedPlan" class="map-legend">
          <span
            v-for="(seg, idx) in selectedPlan.segments"
            :key="`${selectedPlan.plan_id}-legend-${idx}`"
            class="legend-item"
          >
            <i class="legend-line" :style="{ background: selectedSegmentColor(idx) }" />
            第 {{ idx + 1 }} 段 · {{ seg.line_name }}
          </span>
          <span v-if="selectedPlan.transfer && !selectedPlan.transfer.same_stop" class="legend-item">
            <i class="legend-line walk" />换乘步行
          </span>
        </div>
      </section>
    </div>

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
import LineDetailModal from '../components/LineDetailModal.vue';
import MapCanvas from '../components/MapCanvas.vue';
import StopDetailModal from '../components/StopDetailModal.vue';
import { apiRequest } from '../api/client';
import { stopToLngLat } from '../geo/coords';
import { DEFAULT_CENTER } from '../map/base';
import { canonicalLineName } from '../utils/lineGroups';
import { notify } from '../stores/toast';

const DEFAULT_SEGMENT_COLORS = ['#1f6fc4', '#0e9f6e'];
const FALLBACK_COLOR_CANDIDATES = ['#1f6fc4', '#0e9f6e', '#7c3aed', '#d97706'];

function normalizeHexColor(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  const prefixed = s.startsWith('#') ? s : `#${s}`;
  if (/^#[0-9a-fA-F]{3}$/.test(prefixed)) {
    const [, r, g, b] = prefixed;
    return `#${r}${r}${g}${g}${b}${b}`.toUpperCase();
  }
  if (/^#[0-9a-fA-F]{6}$/.test(prefixed) || /^#[0-9a-fA-F]{8}$/.test(prefixed)) {
    return prefixed.slice(0, 7).toUpperCase();
  }
  return null;
}

function parseHexRgb(hex) {
  const norm = normalizeHexColor(hex);
  if (!norm) return null;
  return [
    parseInt(norm.slice(1, 3), 16),
    parseInt(norm.slice(3, 5), 16),
    parseInt(norm.slice(5, 7), 16)
  ];
}

function colorDistance(hexA, hexB) {
  const a = parseHexRgb(hexA);
  const b = parseHexRgb(hexB);
  if (!a || !b) return Infinity;
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

function isLightColor(hex) {
  const rgb = parseHexRgb(hex);
  if (!rgb) return false;
  const luminance = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
  return luminance > 0.62;
}

function resolvePlanSegmentColors(segments) {
  const list = segments || [];
  const explicit = list.map((seg) => normalizeHexColor(seg && seg.ui_color));
  if (explicit.every((c) => !c)) {
    return list.map((_, idx) => DEFAULT_SEGMENT_COLORS[idx] || DEFAULT_SEGMENT_COLORS[0]);
  }
  const explicitSet = explicit.filter(Boolean);
  return explicit.map((color, idx) => {
    if (color) return color;
    const preferred = DEFAULT_SEGMENT_COLORS[idx] || DEFAULT_SEGMENT_COLORS[0];
    const collides = explicitSet.some((other) => colorDistance(preferred, other) < 90);
    if (!collides) return preferred;
    const alt = FALLBACK_COLOR_CANDIDATES.find(
      (cand) => explicitSet.every((other) => colorDistance(cand, other) >= 90)
    );
    return alt || preferred;
  });
}

function buildCircleRing(lng, lat, radiusMeters, steps = 64) {
  const earthRadius = 6371008.8;
  const latRad = (lat * Math.PI) / 180;
  const dLat = (radiusMeters / earthRadius) * (180 / Math.PI);
  const dLng = dLat / Math.max(0.1, Math.cos(latRad));
  const ring = [];
  for (let i = 0; i <= steps; i += 1) {
    const angle = (i / steps) * 2 * Math.PI;
    ring.push([lng + dLng * Math.cos(angle), lat + dLat * Math.sin(angle)]);
  }
  return ring;
}

export default {
  name: 'TripAssistantView',
  components: {
    AppIcon,
    LineDetailModal,
    MapCanvas,
    StopDetailModal
  },
  data() {
    return {
      activeTab: 'nearby',
      stopQuery: '',
      searchingAnchor: false,
      anchorCandidates: [],
      cityCode: '021',
      radiusM: 500,
      radiusOptions: [300, 500, 800, 1000, 1500],
      centerCoords: [...DEFAULT_CENTER],
      centerCoordSystem: 'WGS84',
      centerLabel: '人民广场周边（点击地图可重选）',
      loading: false,
      queried: false,
      nearbyItems: [],
      totalStops: 0,
      distinctLineCount: 0,
      renderedWgsCenter: [...DEFAULT_CENTER],
      map: null,
      plannerMap: null,
      planner: {
        originQuery: '',
        destinationQuery: '',
        originStopId: null,
        destinationStopId: null,
        cityCode: '021',
        sortBy: 'recommended',
        maxWalkM: 250,
        loading: false,
        searched: false,
        totalPlans: 0,
        matchedOriginCount: 0,
        matchedDestCount: 0,
        plans: [],
        selectedPlanId: null
      },
      stopModal: { visible: false, id: null },
      lineModal: { visible: false, id: null }
    };
  },
  computed: {
    tabs() {
      return [
        { key: 'nearby', label: '周边半径站点' },
        { key: 'planner', label: '直达与换乘规划' }
      ];
    },
    selectedPlan() {
      if (!this.planner.plans.length) return null;
      return (
        this.planner.plans.find((p) => p.plan_id === this.planner.selectedPlanId)
        || this.planner.plans[0]
      );
    }
  },
  watch: {
    activeTab(value) {
      this.$nextTick(() => {
        if (value === 'nearby' && this.map) {
          this.map.resize();
        } else if (value === 'planner' && this.plannerMap) {
          this.plannerMap.resize();
          this.renderPlannerMap();
        }
      });
    }
  },
  mounted() {
    this.fetchNearby();
  },
  methods: {
    formatDistance(meters) {
      if (meters == null) return '—';
      const val = Math.round(Number(meters));
      return val >= 1000 ? `${(val / 1000).toFixed(2)} km` : `${val} m`;
    },
    groupedStopLines(lines) {
      const seen = new Map();
      for (const line of lines || []) {
        const label = canonicalLineName(line.line_name || line.amap_name || '') || line.line_name;
        if (!seen.has(label)) {
          seen.set(label, { key: label, label, repId: line.id });
        }
      }
      return Array.from(seen.values());
    },
    async searchAnchorStop() {
      if (!this.stopQuery) {
        notify('请输入要定位的站点名称', 'error');
        return;
      }
      this.searchingAnchor = true;
      this.anchorCandidates = [];
      try {
        const params = new URLSearchParams({ q: this.stopQuery, limit: 8 });
        if (this.cityCode) params.set('city_code', this.cityCode);
        const data = await apiRequest(`/stops/search?${params}`);
        const items = data.items || [];
        if (!items.length) {
          notify('未找到匹配站点', 'info');
          return;
        }
        if (items.length === 1) {
          this.selectAnchorStop(items[0]);
        } else {
          this.anchorCandidates = items;
          this.selectAnchorStop(items[0]);
        }
      } catch (error) {
        /* 已提示 */
      } finally {
        this.searchingAnchor = false;
      }
    },
    selectAnchorStop(stop) {
      this.centerCoords = [parseFloat(stop.longitude), parseFloat(stop.latitude)];
      this.centerCoordSystem = 'GCJ02';
      this.centerLabel = stop.stop_name;
      this.fetchNearby();
    },
    setRadius(radius) {
      this.radiusM = radius;
      this.fetchNearby();
    },
    async fetchNearby() {
      this.loading = true;
      this.queried = true;
      try {
        const params = new URLSearchParams({
          longitude: String(this.centerCoords[0]),
          latitude: String(this.centerCoords[1]),
          radius_m: String(this.radiusM),
          coordinate_system: this.centerCoordSystem,
          limit: '40'
        });
        if (this.cityCode) params.set('city_code', this.cityCode);

        const data = await apiRequest(`/stops/nearby?${params}`);
        this.nearbyItems = data.items || [];
        this.totalStops = data.total_stops ?? this.nearbyItems.length;
        this.distinctLineCount = data.distinct_line_count ?? 0;
        if (Array.isArray(data.center_wgs84) && data.center_wgs84.length === 2) {
          this.renderedWgsCenter = data.center_wgs84;
        }
        this.renderMap();
      } catch (error) {
        this.nearbyItems = [];
        this.totalStops = 0;
        this.distinctLineCount = 0;
      } finally {
        this.loading = false;
      }
    },
    onMapReady(map) {
      this.map = map;
      map.on('click', (event) => {
        if (map.getLayer('nearby-stops-layer')) {
          const hit = map.queryRenderedFeatures(event.point, { layers: ['nearby-stops-layer'] });
          if (hit.length) return;
        }
        this.anchorCandidates = [];
        this.centerCoords = [event.lngLat.lng, event.lngLat.lat];
        this.centerCoordSystem = 'WGS84';
        this.centerLabel = '地图自选位置';
        this.fetchNearby();
      });
      this.renderMap();
    },
    renderMap() {
      if (!this.map) return;
      const [lng, lat] = this.renderedWgsCenter;
      const ring = buildCircleRing(lng, lat, this.radiusM);

      const circleGeojson = {
        type: 'FeatureCollection',
        features: [{
          type: 'Feature',
          geometry: { type: 'Polygon', coordinates: [ring] },
          properties: {}
        }]
      };

      const centerGeojson = {
        type: 'FeatureCollection',
        features: [{
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [lng, lat] },
          properties: { label: this.centerLabel }
        }]
      };

      const stopsGeojson = {
        type: 'FeatureCollection',
        features: this.nearbyItems.map((item) => ({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: stopToLngLat(item.stop) },
          properties: {
            id: item.stop.id,
            name: item.stop.stop_name,
            distance_m: item.distance_m
          }
        }))
      };

      if (this.map.getSource('nearby-circle')) {
        this.map.getSource('nearby-circle').setData(circleGeojson);
      } else {
        this.map.addSource('nearby-circle', { type: 'geojson', data: circleGeojson });
        this.map.addLayer({
          id: 'nearby-circle-fill',
          type: 'fill',
          source: 'nearby-circle',
          paint: { 'fill-color': '#1f6fc4', 'fill-opacity': 0.12 }
        });
        this.map.addLayer({
          id: 'nearby-circle-outline',
          type: 'line',
          source: 'nearby-circle',
          paint: { 'line-color': '#1f6fc4', 'line-width': 2, 'line-dasharray': [2, 2] }
        });
      }

      if (this.map.getSource('nearby-stops')) {
        this.map.getSource('nearby-stops').setData(stopsGeojson);
      } else {
        this.map.addSource('nearby-stops', { type: 'geojson', data: stopsGeojson });
        this.map.addLayer({
          id: 'nearby-stops-layer',
          type: 'circle',
          source: 'nearby-stops',
          paint: {
            'circle-radius': 7,
            'circle-color': '#1f6fc4',
            'circle-stroke-width': 2,
            'circle-stroke-color': '#ffffff'
          }
        });
        this.map.on('click', 'nearby-stops-layer', (event) => {
          const stopId = event.features?.[0]?.properties?.id;
          if (stopId != null) this.openStop(stopId);
        });
        this.map.on('mouseenter', 'nearby-stops-layer', () => {
          this.map.getCanvas().style.cursor = 'pointer';
        });
        this.map.on('mouseleave', 'nearby-stops-layer', () => {
          this.map.getCanvas().style.cursor = '';
        });
      }

      if (this.map.getSource('nearby-center')) {
        this.map.getSource('nearby-center').setData(centerGeojson);
      } else {
        this.map.addSource('nearby-center', { type: 'geojson', data: centerGeojson });
        this.map.addLayer({
          id: 'nearby-center-layer',
          type: 'circle',
          source: 'nearby-center',
          paint: {
            'circle-radius': 9,
            'circle-color': '#e67e22',
            'circle-stroke-width': 3,
            'circle-stroke-color': '#ffffff'
          }
        });
      }

      if (this.$refs.mapCanvas) {
        this.$refs.mapCanvas.fitToCoordinates(ring, 36);
      }
    },
    useAsOrigin(stop) {
      this.planner.originQuery = stop.stop_name;
      this.planner.originStopId = stop.id;
      this.planner.cityCode = stop.city_code || this.cityCode || '021';
      this.activeTab = 'planner';
      if (this.planner.destinationQuery) {
        this.planTrip();
      } else {
        notify(`已将「${stop.stop_name}」设为起点`, 'success');
      }
    },
    useAsDestination(stop) {
      this.planner.destinationQuery = stop.stop_name;
      this.planner.destinationStopId = stop.id;
      this.planner.cityCode = stop.city_code || this.cityCode || '021';
      this.activeTab = 'planner';
      if (this.planner.originQuery) {
        this.planTrip();
      } else {
        notify(`已将「${stop.stop_name}」设为终点`, 'success');
      }
    },
    swapTerminals() {
      const q = this.planner.originQuery;
      const sid = this.planner.originStopId;
      this.planner.originQuery = this.planner.destinationQuery;
      this.planner.originStopId = this.planner.destinationStopId;
      this.planner.destinationQuery = q;
      this.planner.destinationStopId = sid;
      if (this.planner.originQuery && this.planner.destinationQuery) {
        this.planTrip();
      }
    },
    replanIfSearched() {
      if (this.planner.searched && this.planner.originQuery && this.planner.destinationQuery) {
        this.planTrip();
      }
    },
    formatTransferText(transfer) {
      if (transfer.same_stop) {
        return `在「${transfer.from_stop.stop_name}」同站换乘`;
      }
      if (transfer.same_name) {
        return `同名站台换乘（步行约 ${Math.round(transfer.walk_distance_m)} m）：${transfer.from_stop.stop_name} → ${transfer.to_stop.stop_name}`;
      }
      return `步行 ${Math.round(transfer.walk_distance_m)} m 换乘：${transfer.from_stop.stop_name} → ${transfer.to_stop.stop_name}`;
    },
    async planTrip() {
      const p = this.planner;
      if (!p.originQuery || !p.destinationQuery) {
        notify('请输入起点和终点名称', 'error');
        return;
      }
      p.loading = true;
      p.searched = true;
      try {
        const params = new URLSearchParams({
          origin: p.originQuery,
          destination: p.destinationQuery,
          city_code: p.cityCode || '021',
          max_walk_m: String(p.maxWalkM),
          sort_by: p.sortBy,
          limit: '15'
        });
        if (p.originStopId) params.set('origin_stop_id', String(p.originStopId));
        if (p.destinationStopId) params.set('destination_stop_id', String(p.destinationStopId));

        const data = await apiRequest(`/trip/plan?${params}`);
        p.plans = data.items || [];
        p.totalPlans = data.total_plans ?? p.plans.length;
        p.matchedOriginCount = (data.matched_origin_stops || []).length;
        p.matchedDestCount = (data.matched_destination_stops || []).length;
        p.selectedPlanId = p.plans[0] ? p.plans[0].plan_id : null;
        this.$nextTick(() => this.renderPlannerMap());
      } catch (error) {
        p.plans = [];
        p.totalPlans = 0;
        p.selectedPlanId = null;
        this.renderPlannerMap();
      } finally {
        p.loading = false;
      }
    },
    planSegmentColors(plan) {
      return resolvePlanSegmentColors(plan && plan.segments);
    },
    segmentPillStyle(plan, idx) {
      const colors = this.planSegmentColors(plan);
      const background = colors[idx] || DEFAULT_SEGMENT_COLORS[0];
      const light = isLightColor(background);
      return {
        background,
        color: light ? '#1f2937' : '#ffffff',
        border: light ? '1px solid rgba(15, 23, 42, 0.18)' : '1px solid transparent'
      };
    },
    selectedSegmentColor(idx) {
      const colors = this.planSegmentColors(this.selectedPlan);
      return colors[idx] || DEFAULT_SEGMENT_COLORS[idx] || DEFAULT_SEGMENT_COLORS[0];
    },
    selectPlan(plan) {
      this.planner.selectedPlanId = plan.plan_id;
      this.renderPlannerMap();
    },
    onPlannerMapReady(map) {
      this.plannerMap = map;
      this.renderPlannerMap();
    },
    renderPlannerMap() {
      const map = this.plannerMap;
      if (!map) return;

      const empty = { type: 'FeatureCollection', features: [] };
      const plan = this.selectedPlan;

      const lineFeatures = [];
      const walkFeatures = [];
      const passStopFeatures = [];
      const keyStopFeatures = [];
      const allCoords = [];

      if (plan && plan.segments && plan.segments.length) {
        const segColors = this.planSegmentColors(plan);
        plan.segments.forEach((seg, idx) => {
          const color = segColors[idx] || DEFAULT_SEGMENT_COLORS[0];
          if (seg.path_wgs84 && seg.path_wgs84.length >= 2) {
            lineFeatures.push({
              type: 'Feature',
              geometry: { type: 'LineString', coordinates: seg.path_wgs84 },
              properties: { color, line_id: seg.line_id }
            });
            seg.path_wgs84.forEach((c) => allCoords.push(c));
          }
          (seg.pass_stops || []).forEach((st) => {
            passStopFeatures.push({
              type: 'Feature',
              geometry: { type: 'Point', coordinates: st.wgs84 },
              properties: { id: st.id, name: st.stop_name, color }
            });
            allCoords.push(st.wgs84);
          });
        });

        if (plan.transfer && !plan.transfer.same_stop) {
          walkFeatures.push({
            type: 'Feature',
            geometry: {
              type: 'LineString',
              coordinates: [plan.transfer.from_stop.wgs84, plan.transfer.to_stop.wgs84]
            },
            properties: {}
          });
        }

        const firstSeg = plan.segments[0];
        const lastSeg = plan.segments[plan.segments.length - 1];
        keyStopFeatures.push({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: firstSeg.board_stop.wgs84 },
          properties: { id: firstSeg.board_stop.id, name: firstSeg.board_stop.stop_name, roleColor: '#0e9f6e' }
        });
        if (plan.transfer) {
          keyStopFeatures.push({
            type: 'Feature',
            geometry: { type: 'Point', coordinates: plan.transfer.from_stop.wgs84 },
            properties: { id: plan.transfer.from_stop.id, name: plan.transfer.from_stop.stop_name, roleColor: '#e67e22' }
          });
          if (!plan.transfer.same_stop) {
            keyStopFeatures.push({
              type: 'Feature',
              geometry: { type: 'Point', coordinates: plan.transfer.to_stop.wgs84 },
              properties: { id: plan.transfer.to_stop.id, name: plan.transfer.to_stop.stop_name, roleColor: '#e67e22' }
            });
          }
        }
        keyStopFeatures.push({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: lastSeg.alight_stop.wgs84 },
          properties: { id: lastSeg.alight_stop.id, name: lastSeg.alight_stop.stop_name, roleColor: '#dc2626' }
        });
      }

      const lineData = lineFeatures.length ? { type: 'FeatureCollection', features: lineFeatures } : empty;
      if (map.getSource('planner-lines')) {
        map.getSource('planner-lines').setData(lineData);
      } else {
        map.addSource('planner-lines', { type: 'geojson', data: lineData });
        map.addLayer({
          id: 'planner-lines-casing-layer',
          type: 'line',
          source: 'planner-lines',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': 'rgba(15, 23, 42, 0.28)', 'line-width': 7.5 }
        });
        map.addLayer({
          id: 'planner-lines-layer',
          type: 'line',
          source: 'planner-lines',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': ['get', 'color'], 'line-width': 5 }
        });
      }

      const setOrAdd = (sourceId, data, layerConfig) => {
        if (map.getSource(sourceId)) {
          map.getSource(sourceId).setData(data);
        } else {
          map.addSource(sourceId, { type: 'geojson', data });
          map.addLayer(layerConfig);
        }
      };

      setOrAdd(
        'planner-walk',
        walkFeatures.length ? { type: 'FeatureCollection', features: walkFeatures } : empty,
        {
          id: 'planner-walk-layer',
          type: 'line',
          source: 'planner-walk',
          paint: { 'line-color': '#e67e22', 'line-width': 3.5, 'line-dasharray': [2, 2] }
        }
      );

      const isNewStopsLayer = !map.getSource('planner-pass-stops');
      setOrAdd(
        'planner-pass-stops',
        passStopFeatures.length ? { type: 'FeatureCollection', features: passStopFeatures } : empty,
        {
          id: 'planner-pass-stops-layer',
          type: 'circle',
          source: 'planner-pass-stops',
          paint: {
            'circle-radius': 4.5,
            'circle-color': '#ffffff',
            'circle-stroke-width': 2,
            'circle-stroke-color': ['get', 'color']
          }
        }
      );

      setOrAdd(
        'planner-key-stops',
        keyStopFeatures.length ? { type: 'FeatureCollection', features: keyStopFeatures } : empty,
        {
          id: 'planner-key-stops-layer',
          type: 'circle',
          source: 'planner-key-stops',
          paint: {
            'circle-radius': 8.5,
            'circle-color': ['get', 'roleColor'],
            'circle-stroke-width': 3,
            'circle-stroke-color': '#ffffff'
          }
        }
      );

      if (isNewStopsLayer) {
        ['planner-pass-stops-layer', 'planner-key-stops-layer'].forEach((layerId) => {
          map.on('click', layerId, (event) => {
            const stopId = event.features?.[0]?.properties?.id;
            if (stopId != null) this.openStop(stopId);
          });
          map.on('mouseenter', layerId, () => {
            map.getCanvas().style.cursor = 'pointer';
          });
          map.on('mouseleave', layerId, () => {
            map.getCanvas().style.cursor = '';
          });
        });
      }

      if (allCoords.length && this.$refs.plannerMapCanvas) {
        this.$refs.plannerMapCanvas.fitToCoordinates(allCoords, 56);
      }
    },
    openStop(stopId) {
      this.lineModal.visible = false;
      this.stopModal = { visible: true, id: stopId };
    },
    openLine(lineId) {
      this.stopModal.visible = false;
      this.lineModal = { visible: true, id: lineId };
    }
  }
};
</script>

<style scoped>
.trip-view {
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

.nearby-layout {
  display: grid;
  grid-template-columns: minmax(340px, 430px) 1fr;
  gap: 16px;
  height: calc(100vh - 220px);
  min-height: 520px;
}

.left-col {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

.control-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--ink-200);
}

.anchor-row {
  display: flex;
  gap: 8px;
}

.search-input-wrap {
  position: relative;
  flex: 1;
}

.search-input-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--ink-400);
  pointer-events: none;
}

.search-input {
  padding-left: 32px;
}

.candidate-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.candidate-label {
  font-size: 12px;
  color: var(--ink-500);
}

.candidate-pill {
  padding: 3px 9px;
  border: 1px solid var(--blue-200);
  border-radius: 999px;
  background: var(--blue-50);
  color: var(--blue-700);
  font-size: 12px;
  cursor: pointer;
}

.candidate-pill:hover {
  background: var(--blue-100);
}

.radius-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.radius-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  flex: 1;
}

.radius-pill {
  height: 26px;
  padding: 0 9px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-xs);
  background: var(--white);
  color: var(--ink-600);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.radius-pill.is-active {
  border-color: var(--blue-500);
  background: var(--blue-50);
  color: var(--blue-700);
}

.city-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.city-input {
  width: 64px;
  height: 28px;
  font-size: 12.5px;
}

.center-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--ink-500);
}

.center-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--ink-800);
}

.coord-text {
  font-variant-numeric: tabular-nums;
  margin-right: auto;
}

.btn-sm {
  height: 28px;
  padding: 0 11px;
  font-size: 12px;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  border-bottom: 1px solid var(--ink-200);
  background: var(--ink-50);
}

.summary-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 12px;
  border-right: 1px solid var(--ink-200);
}

.summary-cell:last-child {
  border-right: none;
}

.summary-label {
  font-size: 11px;
  color: var(--ink-500);
}

.summary-value {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-900);
  font-variant-numeric: tabular-nums;
}

.result-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.nearby-list {
  list-style: none;
}

.nearby-item {
  padding: 12px 16px;
  border-bottom: 1px solid var(--ink-100);
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.nearby-item:last-child {
  border-bottom: none;
}

.nearby-item:hover {
  background: var(--blue-50);
}

.nearby-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.nearby-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-900);
}

.distance-badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--blue-50);
  color: var(--blue-700);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.nearby-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--ink-500);
}

.line-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 8px;
}

.line-chip {
  padding: 2px 8px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-xs);
  background: var(--white);
  color: var(--ink-700);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.13s ease, color 0.13s ease;
}

.line-chip:hover {
  border-color: var(--blue-400);
  color: var(--blue-700);
}

.nearby-actions {
  display: flex;
  gap: 6px;
  margin-top: 8px;
}

.mini-action-btn {
  padding: 2px 9px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-xs);
  background: var(--ink-50);
  color: var(--ink-700);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
}

.mini-action-btn:hover {
  border-color: var(--blue-300);
  background: var(--blue-50);
  color: var(--blue-700);
}

.planner-inputs {
  display: flex;
  align-items: center;
  gap: 8px;
}

.planner-field-stack {
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1;
}

.planner-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  flex-shrink: 0;
}

.dot-origin {
  background: #0e9f6e;
}

.dot-dest {
  background: #dc2626;
}

.swap-btn {
  width: 32px;
  height: 60px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-xs);
  background: var(--ink-50);
  color: var(--ink-600);
  font-size: 15px;
  cursor: pointer;
  flex-shrink: 0;
}

.swap-btn:hover {
  border-color: var(--blue-300);
  color: var(--blue-700);
  background: var(--blue-50);
}

.planner-options {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}

.option-field {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.option-select {
  height: 28px;
  font-size: 12px;
  padding: 0 6px;
}

.planner-hint {
  font-size: 11.5px;
  color: var(--ink-500);
  line-height: 1.4;
}

.plan-list {
  list-style: none;
}

.plan-card {
  padding: 13px 16px;
  border-bottom: 1px solid var(--ink-100);
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.plan-card:last-child {
  border-bottom: none;
}

.plan-card:hover {
  background: var(--ink-50);
}

.plan-card.is-selected {
  background: var(--blue-50);
  box-shadow: inset 3px 0 0 var(--blue-600);
}

.plan-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 9px;
}

.plan-badges {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.plan-type-badge {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
}

.plan-type-badge.is-direct {
  background: #ecfdf3;
  color: #027a48;
  border: 1px solid #abefc6;
}

.plan-type-badge.is-transfer {
  background: var(--blue-50);
  color: var(--blue-700);
  border: 1px solid var(--blue-200);
}

.plan-stat {
  font-size: 12px;
  color: var(--ink-600);
  font-variant-numeric: tabular-nums;
}

.closed-tag {
  font-size: 11px;
  color: #b54708;
  background: #fffaeb;
  border: 1px solid #fedf89;
  border-radius: 999px;
  padding: 1px 7px;
  white-space: nowrap;
}

.plan-segments {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.segment-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}

.seg-line-pill {
  padding: 2px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-xs);
  color: var(--white);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.seg-stops {
  flex: 1;
  min-width: 0;
  color: var(--ink-800);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.seg-count {
  font-size: 11.5px;
  color: var(--ink-500);
  white-space: nowrap;
}

.transfer-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding-left: 6px;
  font-size: 11.5px;
  color: #b54708;
}

.transfer-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #e67e22;
  flex-shrink: 0;
}

.map-legend {
  position: absolute;
  left: 12px;
  bottom: 12px;
  right: 12px;
  width: fit-content;
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid var(--ink-200);
  box-shadow: var(--shadow-sm);
  font-size: 12px;
  color: var(--ink-700);
  pointer-events: none;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.legend-line {
  display: inline-block;
  width: 16px;
  height: 3.5px;
  border-radius: 2px;
  border: 1px solid rgba(15, 23, 42, 0.14);
}

.legend-line.walk {
  border: none;
  border-top: 3px dashed #e67e22;
  height: 0;
}

.map-panel {
  position: relative;
  overflow: hidden;
  min-height: 440px;
}

.map-tip {
  position: absolute;
  left: 12px;
  bottom: 12px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid var(--ink-200);
  box-shadow: var(--shadow-sm);
  font-size: 12px;
  color: var(--ink-600);
  pointer-events: none;
}

.planner-placeholder {
  padding: 56px 24px;
}

.spinner-light {
  border-color: rgba(255, 255, 255, 0.4);
  border-top-color: var(--white);
}

@media (max-width: 1080px) {
  .nearby-layout {
    grid-template-columns: 1fr;
    height: auto;
  }

  .map-panel {
    min-height: 400px;
  }
}
</style>
