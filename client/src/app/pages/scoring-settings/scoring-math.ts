/** Pure TS port of `jae.scoring.deterministic.recompute_from_breakdown` — the free, instant,
 * client-side re-weight math backing the Scoring Settings live re-rank preview (no HTTP call). */

// Mirrors jae.scoring.defaults.NEUTRAL: the fallback when no dimension has both signal (a
// non-null raw) and positive weight left to average.
const NEUTRAL = 50;

export interface BreakdownEntry {
  raw?: number | null;
  weight?: number;
}

export type Breakdown = Record<string, BreakdownEntry>;

/** Python 3's `round()` is round-half-to-even; Math.round() rounds half away from zero. Scores
 * here are always >= 0, so this covers the domain we need to match the backend exactly. */
function pyRound(value: number): number {
  const floor = Math.floor(value);
  const diff = value - floor;
  if (diff < 0.5) return floor;
  if (diff > 0.5) return floor + 1;
  return floor % 2 === 0 ? floor : floor + 1;
}

/** A null/absent raw means that dimension had no signal (unconfigured, or the job lacked the
 * data) and is excluded from the average entirely -- matching the backend's score_job /
 * recompute_from_breakdown, which is what keeps scores from compressing toward NEUTRAL. */
export function recomputeFromBreakdown(breakdown: Breakdown, weights: Record<string, number>): number {
  let weightedSum = 0;
  let weightTotal = 0;
  for (const [key, entry] of Object.entries(breakdown)) {
    if (entry.raw == null) continue;
    const weight = weights[key] ?? entry.weight ?? 0;
    if (weight <= 0) continue;
    weightedSum += weight * entry.raw;
    weightTotal += weight;
  }
  return weightTotal > 0 ? pyRound(weightedSum / weightTotal) : NEUTRAL;
}
