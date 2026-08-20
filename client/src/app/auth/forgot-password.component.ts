/** Forgot-password screen — emails a reset link via AuthStore; the confirmation is deliberately
 * neutral (enumeration-safe), shown whether or not the address has an account. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AuthStore } from './auth.service';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { ButtonComponent } from '../ui/button/button.component';

@Component({
  selector: 'jae-forgot-password',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, RouterLink],
  templateUrl: './forgot-password.component.html',
})
export class ForgotPasswordComponent {
  private readonly auth = inject(AuthStore);
  readonly email = signal('');
  readonly sent = signal(false);

  async submit(): Promise<void> {
    try {
      await this.auth.requestPasswordReset(this.email());
    } finally {
      // Always show the same neutral confirmation, even on error, to avoid leaking whether the
      // account exists.
      this.sent.set(true);
    }
  }
}
