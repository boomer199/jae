/**
 * Settings > Notifications section — the discrete notify-interval cadence, connect a Slack
 * channel (webhook, quiet hours, test-ping), and build watch rules: either the simple
 * WORD-1/WORD-2 keyword form or an advanced AND/OR condition-group builder (advanced_conditions),
 * with scope/channels/active and a debounced "≈N current jobs match" preview.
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
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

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

// -- Advanced watch-rule condition builder ------------------------------------
//
// The advanced mode composes a small AND/OR tree (WatchRule.advanced_conditions). The UI is a
// one-level-of-groups builder: a top-level combinator (match ALL / ANY of the groups) over
// groups, each of which is itself an AND/OR of "field contains value" condition rows. That
// canonical shape is exactly the {op, children:[{op, children:[{field, contains}]}]} tree the
// backend evaluates (see notifications/match.py) -- 3 levels deep, which the API's depth cap
// allows. NULL advanced_conditions falls back to the simple title/description keyword match.

type GroupOp = 'and' | 'or';
type AdvancedField = 'title' | 'description' | 'company' | 'location';

interface ConditionRow {
  field: AdvancedField;
  value: string;
}
interface ConditionGroup {
  op: GroupOp;
  conditions: ConditionRow[];
}

const ADVANCED_FIELD_OPTIONS: { value: AdvancedField; label: string }[] = [
  { value: 'title', label: 'Title' },
  { value: 'description', label: 'Description' },
  { value: 'company', label: 'Company' },
  { value: 'location', label: 'Location' },
];

/** A fresh builder state: one group (match ANY) with one blank title condition. */
function defaultGroups(): ConditionGroup[] {
  return [{ op: 'or', conditions: [{ field: 'title', value: '' }] }];
}

/** Builds the advanced_conditions tree from the builder state, dropping blank-value rows and
 * empty groups. Returns null when nothing usable remains (so the rule stays a simple rule). */
function buildAdvancedTree(rootOp: GroupOp, groups: ConditionGroup[]): unknown | null {
  const groupNodes = groups
    .map((g) => ({
      op: g.op,
      children: g.conditions
        .filter((c) => c.value.trim())
        .map((c) => ({ field: c.field, contains: c.value.trim() })),
    }))
    .filter((g) => g.children.length > 0);
  if (groupNodes.length === 0) return null;
  return { op: rootOp, children: groupNodes };
}

/** Best-effort parse of a stored advanced_conditions tree back into builder state, for editing.
 * Understands the canonical two-level shape this builder emits, and degrades gracefully (a bare
 * leaf becomes a single-condition group). Returns null when the tree isn't recognizable. */
function parseAdvancedTree(tree: unknown): { rootOp: GroupOp; groups: ConditionGroup[] } | null {
  if (!tree || typeof tree !== 'object') return null;
  const node = tree as Record<string, unknown>;
  const asLeaf = (leaf: unknown): ConditionRow | null => {
    if (!leaf || typeof leaf !== 'object') return null;
    const l = leaf as Record<string, unknown>;
    if (typeof l['field'] !== 'string') return null;
    return { field: l['field'] as AdvancedField, value: String(l['contains'] ?? '') };
  };
  if (node['op'] === 'and' || node['op'] === 'or') {
    const children = Array.isArray(node['children']) ? node['children'] : [];
    const groups: ConditionGroup[] = [];
    for (const child of children) {
      const c = child as Record<string, unknown>;
      if (c && (c['op'] === 'and' || c['op'] === 'or') && Array.isArray(c['children'])) {
        const conditions = c['children'].map(asLeaf).filter((r): r is ConditionRow => r !== null);
        if (conditions.length > 0) groups.push({ op: c['op'] as GroupOp, conditions });
      } else {
        const row = asLeaf(child);
        if (row) groups.push({ op: 'and', conditions: [row] });
      }
    }
    return groups.length > 0 ? { rootOp: node['op'] as GroupOp, groups } : null;
  }
  const bare = asLeaf(tree);
  return bare ? { rootOp: 'and', groups: [{ op: 'and', conditions: [bare] }] } : null;
}

/** Renders a stored advanced_conditions tree as a compact, human-readable line for the rule
 * card, e.g. `(title contains "engineer" OR title contains "developer") AND description
 * contains "python"`. */
function summarizeAdvancedTree(tree: unknown): string {
  if (!tree || typeof tree !== 'object') return '';
  const node = tree as Record<string, unknown>;
  if (node['op'] === 'and' || node['op'] === 'or') {
    const children = Array.isArray(node['children']) ? node['children'] : [];
    const parts = children.map(summarizeAdvancedTree).filter(Boolean);
    const joiner = node['op'] === 'and' ? ' AND ' : ' OR ';
    return parts.length > 1 ? `(${parts.join(joiner)})` : parts.join(joiner);
  }
  if (typeof node['field'] === 'string') {
    return `${node['field']} contains "${String(node['contains'] ?? '')}"`;
  }
  return '';
}

// Pure builder-state transforms (used by both the add and edit forms via signal.update).
function withGroupOp(groups: ConditionGroup[], gi: number, op: GroupOp): ConditionGroup[] {
  return groups.map((g, i) => (i === gi ? { ...g, op } : g));
}
function withAddedGroup(groups: ConditionGroup[]): ConditionGroup[] {
  return [...groups, { op: 'or', conditions: [{ field: 'title', value: '' }] }];
}
function withRemovedGroup(groups: ConditionGroup[], gi: number): ConditionGroup[] {
  const next = groups.filter((_, i) => i !== gi);
  return next.length > 0 ? next : defaultGroups();
}
function withAddedCondition(groups: ConditionGroup[], gi: number): ConditionGroup[] {
  return groups.map((g, i) =>
    i === gi ? { ...g, conditions: [...g.conditions, { field: 'title', value: '' }] } : g,
  );
}
function withRemovedCondition(groups: ConditionGroup[], gi: number, ci: number): ConditionGroup[] {
  return groups.map((g, i) => {
    if (i !== gi) return g;
    const conditions = g.conditions.filter((_, j) => j !== ci);
    return { ...g, conditions: conditions.length > 0 ? conditions : [{ field: 'title', value: '' }] };
  });
}
function withConditionField(
  groups: ConditionGroup[],
  gi: number,
  ci: number,
  field: AdvancedField,
): ConditionGroup[] {
  return groups.map((g, i) =>
    i === gi ? { ...g, conditions: g.conditions.map((c, j) => (j === ci ? { ...c, field } : c)) } : g,
  );
}
function withConditionValue(
  groups: ConditionGroup[],
  gi: number,
  ci: number,
  value: string,
): ConditionGroup[] {
  return groups.map((g, i) =>
    i === gi ? { ...g, conditions: g.conditions.map((c, j) => (j === ci ? { ...c, value } : c)) } : g,
  );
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
  imports: [
    TextFieldComponent,
    TextAreaComponent,
    ButtonComponent,
    TagComponent,
    SelectComponent,
    CardComponent,
    SkeletonComponent,
  ],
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

  // Edit-Slack-channel form. The webhook is never returned (only a masked hint), so the URL field
  // starts blank and is only sent when the user types a replacement — otherwise the webhook is kept.
  readonly editingChannelId = signal<number | null>(null);
  readonly editWebhookUrl = signal('');
  readonly editQuietStart = signal('');
  readonly editQuietEnd = signal('');
  readonly editTimezone = signal('UTC');
  readonly editChannelActive = signal(true);
  readonly savingChannelEdit = signal(false);
  readonly editChannelError = signal<string | null>(null);

  // Test-ping
  readonly testingChannelId = signal<number | null>(null);
  readonly testResults = signal<Record<number, TestPingState>>({});

  readonly advancedFieldOptions = ADVANCED_FIELD_OPTIONS;

  // Add-rule form
  readonly newRuleName = signal('');
  readonly newTitleKeywords = signal('');
  readonly newDescriptionKeywords = signal('');
  readonly newScope = signal<Scope>('favorites');
  readonly newChannelIds = signal<Set<number>>(new Set());
  readonly newActive = signal(true);
  readonly newUsOnly = signal(false);
  readonly newAdvancedMode = signal(false);
  readonly newRootOp = signal<GroupOp>('and');
  readonly newGroups = signal<ConditionGroup[]>(defaultGroups());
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
  readonly editAdvancedMode = signal(false);
  readonly editRootOp = signal<GroupOp>('and');
  readonly editGroups = signal<ConditionGroup[]>(defaultGroups());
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

  /** Open the inline edit form for a channel, seeding quiet hours / timezone / active from it.
   * The webhook URL stays blank (it's never returned) and is only changed if the user types one. */
  startEditChannel(channel: NotificationChannel): void {
    this.editingChannelId.set(channel.id ?? null);
    this.editWebhookUrl.set('');
    this.editQuietStart.set(channel.quiet_start ?? '');
    this.editQuietEnd.set(channel.quiet_end ?? '');
    this.editTimezone.set(channel.timezone ?? 'UTC');
    this.editChannelActive.set(channel.is_active ?? true);
    this.editChannelError.set(null);
  }

  cancelEditChannel(): void {
    this.editingChannelId.set(null);
  }

  async saveChannelEdit(channelId: number): Promise<void> {
    this.savingChannelEdit.set(true);
    this.editChannelError.set(null);
    const webhookUrl = this.editWebhookUrl().trim();
    try {
      const updated = await firstValueFrom(
        this.channelsApi.updateChannel({
          channel_id: channelId,
          body: {
            // Only send the webhook if the user typed a replacement — blank means keep the current.
            ...(webhookUrl ? { webhook_url: webhookUrl } : {}),
            quiet_start: this.editQuietStart().trim() || null,
            quiet_end: this.editQuietEnd().trim() || null,
            timezone: this.editTimezone().trim() || 'UTC',
            is_active: this.editChannelActive(),
          },
        }),
      );
      this.channels.update((list) => list.map((c) => (c.id === channelId ? updated : c)));
      this.editingChannelId.set(null);
    } catch {
      this.editChannelError.set('Could not save changes. Check the fields and try again.');
    } finally {
      this.savingChannelEdit.set(false);
    }
  }

  toggleNewChannel(channelId: number, checked: boolean): void {
    this.newChannelIds.update((s) => withToggled(s, channelId, checked));
  }

  toggleEditChannel(channelId: number, checked: boolean): void {
    this.editChannelIds.update((s) => withToggled(s, channelId, checked));
  }

  // -- Advanced condition-builder mutators (add form) --
  addNewGroup(): void {
    this.newGroups.update(withAddedGroup);
  }
  removeNewGroup(gi: number): void {
    this.newGroups.update((g) => withRemovedGroup(g, gi));
  }
  setNewGroupOp(gi: number, op: GroupOp): void {
    this.newGroups.update((g) => withGroupOp(g, gi, op));
  }
  addNewCondition(gi: number): void {
    this.newGroups.update((g) => withAddedCondition(g, gi));
  }
  removeNewCondition(gi: number, ci: number): void {
    this.newGroups.update((g) => withRemovedCondition(g, gi, ci));
  }
  setNewConditionField(gi: number, ci: number, field: AdvancedField): void {
    this.newGroups.update((g) => withConditionField(g, gi, ci, field));
  }
  setNewConditionValue(gi: number, ci: number, value: string): void {
    this.newGroups.update((g) => withConditionValue(g, gi, ci, value));
  }

  // -- Advanced condition-builder mutators (edit form) --
  addEditGroup(): void {
    this.editGroups.update(withAddedGroup);
  }
  removeEditGroup(gi: number): void {
    this.editGroups.update((g) => withRemovedGroup(g, gi));
  }
  setEditGroupOp(gi: number, op: GroupOp): void {
    this.editGroups.update((g) => withGroupOp(g, gi, op));
  }
  addEditCondition(gi: number): void {
    this.editGroups.update((g) => withAddedCondition(g, gi));
  }
  removeEditCondition(gi: number, ci: number): void {
    this.editGroups.update((g) => withRemovedCondition(g, gi, ci));
  }
  setEditConditionField(gi: number, ci: number, field: AdvancedField): void {
    this.editGroups.update((g) => withConditionField(g, gi, ci, field));
  }
  setEditConditionValue(gi: number, ci: number, value: string): void {
    this.editGroups.update((g) => withConditionValue(g, gi, ci, value));
  }

  /** A rule needs a name; either/both keyword lists may be empty (empty = match any). */
  canAddRule(): boolean {
    return this.newRuleName().trim().length > 0;
  }

  /** Compact human-readable line for an advanced rule on its display card. */
  describeAdvanced(rule: WatchRule): string {
    return summarizeAdvancedTree(rule.advanced_conditions);
  }

  addRule(): void {
    if (!this.canAddRule()) return;
    this.addingRule.set(true);
    this.addRuleError.set(null);
    const advancedConditions = this.newAdvancedMode()
      ? buildAdvancedTree(this.newRootOp(), this.newGroups())
      : null;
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
          advanced_conditions: advancedConditions,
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
          this.newAdvancedMode.set(false);
          this.newRootOp.set('and');
          this.newGroups.set(defaultGroups());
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
    const parsed = parseAdvancedTree(rule.advanced_conditions);
    this.editAdvancedMode.set(parsed !== null);
    this.editRootOp.set(parsed?.rootOp ?? 'and');
    this.editGroups.set(parsed?.groups ?? defaultGroups());
  }

  cancelEditRule(): void {
    this.editingRuleId.set(null);
  }

  saveRuleEdit(id: number): void {
    const name = this.editRuleName().trim();
    const titleKeywords = fromListText(this.editTitleKeywords());
    const descriptionKeywords = fromListText(this.editDescriptionKeywords());
    if (!name) return;
    this.savingRuleEdit.set(true);
    const advancedConditions = this.editAdvancedMode()
      ? buildAdvancedTree(this.editRootOp(), this.editGroups())
      : null;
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
          advanced_conditions: advancedConditions,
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
