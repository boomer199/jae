/** Login screen — email/password form that authenticates via AuthStore and routes to /dashboard. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { AuthStore } from './auth.service';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { ButtonComponent } from '../ui/button/button.component';

@Component({
  selector: 'jae-login',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, RouterLink],
  templateUrl: './login.component.html',
})
export class LoginComponent {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  readonly email = signal('');
  readonly password = signal('');
  readonly error = signal('');

  async submit(): Promise<void> {
    this.error.set('');
    try {
      await this.auth.login(this.email(), this.password());
      await this.router.navigateByUrl('/dashboard');
    } catch {
      this.error.set('Invalid email or password.');
    }
  }
}
