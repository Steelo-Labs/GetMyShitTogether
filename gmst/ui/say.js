// Numbers and dates as words, the same on every page.

export const n = (x) => Number(x || 0).toLocaleString();
export const many = (x, one, more = `${one}s`) => `${n(x)} ${x === 1 ? one : more}`;
/** A time in seconds, as how long ago that is. */
export function ago(at) {
  const days = Math.round((Date.now() / 1000 - at) / 86400);
  if (days < 1) return "today";
  if (days < 2) return "yesterday";
  if (days < 60) return `${n(days)} days ago`;
  return days < 730 ? `${n(Math.round(days / 30))} months ago` : `${n(Math.round(days / 365))} years ago`;
}
