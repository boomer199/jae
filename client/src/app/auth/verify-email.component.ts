/** Verify-email landing page — consumes the signed ?token= (bound as an input) against the API
 * on load and reports success or an invalid/expired link. */
import { ChangeDetectionStrategy, Component, OnInit, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AuthStore } from './auth.service';

type State = 'checking' | 'ok' | 'failed';

@Component({
  selector: 'jae-verify-email',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  templateUrl: './verify-email.component.html',
})
export class VerifyEmailComponent implements OnInit {
  private readonly auth = inject(AuthStore);
  readonly token = input('');
  readonly state = signal<State>('checking');

  async ngOnInit(): Promise<void> {
    if (!this.token()) {
      this.state.set('failed');
      return;
    }
    try {
      const ok = await this.auth.verifyEmail(this.token());
      this.state.set(ok ? 'ok' : 'failed');
    } catch {
      this.state.set('failed');
    }
  }
}
