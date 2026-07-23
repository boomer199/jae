/** Unit tests for FavoritesComponent — loads favorites via FavoritesStoreService, renders a
 * count + alphabetically-sorted (case-insensitive) list, filters client-side by substring, and
 * Remove calls DELETE /api/favorites/{id} and drops the row on success. */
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

  it('Remove calls DELETE /api/favorites/{id} and drops the row on success', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const row = Array.from(el.querySelectorAll('[data-testid="favorite-row"]')).find((r) =>
      r.textContent?.includes('Acme Corp'),
    ) as HTMLElement;
    findButton(row, 'Remove').dispatchEvent(new Event('click'));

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
});
