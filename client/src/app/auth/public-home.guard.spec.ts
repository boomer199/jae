/** Unit tests for publicHomeGuard — homepage matches only when no access/refresh token is present. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { publicHomeGuard } from './public-home.guard';
import { AuthStore } from './auth.service';

function run(): boolean {
  // The guard reads only injected state, so we invoke it argument-free within an injection context.
  return TestBed.runInInjectionContext(() => (publicHomeGuard as unknown as () => boolean)());
}

describe('publicHomeGuard', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('matches the homepage for a logged-out visitor (no tokens)', () => {
    expect(run()).toBe(true);
  });

  it('skips the homepage when an access token is present', () => {
    TestBed.inject(AuthStore).accessToken.set('ACCESS');
    expect(run()).toBe(false);
  });

  it('skips the homepage when only a persisted refresh token is present', () => {
    localStorage.setItem('jae_refresh', 'REFRESH');
    expect(run()).toBe(false);
  });
});
