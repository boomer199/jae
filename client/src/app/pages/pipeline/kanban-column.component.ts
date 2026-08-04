/** One Kanban column -- a CDK `cdkDropList` for a single pipeline stage, rendering its
 * applications as draggable `jae-application-card`s; closed-group stages render muted. */
import { ChangeDetectionStrategy, Component, computed, inject, input, output } from '@angular/core';
import { CdkDragDrop, DragDropModule } from '@angular/cdk/drag-drop';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import {
  ApplicationCardComponent,
  AddTagRequestedEvent,
  CreateTagRequestedEvent,
  RemoveTagRequestedEvent,
} from './application-card.component';
import { PipelinePrefsService } from './pipeline-prefs.service';

export interface MoveRequestedEvent {
  application: ApplicationListItem;
  stageId: number;
}

@Component({
  selector: 'jae-kanban-column',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DragDropModule, ApplicationCardComponent],
  templateUrl: './kanban-column.component.html',
})
export class KanbanColumnComponent {
  readonly stage = input.required<PipelineStage>();
  readonly applications = input.required<ApplicationListItem[]>();
  readonly stages = input.required<PipelineStage[]>();
  readonly allTags = input<Tag[]>([]);
  readonly dropListId = input.required<string>();
  readonly connectedListIds = input<string[]>([]);

  readonly dropped = output<CdkDragDrop<ApplicationListItem[]>>();
  readonly moveRequested = output<MoveRequestedEvent>();
  readonly addTagRequested = output<AddTagRequestedEvent>();
  readonly createTagRequested = output<CreateTagRequestedEvent>();
  readonly removeTagRequested = output<RemoveTagRequestedEvent>();

  private readonly prefs = inject(PipelinePrefsService);

  readonly compact = computed(() => {
    const id = this.stage().id;
    return id != null && this.prefs.isCompact(id);
  });

  toggleCompact(): void {
    const id = this.stage().id;
    if (id != null) this.prefs.toggle(id);
  }
}
