/** Unit tests for PipelineComponent -- a column per stage (closed-group last), cards placed by
 * stage, the CDK drop handler (cross-column PATCH + optimistic move + revert, same-column no-op),
 * the per-card "move to" menu, the Kanban/List toggle, and the empty state. CDK drag-drop is
 * exercised by calling `drop()` directly with a minimal fake `CdkDragDrop`, per plan guidance --
 * simulating real pointer drags in jsdom is not attempted. */
import { vi } from 'vitest';
import { of, throwError } from 'rxjs';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { CdkDragDrop } from '@angular/cdk/drag-drop';
import { PipelineComponent } from './pipeline.component';
import { StagesService } from '../../api/services/stages.service';
import { ApplicationsService } from '../../api/services/applications.service';
import { TagsService } from '../../api/services/tags.service';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';

const STAGE_APPLIED: PipelineStage = { id: 1, key: 'applied', display_name: 'Applied', order: 1, group: 'open' };
const STAGE_PHONE: PipelineStage = { id: 2, key: 'phone_screen', display_name: 'Phone Screen', order: 2, group: 'open' };
const STAGE_REJECTED: PipelineStage = {
  id: 3,
  key: 'rejected',
  display_name: 'Rejected',
  order: 1,
  group: 'closed',
  closed_reason: 'rejected',
};
const STAGES = [STAGE_REJECTED, STAGE_APPLIED, STAGE_PHONE]; // deliberately out of display order

function appItem(id: number, stage: PipelineStage, overrides: Partial<ApplicationListItem> = {}): ApplicationListItem {
  return {
    id,
    stage,
    days_in_stage: 3,
    tags: [],
    job: { id: 100 + id, company: `Co ${id}`, title: `Role ${id}`, location: 'Remote', deterministic_score: 70, ai_score: null },
    ...overrides,
  };
}

function setup(stages: PipelineStage[] = STAGES, applications: ApplicationListItem[] = [], tags: Tag[] = []) {
  TestBed.configureTestingModule({
    providers: [provideRouter([{ path: '**', children: [] }]), provideHttpClient(), provideHttpClientTesting()],
  });
  const stagesService = TestBed.inject(StagesService);
  const applicationsService = TestBed.inject(ApplicationsService);
  const tagsService = TestBed.inject(TagsService);
  vi.spyOn(stagesService, 'listPipelineStages').mockReturnValue(of(stages));
  vi.spyOn(applicationsService, 'listApplications').mockReturnValue(of(applications));
  vi.spyOn(tagsService, 'listPipelineTags').mockReturnValue(of(tags));
  const moveSpy = vi.spyOn(applicationsService, 'moveApplicationStage');
  const fixture = TestBed.createComponent(PipelineComponent);
  fixture.detectChanges();
  return { fixture, applicationsService, tagsService, moveSpy };
}

function fakeDrop(
  application: ApplicationListItem,
  previousId: string,
  containerId: string,
): CdkDragDrop<ApplicationListItem[]> {
  return {
    previousContainer: { id: previousId },
    container: { id: containerId },
    item: { data: application },
  } as unknown as CdkDragDrop<ApplicationListItem[]>;
}

describe('PipelineComponent', () => {
  it('renders open stages and collapses closed (terminal) stages by default; expanding reveals them', async () => {
    const apps = [appItem(1, STAGE_APPLIED), appItem(2, STAGE_PHONE)];
    const { fixture } = setup(STAGES, apps);
    await fixture.whenStable();
    fixture.detectChanges();

    const component = fixture.componentInstance;
    expect(component.openStages().map((s) => s.key)).toEqual(['applied', 'phone_screen']);
    expect(component.closedStages().map((s) => s.key)).toEqual(['rejected']);
    // Closed stages are collapsed by default — only the open columns render.
    expect(component.visibleStages().map((s) => s.key)).toEqual(['applied', 'phone_screen']);
    expect(component.applicationsForStage(STAGE_APPLIED).map((a) => a.id)).toEqual([1]);
    expect(component.applicationsForStage(STAGE_PHONE).map((a) => a.id)).toEqual([2]);

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Co 1');
    expect(el.textContent).toContain('Co 2');
    expect(el.querySelectorAll('jae-kanban-column').length).toBe(2);

    // Expanding the collapsed closed stages reveals the rejected column.
    component.toggleClosed();
    fixture.detectChanges();
    expect(component.visibleStages().map((s) => s.key)).toEqual([
      'applied',
      'phone_screen',
      'rejected',
    ]);
    expect(el.querySelectorAll('jae-kanban-column').length).toBe(3);
  });

  it('a cross-column drop calls moveApplicationStage with the target stage_id and moves the card', async () => {
    const apps = [appItem(1, STAGE_APPLIED)];
    const { fixture, moveSpy } = setup(STAGES, apps);
    moveSpy.mockReturnValue(of({}));
    await fixture.whenStable();

    const component = fixture.componentInstance;
    const app = component.applications().find((a) => a.id === 1)!;
    const event = fakeDrop(app, 'stage-1', 'stage-2');

    component.drop(event, STAGE_PHONE);

    expect(moveSpy).toHaveBeenCalledWith({ application_id: 1, body: { stage_id: 2 } });
    expect(component.applications().find((a) => a.id === 1)?.stage?.id).toBe(2);
  });

  it('a same-column drop does not call the API', async () => {
    const apps = [appItem(1, STAGE_APPLIED)];
    const { fixture, moveSpy } = setup(STAGES, apps);
    await fixture.whenStable();

    const component = fixture.componentInstance;
    const app = component.applications().find((a) => a.id === 1)!;
    const sameContainer = { id: 'stage-1' };
    const event = { previousContainer: sameContainer, container: sameContainer, item: { data: app } } as unknown as CdkDragDrop<
      ApplicationListItem[]
    >;

    component.drop(event, STAGE_APPLIED);

    expect(moveSpy).not.toHaveBeenCalled();
    expect(component.applications().find((a) => a.id === 1)?.stage?.id).toBe(1);
  });

  it('reverts the optimistic move if moveApplicationStage errors', async () => {
    const apps = [appItem(1, STAGE_APPLIED)];
    const { fixture, moveSpy } = setup(STAGES, apps);
    moveSpy.mockReturnValue(throwError(() => new Error('boom')));
    await fixture.whenStable();

    const component = fixture.componentInstance;
    const app = component.applications().find((a) => a.id === 1)!;
    component.drop(fakeDrop(app, 'stage-1', 'stage-2'), STAGE_PHONE);

    expect(component.applications().find((a) => a.id === 1)?.stage?.id).toBe(1);
  });

  it('the card "move to" menu calls moveApplicationStage', async () => {
    const apps = [appItem(1, STAGE_APPLIED)];
    const { fixture, moveSpy } = setup(STAGES, apps);
    moveSpy.mockReturnValue(of({}));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const select = el.querySelector('jae-application-card select') as HTMLSelectElement;
    expect(select).toBeTruthy();
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(moveSpy).toHaveBeenCalledWith({ application_id: 1, body: { stage_id: 2 } });
  });

  it('clicking "+" and selecting a tag calls addApplicationTag and shows the tag on that card', async () => {
    const apps = [appItem(1, STAGE_APPLIED, { tags: [] })];
    const TAG: Tag = { id: 9, name: 'Priority' };
    const { fixture, applicationsService } = setup(STAGES, apps, [TAG]);
    const addTagSpy = vi.spyOn(applicationsService, 'addApplicationTag').mockReturnValue(of([TAG]));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const plus = el.querySelector('jae-application-card button[aria-label="Add tag"]') as HTMLButtonElement;
    plus.click();
    fixture.detectChanges();

    const tagButton = Array.from(el.querySelectorAll('jae-application-card button')).find(
      (b) => b.textContent?.trim() === 'Priority',
    ) as HTMLButtonElement;
    tagButton.click();
    fixture.detectChanges();

    expect(addTagSpy).toHaveBeenCalledWith({ application_id: 1, body: { tag_id: 9 } });
    expect(el.textContent).toContain('Priority');
  });

  it('clicking a tag\'s remove "×" calls removeApplicationTag and removes the tag from that card', async () => {
    const TAG: Tag = { id: 9, name: 'Priority' };
    const apps = [appItem(1, STAGE_APPLIED, { tags: [TAG] })];
    const { fixture, applicationsService } = setup(STAGES, apps, [TAG]);
    const removeTagSpy = vi.spyOn(applicationsService, 'removeApplicationTag').mockReturnValue(of(undefined));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const removeButton = el.querySelector(
      'jae-application-card button[aria-label="Remove tag Priority"]',
    ) as HTMLButtonElement;
    expect(removeButton).toBeTruthy();
    removeButton.click();
    fixture.detectChanges();

    expect(removeTagSpy).toHaveBeenCalledWith({ application_id: 1, tag_id: 9 });
    expect(el.textContent).not.toContain('Priority');
  });

  it('the Kanban/List toggle renders a table of applications', async () => {
    const apps = [appItem(1, STAGE_APPLIED)];
    const { fixture } = setup(STAGES, apps);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('table')).toBeNull();

    const listTab = Array.from(el.querySelectorAll('[role="tab"]')).find((b) => b.textContent?.trim() === 'List');
    expect(listTab).toBeTruthy();
    listTab?.dispatchEvent(new Event('click'));
    fixture.detectChanges();

    const table = el.querySelector('table');
    expect(table).toBeTruthy();
    expect(table?.textContent).toContain('Co 1');
  });

  it('shows an empty state linking to the inbox when there are no applications', async () => {
    const { fixture } = setup(STAGES, []);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No applications yet');
    expect(el.querySelector('a[href="/inbox"]')).toBeTruthy();
  });
});
