/** Unit test for WelcomeComponent — verifies the first-run wizard starts on the Roles step. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { WelcomeComponent } from './welcome.component';

describe('WelcomeComponent', () => {
  it('starts on the Roles step with the two suggestions', async () => {
    TestBed.configureTestingModule({
      providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(WelcomeComponent);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('SWE Internship');
    expect(text).toContain('SWE New Grad');
    expect(text).toContain('Continue');
  });
});
