/**
 * Settings > Email intake section — the copyable inbound address/token (+ regenerate), an
 * enabled toggle, and the auto-reject toggle (with a clear warning) + reject-confidence
 * threshold, saved via EmailSettingsService.updateEmailSettings.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { EmailSettingsService } from '../../../api/services/email-settings.service';
import { ButtonComponent } from '../../../ui/button/button.component';

const COPY_RESET_MS = 2000;

/** Serializes reject_confidence for the text/range control, falling back when unset. */
function numText(value: number | undefined, fallback: number): string {
  return typeof value === 'number' && !Number.isNaN(value) ? String(value) : String(fallback);
}

@Component({
  selector: 'jae-settings-email-intake',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent],
  templateUrl: './email-intake.component.html',
})
export class EmailIntakeSectionComponent {
  private readonly api = inject(EmailSettingsService);

  readonly loading = signal(true);

  readonly inboundAddress = signal('');
  readonly inboundToken = signal('');
  readonly copied = signal(false);
  readonly regenerating = signal(false);

  readonly enabled = signal(false);
  readonly autoRejectEnabled = signal(false);
  readonly rejectConfidenceText = signal('0.9');
  readonly savingSettings = signal(false);
  readonly savedSettings = signal(false);
  readonly saveError = signal<string | null>(null);

  private copyTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    this.api.getEmailSettings().subscribe((settings) => {
      this.applySettings(settings);
      this.loading.set(false);
    });
  }

  copyAddress(): void {
    const address = this.inboundAddress();
    if (!address) return;
    navigator.clipboard?.writeText(address).then(
      () => {
        this.copied.set(true);
        clearTimeout(this.copyTimer);
        this.copyTimer = setTimeout(() => this.copied.set(false), COPY_RESET_MS);
      },
      () => {
        // Clipboard access can be denied by the browser; the address is still visible and
        // selectable, so this is a silent no-op rather than a hard error.
      },
    );
  }

  async regenerateToken(): Promise<void> {
    this.regenerating.set(true);
    try {
      const updated = await firstValueFrom(this.api.updateEmailSettings({ body: { regenerate_token: true } }));
      this.applySettings(updated);
    } finally {
      this.regenerating.set(false);
    }
  }

  async saveSettings(): Promise<void> {
    this.savingSettings.set(true);
    this.savedSettings.set(false);
    this.saveError.set(null);
    try {
      const updated = await firstValueFrom(
        this.api.updateEmailSettings({
          body: {
            enabled: this.enabled(),
            auto_reject_enabled: this.autoRejectEnabled(),
            reject_confidence: Math.max(0, Math.min(1, Number(this.rejectConfidenceText()) || 0)),
          },
        }),
      );
      this.applySettings(updated);
      this.savedSettings.set(true);
    } catch {
      this.saveError.set('Could not save email intake settings.');
    } finally {
      this.savingSettings.set(false);
    }
  }

  private applySettings(settings: {
    enabled?: boolean;
    auto_reject_enabled?: boolean;
    inbound_address?: string;
    inbound_token?: string;
    reject_confidence?: number;
  }): void {
    this.enabled.set(settings.enabled ?? false);
    this.autoRejectEnabled.set(settings.auto_reject_enabled ?? false);
    this.inboundAddress.set(settings.inbound_address ?? '');
    this.inboundToken.set(settings.inbound_token ?? '');
    this.rejectConfidenceText.set(numText(settings.reject_confidence, 0.9));
  }
}
