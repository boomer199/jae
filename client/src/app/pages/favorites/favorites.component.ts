/**
 * Favorites page — a debounced company search (FavoritesService) to add new favorites, plus the
 * starred-companies list (FavoritesStoreService) sorted alphabetically with a client-side
 * substring filter and a filled star-button to unfavorite per row; empty state when there are none.
 */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { FavoritesStoreService } from '../favorites-store.service';
import { FavoritesService } from '../../api/services/favorites.service';
import { ContactsService } from '../../api/services/contacts.service';
import { CompanySearchResult } from '../../api/models/company-search-result';
import { ButtonComponent } from '../../ui/button/button.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { StarButtonComponent } from '../../ui/star-button/star-button.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { TagComponent } from '../../ui/tag/tag.component';

/** Mirrors the backend's `q` minLength on `GET /api/favorites/company-search`. */
const SEARCH_MIN_CHARS = 2;
const SEARCH_DEBOUNCE_MS = 250;

@Component({
  selector: 'jae-favorites',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, EmptyStateComponent, StarButtonComponent, SkeletonComponent, TagComponent],
  templateUrl: './favorites.component.html',
})
export class FavoritesComponent implements OnDestroy {
  protected readonly store = inject(FavoritesStoreService);
  private readonly searchApi = inject(FavoritesService);
  private readonly contactsApi = inject(ContactsService);
  private readonly router = inject(Router);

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

  // Company search (add flow)
  readonly companySearchQuery = signal('');
  readonly companySearchResults = signal<CompanySearchResult[]>([]);
  readonly companySearchLoading = signal(false);
  private companySearchTimer: ReturnType<typeof setTimeout> | undefined;

  // Add-contact shortcut — tracks the company currently in flight (at most one row busy).
  readonly addingContactFor = signal<string | null>(null);

  constructor() {
    this.store.ensureLoaded();
  }

  ngOnDestroy(): void {
    clearTimeout(this.companySearchTimer);
  }

  remove(company: string): void {
    void this.store.toggle(company);
  }

  onCompanySearchInput(value: string): void {
    this.companySearchQuery.set(value);
    clearTimeout(this.companySearchTimer);
    const q = value.trim();
    if (q.length < SEARCH_MIN_CHARS) {
      this.companySearchResults.set([]);
      this.companySearchLoading.set(false);
      return;
    }
    this.companySearchTimer = setTimeout(() => this.runCompanySearch(q), SEARCH_DEBOUNCE_MS);
  }

  private runCompanySearch(q: string): void {
    this.companySearchLoading.set(true);
    this.searchApi.searchFavoriteCompanies({ q }).subscribe({
      next: (results) => {
        this.companySearchResults.set(results);
        this.companySearchLoading.set(false);
      },
      error: () => {
        this.companySearchResults.set([]);
        this.companySearchLoading.set(false);
      },
    });
  }

  addFromSearch(result: CompanySearchResult): void {
    if (!result.company) return;
    void this.store.toggle(result.company, result.job_source_id ?? undefined);
  }

  /** Add-contact shortcut: creates a Contact prefilled with this favorite's company, then
   * navigates to the new contact's detail page. */
  async addContactForCompany(company: string): Promise<void> {
    this.addingContactFor.set(company);
    try {
      const created = await firstValueFrom(this.contactsApi.createContact({ body: { name: 'New contact', company } }));
      await this.router.navigateByUrl(`/contacts/${created.id}`);
    } finally {
      this.addingContactFor.set(null);
    }
  }
}
