/** Unit tests for AutomationSectionComponent — loads budget/spend-status/pipeline-automation on
 * init, saving budget calls the right endpoint with the right body, and the spend dashboard
 * renders the progress bar / warn state / budget-0 off note. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { AutomationSectionComponent } from './automation.component';

const BUDGET = { monthly_budget_usd: 20, hard_stop: true, alert_threshold_pct: 80, updated_at: '2026-07-01T00:00:00Z' };
const STATUS = {
  month_to_date_usd: 6,
  budget_usd: 20,
  remaining_usd: 14,
  hard_stop: true,
  alert_threshold_pct: 80,
  over_threshold: false,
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
  status: Record<string, unknown> = STATUS,
  pipelineAutomation: Record<string, unknown> = { ghosting_enabled: false, ghosting_days: 21 },
) {
  http.expectOne((r) => r.url.endsWith('/api/budget') && r.method === 'GET').flush(budget);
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
    expect(el.textContent).toContain('$6.00');
    expect(el.textContent).toContain('$20.00');
    expect(el.textContent).toContain('$14.00');
    expect(el.textContent).toContain('Background AI (email classification, location matching) runs only within this budget.');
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
    flushAll(http, BUDGET, { ...STATUS, month_to_date_usd: 18, remaining_usd: 2, over_threshold: true });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    const bar = el.querySelector('.spend-section .h-2 > div') as HTMLElement;
    expect(bar.style.width).toBe('90%');
    expect(bar.classList.contains('bg-warn')).toBe(true);
    expect(bar.classList.contains('bg-accent')).toBe(false);
  });

  it('shows the "autonomous AI off" state when budget is 0', async () => {
    const { fixture, http } = setup();
    flushAll(http, { ...BUDGET, monthly_budget_usd: 0 }, { ...STATUS, budget_usd: 0, remaining_usd: 0 });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Autonomous AI is off');
    expect(el.querySelector('.spend-section .h-2')).toBeNull();
  });

  it('renders ghosting controls and saves them via updatePipelineAutomation', async () => {
    const { fixture, http } = setup();
    flushAll(http, BUDGET, STATUS, { ghosting_enabled: true, ghosting_days: 31 });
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
