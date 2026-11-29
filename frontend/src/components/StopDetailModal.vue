<template>
  <BaseModal :visible="visible" large @close="$emit('close')">
    <template #header>
      <div v-if="stop" class="detail-head">
        <div class="detail-head-main">
          <h2 class="detail-title">{{ stop.stop_name }}</h2>
          <div class="detail-tags">
            <span class="badge badge-blue">站点 #{{ stop.id }}</span>
            <span v-if="stop.city_code" class="badge">城市 {{ stop.city_code }}</span>
            <span class="badge">{{ stop.coordinate_system }}</span>
            <span v-if="dataSource" class="badge" :class="dataSource === 'amap' ? 'badge-warning' : 'badge-success'">
              {{ dataSource === 'amap' ? '高德补全' : '本地数据库' }}
            </span>
          </div>
        </div>
        <FavoriteButton
          :active="favorite"
          large
          @toggle="toggleFavorite"
        />
      </div>
      <div v-else class="detail-head">
        <h2 class="detail-title">站点详情</h2>
      </div>
    </template>

    <div v-if="loading" class="loading-row">
      <span class="spinner" />
      正在加载站点详情…
    </div>

    <div v-else-if="error" class="empty-state">
      <AppIcon name="info" :size="26" />
      <strong>加载失败</strong>
      <span>{{ error }}</span>
    </div>

    <div v-else-if="stop" class="detail-body">
      <div class="detail-grid">
        <div class="detail-cell">
          <span class="detail-label">高德 ID</span>
          <span class="detail-value">{{ stop.amap_stop_id || '—' }}</span>
        </div>
        <div class="detail-cell">
          <span class="detail-label">坐标</span>
          <span class="detail-value">{{ stop.longitude }}, {{ stop.latitude }}</span>
        </div>
        <div class="detail-cell">
          <span class="detail-label">城市编码</span>
          <span class="detail-value">{{ stop.city_code || '—' }}</span>
        </div>
        <div class="detail-cell">
          <span class="detail-label">更新时间</span>
          <span class="detail-value">{{ updatedAt }}</span>
        </div>
      </div>

      <div class="detail-split">
        <section class="detail-lines">
          <h3 class="section-title">
            途经线路
            <span v-if="groupedLines.length" class="badge badge-blue">
              {{ totalDirectionCount > groupedLines.length ? `${groupedLines.length} 条 · ${totalDirectionCount} 个方向` : `${groupedLines.length} 条` }}
            </span>
          </h3>

          <div v-if="!groupedLines.length" class="empty-state compact">
            <span>暂无途经线路</span>
          </div>

          <ul v-else class="line-list">
            <li
              v-for="group in groupedLines"
              :key="group.key"
              class="line-group"
            >
              <template v-if="group.directions.length === 1">
                <div
                  v-if="group.directions[0]._resolved"
                  class="line-row"
                  @click="$emit('open-line', group.directions[0].id)"
                >
                  <span class="line-color" :style="{ background: lineColor(group.directions[0]) }" />
                  <div class="line-row-main">
                    <span class="line-name">{{ group.line_name }}</span>
                    <span class="line-meta">
                      {{ group.directions[0].start_stop_name || '—' }} → {{ group.directions[0].end_stop_name || '—' }}
                    </span>
                  </div>
                  <FavoriteButton
                    :active="isLineFavorite(group.directions[0].id)"
                    @toggle="toggleLine(group.directions[0].id)"
                  />
                </div>

                <div
                  v-else
                  class="line-row is-unresolved"
                  @click="resolveSummary(group.directions[0].amap_line_id)"
                >
                  <span class="line-color is-muted" />
                  <div class="line-row-main">
                    <span class="line-name">{{ group.line_name }}</span>
                    <span class="line-meta">
                      {{ group.directions[0].start_stop_name || '—' }} → {{ group.directions[0].end_stop_name || '—' }}
                    </span>
                  </div>
                  <span class="badge badge-warning">点击补全</span>
                </div>
              </template>

              <template v-else>
                <div class="line-group-head" @click="toggleGroup(group.key)">
                  <AppIcon
                    name="chevron"
                    :size="14"
                    class="group-chevron"
                    :class="{ 'is-open': isGroupExpanded(group.key) }"
                  />
                  <span
                    class="line-color"
                    :class="{ 'is-muted': isAllUnresolved(group) }"
                    :style="isAllUnresolved(group) ? null : { background: lineColor(group) }"
                  />
                  <span class="line-name">{{ group.line_name }}</span>
                  <span class="badge badge-blue">{{ group.directions.length }} 个方向</span>
                </div>

                <ul v-show="isGroupExpanded(group.key)" class="line-sublist">
                  <li
                    v-for="dir in group.directions"
                    :key="dir._key"
                    class="line-subrow"
                    :class="{ 'is-unresolved': !dir._resolved }"
                    @click="dir._resolved ? $emit('open-line', dir.id) : resolveSummary(dir.amap_line_id)"
                  >
                    <div class="line-row-main">
                      <span class="line-meta is-dir">
                        {{ dir.start_stop_name || '—' }} → {{ dir.end_stop_name || '—' }}
                      </span>
                    </div>
                    <FavoriteButton
                      v-if="dir._resolved"
                      :active="isLineFavorite(dir.id)"
                      @toggle="toggleLine(dir.id)"
                    />
                    <span v-else class="badge badge-warning">点击补全</span>
                  </li>
                </ul>
              </template>
            </li>
          </ul>
        </section>

        <section class="detail-map">
          <MapCanvas ref="mapCanvas" :center="mapCenter" :zoom="15" @ready="onMapReady" />
        </section>
      </div>
    </div>
  </BaseModal>
</template>

<script>
import BaseModal from './BaseModal.vue';
import AppIcon from './AppIcon.vue';
import FavoriteButton from './FavoriteButton.vue';
import MapCanvas from './MapCanvas.vue';
import { apiRequest } from '../api/client';
import { stopToLngLat } from '../geo/coords';
import { groupLinesByName } from '../utils/lineGroups';
import {
  isStopFavorite,
  isLineFavorite,
  toggleStopFavorite,
  toggleLineFavorite
} from '../stores/favorites';
import { notify } from '../stores/toast';

export default {
  name: 'StopDetailModal',
  components: { BaseModal, AppIcon, FavoriteButton, MapCanvas },
  props: {
    visible: { type: Boolean, default: false },
    stopId: { type: [Number, String], default: null }
  },
  data() {
    return {
      loading: false,
      error: '',
      stop: null,
      lines: [],
      unresolved: [],
      expandedGroups: {},
      dataSource: '',
      map: null,
      favorite: false
    };
  },
  computed: {
    combinedLineEntries() {
      const resolved = (this.lines || []).map((line) => ({
        ...line,
        _resolved: true,
        _key: `line-${line.id}`
      }));
      const pending = (this.unresolved || []).map((summary) => ({
        ...summary,
        city_code: summary.city_code || this.stop?.city_code || '',
        _resolved: false,
        _key: `summary-${summary.amap_line_id}`
      }));
      return [...resolved, ...pending];
    },
    groupedLines() {
      return groupLinesByName(this.combinedLineEntries);
    },
    totalDirectionCount() {
      return this.combinedLineEntries.length;
    },
    mapCenter() {
      if (!this.stop) return [121.475108, 31.232687];
      return stopToLngLat(this.stop);
    },
    updatedAt() {
      if (!this.stop || !this.stop.updated_at) return '—';
      return new Date(this.stop.updated_at).toLocaleString('zh-CN');
    }
  },
  watch: {
    visible(value) {
      if (value && this.stopId != null) this.load();
    },
    stopId() {
      if (this.visible && this.stopId != null) this.load();
    }
  },
  methods: {
    isLineFavorite,
    toggleGroup(key) {
      this.$set(this.expandedGroups, key, !this.expandedGroups[key]);
    },
    isGroupExpanded(key) {
      return Boolean(this.expandedGroups[key]);
    },
    isAllUnresolved(group) {
      return group.directions.every((dir) => !dir._resolved);
    },
    lineColor(line) {
      const color = line.ui_color || '#1f6fc4';
      return color.startsWith('#') ? color : `#${color}`;
    },
    async load() {
      this.loading = true;
      this.error = '';
      this.stop = null;
      this.lines = [];
      this.unresolved = [];
      this.expandedGroups = {};
      try {
        const params = new URLSearchParams({ entry_point: 'search' });
        const data = await apiRequest(`/stops/${this.stopId}?${params}`);
        this.stop = data.stop || data;
        this.dataSource = data.data_source || '';
        this.favorite = isStopFavorite(this.stop.id);

        const linesData = await apiRequest(`/stops/${this.stopId}/lines`);
        this.lines = linesData.lines || [];
        this.unresolved = linesData.unresolved_summaries || [];
        if (this.groupedLines.length <= 2) {
          this.groupedLines.forEach((group) => {
            if (group.directions.length > 1) {
              this.$set(this.expandedGroups, group.key, true);
            }
          });
        }
      } catch (error) {
        this.error = error.message || '加载站点详情失败';
      } finally {
        this.loading = false;
      }
    },
    async toggleFavorite() {
      try {
        const active = await toggleStopFavorite(this.stop.id);
        this.favorite = active;
        notify(active ? '已收藏站点' : '已取消收藏', active ? 'success' : 'info');
      } catch (error) {
        /* 已提示 */
      }
    },
    async toggleLine(lineId) {
      try {
        const active = await toggleLineFavorite(lineId);
        notify(active ? '已收藏线路' : '已取消收藏', active ? 'success' : 'info');
      } catch (error) {
        /* 已提示 */
      }
    },
    async resolveSummary(amapLineId) {
      try {
        notify('正在从高德获取线路详情…', 'info');
        const data = await apiRequest(`/lines/by-amap/${amapLineId}`);
        const line = data.line || data;
        notify('线路详情已加载', 'success');
        this.$emit('open-line', line.id);
      } catch (error) {
        /* 已提示 */
      }
    },
    onMapReady(map) {
      this.map = map;
      this.renderMarker();
    },
    renderMarker() {
      if (!this.map || !this.stop) return;
      const [lng, lat] = stopToLngLat(this.stop);

      if (this.map.getLayer('stop-marker')) this.map.removeLayer('stop-marker');
      if (this.map.getSource('stop-marker')) this.map.removeSource('stop-marker');

      this.map.addSource('stop-marker', {
        type: 'geojson',
        data: { type: 'Feature', geometry: { type: 'Point', coordinates: [lng, lat] } }
      });

      this.map.addLayer({
        id: 'stop-marker',
        type: 'circle',
        source: 'stop-marker',
        paint: {
          'circle-radius': 10,
          'circle-color': '#1f6fc4',
          'circle-stroke-width': 3,
          'circle-stroke-color': '#ffffff'
        }
      });

      this.map.flyTo({ center: [lng, lat], zoom: 16, essential: true });
    }
  }
};
</script>

<style scoped>
.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.detail-head-main {
  min-width: 0;
}

.detail-title {
  font-size: 17px;
  font-weight: 600;
  color: var(--ink-900);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 7px;
}

.detail-body {
  padding: 18px;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1px;
  margin-bottom: 18px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-sm);
  background: var(--ink-200);
  overflow: hidden;
}

.detail-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px 14px;
  background: var(--white);
}

.detail-label {
  font-size: 11.5px;
  color: var(--ink-500);
}

.detail-value {
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-800);
  word-break: break-all;
}

.detail-split {
  display: grid;
  grid-template-columns: minmax(280px, 1fr) 1.15fr;
  gap: 16px;
  min-height: 340px;
}

.detail-lines {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-900);
}

.line-list {
  list-style: none;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.line-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--ink-100);
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.line-row:last-child {
  border-bottom: none;
}

.line-row:hover {
  background: var(--blue-50);
}

.line-row.is-unresolved {
  background: #fffcf5;
}

.line-row.is-unresolved:hover {
  background: #fffaeb;
}

.line-group {
  border-bottom: 1px solid var(--ink-100);
}

.line-group:last-child {
  border-bottom: none;
}

.line-group > .line-row {
  border-bottom: none;
}

.line-group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.line-group-head:hover {
  background: var(--ink-50);
}

.line-group-head .line-name {
  flex: 1;
}

.group-chevron {
  color: var(--ink-400);
  transition: transform 0.16s ease, color 0.16s ease;
}

.group-chevron.is-open {
  transform: rotate(90deg);
  color: var(--blue-600);
}

.line-sublist {
  list-style: none;
  margin: 0 10px 8px 24px;
  border: 1px solid var(--ink-200);
  border-left: 3px solid var(--blue-500);
  border-radius: var(--radius-xs);
  background: var(--ink-50);
  overflow: hidden;
}

.line-subrow {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--ink-200);
  cursor: pointer;
  transition: background-color 0.14s ease;
}

.line-subrow:last-child {
  border-bottom: none;
}

.line-subrow:hover {
  background: var(--blue-50);
}

.line-subrow.is-unresolved {
  background: #fffcf5;
}

.line-subrow.is-unresolved:hover {
  background: #fffaeb;
}

.line-meta.is-dir {
  color: var(--ink-700);
  font-size: 12px;
}

.line-color {
  width: 3px;
  height: 26px;
  flex-shrink: 0;
  border-radius: 999px;
}

.line-color.is-muted {
  background: var(--ink-300);
}

.line-row-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  line-height: 1.35;
}

.line-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-900);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.line-meta {
  font-size: 11.5px;
  color: var(--ink-500);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-map {
  min-height: 340px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.empty-state.compact {
  padding: 28px 16px;
  border: 1px dashed var(--ink-300);
  border-radius: var(--radius-sm);
}

@media (max-width: 860px) {
  .detail-split {
    grid-template-columns: 1fr;
  }

  .detail-map {
    min-height: 260px;
  }
}
</style>
