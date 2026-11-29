/**
 * Build a stable grouping key for directional transit lines.
 */
export function lineGroupKey(item) {
  const name = String(item.line_name || item.amap_name || '').trim();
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
        line_name: item.line_name || item.amap_name || '未命名线路',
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
