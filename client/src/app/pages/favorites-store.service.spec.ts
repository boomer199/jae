/** Unit tests for FavoritesStoreService — loads favorites once, and toggle() adds/removes via
 * FavoritesService (addFavorite/deleteFavorite) keeping the shared cache in sync. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { FavoritesStoreService } from './favorites-store.service';

function setup() {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const service = TestBed.inject(FavoritesStoreService);
  const http = TestBed.inject(HttpTestingController);
  return { service, http };
}

describe('FavoritesStoreService', () => {
  it('ensureLoaded fetches favorites once, even if called multiple times', () => {
    const { service, http } = setup();
    service.ensureLoaded();
    service.ensureLoaded();
    service.ensureLoaded();

    http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush([
      { id: 1, company: 'NVIDIA', job_source_id: null },
    ]);

    expect(service.loaded()).toBe(true);
    expect(service.isFavorited('nvidia')).toBe(true);
    expect(service.isFavorited('Anthropic')).toBe(false);
    http.verify();
  });

  it('toggle adds a favorite via addFavorite when not already favorited', async () => {
    const { service, http } = setup();
    service.ensureLoaded();
    http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush([]);

    const promise = service.toggle('Anthropic', 7);
    const req = http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'POST');
    expect(req.request.body).toEqual({ company: 'Anthropic', job_source_id: 7 });
    req.flush({ id: 2, company: 'Anthropic', job_source_id: 7 });
    await promise;

    expect(service.isFavorited('anthropic')).toBe(true);
  });

  it('toggle removes a favorite via deleteFavorite when already favorited', async () => {
    const { service, http } = setup();
    service.ensureLoaded();
    http.expectOne((r) => r.url.endsWith('/api/favorites') && r.method === 'GET').flush([
      { id: 3, company: 'NVIDIA', job_source_id: null },
    ]);
    expect(service.isFavorited('NVIDIA')).toBe(true);

    const promise = service.toggle('NVIDIA');
    const req = http.expectOne((r) => r.url.endsWith('/api/favorites/3') && r.method === 'DELETE');
    req.flush(null);
    await promise;

    expect(service.isFavorited('NVIDIA')).toBe(false);
  });
});
