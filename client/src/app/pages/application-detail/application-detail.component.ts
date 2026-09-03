/** Application detail -- read-mostly view of one tracked application: current stage + move
 * control, the linked job posting, a tags editor (add/remove/create), notes, and the full
 * stage-transition history. Route: /applications/:id. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { firstValueFrom, forkJoin } from 'rxjs';
import { ApplicationsService } from '../../api/services/applications.service';
import { StagesService } from '../../api/services/stages.service';
import { TagsService } from '../../api/services/tags.service';
import { FollowUpsService } from '../../api/services/follow-ups.service';
import { ContactsService } from '../../api/services/contacts.service';
import { ApplicationDetail } from '../../api/models/application-detail';
import { ApplicationTransition } from '../../api/models/application-transition';
import { PipelineStage } from '../../api/models/pipeline-stage';
import { Tag } from '../../api/models/tag';
import { FollowUp } from '../../api/models/follow-up';
import { FollowUpCreate } from '../../api/models/follow-up-create';
import { TagComponent } from '../../ui/tag/tag.component';
import { ScoreBadgeComponent } from '../../ui/score-badge/score-badge.component';
import { ButtonComponent } from '../../ui/button/button.component';
import { TextAreaComponent } from '../../ui/text-area/text-area.component';
import { TextFieldComponent } from '../../ui/text-field/text-field.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { MaterialsPanelComponent } from './materials-panel.component';

type Kind = Exclude<FollowUpCreate['kind'], undefined>;

const KIND_OPTIONS: Kind[] = ['nudge', 'thank_you', 'check_in', 'custom'];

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
    MaterialsPanelComponent,
  ],
  templateUrl: './application-detail.component.html',
})
export class ApplicationDetailComponent {
  private readonly applicationsApi = inject(ApplicationsService);
  private readonly stagesApi = inject(StagesService);
  private readonly tagsApi = inject(TagsService);
  private readonly followUpsApi = inject(FollowUpsService);
  private readonly contactsApi = inject(ContactsService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  readonly application = signal<ApplicationDetail | null>(null);
  readonly stages = signal<PipelineStage[]>([]);
  readonly allTags = signal<Tag[]>([]);
  readonly loading = signal(true);
  readonly notFound = signal(false);

  readonly newNoteBody = signal('');
  readonly addingNote = signal(false);
  readonly newTagName = signal('');
  readonly addingTag = signal(false);

  readonly kindOptions = KIND_OPTIONS;
  readonly followUps = signal<FollowUp[]>([]);
  readonly loadingFollowUps = signal(true);
  readonly newFollowUpTitle = signal('');
  readonly newFollowUpDueAt = signal('');
  readonly newFollowUpKind = signal<Kind>('nudge');
  readonly addingFollowUp = signal(false);

  // Untrack (delete) this application — for something tracked by accident. Two-step confirm.
  readonly untrackConfirming = signal(false);
  readonly untracking = signal(false);
  readonly untrackError = signal<string | null>(null);

  // Add-contact shortcut — creates a Contact prefilled from this application and jumps to it.
  readonly addingContact = signal(false);

  /** Transition history, newest first (the API returns them oldest-first, storage order). */
  readonly historyDesc = computed<ApplicationTransition[]>(() =>
    [...(this.application()?.transitions ?? [])].reverse(),
  );

  /** The user's tags not already applied to this application, for the "add tag" dropdown. */
  readonly addableTags = computed<Tag[]>(() => {
    const applied = new Set((this.application()?.tags ?? []).map((t) => t.id));
    return this.allTags().filter((t) => !applied.has(t.id));
  });

  private applicationId = 0;

  constructor() {
    const id = Number(this.route.snapshot.paramMap.get('id'));
    if (!id) {
      this.loading.set(false);
      this.loadingFollowUps.set(false);
      this.notFound.set(true);
      return;
    }
    this.applicationId = id;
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
        this.loadingFollowUps.set(false);
        this.notFound.set(true);
      },
    });
    // The follow-ups endpoint isn't scoped by application_id (spec §7: filter client-side), so
    // this loads independently of the forkJoin above rather than blocking the main page render.
    this.followUpsApi.listFollowUps({ status: 'all' }).subscribe({
      next: (list) => {
        this.followUps.set(list.filter((f) => f.application_id === id));
        this.loadingFollowUps.set(false);
      },
      error: () => this.loadingFollowUps.set(false),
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

  /** Untrack this application (delete it) — the job returns to the catalog. Navigates to the
   * pipeline on success. Two-step: `untrackConfirming` must be set first. */
  async untrack(): Promise<void> {
    const app = this.application();
    if (!app?.id) return;
    this.untracking.set(true);
    this.untrackError.set(null);
    try {
      await firstValueFrom(this.applicationsApi.deleteApplication({ application_id: app.id }));
      await this.router.navigateByUrl('/pipeline');
    } catch {
      this.untrackError.set("Couldn't untrack this application — please try again.");
      this.untracking.set(false);
    }
  }

  /** Add-contact shortcut: creates a Contact prefilled with this application's company and links
   * it back via `application_id`, then navigates to the new contact's detail page. */
  async addContactForThisApplication(): Promise<void> {
    const app = this.application();
    if (!app?.id) return;
    this.addingContact.set(true);
    try {
      const created = await firstValueFrom(
        this.contactsApi.createContact({
          body: { name: 'New contact', company: app.job?.company ?? '', application_id: app.id },
        }),
      );
      await this.router.navigateByUrl(`/contacts/${created.id}`);
    } finally {
      this.addingContact.set(false);
    }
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

  onFollowUpSubjectInput(followUp: FollowUp, value: string): void {
    this.followUps.update((list) => list.map((f) => (f.id === followUp.id ? { ...f, draft_subject: value } : f)));
  }

  onFollowUpBodyInput(followUp: FollowUp, value: string): void {
    this.followUps.update((list) => list.map((f) => (f.id === followUp.id ? { ...f, draft_body: value } : f)));
  }

  async addFollowUp(): Promise<void> {
    const title = this.newFollowUpTitle().trim();
    const dueAtRaw = this.newFollowUpDueAt();
    if (!this.applicationId || !title || !dueAtRaw) return;
    this.addingFollowUp.set(true);
    try {
      const created = await firstValueFrom(
        this.followUpsApi.createFollowUp({
          application_id: this.applicationId,
          body: { title, due_at: new Date(dueAtRaw).toISOString(), kind: this.newFollowUpKind() },
        }),
      );
      this.followUps.update((list) => [...list, created]);
      this.newFollowUpTitle.set('');
      this.newFollowUpDueAt.set('');
    } finally {
      this.addingFollowUp.set(false);
    }
  }

  async markFollowUpDone(followUp: FollowUp): Promise<void> {
    await this.patchFollowUpStatus(followUp, 'done');
  }

  async dismissFollowUp(followUp: FollowUp): Promise<void> {
    await this.patchFollowUpStatus(followUp, 'dismissed');
  }

  private async patchFollowUpStatus(followUp: FollowUp, status: 'done' | 'dismissed'): Promise<void> {
    if (followUp.id == null) return;
    const updated = await firstValueFrom(
      this.followUpsApi.updateFollowUp({
        followup_id: followUp.id,
        body: { status, draft_subject: followUp.draft_subject ?? '', draft_body: followUp.draft_body ?? '' },
      }),
    );
    this.followUps.update((list) => list.filter((f) => f.id !== updated.id));
  }
}
