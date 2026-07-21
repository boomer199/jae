/** A single pipeline card -- company/title/tags/days-in-stage/score, a link to its detail page,
 * and a keyboard-accessible "Move to" menu (the drag handle is applied to the whole card by its
 * parent kanban-column, via `cdkDrag`). */
import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';

@Component({
  selector: 'jae-application-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, TagComponent, ScoreBadgeComponent],
  templateUrl: './application-card.component.html',
  host: { class: 'block cursor-grab rounded-control border border-line bg-bg p-3 active:cursor-grabbing' },
})
export class ApplicationCardComponent {
  readonly application = input.required<ApplicationListItem>();
  readonly stages = input.required<PipelineStage[]>();

  /** Emits the chosen stage id when a "Move to" option is picked. */
  readonly moveRequested = output<number>();

  protected moveOptions(): PipelineStage[] {
    return this.stages().filter((s) => s.id !== this.application().stage?.id);
  }

  protected onMoveSelect(value: string, select: HTMLSelectElement): void {
    const stageId = Number(value);
    if (Number.isFinite(stageId) && stageId > 0) this.moveRequested.emit(stageId);
    select.value = '';
  }
}
