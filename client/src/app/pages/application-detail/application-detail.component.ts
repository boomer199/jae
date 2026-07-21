/** Application detail -- read-mostly view of one tracked application: current stage + move
 * control, the linked job posting, a tags editor (add/remove/create), notes, and the full
 * stage-transition history. Route: /applications/:id. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import { ApplicationsService } from '../../api/services/applications.service';
import { StagesService } from '../../api/services/stages.service';
import { TagsService } from '../../api/services/tags.service';
import { ApplicationDetail } from '../../api/models/application-detail';
import { ApplicationTransition } from '../../api/models/application-transition';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { ButtonComponent } from '../../ui/button/button.component';
import { TextAreaComponent } from '../../ui/text-area/text-area.component';
import { TextFieldComponent } from '../../ui/text-field/text-field.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';

@Component({
  selector: 'jae-application-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    TagComponent,
    ScoreBadgeComponent,
    ButtonComponent,
    TextAreaComponent,
    TextFieldComponent,
    SkeletonComponent,
    EmptyStateComponent,
  ],
  templateUrl: './application-detail.component.html',
})
export class ApplicationDetailComponent {
  private readonly applicationsApi = inject(ApplicationsService);
  private readonly stagesApi = inject(StagesService);
  private readonly tagsApi = inject(TagsService);
  private readonly route = inject(ActivatedRoute);

  readonly application = signal<ApplicationDetail | null>(null);
  readonly stages = signal<PipelineStage[]>([]);
  readonly allTags = signal<Tag[]>([]);
  readonly loading = signal(true);
  readonly notFound = signal(false);

  readonly newNoteBody = signal('');
  readonly addingNote = signal(false);
  readonly newTagName = signal('');
  readonly addingTag = signal(false);

  /** Transition history, newest first (the API returns them oldest-first, storage order). */
  readonly historyDesc = computed<ApplicationTransition[]>(() =>
    [...(this.application()?.transitions ?? [])].reverse(),
  );

  /** The user's tags not already applied to this application, for the "add tag" dropdown. */
  readonly addableTags = computed<Tag[]>(() => {
    const applied = new Set((this.application()?.tags ?? []).map((t) => t.id));
    return this.allTags().filter((t) => !applied.has(t.id));
  });

  constructor() {
    const id = Number(this.route.snapshot.paramMap.get('id'));
    if (!id) {
      this.loading.set(false);
      this.notFound.set(true);
      return;
    }
    forkJoin({
      application: this.applicationsApi.getApplication({ application_id: id }),
      stages: this.stagesApi.listPipelineStages(),
      tags: this.tagsApi.listPipelineTags(),
    }).subscribe({
      next: ({ application, stages, tags }) => {
        this.application.set(application);
        this.stages.set(stages);
        this.allTags.set(tags);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.notFound.set(true);
      },
    });
  }

  stageName(stageId: number | null | undefined): string {
    if (stageId == null) return 'Created';
    return this.stages().find((s) => s.id === stageId)?.display_name ?? `Stage ${stageId}`;
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  onStageChange(value: string): void {
    const app = this.application();
    const stageId = Number(value);
    if (!app?.id || !Number.isFinite(stageId) || stageId === app.stage?.id) return;
    this.applicationsApi
      .moveApplicationStage({ application_id: app.id, body: { stage_id: stageId } })
      .subscribe((updated) => this.application.set(updated));
  }

  addNote(): void {
    const app = this.application();
    const body = this.newNoteBody().trim();
    if (!app?.id || !body) return;
    this.addingNote.set(true);
    this.applicationsApi.addApplicationNote({ application_id: app.id, body: { body } }).subscribe({
      next: (note) => {
        this.application.update((current) =>
          current ? { ...current, notes: [note, ...(current.notes ?? [])] } : current,
        );
        this.newNoteBody.set('');
        this.addingNote.set(false);
      },
      error: () => this.addingNote.set(false),
    });
  }

  addTag(tagId: number): void {
    const app = this.application();
    if (!app?.id || !Number.isFinite(tagId) || tagId <= 0) return;
    this.applicationsApi.addApplicationTag({ application_id: app.id, body: { tag_id: tagId } }).subscribe((tags) => {
      this.application.update((current) => (current ? { ...current, tags } : current));
    });
  }

  onAddTagSelect(value: string, select: HTMLSelectElement): void {
    this.addTag(Number(value));
    select.value = '';
  }

  removeTag(tagId: number): void {
    const app = this.application();
    if (!app?.id) return;
    this.applicationsApi.removeApplicationTag({ application_id: app.id, tag_id: tagId }).subscribe(() => {
      this.application.update((current) =>
        current ? { ...current, tags: (current.tags ?? []).filter((t) => t.id !== tagId) } : current,
      );
    });
  }

  createTag(): void {
    const name = this.newTagName().trim();
    if (!name) return;
    this.addingTag.set(true);
    this.tagsApi.createPipelineTag({ body: { name } }).subscribe({
      next: (tag) => {
        this.allTags.update((tags) => [...tags, tag]);
        this.newTagName.set('');
        this.addingTag.set(false);
        if (tag.id != null) this.addTag(tag.id);
      },
      error: () => this.addingTag.set(false),
    });
  }
}
