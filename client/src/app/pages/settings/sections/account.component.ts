/**
 * Settings > Account — delete your account (irreversible). Logging out lives in the sidebar.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AuthService as AuthApi } from '../../../api/services/auth.service';
import { AuthStore } from '../../../auth/auth.service';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';

@Component({
  selector: 'jae-settings-account',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, CardComponent],
  templateUrl: './account.component.html',
})
export class AccountSectionComponent {
  private readonly api = inject(AuthApi);
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);
  readonly confirming = signal(false);
  readonly deleting = signal(false);
  readonly error = signal<string | null>(null);

  async deleteAccount(): Promise<void> {
    this.deleting.set(true);
    this.error.set(null);
    try {
      await firstValueFrom(this.api.deleteAccount());
      this.auth.logout();
      await this.router.navigateByUrl('/');
    } catch {
      this.error.set("Couldn't delete your account — please try again.");
      this.deleting.set(false);
    }
  }
}
