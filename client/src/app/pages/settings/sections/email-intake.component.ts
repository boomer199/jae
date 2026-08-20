/**
 * Settings > Email intake section — the copyable inbound address/token (+ regenerate), an
 * enabled toggle, the auto-reject toggle + reject-confidence threshold, and a "Connect your job
 * mailbox" card (IMAP connect, Test connection, last-sync status, Sync now) — all via EmailSettingsService.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { EmailSettingsService } from '../../../api/services/email-settings.service';
import { EmailIntakeSettings } from '../../../api/models/email-intake-settings';
import { EmailIntakeSettingsUpdate } from '../../../api/models/email-intake-settings-update';
import { ButtonComponent } from '../../../ui/button/button.component';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

const COPY_RESET_MS = 2000;
const MS_PER_MIN = 60_000;

/** Serializes reject_confidence for the text/range control, falling back when unset. */
function numText(value: number | undefined, fallback: number): string {
  return typeof value === 'number' && !Number.isNaN(value) ? String(value) : String(fallback);
}

/** Renders an ISO timestamp as a short "N min/hr/days ago" string, or 'never' when absent. */
function relativeTime(iso: string | null | undefined): string {
  if (!iso) return 'never';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return 'never';
  const diffMin = Math.max(0, Math.round((Date.now() - then) / MS_PER_MIN));
  if (diffMin < 1) return 'just now';
  if (diffMin < 60) return `${diffMin} min ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr} hr ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay} day${diffDay === 1 ? '' : 's'} ago`;
}

@Component({
  selector: 'jae-settings-email-intake',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent, TextFieldComponent, CardComponent, SkeletonComponent],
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

  // Mailbox connect card
  readonly imapUsername = signal('');
  readonly imapPasswordInput = signal('');
  readonly imapPasswordSet = signal(false);
  readonly advancedOpen = signal(false);
  readonly imapHost = signal('imap.gmail.com');
  readonly imapPortText = signal('993');
  readonly imapFolder = signal('INBOX');
  readonly savingMailbox = signal(false);
  readonly mailboxSaveError = signal<string | null>(null);

  readonly testingConnection = signal(false);
  readonly testConnectionResult = signal<{ ok: boolean; error?: string | null } | null>(null);

  readonly syncing = signal(false);
  readonly syncResult = signal<number | null>(null);
  readonly syncError = signal<string | null>(null);

  readonly imapLastStatus = signal<string | null>(null);
  readonly imapLastPollAt = signal<string | null>(null);
  readonly imapLastError = signal<string | null>(null);

  readonly lastSyncRelative = computed(() => relativeTime(this.imapLastPollAt()));
  readonly mailboxConnected = computed(() => this.imapPasswordSet() && !this.imapPasswordInput());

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

  toggleAdvanced(): void {
    this.advancedOpen.update((v) => !v);
  }

  async connectMailbox(): Promise<void> {
    this.savingMailbox.set(true);
    this.mailboxSaveError.set(null);
    try {
      const body: Partial<EmailIntakeSettingsUpdate> = {
        imap_username: this.imapUsername().trim() || null,
        imap_host: this.imapHost().trim() || 'imap.gmail.com',
        imap_port: Math.max(1, Number(this.imapPortText()) || 993),
        imap_folder: this.imapFolder().trim() || 'INBOX',
      };
      const password = this.imapPasswordInput();
      if (password) body['imap_password'] = password;
      const updated = await firstValueFrom(this.api.updateEmailSettings({ body }));
      this.applySettings(updated);
      this.imapPasswordInput.set('');
    } catch {
      this.mailboxSaveError.set('Could not save mailbox settings.');
    } finally {
      this.savingMailbox.set(false);
    }
  }

  testConnection(): void {
    this.testingConnection.set(true);
    this.testConnectionResult.set(null);
    this.api.testEmailSettingsConnection().subscribe({
      next: (result) => {
        this.testConnectionResult.set({ ok: result.ok ?? false, error: result.error });
        this.testingConnection.set(false);
      },
      error: () => {
        this.testConnectionResult.set({ ok: false, error: 'Request failed.' });
        this.testingConnection.set(false);
      },
    });
  }

  syncNow(): void {
    this.syncing.set(true);
    this.syncError.set(null);
    this.syncResult.set(null);
    this.api.syncEmailSettings().subscribe({
      next: (result) => {
        this.syncResult.set(result.ingested ?? 0);
        this.syncing.set(false);
        this.api.getEmailSettings().subscribe((settings) => this.applySettings(settings));
      },
      error: () => {
        this.syncError.set('Sync failed.');
        this.syncing.set(false);
      },
    });
  }

  private applySettings(settings: EmailIntakeSettings): void {
    this.enabled.set(settings.enabled ?? false);
    this.autoRejectEnabled.set(settings.auto_reject_enabled ?? false);
    this.inboundAddress.set(settings.inbound_address ?? '');
    this.inboundToken.set(settings.inbound_token ?? '');
    this.rejectConfidenceText.set(numText(settings.reject_confidence, 0.9));

    this.imapUsername.set(settings.imap_username ?? '');
    this.imapPasswordSet.set(settings.imap_password_set ?? false);
    this.imapHost.set(settings.imap_host ?? 'imap.gmail.com');
    this.imapPortText.set(numText(settings.imap_port, 993));
    this.imapFolder.set(settings.imap_folder ?? 'INBOX');
    this.imapLastStatus.set(settings.imap_last_status ?? null);
    this.imapLastPollAt.set(settings.imap_last_poll_at ?? null);
    this.imapLastError.set(settings.imap_last_error ?? null);
  }
}
