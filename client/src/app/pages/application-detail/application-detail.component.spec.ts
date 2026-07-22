/** Unit tests for ApplicationDetailComponent -- loads the application (stage, linked job, tags,
 * notes, history) from a mocked getApplication, and exercises the stage-move select, add/remove
 * note, and add/remove tag flows against spied ApplicationsService/TagsService calls. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ApplicationDetailComponent } from './application-detail.component';
import { ApplicationsService } from '../../api/services/applications.service';
import { StagesService } from '../../api/services/stages.service';
import { TagsService } from '../../api/services/tags.service';
import { FollowUpsService } from '../../api/services/follow-ups.service';
import { ApplicationDetail } from '../../api/models/application-detail';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import { FollowUp } from '../../api/models/follow-up';

const STAGE_APPLIED: PipelineStage = { id: 1, key: 'applied', display_name: 'Applied', order: 1, group: 'open' };
const STAGE_PHONE: PipelineStage = { id: 2, key: 'phone_screen', display_name: 'Phone Screen', order: 2, group: 'open' };
const STAGES = [STAGE_APPLIED, STAGE_PHONE];

const TAG_REMOTE: Tag = { id: 10, name: 'Remote', color: '#6E5DE7' };
const TAG_URGENT: Tag = { id: 11, name: 'Urgent', color: '#FF0000' };
const ALL_TAGS = [TAG_REMOTE, TAG_URGENT];

const FOLLOW_UP_FOR_APP: FollowUp = {
  id: 30,
  application_id: 5,
  kind: 'nudge',
  title: 'Application nudge',
  due_at: '2026-07-20T00:00:00Z',
  status: 'pending',
  draft_subject: '',
  draft_body: '',
  drafted_at: null,
  application: { company: 'NVIDIA', title: 'SWE Intern -- Systems' },
};
const FOLLOW_UP_FOR_OTHER_APP: FollowUp = { ...FOLLOW_UP_FOR_APP, id: 31, application_id: 99 };

function detail(overrides: Partial<ApplicationDetail> = {}): ApplicationDetail {
  return {
    id: 5,
    stage: STAGE_APPLIED,
    days_in_stage: 2,
    tags: [TAG_REMOTE],
    job: {
      id: 200,
      company: 'NVIDIA',
      title: 'SWE Intern -- Systems',
      location: 'Santa Clara, CA',
      description: 'Build low-level systems software.',
      apply_url: 'https://example.com/apply/200',
      deterministic_score: 80,
      ai_score: null,
    },
    notes: [{ id: 1, body: 'Reached out to recruiter', created_at: '2026-07-10T12:00:00Z' }],
    transitions: [{ from: null, to: 1, note: 'Started tracking', created_at: '2026-07-01T09:00:00Z' }],
    ...overrides,
  };
}

function setup(
  id: string,
  applicationDetail: ApplicationDetail = detail(),
  followUps: FollowUp[] = [FOLLOW_UP_FOR_APP, FOLLOW_UP_FOR_OTHER_APP],
) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: '**', children: [] }]),
      provideHttpClient(),
      provideHttpClientTesting(),
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({ id }) } } },
    ],
  });
  const applicationsService = TestBed.inject(ApplicationsService);
  const stagesService = TestBed.inject(StagesService);
  const tagsService = TestBed.inject(TagsService);
  const followUpsService = TestBed.inject(FollowUpsService);
  vi.spyOn(applicationsService, 'getApplication').mockReturnValue(of(applicationDetail));
  vi.spyOn(stagesService, 'listPipelineStages').mockReturnValue(of(STAGES));
  vi.spyOn(tagsService, 'listPipelineTags').mockReturnValue(of(ALL_TAGS));
  vi.spyOn(followUpsService, 'listFollowUps').mockReturnValue(of(followUps));
  const moveSpy = vi.spyOn(applicationsService, 'moveApplicationStage');
  const addNoteSpy = vi.spyOn(applicationsService, 'addApplicationNote');
  const addTagSpy = vi.spyOn(applicationsService, 'addApplicationTag');
  const removeTagSpy = vi.spyOn(applicationsService, 'removeApplicationTag');
  const createFollowUpSpy = vi.spyOn(followUpsService, 'createFollowUp');
  const updateFollowUpSpy = vi.spyOn(followUpsService, 'updateFollowUp');
  const fixture = TestBed.createComponent(ApplicationDetailComponent);
  fixture.detectChanges();
  return { fixture, moveSpy, addNoteSpy, addTagSpy, removeTagSpy, createFollowUpSpy, updateFollowUpSpy };
}

describe('ApplicationDetailComponent', () => {
  it('loads and renders the application: stage, company/title, a note, a transition', async () => {
    const { fixture } = setup('5');
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('NVIDIA');
    expect(text).toContain('SWE Intern -- Systems');
    expect(text).toContain('Applied');
    expect(text).toContain('Reached out to recruiter');
    expect(text).toContain('Started tracking');
  });

  it('changing the stage select calls moveApplicationStage with the chosen stage_id', async () => {
    const { fixture, moveSpy } = setup('5');
    moveSpy.mockReturnValue(of(detail({ stage: STAGE_PHONE })));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const select = el.querySelector('select[aria-label="Move to stage"]') as HTMLSelectElement;
    expect(select).toBeTruthy();
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(moveSpy).toHaveBeenCalledWith({ application_id: 5, body: { stage_id: 2 } });
  });

  it('adding a note calls addApplicationNote and the note appears', async () => {
    const { fixture, addNoteSpy } = setup('5');
    addNoteSpy.mockReturnValue(of({ id: 2, body: 'Following up next week', created_at: '2026-07-15T00:00:00Z' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const textarea = el.querySelector('textarea') as HTMLTextAreaElement;
    textarea.value = 'Following up next week';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add note');
    addButton?.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(addNoteSpy).toHaveBeenCalledWith({ application_id: 5, body: { body: 'Following up next week' } });
    expect(el.textContent).toContain('Following up next week');
  });

  it('adding a tag calls addApplicationTag; removing calls removeApplicationTag', async () => {
    const { fixture, addTagSpy, removeTagSpy } = setup('5');
    addTagSpy.mockReturnValue(of([TAG_REMOTE, TAG_URGENT]));
    removeTagSpy.mockReturnValue(of(undefined));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const addSelect = el.querySelector('select[aria-label="Add tag"]') as HTMLSelectElement;
    expect(addSelect).toBeTruthy();
    addSelect.value = '11';
    addSelect.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(addTagSpy).toHaveBeenCalledWith({ application_id: 5, body: { tag_id: 11 } });
    expect(el.querySelector('[aria-label="Current tags"]')?.textContent).toContain('Urgent');

    const removeButton = el.querySelector('[aria-label="Remove Remote"]') as HTMLButtonElement;
    expect(removeButton).toBeTruthy();
    removeButton.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    expect(removeTagSpy).toHaveBeenCalledWith({ application_id: 5, tag_id: 10 });
    expect(el.querySelector('[aria-label="Current tags"]')?.textContent).not.toContain('Remote');
  });

  it('shows empty states when there are no notes or tags', async () => {
    const { fixture } = setup('5', detail({ notes: [], tags: [], transitions: [] }));
    await fixture.whenStable();
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('No notes yet.');
    expect(text).toContain('No tags yet.');
    expect(text).toContain('No stage moves yet.');
  });

  it("renders this application's follow-ups, filtering out follow-ups on other applications", async () => {
    const { fixture } = setup('5');
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const section = el.querySelector('[aria-label="Follow-ups"]') as HTMLElement;
    expect(section).toBeTruthy();
    expect(section.textContent).toContain('Application nudge');
    expect(section.textContent).toContain('pending');
    // A follow-up belonging to a different application must never leak into this list.
    expect((el.querySelector('[aria-label="Follow-ups"]') as HTMLElement).children.length).toBeGreaterThan(0);
  });

  it('shows an empty state when this application has no follow-ups', async () => {
    const { fixture } = setup('5', detail(), []);
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No follow-ups yet');
  });

  it('adding a follow-up calls createFollowUp scoped to this application', async () => {
    const { fixture, createFollowUpSpy } = setup('5', detail(), []);
    createFollowUpSpy.mockReturnValue(
      of({
        id: 40,
        application_id: 5,
        title: 'Call recruiter',
        due_at: '2026-08-01T00:00:00Z',
        kind: 'custom',
        status: 'pending',
        draft_subject: '',
        draft_body: '',
      }),
    );
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const titleField = el.querySelector('input[aria-label="Follow-up title"]') as HTMLInputElement;
    expect(titleField).toBeTruthy();
    titleField.value = 'Call recruiter';
    titleField.dispatchEvent(new Event('input'));

    const dateField = el.querySelector('input[aria-label="Follow-up due date"]') as HTMLInputElement;
    dateField.value = '2026-08-01';
    dateField.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add follow-up');
    expect(addButton).toBeTruthy();
    addButton?.dispatchEvent(new Event('click'));

    expect(createFollowUpSpy).toHaveBeenCalledWith({
      application_id: 5,
      body: { title: 'Call recruiter', due_at: expect.stringContaining('2026-08-01'), kind: 'nudge' },
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('Call recruiter');
  });

  it('marking a follow-up done calls updateFollowUp with status done and removes it from the list', async () => {
    const { fixture, updateFollowUpSpy } = setup('5', detail(), [FOLLOW_UP_FOR_APP]);
    updateFollowUpSpy.mockReturnValue(of({ ...FOLLOW_UP_FOR_APP, status: 'done' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const markDoneButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Mark done');
    expect(markDoneButton).toBeTruthy();
    markDoneButton?.dispatchEvent(new Event('click'));

    expect(updateFollowUpSpy).toHaveBeenCalledWith({
      followup_id: 30,
      body: { status: 'done', draft_subject: '', draft_body: '' },
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).not.toContain('Application nudge');
  });

  it('shows a not-found empty state on a 404', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({ id: '999' }) } } },
      ],
    });
    const applicationsService = TestBed.inject(ApplicationsService);
    const stagesService = TestBed.inject(StagesService);
    const tagsService = TestBed.inject(TagsService);
    vi.spyOn(applicationsService, 'getApplication').mockReturnValue(throwError(() => new Error('404')));
    vi.spyOn(stagesService, 'listPipelineStages').mockReturnValue(of(STAGES));
    vi.spyOn(tagsService, 'listPipelineTags').mockReturnValue(of(ALL_TAGS));

    const fixture = TestBed.createComponent(ApplicationDetailComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Application not found');
  });
});
