/** Pipeline board -- Kanban (CDK drag-drop) + list toggle over the user's tracked applications;
 * cards/rows move between stages via drag, a per-card "move to" menu, or optimistically with
 * revert on error. Loads stages + applications on init. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { CdkDragDrop } from '@angular/cdk/drag-drop';
import { forkJoin } from 'rxjs';
import { ApplicationsService } from '../../api/services/applications.service';
import { StagesService } from '../../api/services/stages.service';
import { TagsService } from '../../api/services/tags.service';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { KanbanColumnComponent, MoveRequestedEvent } from './kanban-column.component';
import { AddTagRequestedEvent, CreateTagRequestedEvent, RemoveTagRequestedEvent } from './application-card.component';

type ViewMode = 'kanban' | 'list';

const dropListIdFor = (stage: PipelineStage): string => `stage-${stage.id}`;

@Component({
  selector: 'jae-pipeline',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, EmptyStateComponent, SkeletonComponent, TagComponent, ScoreBadgeComponent, KanbanColumnComponent],
  templateUrl: './pipeline.component.html',
})
export class PipelineComponent {
  private readonly applicationsApi = inject(ApplicationsService);
  private readonly stagesApi = inject(StagesService);
  private readonly tagsApi = inject(TagsService);

  readonly stages = signal<PipelineStage[]>([]);
  readonly applications = signal<ApplicationListItem[]>([]);
  /** The user's full pipeline tag set, loaded once and handed down to every card's "+" picker. */
  readonly allTags = signal<Tag[]>([]);
  readonly loading = signal(true);
  readonly view = signal<ViewMode>('kanban');
  /** Closed/terminal stages (rejected, accepted, withdrawn, Ghosted) are collapsed by default to
   * keep the board narrow; this toggle reveals them. */
  readonly showClosed = signal(false);

  private static readonly byOrder = (a: PipelineStage, b: PipelineStage) =>
    (a.order ?? 0) - (b.order ?? 0);

  /** Open-group (active) stages, ordered. Always shown. */
  readonly openStages = computed<PipelineStage[]>(() =>
    this.stages()
      .filter((s) => s.group !== 'closed')
      .sort(PipelineComponent.byOrder),
  );
  /** Closed-group terminal stages (incl. Ghosted, key "ghosted", group "closed"), ordered. */
  readonly closedStages = computed<PipelineStage[]>(() =>
    this.stages()
      .filter((s) => s.group === 'closed')
      .sort(PipelineComponent.byOrder),
  );
  /** Columns actually rendered: open always, closed only when expanded. */
  readonly visibleStages = computed<PipelineStage[]>(() =>
    this.showClosed() ? [...this.openStages(), ...this.closedStages()] : this.openStages(),
  );

  private readonly dropListIds = computed(() => this.visibleStages().map(dropListIdFor));

  toggleClosed(): void {
    this.showClosed.update((v) => !v);
  }

  constructor() {
    forkJoin({
      stages: this.stagesApi.listPipelineStages(),
      applications: this.applicationsApi.listApplications(),
      tags: this.tagsApi.listPipelineTags(),
    }).subscribe(({ stages, applications, tags }) => {
      this.stages.set(stages);
      this.applications.set(applications);
      this.allTags.set(tags);
      this.loading.set(false);
    });
  }

  setView(view: ViewMode): void {
    this.view.set(view);
  }

  applicationsForStage(stage: PipelineStage): ApplicationListItem[] {
    return this.applications().filter((a) => a.stage?.id === stage.id);
  }

  dropListIdFor(stage: PipelineStage): string {
    return dropListIdFor(stage);
  }

  connectedListIdsFor(stage: PipelineStage): string[] {
    const own = dropListIdFor(stage);
    return this.dropListIds().filter((id) => id !== own);
  }

  onMoveRequested(event: MoveRequestedEvent): void {
    const target = this.stages().find((s) => s.id === event.stageId);
    if (target) this.moveApplication(event.application, target);
  }

  /** Adds an existing tag to one card, in place -- no board refetch, just that application's tags. */
  onAddTagRequested(event: AddTagRequestedEvent): void {
    this.applicationsApi
      .addApplicationTag({ application_id: event.applicationId, body: { tag_id: event.tagId } })
      .subscribe((tags) => this.setApplicationTags(event.applicationId, tags));
  }

  /** Creates a brand-new tag (added to the shared tag set for every card's picker), then applies it. */
  onCreateTagRequested(event: CreateTagRequestedEvent): void {
    this.tagsApi.createPipelineTag({ body: { name: event.name } }).subscribe((tag) => {
      this.allTags.update((tags) => [...tags, tag]);
      if (tag.id != null) this.onAddTagRequested({ applicationId: event.applicationId, tagId: tag.id });
    });
  }

  /** Removes one tag from one card, in place -- the endpoint returns void (204), so state is
   * updated manually by filtering the removed tag id out of just that application's tags. */
  onRemoveTagRequested(event: RemoveTagRequestedEvent): void {
    this.applicationsApi
      .removeApplicationTag({ application_id: event.applicationId, tag_id: event.tagId })
      .subscribe(() => {
        this.applications.update((apps) =>
          apps.map((a) =>
            a.id === event.applicationId ? { ...a, tags: (a.tags ?? []).filter((t) => t.id !== event.tagId) } : a,
          ),
        );
      });
  }

  private setApplicationTags(applicationId: number, tags: Tag[]): void {
    this.applications.update((apps) => apps.map((a) => (a.id === applicationId ? { ...a, tags } : a)));
  }

  /** Handles a card dropped into `targetStage`'s column: a same-column drop is a no-op, a
   * cross-column drop moves the card optimistically and PATCHes the stage (reverted on error).
   * Exposed directly (rather than only template-wired) so unit tests can drive it with a minimal
   * fake `CdkDragDrop` object instead of simulating real pointer drags in jsdom. */
  drop(event: CdkDragDrop<ApplicationListItem[]>, targetStage: PipelineStage): void {
    if (event.previousContainer === event.container) return;
    this.moveApplication(event.item.data as ApplicationListItem, targetStage);
  }

  private moveApplication(app: ApplicationListItem, targetStage: PipelineStage): void {
    if (app.id == null || targetStage.id == null || app.stage?.id === targetStage.id) return;
    const previousStage = app.stage;
    this.applications.update((apps) =>
      apps.map((a) => (a.id === app.id ? { ...a, stage: targetStage, days_in_stage: 0 } : a)),
    );
    this.applicationsApi
      .moveApplicationStage({ application_id: app.id, body: { stage_id: targetStage.id } })
      .subscribe({
        error: () => {
          this.applications.update((apps) =>
            apps.map((a) => (a.id === app.id ? { ...a, stage: previousStage } : a)),
          );
        },
      });
  }
}
