/** Unit test for HealthIndicatorComponent — verifies it surfaces the app version + /api/health status in the shell footer. */

import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { HealthIndicatorComponent } from './health-indicator.component';
import { APP_VERSION } from '../version';

describe('HealthIndicatorComponent', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  it('shows the app version when healthy', async () => {
    const fixture = TestBed.createComponent(HealthIndicatorComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/health')
      .flush({ version: '0.1.0', db_ok: true, migration_head: 'abc123' });
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent;
    expect(text).toContain(`v${APP_VERSION}`);
    expect(text).not.toContain('offline');
  });

  it('shows the version with a quiet offline marker on error', async () => {
    const fixture = TestBed.createComponent(HealthIndicatorComponent);
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/health')
      .error(new ProgressEvent('error'));
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent;
    expect(text).toContain(`v${APP_VERSION}`);
    expect(text).toContain('offline');
  });
});
