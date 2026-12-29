// Squarified treemap (Bruls, Huizing and van Wijk, 2000): blocks by size, as square as they can be.

/** Returns [{item, x, y, w, h}] filling the box, each area in proportion to value(item). */
export function layout(items, value, box) {
  const out = [];
  const sorted = [...items].sort((a, b) => value(b) - value(a));
  let left = sorted.reduce((a, i) => a + value(i), 0);
  let { x, y, w, h } = box;
  if (!(left > 0) || w <= 0 || h <= 0) return out;
  const worst = (row, sum, side, scale) => {
    const thick = (sum * scale) / side;
    let bad = 1;
    for (const i of row) {
      const long = (value(i) * scale) / thick;
      bad = Math.max(bad, thick / long, long / thick);
    }
    return bad;
  };
  for (let i = 0; i < sorted.length;) {
    const side = Math.min(w, h),
      scale = (w * h) / left;
    let row = [sorted[i]],
      sum = value(sorted[i]);
    i++;
    while (i < sorted.length) {
      const v = value(sorted[i]);
      if (worst([...row, sorted[i]], sum + v, side, scale) > worst(row, sum, side, scale)) break;
      row.push(sorted[i++]);
      sum += v;
    }
    const thick = (sum * scale) / side;
    let along = 0;
    for (const item of row) {
      const long = (value(item) * scale) / thick;
      out.push(w >= h ? { item, x, y: y + along, w: thick, h: long } : { item, x: x + along, y, w: long, h: thick });
      along += long;
    }
    if (w >= h) {
      x += thick;
      w -= thick;
    } else {
      y += thick;
      h -= thick;
    }
    left -= sum;
  }
  return out;
}
