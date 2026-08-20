/** Unit test — ForgotPasswordComponent renders its email field and swaps to a neutral,
 * enumeration-safe confirmation after submit. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { ForgotPasswordComponent } from './forgot-password.component';

describe('ForgotPasswordComponent', () => {
  it('shows a neutral confirmation after requesting a reset', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const fixture = TestBed.createComponent(ForgotPasswordComponent);
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Email');

    fixture.componentInstance.email.set('a@example.com');
    const done = fixture.componentInstance.submit();
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.url.endsWith('/api/auth/password-reset/request'))
      .flush({ status: 'ok' });
    await done;
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('If an account exists');
  });
});
