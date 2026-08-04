/** Unit tests for AutomationSectionComponent — loads budget/schedule/spend-status on init,
 * toggling scheduling and saving budget/schedule call the right endpoints with the right
 * bodies, and the spend dashboard renders the progress bar / warn state / budget-0 off note. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { AutomationSectionComponent } from './automation.component';

const BUDGET = { monthly_budget_usd: 20, hard_stop: true, alert_threshold_pct: 80, updated_at: '2026-07-01T00:00:00Z' };
const SCHEDULE = { enabled: false, run_times: ['07:00', '19:00'], timezone: 'UTC', last_run_at: null, last_status: null };
const STATUS = {
  month_to_date_usd: 6,
  budget_usd: 20,
  remaining_usd: 14,
  hard_stop: true,
  alert_threshold_pct: 80,
  over_threshold: false,
  scheduling_enabled: false,
  last_run_at: null,
  last_status: null,
};

function fieldByLabel(root: HTMLElement, label: string): HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement {
  const span = Array.from(root.querySelectorAll('label > span')).find((s) => s.textContent?.trim() === label);
  const el = span?.parentElement?.querySelector('input, textarea, select');
  if (!el) throw new Error(`No field found for label "${label}"`);
  return el as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
}

function setValue(el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string): void {
  el.value = value;
  el.dispatchEvent(new Event('input'));
}

function setup() {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  const fixture = TestBed.createComponent(AutomationSectionComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushAll(
  http: HttpTestingController,
  budget: Record<string, unknown> = BUDGET,
  schedule: Record<string, unknown> = SCHEDULE,
  status: Record<string, unknown> = STATUS,
  pipelineAutomation: Record<string, unknown> = { ghosting_enabled: false, ghosting_days: 21 },
) {
  http.expectOne((r) => r.url.endsWith('/api/budget') && r.method === 'GET').flush(budget);
  http.expectOne((r) => r.url.endsWith('/api/schedule') && r.method === 'GET').flush(schedule);
  http.expectOne((r) => r.url.endsWith('/api/spend/status') && r.method === 'GET').flush(status);
  http
    .expectOne((r) => r.url.endsWith('/api/pipeline-automation') && r.method === 'GET')
    .flush(pipelineAutomation);
}

describe('AutomationSectionComponent', () => {
  it('loads and renders budget, schedule, and spend status', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Automation');
    expect(fieldByLabel(el, 'Monthly cap (USD)').value).toBe('20');
    expect(fieldByLabel(el, 'Alert threshold (%)').value).toBe('80');
    expect(fieldByLabel(el, 'Timezone').value).toBe('UTC');
    expect(fieldByLabel(el, 'Run times (HH:MM, comma or newline separated)').value).toContain('07:00');
    expect(el.textContent).toContain('$6.00');
    expect(el.textContent).toContain('$20.00');
    expect(el.textContent).toContain('$14.00');
    expect(el.textContent).toContain('Scheduled AI scoring runs only within this budget. $0 = discovery + free scoring only.');
  });

  it('toggling scheduling calls updateSchedule with enabled', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const checkbox = el.querySelector('.scheduling-section input[type="checkbox"]') as HTMLInputElement;
    checkbox.checked = true;
    checkbox.dispatchEvent(new Event('change'));

    const req = http.expectOne((r) => r.url.endsWith('/api/schedule') && r.method === 'PUT');
    expect(req.request.body.enabled).toBe(true);
    req.flush({ ...SCHEDULE, enabled: true });
  });

  it('round-trips the run-times textarea to a string[] and saves via updateSchedule', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    setValue(fieldByLabel(el, 'Run times (HH:MM, comma or newline separated)'), '08:00, 12:00\n20:00');
    const saveButton = el.querySelector('.scheduling-section button') as HTMLButtonElement;
    expect(saveButton.textContent?.trim()).toBe('Save');
    saveButton.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/schedule') && r.method === 'PUT');
    expect(req.request.body.run_times).toEqual(['08:00', '12:00', '20:00']);
    expect(req.request.body.timezone).toBe('UTC');
    req.flush({ ...SCHEDULE, run_times: ['08:00', '12:00', '20:00'] });
  });

  it('saving the budget calls updateBudget with the monthly cap + hard_stop', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    setValue(fieldByLabel(el, 'Monthly cap (USD)'), '50');
    const saveButton = el.querySelector('.budget-section button') as HTMLButtonElement;
    expect(saveButton.textContent?.trim()).toBe('Save');
    saveButton.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/budget') && r.method === 'PUT');
    expect(req.request.body.monthly_budget_usd).toBe(50);
    expect(req.request.body.hard_stop).toBe(true);
    req.flush({ ...BUDGET, monthly_budget_usd: 50 });
    await fixture.whenStable();
    expect(el.textContent).toContain('Saved.');
  });

  it('progress bar reflects month-to-date/budget and turns warn-colored when over_threshold', async () => {
    const { fixture, http } = setup();
    flushAll(http, BUDGET, SCHEDULE, { ...STATUS, month_to_date_usd: 18, remaining_usd: 2, over_threshold: true });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const bar = el.querySelector('.spend-section .h-2 > div') as HTMLElement;
    expect(bar.style.width).toBe('90%');
    expect(bar.classList.contains('bg-warn')).toBe(true);
    expect(bar.classList.contains('bg-accent')).toBe(false);
  });

  it('shows the "autonomous AI off" state when budget is 0', async () => {
    const { fixture, http } = setup();
    flushAll(http, { ...BUDGET, monthly_budget_usd: 0 }, SCHEDULE, { ...STATUS, budget_usd: 0, remaining_usd: 0 });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Autonomous AI is off');
    expect(el.querySelector('.spend-section .h-2')).toBeNull();
  });

  it('renders the timezone field as a <select> with the curated zone list', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const select = fieldByLabel(el, 'Timezone') as HTMLSelectElement;
    expect(select.tagName).toBe('SELECT');
    const options = Array.from(select.options).map((o) => o.value);
    expect(options).toEqual([
      'UTC',
      'America/New_York',
      'America/Chicago',
      'America/Denver',
      'America/Los_Angeles',
      'America/Anchorage',
      'Pacific/Honolulu',
      'Europe/London',
      'Europe/Paris',
      'Asia/Kolkata',
      'Asia/Tokyo',
      'Australia/Sydney',
    ]);
    expect(select.value).toBe('UTC');
  });

  it('selecting a different timezone and saving calls updateSchedule with the new zone', async () => {
    const { fixture, http } = setup();
    flushAll(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const select = fieldByLabel(el, 'Timezone') as HTMLSelectElement;
    select.value = 'Asia/Tokyo';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    const saveButton = el.querySelector('.scheduling-section button') as HTMLButtonElement;
    saveButton.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/schedule') && r.method === 'PUT');
    expect(req.request.body.timezone).toBe('Asia/Tokyo');
    req.flush({ ...SCHEDULE, timezone: 'Asia/Tokyo' });
  });

  it('prepends the saved timezone as an extra option when it is not in the curated list, so it is not lost', async () => {
    const { fixture, http } = setup();
    flushAll(http, BUDGET, { ...SCHEDULE, timezone: 'EST' }, STATUS);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const select = fieldByLabel(el, 'Timezone') as HTMLSelectElement;
    const options = Array.from(select.options).map((o) => o.value);
    expect(options[0]).toBe('EST');
    expect(options.filter((o) => o === 'EST')).toHaveLength(1);
    expect(select.value).toBe('EST');
  });

  it('renders ghosting controls and saves them via updatePipelineAutomation', async () => {
    const { fixture, http } = setup();
    flushAll(http, BUDGET, SCHEDULE, STATUS, { ghosting_enabled: true, ghosting_days: 31 });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const enabled = el.querySelector('.ghosting-section input[type="checkbox"]') as HTMLInputElement;
    const days = el.querySelector('.ghosting-section input[type="number"]') as HTMLInputElement;
    expect(enabled.checked).toBe(true);
    expect(days.value).toBe('31');

    days.value = '45';
    days.dispatchEvent(new Event('input'));
    (el.querySelector('.ghosting-section button') as HTMLButtonElement).dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/pipeline-automation') && r.method === 'PUT');
    expect(req.request.body.ghosting_enabled).toBe(true);
    expect(req.request.body.ghosting_days).toBe(45);
    req.flush({ ghosting_enabled: true, ghosting_days: 45 });
  });
});
