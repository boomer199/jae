/** Unit tests for the TS port of recompute_from_breakdown — verifies parity with the backend
 * weighted-sum-over-positive-weights math, including the round-half-to-even edge case. */
import { Breakdown, recomputeFromBreakdown } from './scoring-math';

describe('recomputeFromBreakdown', () => {
  it('computes the weighted average over positive-weight dimensions', () => {
    const breakdown = {
      role_match: { raw: 100, weight: 20 },
      location: { raw: 0, weight: 20 },
    };
    expect(recomputeFromBreakdown(breakdown, { role_match: 20, location: 20 })).toBe(50);
  });

  it('re-weighting doubles the influence of the boosted dimension', () => {
    const breakdown = {
      role_match: { raw: 100, weight: 20 },
      location: { raw: 0, weight: 20 },
    };
    expect(recomputeFromBreakdown(breakdown, { role_match: 40, location: 20 })).toBe(67);
  });

  it('ignores zero and negative weights', () => {
    const breakdown = {
      role_match: { raw: 100, weight: 20 },
      location: { raw: 0, weight: 20 },
    };
    expect(recomputeFromBreakdown(breakdown, { role_match: 100, location: 0 })).toBe(100);
  });

  it('falls back to NEUTRAL (50) when every weight is zero -- nothing to average', () => {
    const breakdown = { role_match: { raw: 100, weight: 0 } };
    expect(recomputeFromBreakdown(breakdown, { role_match: 0 })).toBe(50);
  });

  it('falls back to NEUTRAL (50) for an empty breakdown', () => {
    expect(recomputeFromBreakdown({}, {})).toBe(50);
  });

  it('excludes null (no-signal) raw entries from the weighted average', () => {
    const breakdown = {
      role_match: { raw: 100, weight: 20 },
      location: { raw: null, weight: 20 },
    };
    expect(recomputeFromBreakdown(breakdown, { role_match: 20, location: 20 })).toBe(100);
  });

  it('falls back to NEUTRAL (50) when every entry is null', () => {
    const breakdown = {
      role_match: { raw: null, weight: 20 },
      location: { raw: null, weight: 20 },
    };
    expect(recomputeFromBreakdown(breakdown, { role_match: 20, location: 20 })).toBe(50);
  });

  it('falls back to the breakdown-stored weight when no override is given', () => {
    const breakdown = { role_match: { raw: 80, weight: 10 } };
    expect(recomputeFromBreakdown(breakdown, {})).toBe(80);
  });

  it('rounds half-to-even like Python round()', () => {
    const breakdown = { a: { raw: 50, weight: 1 }, b: { raw: 51, weight: 1 } };
    // (50+51)/2 = 50.5 -> Python round(50.5) == 50 (rounds to even)
    expect(recomputeFromBreakdown(breakdown, { a: 1, b: 1 })).toBe(50);
  });

  it('with no required dimensions the gate is a no-op -- plain weighted average, unbanded', () => {
    const breakdown = { role_match: { raw: 10, weight: 20 } };
    expect(recomputeFromBreakdown(breakdown, { role_match: 20 })).toBe(10);
  });

  it('a breakdown that passes its required dimension bands the score into 60-100', () => {
    const breakdown = {
      role_match: { raw: 100, weight: 20, required: true, min_raw: 50 },
      seniority_fit: { raw: 20, weight: 12, required: false, min_raw: 50 },
    };
    const score = recomputeFromBreakdown(breakdown, { seniority_fit: 12 });
    expect(score).toBe(60 + Math.round(20 * 0.4));
    expect(score).toBeGreaterThanOrEqual(60);
    expect(score).toBeLessThanOrEqual(100);
  });

  it('a breakdown that fails its required dimension caps the score at 59', () => {
    const breakdown = {
      role_match: { raw: 10, weight: 20, required: true, min_raw: 50 },
      seniority_fit: { raw: 90, weight: 12, required: false, min_raw: 50 },
    };
    const score = recomputeFromBreakdown(breakdown, { seniority_fit: 12 });
    expect(score).toBeLessThanOrEqual(59);
  });

  it('a required dimension with a null raw (no signal) fails the gate like a too-low raw', () => {
    const breakdown = {
      role_match: { raw: null, weight: 20, required: true, min_raw: 50 },
      seniority_fit: { raw: 90, weight: 12, required: false, min_raw: 50 },
    };
    // Boosting the scoring dim's weight can't rescue a job out of the fail band.
    expect(recomputeFromBreakdown(breakdown, { seniority_fit: 999 })).toBeLessThanOrEqual(59);
  });

  it('skips the reserved "_gate" top-level breakdown entry', () => {
    // The real stored breakdown JSON carries a top-level "_gate" informational entry shaped
    // unlike a dimension entry -- cast the same way the app does at the API boundary
    // (deterministic_breakdown is a generic JSON dict server-side).
    const breakdown = {
      role_match: { raw: 100, weight: 20, required: true, min_raw: 50 },
      seniority_fit: { raw: 20, weight: 12, required: false, min_raw: 50 },
      _gate: { passed: true, required_keys: ['role_match'] },
    } as unknown as Breakdown;
    expect(() => recomputeFromBreakdown(breakdown, { seniority_fit: 12 })).not.toThrow();
    expect(recomputeFromBreakdown(breakdown, { seniority_fit: 12 })).toBe(60 + Math.round(20 * 0.4));
  });
});
