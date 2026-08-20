/** Unit test for WelcomeComponent — verifies the setup wizard opens on the required Resume step. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { WelcomeComponent } from './welcome.component';

describe('WelcomeComponent', () => {
  it('starts on the required Resume step, prefilled from the profile', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const fixture = TestBed.createComponent(WelcomeComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne((r) => r.url.endsWith('/api/settings/profile'))
      .flush({ facts: '', resume_text: 'My existing resume', structured_profile: {} });
    await fixture.whenStable();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Set up your job search');
    expect(text).toContain('Add your resume');
    expect(text).toContain('Required');
    expect(text).toContain('Step 1 of 5');
    expect(fixture.componentInstance.resumeText()).toBe('My existing resume');
  });
});
