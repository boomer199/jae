/** Unit test for WritingSamplesSectionComponent — verifies fetched samples render. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { WritingSamplesSectionComponent } from './writing-samples.component';

describe('WritingSamplesSectionComponent', () => {
  it('lists samples fetched on init', async () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(WritingSamplesSectionComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((r) => r.url.endsWith('/api/settings/writing-samples')).flush([
      { id: 1, kind: 'cover_letter', title: 'Grad app', body: 'Dear ...' },
    ]);
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Grad app');
  });
});
