/** Unit tests for FavoritesComponent — loads favorites via FavoritesStoreService, renders a
 * count + alphabetically-sorted (case-insensitive) list, filters client-side by substring, the
 * per-row unfavorite star calls DELETE /api/favorites/{id} and drops the row on success, and a
 * debounced company search (FavoritesService.searchFavoriteCompanies) lets the user add a new
 * favorite from the results. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { FavoritesComponent } from './favorites.component';

const FAVORITES = [
  { id: 3, company: 'zeta labs', job_source_id: null },
  { id: 1, company: 'Acme Corp', job_source_id: null },
  { id: 2, company: 'bravo Industries', job_source_id: 9 },
];

function setup(favorites: unknown[] = FAVORITES) {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(FavoritesComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush(favorites);
  return { fixture, http };
}

function rowNames(el: HTMLElement): string[] {
  return Array.from(el.querySelectorAll('[data-testid="favorite-row"]')).map(
    (row) => row.querySelector('[data-testid="favorite-name"]')?.textContent?.trim() ?? '',
  );
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

describe('FavoritesComponent', () => {
  it('shows a count and renders companies sorted alphabetically (case-insensitive)', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('3 companies');
    expect(rowNames(el)).toEqual(['Acme Corp', 'bravo Industries', 'zeta labs']);
  });

  it('shows singular "1 company" for exactly one favorite', async () => {
    const { fixture } = setup([{ id: 1, company: 'Acme Corp', job_source_id: null }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('1 company');
    expect(el.textContent).not.toContain('1 companies');
  });

  it('filters the visible list by typed substring without changing the total count', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const filterInput = el.querySelector('input[aria-label="Filter companies"]') as HTMLInputElement;
    expect(filterInput).toBeTruthy();
    filterInput.value = 'bra';
    filterInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    expect(rowNames(el)).toEqual(['bravo Industries']);
    expect(el.textContent).toContain('3 companies');
  });

  it('clicking a row\'s unfavorite star calls DELETE /api/favorites/{id} and drops the row on success', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const row = Array.from(el.querySelectorAll('[data-testid="favorite-row"]')).find((r) =>
      r.textContent?.includes('Acme Corp'),
    ) as HTMLElement;
    const star = row.querySelector('button[aria-label="Unfavorite Acme Corp"]') as HTMLButtonElement;
    expect(star).toBeTruthy();
    star.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/favorites/1') && r.method === 'DELETE');
    req.flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(rowNames(el)).toEqual(['bravo Industries', 'zeta labs']);
    expect(el.textContent).toContain('2 companies');
  });

  it('shows an empty state when there are no favorites', async () => {
    const { fixture } = setup([]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No favorites yet');
    expect(rowNames(el)).toEqual([]);
  });

  it('typing a query (debounced, min 2 chars) flushes a company-search GET and renders results with Add buttons', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const searchInput = el.querySelector('input[aria-label="Search companies to favorite"]') as HTMLInputElement;
    expect(searchInput).toBeTruthy();

    vi.useFakeTimers();
    try {
      searchInput.value = 'nv';
      searchInput.dispatchEvent(new Event('input'));

      // No request yet -- the debounce hasn't elapsed.
      http.expectNone((r) => r.url.includes('company-search'));

      await vi.advanceTimersByTimeAsync(250);

      const req = http.expectOne(
        (r) => r.url.endsWith('/api/favorites/company-search') && r.method === 'GET',
      );
      expect(req.request.params.get('q')).toBe('nv');
      req.flush([
        { company: 'NVIDIA', job_source_id: 7 },
        { company: 'Nvidia Robotics', job_source_id: null },
      ]);
      fixture.detectChanges();
    } finally {
      vi.useRealTimers();
    }

    expect(el.textContent).toContain('NVIDIA');
    expect(el.textContent).toContain('Nvidia Robotics');
    const rows = Array.from(el.querySelectorAll('[data-testid="search-result-row"]'));
    expect(rows.length).toBe(2);
    for (const row of rows) {
      expect(findButton(row as HTMLElement, 'Add')).toBeTruthy();
    }
  });

  it('does not search below 2 characters', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const searchInput = el.querySelector('input[aria-label="Search companies to favorite"]') as HTMLInputElement;

    vi.useFakeTimers();
    try {
      searchInput.value = 'n';
      searchInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(250);
      http.expectNone((r) => r.url.includes('company-search'));
    } finally {
      vi.useRealTimers();
    }
  });

  it('clicking Add on a search result calls POST /api/favorites with company + job_source_id and hides Add once favorited', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const searchInput = el.querySelector('input[aria-label="Search companies to favorite"]') as HTMLInputElement;

    vi.useFakeTimers();
    try {
      searchInput.value = 'nvidia';
      searchInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(250);
      http
        .expectOne((r) => r.url.endsWith('/api/favorites/company-search') && r.method === 'GET')
        .flush([{ company: 'NVIDIA', job_source_id: 7 }]);
      fixture.detectChanges();
    } finally {
      vi.useRealTimers();
    }

    const row = el.querySelector('[data-testid="search-result-row"]') as HTMLElement;
    findButton(row, 'Add').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'POST');
    expect(req.request.body).toEqual({ company: 'NVIDIA', job_source_id: 7 });
    req.flush({ id: 42, company: 'NVIDIA', job_source_id: 7 });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(row.querySelector('button')).toBeNull();
    expect(row.textContent).toContain('Added');
  });

  it('a company already in the favorites list shows no Add button in search results', async () => {
    const { fixture, http } = setup(); // FAVORITES already includes "Acme Corp"
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const searchInput = el.querySelector('input[aria-label="Search companies to favorite"]') as HTMLInputElement;

    vi.useFakeTimers();
    try {
      searchInput.value = 'acme';
      searchInput.dispatchEvent(new Event('input'));
      await vi.advanceTimersByTimeAsync(250);
      http
        .expectOne((r) => r.url.endsWith('/api/favorites/company-search') && r.method === 'GET')
        .flush([{ company: 'Acme Corp', job_source_id: null }]);
      fixture.detectChanges();
    } finally {
      vi.useRealTimers();
    }

    const row = el.querySelector('[data-testid="search-result-row"]') as HTMLElement;
    expect(row.querySelector('button')).toBeNull();
    expect(row.textContent).toContain('Added');
  });
});
