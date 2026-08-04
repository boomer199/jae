/** Board UI prefs persisted per browser: which Kanban columns are compacted, keyed by stage id.
 * Best-effort localStorage; degrades to in-memory when storage is unavailable or corrupt. */
import { Injectable, signal } from '@angular/core';

const STORAGE_KEY = 'jae.pipeline.compact';

function loadCompacted(): Set<number> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return new Set();
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed)
      ? new Set(parsed.filter((n): n is number => typeof n === 'number'))
      : new Set();
  } catch {
    return new Set();
  }
}

@Injectable({ providedIn: 'root' })
export class PipelinePrefsService {
  private readonly compacted = signal<Set<number>>(loadCompacted());

  isCompact(stageId: number): boolean {
    return this.compacted().has(stageId);
  }

  toggle(stageId: number): void {
    const next = new Set(this.compacted());
    if (next.has(stageId)) next.delete(stageId);
    else next.add(stageId);
    this.compacted.set(next);
    this.persist(next);
  }

  private persist(set: Set<number>): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify([...set]));
    } catch {
      // A full/blocked storage just means the pref won't survive a reload — never throw.
    }
  }
}
