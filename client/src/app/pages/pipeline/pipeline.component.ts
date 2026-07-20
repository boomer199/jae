/** Pipeline board -- Kanban (CDK drag-drop) + list toggle over the user's tracked applications;
 * cards/rows move between stages via drag, a per-card "move to" menu, or optimistically with
 * revert on error. Loads stages + applications on init. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { CdkDragDrop } from '@angular/cdk/drag-drop';
import { forkJoin } from 'rxjs';
import { ApplicationsService } from '../../api/services/applications.service';
import { StagesService } from '../../api/services/stages.service';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { KanbanColumnComponent, MoveRequestedEvent } from './kanban-column.component';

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

  readonly stages = signal<PipelineStage[]>([]);
  readonly applications = signal<ApplicationListItem[]>([]);
  readonly loading = signal(true);
  readonly view = signal<ViewMode>('kanban');

  /** Open-group stages first (by order), closed-group stages after (by order) -- spec §5. */
  readonly orderedStages = computed<PipelineStage[]>(() => {
    const byOrder = (a: PipelineStage, b: PipelineStage) => (a.order ?? 0) - (b.order ?? 0);
    const open = this.stages().filter((s) => s.group !== 'closed').sort(byOrder);
    const closed = this.stages().filter((s) => s.group === 'closed').sort(byOrder);
    return [...open, ...closed];
  });

  private readonly dropListIds = computed(() => this.orderedStages().map(dropListIdFor));

  constructor() {
    forkJoin({
      stages: this.stagesApi.listPipelineStages(),
      applications: this.applicationsApi.listApplications(),
    }).subscribe(({ stages, applications }) => {
      this.stages.set(stages);
      this.applications.set(applications);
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
