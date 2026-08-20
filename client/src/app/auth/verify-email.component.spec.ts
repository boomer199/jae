/** Unit test — VerifyEmailComponent reports failure when it lands with no token (no request made)
 * and consumes a valid token against the API on init. */
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { VerifyEmailComponent } from './verify-email.component';

function setup() {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: '**', children: [] }]),
      provideHttpClient(),
      provideHttpClientTesting(),
    ],
  });
}

describe('VerifyEmailComponent', () => {
  it('reports failure with no token and issues no request', async () => {
    setup();
    const fixture = TestBed.createComponent(VerifyEmailComponent);
    await fixture.whenStable();
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Verification failed');
    TestBed.inject(HttpTestingController).verify();
  });

  it('reports success after consuming a valid token', async () => {
    setup();
    const fixture = TestBed.createComponent(VerifyEmailComponent);
    fixture.componentRef.setInput('token', 'good-token');
    fixture.detectChanges(); // ngOnInit fires the request
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.url.endsWith('/api/auth/verify-email'))
      .flush({ email_verified: true });
    await new Promise((resolve) => setTimeout(resolve, 0));
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Email verified');
  });
});
