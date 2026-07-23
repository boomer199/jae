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

  /** Fires the one-time GET /api/favorites load; safe to call from every consumer's constructor. */
  ensureLoaded(): void {
    if (this.loadStarted) return;
    this.loadStarted = true;
    this.api.listFavorites().subscribe((list) => {
      this.favorites.set(list);
      this.loaded.set(true);
    });
  }

  isFavorited(company: string | undefined): boolean {
    if (!company) return false;
    return this.byCompany().has(company.toLowerCase());
  }

  /** Adds or removes the favorite for `company`, updating the shared cache on success. */
  async toggle(company: string, jobSourceId?: number | null): Promise<void> {
    const existing = this.byCompany().get(company.toLowerCase());
    if (existing) {
      if (existing.id == null) return;
      await firstValueFrom(this.api.deleteFavorite({ favorite_id: existing.id }));
      this.favorites.update((list) => list.filter((f) => f.id !== existing.id));
    } else {
      const created = await firstValueFrom(
        this.api.addFavorite({ body: { company, job_source_id: jobSourceId ?? undefined } }),
      );
      this.favorites.update((list) => [...list, created]);
    }
  }
}
