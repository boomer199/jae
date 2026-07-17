/** Registration screen — display name/email/password form that creates an account via AuthStore and routes to /welcome. */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { AuthStore } from './auth.service';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { ButtonComponent } from '../ui/button/button.component';

@Component({
  selector: 'jae-register',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, RouterLink],
  templateUrl: './register.component.html',
})
export class RegisterComponent {
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  readonly displayName = signal('');
  readonly email = signal('');
  readonly password = signal('');
  readonly error = signal('');

  async submit(): Promise<void> {
    this.error.set('');
    try {
      await this.auth.register(this.email(), this.password(), this.displayName());
      await this.router.navigateByUrl('/welcome');
    } catch {
      this.error.set('Could not create an account with those details.');
    }
  }
}
