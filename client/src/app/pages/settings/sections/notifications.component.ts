/**
 * Settings > Notifications section — the discrete notify-interval cadence, connect a Slack
 * channel (webhook, quiet hours, test-ping), and build WORD-1/WORD-2 keyword watch rules (scope,
 * channels, active) with a debounced "≈N current jobs match" preview.
 */
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { firstValueFrom, forkJoin } from 'rxjs';
import { ChannelsService } from '../../../api/services/channels.service';
import { WatchRulesService } from '../../../api/services/watch-rules.service';
import { NotificationSettingsService } from '../../../api/services/notification-settings.service';
import { NotificationChannel } from '../../../api/models/notification-channel';
import { NotificationSettingsUpdate } from '../../../api/models/notification-settings-update';
import { WatchRule } from '../../../api/models/watch-rule';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { TagComponent } from '../../../ui/tag/tag.component';
import { SelectComponent, SelectOption } from '../../../ui/select/select.component';

type NotifyIntervalMinutes = NonNullable<NotificationSettingsUpdate['notify_interval_minutes']>;

/** The 8 discrete cadences the backend accepts for NotificationSettings.notify_interval_minutes. */
const NOTIFY_INTERVAL_OPTIONS: SelectOption[] = [15, 30, 45, 60, 75, 90, 105, 120].map((minutes) => ({
  value: String(minutes),
  label: `${minutes} minutes`,
}));

const DEFAULT_NOTIFY_INTERVAL_MINUTES: NotifyIntervalMinutes = 30;

const DEFAULT_HEARTBEAT_HOUR = 9;

/** Friendly 12-hour label for an hour-of-day (0-23), e.g. 0 -> "12 AM", 13 -> "1 PM". */
function hourLabel(hour: number): string {
  const period = hour < 12 ? 'AM' : 'PM';
  const twelveHour = hour % 12 === 0 ? 12 : hour % 12;
  return `${twelveHour} ${period}`;
}

const HEARTBEAT_HOUR_OPTIONS: SelectOption[] = Array.from({ length: 24 }, (_, hour) => ({
  value: String(hour),
  label: hourLabel(hour),
}));

type Scope = WatchRule['scope'];

const PREVIEW_DEBOUNCE_MS = 300;

/** Serializes a string[] for display in a comma-or-newline list textarea. */
function toListText(value: string[] | undefined): string {
  return (value ?? []).join('\n');
}

/** Parses a comma-or-newline list textarea back into a trimmed, empty-dropped string[]. */
function fromListText(text: string): string[] {
  return text
    .split(/[,\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function withToggled(current: Set<number>, id: number, checked: boolean): Set<number> {
  const next = new Set(current);
  if (checked) next.add(id);
  else next.delete(id);
  return next;
}

/** ng-openapi-gen renders the nullable `location_filter` enum as `'us' | 'null'` (a literal
 * *string* `'null'`) instead of `'us' | null`; this bridges our real null/'us' value across
 * that generated-code type gap without hand-editing the generated model. */
function usOnlyToLocationFilter(usOnly: boolean): WatchRule['location_filter'] {
  return (usOnly ? 'us' : null) as unknown as WatchRule['location_filter'];
}

interface TestPingState {
  ok: boolean;
  error?: string | null;
}

@Component({
  selector: 'jae-settings-notifications',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, TextAreaComponent, ButtonComponent, TagComponent, SelectComponent],
  templateUrl: './notifications.component.html',
})
export class NotificationsSectionComponent {
  private readonly channelsApi = inject(ChannelsService);
  private readonly rulesApi = inject(WatchRulesService);
  private readonly notificationSettingsApi = inject(NotificationSettingsService);

  readonly loading = signal(true);
  readonly channels = signal<NotificationChannel[]>([]);
  readonly rules = signal<WatchRule[]>([]);

  // Notify-interval cadence
  readonly notifyIntervalOptions = NOTIFY_INTERVAL_OPTIONS;
  readonly notifyIntervalMinutesText = signal(String(DEFAULT_NOTIFY_INTERVAL_MINUTES));
  readonly savingCadence = signal(false);
  readonly savedCadence = signal(false);
  readonly cadenceError = signal<string | null>(null);

  // Urgent email Slack alerts
  readonly notifyUrgentEmails = signal(true);
  readonly savingUrgent = signal(false);
  readonly savedUrgent = signal(false);

  // Daily heartbeat
  readonly heartbeatHourOptions = HEARTBEAT_HOUR_OPTIONS;
  readonly heartbeatEnabled = signal(false);
  readonly heartbeatHourText = signal(String(DEFAULT_HEARTBEAT_HOUR));
  readonly savingHeartbeat = signal(false);
  readonly savedHeartbeat = signal(false);

  // Connect-Slack form
  readonly newWebhookUrl = signal('');
  readonly newQuietStart = signal('');
  readonly newQuietEnd = signal('');
  readonly newTimezone = signal('UTC');
  readonly connecting = signal(false);
  readonly connectError = signal<string | null>(null);

  // Test-ping
  readonly testingChannelId = signal<number | null>(null);
  readonly testResults = signal<Record<number, TestPingState>>({});

  // Add-rule form
  readonly newRuleName = signal('');
  readonly newTitleKeywords = signal('');
  readonly newDescriptionKeywords = signal('');
  readonly newScope = signal<Scope>('favorites');
  readonly newChannelIds = signal<Set<number>>(new Set());
  readonly newActive = signal(true);
  readonly newUsOnly = signal(false);
  readonly addingRule = signal(false);
  readonly addRuleError = signal<string | null>(null);

  // Edit-rule form
  readonly editingRuleId = signal<number | null>(null);
  readonly editRuleName = signal('');
  readonly editTitleKeywords = signal('');
  readonly editDescriptionKeywords = signal('');
  readonly editScope = signal<Scope>('favorites');
  readonly editChannelIds = signal<Set<number>>(new Set());
  readonly editActive = signal(true);
  readonly editUsOnly = signal(false);
  readonly savingRuleEdit = signal(false);

  // Preview
  readonly previewCounts = signal<Record<number, number>>({});
  readonly previewPending = signal<Set<number>>(new Set());
  private previewTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    forkJoin({
      channels: this.channelsApi.listChannels(),
      rules: this.rulesApi.listWatchRules(),
      notificationSettings: this.notificationSettingsApi.getNotificationSettings(),
    }).subscribe(({ channels, rules, notificationSettings }) => {
      this.channels.set(channels);
      this.rules.set(rules);
      this.notifyIntervalMinutesText.set(
        String(notificationSettings.notify_interval_minutes ?? DEFAULT_NOTIFY_INTERVAL_MINUTES),
      );
      this.notifyUrgentEmails.set(notificationSettings.notify_urgent_emails ?? true);
      this.heartbeatEnabled.set(notificationSettings.heartbeat_enabled ?? false);
      this.heartbeatHourText.set(String(notificationSettings.heartbeat_hour ?? DEFAULT_HEARTBEAT_HOUR));
      this.loading.set(false);
    });
  }

  async saveCadence(): Promise<void> {
    const minutes = (Number(this.notifyIntervalMinutesText()) ||
      DEFAULT_NOTIFY_INTERVAL_MINUTES) as NotifyIntervalMinutes;
    this.savingCadence.set(true);
    this.savedCadence.set(false);
    this.cadenceError.set(null);
    try {
      const updated = await firstValueFrom(
        this.notificationSettingsApi.updateNotificationSettings({ body: { notify_interval_minutes: minutes } }),
      );
      this.notifyIntervalMinutesText.set(String(updated.notify_interval_minutes ?? minutes));
      this.savedCadence.set(true);
    } catch {
      this.cadenceError.set('Could not save the notification cadence.');
    } finally {
      this.savingCadence.set(false);
    }
  }

  async saveUrgent(): Promise<void> {
    this.savingUrgent.set(true);
    this.savedUrgent.set(false);
    try {
      const updated = await firstValueFrom(
        this.notificationSettingsApi.updateNotificationSettings({
          body: { notify_urgent_emails: this.notifyUrgentEmails() },
        }),
      );
      this.notifyUrgentEmails.set(updated.notify_urgent_emails ?? true);
      this.savedUrgent.set(true);
    } finally {
      this.savingUrgent.set(false);
    }
  }

  async saveHeartbeat(): Promise<void> {
    const hour = Number(this.heartbeatHourText()) || DEFAULT_HEARTBEAT_HOUR;
    this.savingHeartbeat.set(true);
    this.savedHeartbeat.set(false);
    try {
      const updated = await firstValueFrom(
        this.notificationSettingsApi.updateNotificationSettings({
          body: { heartbeat_enabled: this.heartbeatEnabled(), heartbeat_hour: hour },
        }),
      );
      this.heartbeatEnabled.set(updated.heartbeat_enabled ?? false);
      this.heartbeatHourText.set(String(updated.heartbeat_hour ?? hour));
      this.savedHeartbeat.set(true);
    } finally {
      this.savingHeartbeat.set(false);
    }
  }

  testResult(channelId: number | undefined): TestPingState | undefined {
    return channelId == null ? undefined : this.testResults()[channelId];
  }

  async connectSlack(): Promise<void> {
    const webhookUrl = this.newWebhookUrl().trim();
    if (!webhookUrl) return;
    this.connecting.set(true);
    this.connectError.set(null);
    try {
      const created = await firstValueFrom(
        this.channelsApi.createChannel({
          body: {
            type: 'slack',
            webhook_url: webhookUrl,
            quiet_start: this.newQuietStart().trim() || undefined,
            quiet_end: this.newQuietEnd().trim() || undefined,
            timezone: this.newTimezone().trim() || 'UTC',
          },
        }),
      );
      this.channels.update((list) => [...list, created]);
      this.newWebhookUrl.set('');
      this.newQuietStart.set('');
      this.newQuietEnd.set('');
      this.newTimezone.set('UTC');
    } catch {
      this.connectError.set('Could not connect Slack. Check the webhook URL and try again.');
    } finally {
      this.connecting.set(false);
    }
  }

  testPing(channelId: number): void {
    this.testingChannelId.set(channelId);
    this.channelsApi.testChannel({ channel_id: channelId }).subscribe({
      next: (result) => {
        this.testResults.update((m) => ({ ...m, [channelId]: { ok: result.ok ?? false, error: result.error } }));
        this.testingChannelId.set(null);
      },
      error: () => {
        this.testResults.update((m) => ({ ...m, [channelId]: { ok: false, error: 'Request failed.' } }));
        this.testingChannelId.set(null);
      },
    });
  }

  removeChannel(channelId: number): void {
    this.channelsApi.deleteChannel({ channel_id: channelId }).subscribe(() => {
      this.channels.update((list) => list.filter((c) => c.id !== channelId));
    });
  }

  toggleNewChannel(channelId: number, checked: boolean): void {
    this.newChannelIds.update((s) => withToggled(s, channelId, checked));
  }

  toggleEditChannel(channelId: number, checked: boolean): void {
    this.editChannelIds.update((s) => withToggled(s, channelId, checked));
  }

  canAddRule(): boolean {
    return (
      this.newRuleName().trim().length > 0 &&
      fromListText(this.newTitleKeywords()).length > 0 &&
      fromListText(this.newDescriptionKeywords()).length > 0
    );
  }

  addRule(): void {
    if (!this.canAddRule()) return;
    this.addingRule.set(true);
    this.addRuleError.set(null);
    this.rulesApi
      .createWatchRule({
        body: {
          name: this.newRuleName().trim(),
          title_keywords: fromListText(this.newTitleKeywords()),
          description_keywords: fromListText(this.newDescriptionKeywords()),
          scope: this.newScope(),
          channel_ids: Array.from(this.newChannelIds()),
          is_active: this.newActive(),
          location_filter: usOnlyToLocationFilter(this.newUsOnly()),
        },
      })
      .subscribe({
        next: (created) => {
          this.rules.update((list) => [...list, created]);
          this.newRuleName.set('');
          this.newTitleKeywords.set('');
          this.newDescriptionKeywords.set('');
          this.newScope.set('favorites');
          this.newChannelIds.set(new Set());
          this.newActive.set(true);
          this.newUsOnly.set(false);
          this.addingRule.set(false);
          if (created.id != null) this.schedulePreview(created.id);
        },
        error: () => {
          this.addRuleError.set('Could not add the rule.');
          this.addingRule.set(false);
        },
      });
  }

  startEditRule(rule: WatchRule): void {
    this.editingRuleId.set(rule.id ?? null);
    this.editRuleName.set(rule.name);
    this.editTitleKeywords.set(toListText(rule.title_keywords));
    this.editDescriptionKeywords.set(toListText(rule.description_keywords));
    this.editScope.set(rule.scope);
    this.editChannelIds.set(new Set(rule.channel_ids ?? []));
    this.editActive.set(rule.is_active ?? true);
    this.editUsOnly.set(rule.location_filter === 'us');
  }

  cancelEditRule(): void {
    this.editingRuleId.set(null);
  }

  saveRuleEdit(id: number): void {
    const name = this.editRuleName().trim();
    const titleKeywords = fromListText(this.editTitleKeywords());
    const descriptionKeywords = fromListText(this.editDescriptionKeywords());
    if (!name || titleKeywords.length === 0 || descriptionKeywords.length === 0) return;
    this.savingRuleEdit.set(true);
    this.rulesApi
      .updateWatchRule({
        rule_id: id,
        body: {
          name,
          title_keywords: titleKeywords,
          description_keywords: descriptionKeywords,
          scope: this.editScope(),
          channel_ids: Array.from(this.editChannelIds()),
          is_active: this.editActive(),
          location_filter: usOnlyToLocationFilter(this.editUsOnly()),
        },
      })
      .subscribe({
        next: (updated) => {
          this.rules.update((list) => list.map((r) => (r.id === id ? updated : r)));
          this.editingRuleId.set(null);
          this.savingRuleEdit.set(false);
          this.schedulePreview(id);
        },
        error: () => this.savingRuleEdit.set(false),
      });
  }

  removeRule(id: number): void {
    this.rulesApi.deleteWatchRule({ rule_id: id }).subscribe(() => {
      this.rules.update((list) => list.filter((r) => r.id !== id));
      this.previewCounts.update((m) => {
        const next = { ...m };
        delete next[id];
        return next;
      });
    });
  }

  /** Debounced "≈N current jobs match" preview — called on save/edit or the Preview button. */
  schedulePreview(ruleId: number): void {
    this.previewPending.update((s) => new Set(s).add(ruleId));
    clearTimeout(this.previewTimer);
    this.previewTimer = setTimeout(() => {
      this.rulesApi.getWatchRulePreview({ rule_id: ruleId }).subscribe({
        next: (result) => {
          this.previewCounts.update((m) => ({ ...m, [ruleId]: result.count ?? 0 }));
          this.clearPreviewPending(ruleId);
        },
        error: () => this.clearPreviewPending(ruleId),
      });
    }, PREVIEW_DEBOUNCE_MS);
  }

  private clearPreviewPending(ruleId: number): void {
    this.previewPending.update((s) => {
      const next = new Set(s);
      next.delete(ruleId);
      return next;
    });
  }
}
