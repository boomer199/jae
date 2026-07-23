/**
 * Favorites page — lists all starred companies (FavoritesStoreService), sorted alphabetically
 * with a client-side substring filter and a Remove action per row; empty state when there are none.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FavoritesStoreService } from '../favorites-store.service';
import { ButtonComponent } from '../../ui/button/button.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';

@Component({
  selector: 'jae-favorites',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, EmptyStateComponent],
  templateUrl: './favorites.component.html',
})
export class FavoritesComponent {
  protected readonly store = inject(FavoritesStoreService);

  readonly query = signal('');

  readonly totalCount = computed(() => this.store.favorites().length);

  private readonly sorted = computed(() =>
    [...this.store.favorites()].sort((a, b) =>
      a.company.toLowerCase().localeCompare(b.company.toLowerCase()),
    ),
  );

  readonly filtered = computed(() => {
    const q = this.query().trim().toLowerCase();
    if (!q) return this.sorted();
    return this.sorted().filter((f) => f.company.toLowerCase().includes(q));
  });

  constructor() {
    this.store.ensureLoaded();
  }

  remove(company: string): void {
    void this.store.toggle(company);
  }
}
