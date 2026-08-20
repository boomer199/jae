/** Inbox view prefs held per session (best-effort localStorage): the live search/filter/sort/
 * review-status selections. Root-provided so it outlives the inbox component — navigating to a
 * posting and back restores exactly what the user left. Degrades to in-memory if storage fails. */
import { Injectable, signal } from '@angular/core';
import { ListJobs$Params } from '../api/fn/jobs/list-jobs';

export type InboxSort = NonNullable<ListJobs$Params['sort']>;
export type InboxReviewStatus = NonNullable<ListJobs$Params['review_status']>;

export interface InboxViewState {
  sort: InboxSort;
  q: string;
  title: string;
  location: string;
  sourceType: string;
  minDeterministicScore: number | null;
  minAiScore: number | null;
  postedAfter: string;
  favoritesOnly: boolean;
  reviewStatus: InboxReviewStatus;
}

const STORAGE_KEY = 'jae.inbox.view';

/** No prior state: best matches first (deterministic score, highest first), New tab, no filters. */
const DEFAULT_STATE: InboxViewState = {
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
};

const isSort = (v: unknown): v is InboxSort =>
  v === 'recent' || v === 'deterministic_score' || v === 'ai_score';

const isReviewStatus = (v: unknown): v is InboxReviewStatus =>
  v === 'new' || v === 'tracked' || v === 'rejected' || v === 'all';

const asString = (v: unknown): string => (typeof v === 'string' ? v : '');

const asScore = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

function loadState(): InboxViewState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_STATE };
    const p = JSON.parse(raw) as Record<string, unknown>;
    return {
      sort: isSort(p['sort']) ? p['sort'] : DEFAULT_STATE.sort,
      q: asString(p['q']),
      title: asString(p['title']),
      location: asString(p['location']),
      sourceType: asString(p['sourceType']),
      minDeterministicScore: asScore(p['minDeterministicScore']),
      minAiScore: asScore(p['minAiScore']),
      postedAfter: asString(p['postedAfter']),
      favoritesOnly: p['favoritesOnly'] === true,
      reviewStatus: isReviewStatus(p['reviewStatus']) ? p['reviewStatus'] : DEFAULT_STATE.reviewStatus,
    };
  } catch {
    return { ...DEFAULT_STATE };
  }
}

@Injectable({ providedIn: 'root' })
export class InboxPrefsService {
  private readonly state = signal<InboxViewState>(loadState());

  snapshot(): InboxViewState {
    return this.state();
  }

  set(next: InboxViewState): void {
    this.state.set(next);
    this.persist(next);
  }

  private persist(state: InboxViewState): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // A full/blocked store just means the view won't survive a reload — never throw.
    }
  }
}
