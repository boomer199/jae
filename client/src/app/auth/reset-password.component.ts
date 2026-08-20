/** Reset-password confirm screen — reads the signed token from the ?token= query (bound as an
 * input), sets the new password via AuthStore, and routes to /login on success. */
import { ChangeDetectionStrategy, Component, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { AuthStore } from './auth.service';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { ButtonComponent } from '../ui/button/button.component';

@Component({
  selector: 'jae-reset-password',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, RouterLink],
  templateUrl: './reset-password.component.html',
})
export class ResetPasswordComponent {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  readonly token = input('');
  readonly password = signal('');
  readonly error = signal('');
  readonly done = signal(false);

  async submit(): Promise<void> {
    this.error.set('');
    if (this.password().length < 8) {
      this.error.set('Password must be at least 8 characters.');
      return;
    }
    try {
      await this.auth.confirmPasswordReset(this.token(), this.password());
      this.done.set(true);
      await this.router.navigateByUrl('/login');
    } catch {
      this.error.set('That reset link is invalid or has expired.');
    }
  }
}
