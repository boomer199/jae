/** Tests for PipelinePrefsService: toggle/isCompact semantics, localStorage
 * persistence + rehydration, and graceful degradation on corrupt storage. */
import { TestBed } from '@angular/core/testing';
import { PipelinePrefsService } from './pipeline-prefs.service';

const KEY = 'jae.pipeline.compact';

describe('PipelinePrefsService', () => {
  beforeEach(() => localStorage.clear());

  function make(): PipelinePrefsService {
    TestBed.configureTestingModule({});
    return TestBed.inject(PipelinePrefsService);
  }

  it('toggles membership and reflects isCompact', () => {
    const prefs = make();
    expect(prefs.isCompact(3)).toBe(false);
    prefs.toggle(3);
    expect(prefs.isCompact(3)).toBe(true);
    prefs.toggle(3);
    expect(prefs.isCompact(3)).toBe(false);
  });

  it('persists to localStorage and rehydrates a new instance', () => {
    const prefs = make();
    prefs.toggle(7);
    expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual([7]);
    TestBed.resetTestingModule();
    const rehydrated = make();
    expect(rehydrated.isCompact(7)).toBe(true);
  });

  it('degrades to empty on corrupt storage', () => {
    localStorage.setItem(KEY, '{not json');
    const prefs = make();
    expect(prefs.isCompact(1)).toBe(false);
  });
});
