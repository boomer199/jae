/** Unit tests for FollowUpRulesSectionComponent — loads rules + stages on init, and exercises the
 * add/edit/delete flows against FollowUpRulesService (list/create/update/delete). */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { FollowUpRulesSectionComponent } from './followup-rules.component';

const STAGE_APPLIED = { id: 1, key: 'applied', display_name: 'Applied', order: 1, group: 'open' };
const STAGE_INTERVIEW = { id: 2, key: 'interview', display_name: 'Interview', order: 2, group: 'interview' };
const STAGES = [STAGE_APPLIED, STAGE_INTERVIEW];

const RULE_NUDGE = {
  id: 1,
  name: 'Application nudge',
  trigger_stage_id: 1,
  delay_days: 5,
  kind: 'nudge' as const,
  role_type_id: null,
  is_active: true,
};

function setup() {
  TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting()],
  });
  const fixture = TestBed.createComponent(FollowUpRulesSectionComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushInitialLoad(http: HttpTestingController, rules: unknown[] = [RULE_NUDGE]) {
  http.expectOne((r) => r.url.endsWith('/api/followup-rules') && r.method === 'GET').flush(rules);
  http.expectOne((r) => r.url.endsWith('/api/stages') && r.method === 'GET').flush(STAGES);
}

describe('FollowUpRulesSectionComponent', () => {
  it('loads and renders rules with their trigger stage', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Application nudge');
    expect(text).toContain('Applied');
  });

  it('shows an empty state when there are no rules', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No follow-up rules yet');
  });

  it('add fills the form and calls createFollowUpRule', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const nameInput = el.querySelector('input[type="text"]') as HTMLInputElement;
    nameInput.value = 'Custom check-in';
    nameInput.dispatchEvent(new Event('input'));

    const stageSelect = el.querySelector('select[aria-label="Trigger stage"]') as HTMLSelectElement;
    stageSelect.value = '2';
    stageSelect.dispatchEvent(new Event('change'));

    const delayInput = el.querySelector('input[type="number"]') as HTMLInputElement;
    delayInput.value = '3';
    delayInput.dispatchEvent(new Event('input'));

    const kindSelect = el.querySelector('select[aria-label="Kind"]') as HTMLSelectElement;
    kindSelect.value = 'check_in';
    kindSelect.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add rule');
    expect(addButton).toBeTruthy();
    addButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/followup-rules') && r.method === 'POST');
    expect(req.request.body).toEqual({
      name: 'Custom check-in',
      trigger_stage_id: 2,
      delay_days: 3,
      kind: 'check_in',
      is_active: true,
    });
    req.flush({ id: 9, name: 'Custom check-in', trigger_stage_id: 2, delay_days: 3, kind: 'check_in', is_active: true });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Custom check-in');
  });

  it('editing a rule calls updateFollowUpRule with the edited fields', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const editButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Edit');
    editButton?.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const delayInput = el.querySelector('input[type="number"]') as HTMLInputElement;
    delayInput.value = '7';
    delayInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    saveButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/followup-rules/1') && r.method === 'PUT');
    expect(req.request.body).toEqual({
      name: 'Application nudge',
      trigger_stage_id: 1,
      delay_days: 7,
      kind: 'nudge',
      is_active: true,
    });
    req.flush({ ...RULE_NUDGE, delay_days: 7 });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('7');
  });

  it('delete calls deleteFollowUpRule and removes the rule', async () => {
    const { fixture, http } = setup();
    flushInitialLoad(http);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const deleteButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Delete');
    deleteButton?.dispatchEvent(new Event('click'));

    http.expectOne((r) => r.url.endsWith('/api/followup-rules/1') && r.method === 'DELETE').flush(null);
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).not.toContain('Application nudge');
  });
});
