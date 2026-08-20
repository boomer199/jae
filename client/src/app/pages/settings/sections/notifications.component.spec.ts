/** Unit tests for NotificationsSectionComponent — loads channels + watch rules + the notify
 * cadence on init, exercises connect/test-ping/delete for channels and the add/edit/delete/preview
 * flows for watch rules, and the discrete notify-interval-minutes select against
 * ChannelsService/WatchRulesService/NotificationSettingsService. */
import { vi } from 'vitest';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { NotificationsSectionComponent } from './notifications.component';

const NOTIFICATION_SETTINGS = { notify_interval_minutes: 30, notify_urgent_emails: false };

const CHANNEL_SLACK = {
  id: 1,
  type: 'slack',
  config_hint: 'https://hooks.slack.com/…/T0…/B0…/xxx',
  is_active: true,
  quiet_start: null,
  quiet_end: null,
  timezone: 'UTC',
};

const RULE_NVIDIA = {
  id: 5,
  name: 'NVIDIA systems roles',
  title_keywords: ['systems', 'kernel'],
  description_keywords: ['linux', 'driver'],
  scope: 'favorites' as const,
  channel_ids: [1],
  is_active: true,
};

function setup(
  channels: unknown[] = [CHANNEL_SLACK],
  rules: unknown[] = [RULE_NVIDIA],
  notificationSettings: Record<string, unknown> = NOTIFICATION_SETTINGS,
) {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(NotificationsSectionComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  http.expectOne((r) => r.url.endsWith('/api/channels') && r.method === 'GET').flush(channels);
  http.expectOne((r) => r.url.endsWith('/api/watch-rules') && r.method === 'GET').flush(rules);
  http.expectOne((r) => r.url.endsWith('/api/notification-settings') && r.method === 'GET').flush(notificationSettings);
  return { fixture, http };
}

function selectByLabel(root: HTMLElement, label: string): HTMLSelectElement {
  const span = Array.from(root.querySelectorAll('label > span')).find((s) => s.textContent?.trim() === label);
  const el = span?.parentElement?.querySelector('select');
  if (!el) throw new Error(`No select found for label "${label}"`);
  return el as HTMLSelectElement;
}

function findButton(el: HTMLElement, text: string): HTMLButtonElement {
  const button = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === text);
  if (!button) throw new Error(`no button found with text "${text}"`);
  return button as HTMLButtonElement;
}

function allByAria(el: HTMLElement, label: string): HTMLElement[] {
  return Array.from(el.querySelectorAll(`[aria-label="${label}"]`)) as HTMLElement[];
}

function setSelectValue(select: HTMLSelectElement, value: string): void {
  select.value = value;
  select.dispatchEvent(new Event('change'));
}

function setInputValue(input: HTMLInputElement, value: string): void {
  input.value = value;
  input.dispatchEvent(new Event('input'));
}

/** Finds the smallest ancestor <div> whose text includes `text` and which also contains a
 * button — scopes a button lookup to one row (e.g. a specific rule card) when the same button
 * label (Delete, Edit…) appears in both the channels list and the watch-rules list. */
function rowContaining(el: HTMLElement, text: string): HTMLElement {
  const divs = Array.from(el.querySelectorAll('div')) as HTMLElement[];
  const matches = divs.filter((d) => d.textContent?.includes(text) && d.querySelector('button'));
  if (matches.length === 0) throw new Error(`no row with a button found containing "${text}"`);
  return matches.reduce((smallest, d) => (d.textContent!.length < smallest.textContent!.length ? d : smallest));
}

describe('NotificationsSectionComponent', () => {
  it('loads and renders channels + watch rules', async () => {
    const { fixture } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('slack');
    expect(text).toContain('T0…/B0…/xxx');
    expect(text).toContain('NVIDIA systems roles');
    expect(text).toContain('systems');
    expect(text).toContain('linux');
  });

  it('shows empty states when there are no channels or rules', async () => {
    const { fixture } = setup([], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('No Slack channel connected yet.');
    expect(text).toContain('No watch rules yet');
  });

  it('connecting Slack fills the form and calls createChannel with the right body', async () => {
    const { fixture, http } = setup([], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const inputs = Array.from(el.querySelectorAll('input[type="text"]')) as HTMLInputElement[];
    const webhookInput = inputs.find((i) => i.closest('label')?.textContent?.includes('Webhook URL'));
    expect(webhookInput).toBeTruthy();
    webhookInput!.value = 'https://hooks.slack.com/services/T0/B0/xxx';
    webhookInput!.dispatchEvent(new Event('input'));

    const timezoneInput = inputs.find((i) => i.closest('label')?.textContent?.includes('Timezone'));
    timezoneInput!.value = 'America/Los_Angeles';
    timezoneInput!.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Connect Slack').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/channels') && r.method === 'POST');
    expect(req.request.body).toEqual({
      type: 'slack',
      webhook_url: 'https://hooks.slack.com/services/T0/B0/xxx',
      timezone: 'America/Los_Angeles',
    });
    req.flush({ ...CHANNEL_SLACK, id: 9, timezone: 'America/Los_Angeles' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('T0…/B0…/xxx');
  });

  it('Send test ping calls testChannel and shows the ok/fail result', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Send test ping').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/channels/1/test') && r.method === 'POST');
    req.flush({ ok: true, error: null });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Test ping sent.');
  });

  it('shows a failure message when testChannel reports ok: false', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Send test ping').dispatchEvent(new Event('click'));

    http.expectOne((r) => r.url.endsWith('/api/channels/1/test') && r.method === 'POST').flush({
      ok: false,
      error: 'Slack returned 404',
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Slack returned 404');
  });

  it('deleting a channel calls deleteChannel and removes it from the list', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(rowContaining(el, 'T0…/B0…/xxx'), 'Delete').dispatchEvent(new Event('click'));

    http.expectOne((r) => r.url.endsWith('/api/channels/1') && r.method === 'DELETE').flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('No Slack channel connected yet.');
  });

  it('adding a watch rule round-trips comma/newline keyword text into string[] and calls createWatchRule', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const nameInput = Array.from(el.querySelectorAll('input[type="text"]')).find((i) =>
      (i as HTMLInputElement).closest('label')?.textContent?.includes('Name'),
    ) as HTMLInputElement;
    nameInput.value = 'Anthropic research';
    nameInput.dispatchEvent(new Event('input'));

    const textareas = Array.from(el.querySelectorAll('textarea')) as HTMLTextAreaElement[];
    const titleArea = textareas.find((t) => t.closest('label')?.textContent?.includes('Title keywords'));
    const descArea = textareas.find((t) => t.closest('label')?.textContent?.includes('Description keywords'));
    titleArea!.value = 'research, safety\nalignment';
    titleArea!.dispatchEvent(new Event('input'));
    descArea!.value = 'python';
    descArea!.dispatchEvent(new Event('input'));

    const channelCheckbox = Array.from(el.querySelectorAll('input[type="checkbox"]')).find((c) =>
      (c as HTMLInputElement).closest('label')?.textContent?.includes('T0…/B0…/xxx'),
    ) as HTMLInputElement;
    channelCheckbox.checked = true;
    channelCheckbox.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Add rule').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules') && r.method === 'POST');
    expect(req.request.body).toEqual({
      name: 'Anthropic research',
      title_keywords: ['research', 'safety', 'alignment'],
      description_keywords: ['python'],
      scope: 'favorites',
      channel_ids: [1],
      is_active: true,
      location_filter: null,
      advanced_conditions: null,
    });
    req.flush({
      id: 11,
      name: 'Anthropic research',
      title_keywords: ['research', 'safety', 'alignment'],
      description_keywords: ['python'],
      scope: 'favorites',
      channel_ids: [1],
      is_active: true,
      location_filter: null,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Anthropic research');
  });

  it('checking "US jobs only" sends location_filter: "us" when adding a rule', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const nameInput = Array.from(el.querySelectorAll('input[type="text"]')).find((i) =>
      (i as HTMLInputElement).closest('label')?.textContent?.includes('Name'),
    ) as HTMLInputElement;
    nameInput.value = 'US remote roles';
    nameInput.dispatchEvent(new Event('input'));

    const textareas = Array.from(el.querySelectorAll('textarea')) as HTMLTextAreaElement[];
    const titleArea = textareas.find((t) => t.closest('label')?.textContent?.includes('Title keywords'));
    const descArea = textareas.find((t) => t.closest('label')?.textContent?.includes('Description keywords'));
    titleArea!.value = 'engineer';
    titleArea!.dispatchEvent(new Event('input'));
    descArea!.value = 'remote';
    descArea!.dispatchEvent(new Event('input'));

    const usOnlyCheckbox = el.querySelector('input[aria-label="US jobs only"]') as HTMLInputElement;
    expect(usOnlyCheckbox).toBeTruthy();
    usOnlyCheckbox.checked = true;
    usOnlyCheckbox.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Add rule').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules') && r.method === 'POST');
    expect(req.request.body).toEqual({
      name: 'US remote roles',
      title_keywords: ['engineer'],
      description_keywords: ['remote'],
      scope: 'favorites',
      channel_ids: [],
      is_active: true,
      location_filter: 'us',
      advanced_conditions: null,
    });
  });

  it('adds a rule with blank keyword fields, sending empty keyword lists (match any)', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const nameInput = Array.from(el.querySelectorAll('input[type="text"]')).find((i) =>
      (i as HTMLInputElement).closest('label')?.textContent?.includes('Name'),
    ) as HTMLInputElement;
    nameInput.value = 'Any role at a favorite';
    nameInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    // Both keyword textareas are left blank — the Add rule button must still be enabled.
    const addButton = findButton(el, 'Add rule');
    expect(addButton.disabled).toBe(false);
    addButton.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules') && r.method === 'POST');
    expect(req.request.body).toEqual({
      name: 'Any role at a favorite',
      title_keywords: [],
      description_keywords: [],
      scope: 'favorites',
      channel_ids: [],
      is_active: true,
      location_filter: null,
      advanced_conditions: null,
    });
    req.flush({
      id: 12,
      name: 'Any role at a favorite',
      title_keywords: [],
      description_keywords: [],
      scope: 'favorites',
      channel_ids: [],
      is_active: true,
      location_filter: null,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Any role at a favorite');
  });

  it('builds an advanced_conditions AND/OR tree when advanced mode is on', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const nameInput = Array.from(el.querySelectorAll('input[type="text"]')).find((i) =>
      (i as HTMLInputElement).closest('label')?.textContent?.includes('Name'),
    ) as HTMLInputElement;
    setInputValue(nameInput, 'Advanced rule');

    // Turn on advanced mode -- the keyword textareas are replaced by the condition builder.
    const advToggle = el.querySelector('input[aria-label="Advanced conditions"]') as HTMLInputElement;
    expect(advToggle).toBeTruthy();
    advToggle.checked = true;
    advToggle.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    // Group 0 -> match ANY (or); two title conditions: engineer OR developer.
    setSelectValue(allByAria(el, 'Group operator')[0] as HTMLSelectElement, 'or');
    fixture.detectChanges();
    setSelectValue(allByAria(el, 'Condition field')[0] as HTMLSelectElement, 'title');
    setInputValue(allByAria(el, 'Condition value')[0] as HTMLInputElement, 'engineer');
    fixture.detectChanges();
    findButton(el, 'Add condition').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    setSelectValue(allByAria(el, 'Condition field')[1] as HTMLSelectElement, 'title');
    setInputValue(allByAria(el, 'Condition value')[1] as HTMLInputElement, 'developer');
    fixture.detectChanges();

    // A second group: description contains python (the AND-ed requirement).
    findButton(el, 'Add group').dispatchEvent(new Event('click'));
    fixture.detectChanges();
    setSelectValue(allByAria(el, 'Condition field')[2] as HTMLSelectElement, 'description');
    setInputValue(allByAria(el, 'Condition value')[2] as HTMLInputElement, 'python');
    fixture.detectChanges();

    findButton(el, 'Add rule').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules') && r.method === 'POST');
    expect(req.request.body.advanced_conditions).toEqual({
      op: 'and',
      children: [
        {
          op: 'or',
          children: [
            { field: 'title', contains: 'engineer' },
            { field: 'title', contains: 'developer' },
          ],
        },
        { op: 'or', children: [{ field: 'description', contains: 'python' }] },
      ],
    });
    // The simple keyword lists still ride along (empty) -- the backend ignores them when
    // advanced_conditions is set.
    expect(req.request.body.title_keywords).toEqual([]);
  });

  it('renders an advanced rule as a readable summary on its card', async () => {
    const advancedRule = {
      ...RULE_NVIDIA,
      id: 7,
      title_keywords: [],
      description_keywords: [],
      advanced_conditions: {
        op: 'and',
        children: [
          {
            op: 'or',
            children: [
              { field: 'title', contains: 'engineer' },
              { field: 'title', contains: 'developer' },
            ],
          },
          { field: 'description', contains: 'python' },
        ],
      },
    };
    const { fixture } = setup([CHANNEL_SLACK], [advancedRule]);
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Advanced:');
    expect(text).toContain('title contains "engineer"');
    expect(text).toContain('description contains "python"');
  });

  it('editing a rule calls updateWatchRule with the edited fields', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Edit').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const nameInput = Array.from(el.querySelectorAll('input[type="text"]')).find((i) =>
      (i as HTMLInputElement).closest('label')?.textContent?.includes('Name'),
    ) as HTMLInputElement;
    nameInput.value = 'NVIDIA systems roles (updated)';
    nameInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    findButton(el, 'Save').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules/5') && r.method === 'PUT');
    expect(req.request.body).toEqual({
      name: 'NVIDIA systems roles (updated)',
      title_keywords: ['systems', 'kernel'],
      description_keywords: ['linux', 'driver'],
      scope: 'favorites',
      channel_ids: [1],
      is_active: true,
      location_filter: null,
      advanced_conditions: null,
    });
    req.flush({ ...RULE_NVIDIA, name: 'NVIDIA systems roles (updated)' });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('NVIDIA systems roles (updated)');
  });

  it('reflects a saved us-only rule\'s "US jobs only" checkbox as checked when editing', async () => {
    const { fixture } = setup([CHANNEL_SLACK], [{ ...RULE_NVIDIA, location_filter: 'us' }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Edit').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const usOnlyCheckbox = el.querySelector('input[aria-label="US jobs only (edit)"]') as HTMLInputElement;
    expect(usOnlyCheckbox).toBeTruthy();
    expect(usOnlyCheckbox.checked).toBe(true);
  });

  it('unchecking "US jobs only" while editing sends location_filter: null on save', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], [{ ...RULE_NVIDIA, location_filter: 'us' }]);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(el, 'Edit').dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const usOnlyCheckbox = el.querySelector('input[aria-label="US jobs only (edit)"]') as HTMLInputElement;
    usOnlyCheckbox.checked = false;
    usOnlyCheckbox.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Save').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules/5') && r.method === 'PUT');
    expect(req.request.body.location_filter).toBe(null);
  });

  it('deleting a rule calls deleteWatchRule and removes it', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    findButton(rowContaining(el, 'NVIDIA systems roles'), 'Delete').dispatchEvent(new Event('click'));

    http.expectOne((r) => r.url.endsWith('/api/watch-rules/5') && r.method === 'DELETE').flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).not.toContain('NVIDIA systems roles');
  });

  it('Preview debounces and shows the ≈N current jobs match count from getWatchRulePreview', async () => {
    // Load with real timers first (whenStable relies on them); switch to fake timers only for
    // the debounce assertion itself, mirroring the inbox search-debounce test.
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    vi.useFakeTimers();
    try {
      const el = fixture.nativeElement as HTMLElement;
      findButton(el, 'Preview').dispatchEvent(new Event('click'));

      // No request fires before the debounce elapses.
      http.expectNone((r) => r.url.endsWith('/api/watch-rules/5/preview'));

      await vi.advanceTimersByTimeAsync(300);

      const req = http.expectOne((r) => r.url.endsWith('/api/watch-rules/5/preview') && r.method === 'GET');
      req.flush({ count: 4 });
      fixture.detectChanges();

      expect(el.textContent).toContain('≈4 current jobs match');
    } finally {
      vi.useRealTimers();
    }
  });

  it('loads and renders the notify-interval cadence as a select of the 8 discrete options', async () => {
    const { fixture } = setup([CHANNEL_SLACK], [RULE_NVIDIA], { notify_interval_minutes: 45 });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const cadenceSelect = selectByLabel(el, 'Check every');
    expect(cadenceSelect).toBeTruthy();
    expect(cadenceSelect.value).toBe('45');
    const options = Array.from(cadenceSelect.options).map((o) => o.value);
    expect(options).toEqual(['15', '30', '45', '60', '75', '90', '105', '120']);
  });

  it('saving the cadence calls updateNotificationSettings with the selected minutes', async () => {
    const { fixture, http } = setup();
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const cadenceSelect = selectByLabel(el, 'Check every');
    cadenceSelect.value = '15';
    cadenceSelect.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Save cadence').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/notification-settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({ notify_interval_minutes: 15 });
    req.flush({ notify_interval_minutes: 15 });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Saved.');
  });

  it('toggles notify_urgent_emails and saves it', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], [RULE_NVIDIA], {
      notify_interval_minutes: 30,
      notify_urgent_emails: false,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const checkbox = Array.from(el.querySelectorAll('input[type="checkbox"]')).find((c) =>
      c.parentElement?.textContent?.includes('Push urgent emails to Slack'),
    ) as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
    checkbox.checked = true;
    checkbox.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    // No rule is being edited here, so this is the only bare "Save" button in the DOM
    // (the rule-edit form's "Save" only renders while editing, and cadence's is "Save cadence").
    findButton(el, 'Save').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/notification-settings') && r.method === 'PUT');
    expect(req.request.body.notify_urgent_emails).toBe(true);
    req.flush({ notify_interval_minutes: 30, notify_urgent_emails: true });
  });

  it('loads and renders the daily heartbeat settings from notification-settings', async () => {
    const { fixture } = setup([CHANNEL_SLACK], [RULE_NVIDIA], {
      notify_interval_minutes: 30,
      notify_urgent_emails: true,
      heartbeat_enabled: true,
      heartbeat_hour: 18,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const heartbeatCheckbox = Array.from(el.querySelectorAll('input[type="checkbox"]')).find((c) =>
      c.parentElement?.textContent?.includes('Send a daily'),
    ) as HTMLInputElement;
    expect(heartbeatCheckbox.checked).toBe(true);

    const hourSelect = selectByLabel(el, 'Send at');
    expect(hourSelect.value).toBe('18');
    expect(hourSelect.selectedOptions[0].textContent?.trim()).toBe('6 PM');
  });

  it('toggling the heartbeat and changing the hour saves via updateNotificationSettings', async () => {
    const { fixture, http } = setup([CHANNEL_SLACK], [RULE_NVIDIA], {
      notify_interval_minutes: 30,
      notify_urgent_emails: true,
      heartbeat_enabled: false,
      heartbeat_hour: 9,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const heartbeatCheckbox = Array.from(el.querySelectorAll('input[type="checkbox"]')).find((c) =>
      c.parentElement?.textContent?.includes('Send a daily'),
    ) as HTMLInputElement;
    expect(heartbeatCheckbox.checked).toBe(false);
    heartbeatCheckbox.checked = true;
    heartbeatCheckbox.dispatchEvent(new Event('change'));

    const hourSelect = selectByLabel(el, 'Send at');
    hourSelect.value = '18';
    hourSelect.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    findButton(el, 'Save heartbeat').dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/notification-settings') && r.method === 'PUT');
    expect(req.request.body).toEqual({ heartbeat_enabled: true, heartbeat_hour: 18 });
    req.flush({
      notify_interval_minutes: 30,
      notify_urgent_emails: true,
      heartbeat_enabled: true,
      heartbeat_hour: 18,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Saved.');
  });
});
