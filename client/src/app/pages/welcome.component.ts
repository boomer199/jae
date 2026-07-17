/**
 * First-run wizard — walks a new user through picking/adding role types
 * (with suggestions) before routing into the app; seeds initial settings.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AuthStore } from '../auth/auth.service';
import { SettingsConfigService } from '../api/services/settings-config.service';
import { SettingsCoreService } from '../api/services/settings-core.service';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { ButtonComponent } from '../ui/button/button.component';

export interface RoleSuggestion {
  key: string;
  label: string;
}

const SUGGESTIONS: RoleSuggestion[] = [
  { key: 'swe_intern', label: 'SWE Internship' },
  { key: 'swe_newgrad', label: 'SWE New Grad' },
];

const slugify = (label: string): string =>
  label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

@Component({
  selector: 'jae-welcome',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent],
  templateUrl: './welcome.component.html',
})
export class WelcomeComponent {
  private readonly auth = inject(AuthStore);
  private readonly configApi = inject(SettingsConfigService);
  private readonly coreApi = inject(SettingsCoreService);
  private readonly router = inject(Router);

  readonly suggestions = SUGGESTIONS;
  readonly step = signal<'roles' | 'key'>('roles');
  readonly selected = signal<Set<string>>(new Set());
  readonly customLabel = signal('');
  readonly savingRoles = signal(false);
  readonly rolesError = signal('');

  readonly apiKey = signal('');
  readonly validating = signal(false);
  readonly savingKey = signal(false);
  readonly validation = signal<{ ok: boolean; error: string | null } | null>(null);

  isSelected(key: string): boolean {
    return this.selected().has(key);
  }

  toggle(key: string): void {
    const next = new Set(this.selected());
    if (next.has(key)) next.delete(key);
    else next.add(key);
    this.selected.set(next);
  }

  async continueFromRoles(): Promise<void> {
    this.rolesError.set('');
    const chosen: RoleSuggestion[] = this.suggestions.filter((s) => this.isSelected(s.key));
    const custom = this.customLabel().trim();
    if (custom) chosen.push({ key: slugify(custom), label: custom });
    if (chosen.length === 0) {
      this.rolesError.set('Pick at least one role type to continue.');
      return;
    }
    this.savingRoles.set(true);
    try {
      for (const role of chosen) {
        await firstValueFrom(
          this.configApi.createRoleType({ body: { key: role.key, display_name: role.label } }),
        );
      }
      await this.auth.loadMe();
      this.step.set('key');
    } catch {
      this.rolesError.set('Could not save your roles. Try again.');
    } finally {
      this.savingRoles.set(false);
    }
  }

  async validateKey(): Promise<void> {
    const key = this.apiKey().trim();
    if (!key) return;
    this.validating.set(true);
    this.validation.set(null);
    try {
      await firstValueFrom(this.coreApi.putApiKey({ body: { key } }));
      const result = await firstValueFrom(this.coreApi.validateApiKey());
      this.validation.set({ ok: !!result.ok, error: result.error ?? null });
    } catch {
      this.validation.set({ ok: false, error: 'Could not validate the key.' });
    } finally {
      this.validating.set(false);
    }
  }

  async finish(): Promise<void> {
    const key = this.apiKey().trim();
    if (key && !this.validation()) {
      this.savingKey.set(true);
      try {
        await firstValueFrom(this.coreApi.putApiKey({ body: { key } }));
      } catch {
        /* empty */
      } finally {
        this.savingKey.set(false);
      }
    }
    await this.router.navigateByUrl('/dashboard');
  }

  async skip(): Promise<void> {
    await this.router.navigateByUrl('/dashboard');
  }
}
