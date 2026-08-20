/** A single pipeline card -- company/title/tags (hover-to-remove, "+" picker to add)/days-in-stage/
 * score, a link to its detail page, and a keyboard-accessible "Move to" menu (the drag handle is
 * applied to the whole card by its parent kanban-column, via `cdkDrag`). */
import { ChangeDetectionStrategy, Component, ElementRef, HostListener, computed, inject, input, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';

export interface AddTagRequestedEvent {
  applicationId: number;
  tagId: number;
}

export interface CreateTagRequestedEvent {
  applicationId: number;
  name: string;
}

export interface RemoveTagRequestedEvent {
  applicationId: number;
  tagId: number;
}

@Component({
  selector: 'jae-application-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, TagComponent, ScoreBadgeComponent],
  templateUrl: './application-card.component.html',
  host: {
    class:
      'block cursor-grab rounded-control border border-line bg-surface p-3 transition-colors ' +
      'hover:border-muted/40 active:cursor-grabbing',
  },
})
export class ApplicationCardComponent {
  private readonly elementRef = inject<ElementRef<HTMLElement>>(ElementRef);

  readonly application = input.required<ApplicationListItem>();
  readonly stages = input.required<PipelineStage[]>();
  /** The user's full tag set, so the picker can exclude ones already on this card. */
  readonly allTags = input<Tag[]>([]);
  /** When true, render the condensed card (company + title + days + score; no picker/move menu). */
  readonly compact = input(false);

  /** Emits the chosen stage id when a "Move to" option is picked. */
  readonly moveRequested = output<number>();
  /** Emits when an existing tag is picked; the parent owns the API call and state update. */
  readonly addTagRequested = output<AddTagRequestedEvent>();
  /** Emits when a brand-new tag name is submitted; the parent creates it, then adds it. */
  readonly createTagRequested = output<CreateTagRequestedEvent>();
  /** Emits when a tag chip's hover-revealed "×" is clicked; the parent owns the API call and state update. */
  readonly removeTagRequested = output<RemoveTagRequestedEvent>();

  protected readonly pickerOpen = signal(false);
  protected readonly newTagName = signal('');

  protected readonly addableTags = computed<Tag[]>(() => {
    const applied = new Set((this.application().tags ?? []).map((t) => t.id));
    return this.allTags().filter((t) => !applied.has(t.id));
  });

  protected moveOptions(): PipelineStage[] {
    return this.stages().filter((s) => s.id !== this.application().stage?.id);
  }

  protected onMoveSelect(value: string, select: HTMLSelectElement): void {
    const stageId = Number(value);
    if (Number.isFinite(stageId) && stageId > 0) this.moveRequested.emit(stageId);
    select.value = '';
  }

  protected togglePicker(event: Event): void {
    event.stopPropagation();
    this.pickerOpen.update((open) => !open);
  }

  protected closePicker(): void {
    this.pickerOpen.set(false);
    this.newTagName.set('');
  }

  protected selectTag(tagId: number | undefined, event: Event): void {
    event.stopPropagation();
    const applicationId = this.application().id;
    if (!applicationId || tagId == null) return;
    this.addTagRequested.emit({ applicationId, tagId });
    this.closePicker();
  }

  protected removeTag(tagId: number | undefined): void {
    const applicationId = this.application().id;
    if (!applicationId || tagId == null) return;
    this.removeTagRequested.emit({ applicationId, tagId });
  }

  protected submitNewTag(event: Event): void {
    event.stopPropagation();
    const applicationId = this.application().id;
    const name = this.newTagName().trim();
    if (!applicationId || !name) return;
    this.createTagRequested.emit({ applicationId, name });
    this.closePicker();
  }

  @HostListener('document:click', ['$event'])
  protected onDocumentClick(event: MouseEvent): void {
    if (!this.pickerOpen()) return;
    if (!this.elementRef.nativeElement.contains(event.target as Node)) this.closePicker();
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    if (this.pickerOpen()) this.closePicker();
  }
}
