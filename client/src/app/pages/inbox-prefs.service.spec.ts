/** Tests for InboxPrefsService: the default view (deterministic-score sort), localStorage
 * persistence + rehydration across instances, and graceful degradation on corrupt storage. */
import { TestBed } from '@angular/core/testing';
import { InboxPrefsService, InboxViewState } from './inbox-prefs.service';

const KEY = 'jae.inbox.view';

const baseState = (over: Partial<InboxViewState> = {}): InboxViewState => ({
  sort: 'deterministic_score',
  q: '',
  title: '',
  location: '',
  sourceType: '',
  minDeterministicScore: null,
  minAiScore: null,
  postedAfter: '',
  favoritesOnly: false,
  reviewStatus: 'new',
  ...over,
});

describe('InboxPrefsService', () => {
  beforeEach(() => localStorage.clear());

  function make(): InboxPrefsService {
    TestBed.configureTestingModule({});
    return TestBed.inject(InboxPrefsService);
  }

  it('defaults to deterministic-score sort with no persisted state', () => {
    const prefs = make();
    expect(prefs.snapshot().sort).toBe('deterministic_score');
    expect(prefs.snapshot().reviewStatus).toBe('new');
  });

  it('persists to localStorage and rehydrates a new instance', () => {
    const prefs = make();
    prefs.set(baseState({ sort: 'ai_score', title: 'Engineer', minDeterministicScore: 70 }));
    expect(JSON.parse(localStorage.getItem(KEY)!)).toMatchObject({
      sort: 'ai_score',
      title: 'Engineer',
      minDeterministicScore: 70,
    });

    TestBed.resetTestingModule();
    const rehydrated = make();
    expect(rehydrated.snapshot().sort).toBe('ai_score');
    expect(rehydrated.snapshot().title).toBe('Engineer');
    expect(rehydrated.snapshot().minDeterministicScore).toBe(70);
  });

  it('degrades to defaults on corrupt storage', () => {
    localStorage.setItem(KEY, '{not json');
    const prefs = make();
    expect(prefs.snapshot()).toEqual(baseState());
  });

  it('coerces an invalid persisted sort back to the default', () => {
    localStorage.setItem(KEY, JSON.stringify({ sort: 'bogus', reviewStatus: 'tracked' }));
    const prefs = make();
    expect(prefs.snapshot().sort).toBe('deterministic_score');
    expect(prefs.snapshot().reviewStatus).toBe('tracked');
  });
});
