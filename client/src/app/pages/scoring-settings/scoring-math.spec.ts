/** Unit tests for the TS port of recompute_from_breakdown — verifies parity with the backend
 * weighted-sum-over-positive-weights math, including the round-half-to-even edge case. */
import { recomputeFromBreakdown } from './scoring-math';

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
});
