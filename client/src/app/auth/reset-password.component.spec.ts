/** Unit test — ResetPasswordComponent renders its new-password field and enforces the minimum
 * length client-side before calling the API. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { ResetPasswordComponent } from './reset-password.component';

describe('ResetPasswordComponent', () => {
  it('rejects a too-short password without hitting the API', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const fixture = TestBed.createComponent(ResetPasswordComponent);
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('New password');

    fixture.componentInstance.password.set('short');
    await fixture.componentInstance.submit();
    expect(fixture.componentInstance.error()).toContain('at least 8');
    TestBed.inject(HttpTestingController).verify();
  });
});
