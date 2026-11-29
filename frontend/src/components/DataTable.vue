<template>
  <div class="data-table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th v-if="expandable" class="expand-col" />
          <th
            v-for="column in columns"
            :key="column.key"
            :style="{ width: column.width, textAlign: column.align || 'left' }"
          >
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <template v-for="(row, index) in rows">
          <tr
            :key="`${keyForRow(row, index)}-main`"
            :class="{
              'is-expandable': isRowExpandable(row),
              'is-expanded': isExpanded(row, index)
            }"
            @click="isRowExpandable(row) && toggleExpand(row, index)"
          >
            <td v-if="expandable" class="expand-col">
              <button
                v-if="isRowExpandable(row)"
                class="expand-btn"
                type="button"
                :aria-expanded="isExpanded(row, index)"
                :title="isExpanded(row, index) ? '收起方向明细' : '展开方向明细'"
                @click.stop="toggleExpand(row, index)"
              >
                <AppIcon
                  name="chevron"
                  :size="14"
                  class="expand-icon"
                  :class="{ 'is-open': isExpanded(row, index) }"
                />
              </button>
            </td>
            <td
              v-for="column in columns"
              :key="column.key"
              :style="{ textAlign: column.align || 'left' }"
            >
              <slot :name="`cell-${column.key}`" :row="row" :value="row[column.key]" :index="index">
                <span :class="{ 'cell-mono': column.mono }">{{ row[column.key] }}</span>
              </slot>
            </td>
          </tr>
          <tr
            v-if="expandable && isExpanded(row, index)"
            :key="`${keyForRow(row, index)}-sub`"
            class="expanded-row"
          >
            <td :colspan="columns.length + 1" class="expanded-cell">
              <slot name="expanded" :row="row" :index="index" />
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<script>
import AppIcon from './AppIcon.vue';

export default {
  name: 'DataTable',
  components: { AppIcon },
  props: {
    columns: { type: Array, required: true },
    rows: { type: Array, required: true },
    expandable: { type: Boolean, default: false },
    rowKey: { type: String, default: '' },
    canExpand: { type: Function, default: null }
  },
  data() {
    return { expandedMap: {} };
  },
  watch: {
    rows() {
      this.expandedMap = {};
    }
  },
  methods: {
    keyForRow(row, index) {
      return this.rowKey && row[this.rowKey] != null ? String(row[this.rowKey]) : String(index);
    },
    isRowExpandable(row) {
      return this.expandable && (this.canExpand ? Boolean(this.canExpand(row)) : true);
    },
    isExpanded(row, index) {
      return Boolean(this.expandedMap[this.keyForRow(row, index)]);
    },
    toggleExpand(row, index) {
      if (!this.isRowExpandable(row)) return;
      const key = this.keyForRow(row, index);
      this.$set(this.expandedMap, key, !this.expandedMap[key]);
    }
  }
};
</script>

<style scoped>
.data-table-wrap {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-md);
  background: var(--white);
}

.data-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13px;
}

.data-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 11px 16px;
  background: var(--ink-50);
  border-bottom: 1px solid var(--ink-200);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  color: var(--ink-500);
  white-space: nowrap;
}

.data-table tbody td {
  padding: 12px 16px;
  border-bottom: 1px solid var(--ink-100);
  color: var(--ink-700);
  vertical-align: middle;
}

.data-table tbody tr:last-child td {
  border-bottom: none;
}

.data-table tbody tr {
  transition: background-color 0.13s ease;
}

.data-table tbody tr:hover {
  background: var(--blue-50);
}

.data-table tbody tr.is-expandable {
  cursor: pointer;
}

.data-table tbody tr.is-expanded {
  background: var(--blue-50);
}

.data-table tbody tr.expanded-row:hover {
  background: transparent;
}

.expand-col {
  width: 40px;
  padding: 8px 6px 8px 12px !important;
  text-align: center;
}

.expand-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 1px solid var(--ink-200);
  border-radius: var(--radius-xs);
  background: var(--white);
  color: var(--ink-500);
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease, border-color 0.14s ease;
}

.expand-btn:hover {
  border-color: var(--blue-300);
  color: var(--blue-700);
}

.expand-icon {
  transition: transform 0.16s ease;
}

.expand-icon.is-open {
  transform: rotate(90deg);
}

.expanded-cell {
  padding: 10px 16px 14px 48px !important;
  background: var(--ink-50);
  border-bottom: 1px solid var(--ink-200) !important;
}

.cell-mono {
  font-variant-numeric: tabular-nums;
  font-feature-settings: 'tnum';
}
</style>
