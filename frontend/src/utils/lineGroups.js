const DIRECTION_SUFFIX_RE = /(?:[\s\-·]*[\(（]?(?:内圈|外圈|内环|外环|顺时针|逆时针|上行|下行)[\)）]?)+$/;

/**
 * Strip trailing ring/directional suffixes while keeping distinct service variants (区间/大站车/延伸).
 */
export function canonicalLineName(lineName) {
  const raw = String(lineName || '').trim();
  if (!raw) return '';
  const stripped = raw.replace(DIRECTION_SUFFIX_RE, '').trim();
  return stripped || raw;
}

/**
 * Extract normalized trailing directional suffix (e.g. '内圈', '外环'), or ''.
 */
export function directionSuffix(lineName) {
  const raw = String(lineName || '').trim();
  if (!raw) return '';
  const match = raw.match(DIRECTION_SUFFIX_RE);
  if (!match) return '';
  return match[0].replace(/[\s\-·()（）]+/g, '');
}

/**
 * Format a directional entry label, prefixing ring/directional suffix when present.
 */
export function formatDirectionLabel(dir) {
  const endpoints = `${dir.start_stop_name || '—'} → ${dir.end_stop_name || '—'}`;
  const rawName = dir.line_name || (dir.amap_name ? String(dir.amap_name).split('(')[0] : '');
  const suffix = directionSuffix(rawName);
  return suffix ? `${suffix} · ${endpoints}` : endpoints;
}

/**
 * Build a stable grouping key for directional transit lines.
 */
export function lineGroupKey(item) {
  const name = canonicalLineName(item.line_name || item.amap_name || '');
  const city = String(item.city_code || '').trim();
  return `${city}::${name}`;
}

/**
 * Group directional line items into physical line groups while preserving first-seen order.
 */
export function groupLinesByName(items) {
  const groups = [];
  const indexMap = new Map();

  for (const item of items || []) {
    const key = lineGroupKey(item);
    let group = indexMap.get(key);
    if (!group) {
      group = {
        key,
        line_name: canonicalLineName(item.line_name || item.amap_name || '') || '未命名线路',
        city_code: item.city_code || '',
        amap_type: item.amap_type || '',
        ui_color: item.ui_color || null,
        directions: []
      };
      indexMap.set(key, group);
      groups.push(group);
    } else {
      if (!group.ui_color && item.ui_color) group.ui_color = item.ui_color;
      if (!group.amap_type && item.amap_type) group.amap_type = item.amap_type;
    }
    group.directions.push(item);
  }

  return groups;
}
