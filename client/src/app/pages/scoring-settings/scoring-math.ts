/** Pure TS port of `jae.scoring.deterministic.recompute_from_breakdown` — the free, instant,
 * client-side re-weight math backing the Scoring Settings live re-rank preview (no HTTP call).
 * Also ports the required-dimension gate/banding so the preview matches the server exactly. */

// Mirrors jae.scoring.defaults.NEUTRAL: the fallback when no dimension has both signal (a
// non-null raw) and positive weight left to average.
const NEUTRAL = 50;

// Mirrors jae.scoring.deterministic's gate constants.
const DEFAULT_MIN_RAW = 50;
const PASS_FLOOR = 60;
const PASS_SPAN = 40;
const FAIL_SPAN = 59;

export interface BreakdownEntry {
  raw?: number | null;
  weight?: number;
  required?: boolean;
  min_raw?: number;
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

/** Mirrors jae.scoring.deterministic._gate_band: rescales the "quality" base (0-100, averaged
 * over the non-required dims) into 60-100 on a pass or 0-59 on a fail, so the two bands never
 * overlap and a hard requirement can't be out-averaged by unrelated quality dimensions. */
function gateBand(base: number, gatePass: boolean): number {
  return gatePass ? PASS_FLOOR + pyRound((base * PASS_SPAN) / 100) : pyRound((base * FAIL_SPAN) / 100);
}

/** A null/absent raw means that dimension had no signal (unconfigured, or the job lacked the
 * data) and is excluded from the average entirely -- matching the backend's score_job /
 * recompute_from_breakdown, which is what keeps scores from compressing toward NEUTRAL.
 *
 * Entries with `required: true` are pulled out of that average entirely and instead gate the
 * score, exactly like the backend: every required entry's raw must be non-null and >= its
 * min_raw (default 50) for the job to pass. With no required entries the gate is a no-op and
 * this returns the plain weighted average, unchanged. With at least one required entry, a pass
 * bands the result into 60-100 and a fail caps it into 0-59 -- weight overrides never move a
 * required dimension into the average or change whether it clears its own floor. The reserved
 * "_gate" top-level breakdown key (informational only) is skipped. */
export function recomputeFromBreakdown(breakdown: Breakdown, weights: Record<string, number>): number {
  let weightedSum = 0;
  let weightTotal = 0;
  const requiredChecks: { raw: number | null | undefined; minRaw: number }[] = [];
  for (const [key, entry] of Object.entries(breakdown)) {
    if (key === '_gate') continue;
    if (entry.required) {
      requiredChecks.push({ raw: entry.raw, minRaw: entry.min_raw ?? DEFAULT_MIN_RAW });
      continue;
    }
    if (entry.raw == null) continue;
    const weight = weights[key] ?? entry.weight ?? 0;
    if (weight <= 0) continue;
    weightedSum += weight * entry.raw;
    weightTotal += weight;
  }

  const base = weightTotal > 0 ? pyRound(weightedSum / weightTotal) : NEUTRAL;
  if (requiredChecks.length === 0) return base;
  const gatePass = requiredChecks.every(({ raw, minRaw }) => raw != null && raw >= minRaw);
  return gateBand(base, gatePass);
}
