/**
 * Root-provided favorites cache — loads the user's starred companies once (listFavorites) and
 * exposes isFavorited/toggle so inbox rows and the job detail page share one source of truth.
 */
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { FavoritesService } from '../api/services/favorites.service';
import { FavoriteCompany } from '../api/models/favorite-company';

@Injectable({ providedIn: 'root' })
export class FavoritesStoreService {
  private readonly api = inject(FavoritesService);
  private loadStarted = false;

  readonly favorites = signal<FavoriteCompany[]>([]);
  readonly loaded = signal(false);

  private readonly byCompany = computed(() => {
    const map = new Map<string, FavoriteCompany>();
    for (const f of this.favorites()) map.set(f.company.toLowerCase(), f);
    return map;
  });

  /** Fires the one-time GET /api/favorites load; safe to call from every consumer's constructor.
   * On failure, resets the latch so a later call (e.g. re-navigating to the page) retries
   * instead of leaving `favorites` permanently empty for the rest of the session. */
  ensureLoaded(): void {
    if (this.loadStarted) return;
    this.loadStarted = true;
    this.api.listFavorites().subscribe({
      next: (list) => {
        this.favorites.set(list);
        this.loaded.set(true);
      },
      error: () => {
        this.loadStarted = false;
      },
    });
  }

  /** Clears the cache and the one-time latch so the next `ensureLoaded()` re-fetches. Call this
   * whenever the acting identity changes (login, logout, impersonate, exit impersonation) — the
   * root singleton otherwise keeps the previous user's favorites across an SPA identity swap. */
  reset(): void {
    this.loadStarted = false;
    this.favorites.set([]);
    this.loaded.set(false);
  }

  isFavorited(company: string | undefined): boolean {
    if (!company) return false;
    return this.byCompany().has(company.toLowerCase());
  }

  /** Adds or removes the favorite for `company`, optimistically updating the shared cache so
   * the star flips immediately, then rolling back to the pre-toggle list if the API call fails
   * so the star is never left showing the wrong state. Rethrows on failure so a caller that
   * awaits (rather than fire-and-forgets) can react. */
  async toggle(company: string, jobSourceId?: number | null): Promise<void> {
    const key = company.toLowerCase();
    const existing = this.byCompany().get(key);
    const previous = this.favorites();
    if (existing) {
      if (existing.id == null) return; // an add for this company is still in flight
      this.favorites.update((list) => list.filter((f) => f.id !== existing.id));
      try {
        await firstValueFrom(this.api.deleteFavorite({ favorite_id: existing.id }));
      } catch (err) {
        this.favorites.set(previous);
        throw err;
      }
    } else {
      this.favorites.update((list) => [...list, { company, job_source_id: jobSourceId ?? null }]);
      try {
        const created = await firstValueFrom(
          this.api.addFavorite({ body: { company, job_source_id: jobSourceId ?? undefined } }),
        );
        this.favorites.update((list) =>
          list.map((f) => (f.id == null && f.company.toLowerCase() === key ? created : f)),
        );
      } catch (err) {
        this.favorites.set(previous);
        throw err;
      }
    }
  }
}
