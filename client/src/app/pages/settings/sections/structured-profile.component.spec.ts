/** Unit tests for StructuredProfileComponent — loading renders nested structured_profile
 * values, editing + Save round-trips list textareas to string[] and preserves facts/resume_text. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { StructuredProfileComponent } from './structured-profile.component';

const PROFILE = {
  facts: 'Existing facts text',
  resume_text: 'Existing resume text',
  structured_profile: {
    identity: {
      name: 'Ada Lovelace',
      university: 'Enigma U',
      major: ['Computer Science', 'Mathematics'],
      graduation_date: '2010-05',
      degree: 'BS',
      gpa: 3.9,
    },
    languages: { expert: ['TypeScript', 'Python'], proficient: ['Go'], familiar: [], learning: ['Rust'] },
    frameworks_and_tools: { expert: ['Angular'], proficient: [], familiar: [] },
    domains: { interested: ['fintech'] },
    role_types: ['Backend Engineer'],
    locations: {
      current: ['NYC'],
      preferred: ['Remote'],
      acceptable: [],
      remote: true,
      relocation: false,
      visa_required: false,
    },
    company: { preferred_stage: ['Series A'], preferred_size: [], industries: [], avoid_industries: [] },
    compensation: { rate: 150, minimum_base: 140000, target_base: 160000, equity_matters: true },
    work_style: { enjoy: ['deep work'], avoid: ['excessive meetings'], deal_breakers: [] },
    projects: [{ name: 'JAE', date: '2026', tags: ['angular', 'flask'], description: 'Job app engine' }],
    aspirations: { short_term: 'Ship JAE', long_term: 'Lead eng team', learning_goals: ['distributed systems'] },
  },
};

function fieldByLabel(root: HTMLElement, label: string): HTMLInputElement | HTMLTextAreaElement {
  const span = Array.from(root.querySelectorAll('label > span')).find((s) => s.textContent?.trim() === label);
  const el = span?.parentElement?.querySelector('input, textarea');
  if (!el) throw new Error(`No field found for label "${label}"`);
  return el as HTMLInputElement | HTMLTextAreaElement;
}

function setValue(el: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  el.value = value;
  el.dispatchEvent(new Event('input'));
}

function setup() {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  const fixture = TestBed.createComponent(StructuredProfileComponent);
  const http = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return { fixture, http };
}

function flushProfile(http: HttpTestingController, profile: Record<string, unknown> = PROFILE) {
  http.expectOne((r) => r.url.endsWith('/api/settings/profile') && r.method === 'GET').flush(profile);
}

describe('StructuredProfileComponent', () => {
  it('renders values from a loaded structured_profile across sections', async () => {
    const { fixture, http } = setup();
    flushProfile(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(fieldByLabel(el, 'Name').value).toBe('Ada Lovelace');
    expect(fieldByLabel(el, 'University').value).toBe('Enigma U');
    expect(fieldByLabel(el, 'GPA').value).toBe('3.9');
    expect(fieldByLabel(el, 'Languages — expert').value).toContain('TypeScript');
    expect(fieldByLabel(el, 'Languages — expert').value).toContain('Python');
    expect(fieldByLabel(el, 'Target base').value).toBe('160000');
    expect((fieldByLabel(el, 'Open to remote') as unknown as HTMLInputElement).checked).toBe(true);
    const projectRow = el.querySelector('.project-row') as HTMLElement;
    expect(projectRow).toBeTruthy();
    expect(fieldByLabel(projectRow, 'Name').value).toBe('JAE');
    expect(fieldByLabel(projectRow, 'Description').value).toBe('Job app engine');
    expect(fieldByLabel(el, 'Short-term').value).toBe('Ship JAE');
  });

  it('renders sensible empty defaults when structured_profile is absent', async () => {
    const { fixture, http } = setup();
    flushProfile(http, { facts: '', resume_text: '' });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(fieldByLabel(el, 'Name').value).toBe('');
    expect(el.querySelectorAll('.project-row').length).toBe(0);
  });

  it('editing a scalar field and Save calls putProfile with ONLY the structured profile (partial)', async () => {
    const { fixture, http } = setup();
    flushProfile(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    setValue(fieldByLabel(el, 'Name'), 'Grace Hopper');
    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    expect(saveButton).toBeTruthy();
    saveButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/settings/profile') && r.method === 'PUT');
    // Partial update: facts/resume_text belong to the Candidate Profile page, not sent from here.
    expect(req.request.body.facts).toBeUndefined();
    expect(req.request.body.resume_text).toBeUndefined();
    expect(req.request.body.structured_profile.identity.name).toBe('Grace Hopper');
    // Untouched nested data survives the save.
    expect(req.request.body.structured_profile.languages.expert).toEqual(['TypeScript', 'Python']);
    req.flush(PROFILE);
    await fixture.whenStable();
    expect(el.textContent).toContain('Saved.');
  });

  it('round-trips a comma/newline list textarea to a trimmed string[] on save', async () => {
    const { fixture, http } = setup();
    flushProfile(http);
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    setValue(fieldByLabel(el, 'Languages — expert'), 'React, Vue\nAngular,  \n\nSvelte');
    const saveButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Save');
    saveButton?.dispatchEvent(new Event('click'));

    const req = http.expectOne((r) => r.url.endsWith('/api/settings/profile') && r.method === 'PUT');
    expect(req.request.body.structured_profile.languages.expert).toEqual(['React', 'Vue', 'Angular', 'Svelte']);
  });

  it('adds and removes a project row', async () => {
    const { fixture, http } = setup();
    flushProfile(http, { facts: '', resume_text: '', structured_profile: {} });
    await fixture.whenStable();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('.project-row').length).toBe(0);

    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add project');
    addButton?.dispatchEvent(new Event('click'));
    fixture.detectChanges();
    expect(el.querySelectorAll('.project-row').length).toBe(1);

    const removeButton = el.querySelector('.project-row button') as HTMLButtonElement;
    expect(removeButton.textContent?.trim()).toBe('Remove project');
    removeButton.dispatchEvent(new Event('click'));
    fixture.detectChanges();
    expect(el.querySelectorAll('.project-row').length).toBe(0);
  });
});
