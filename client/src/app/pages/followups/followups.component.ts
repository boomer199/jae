/**
 * Follow-ups page (/followups) — the due/pending follow-ups across applications, a cost-gated
 * batch AI draft run with progress poll (mirrors scoring's estimate->confirm->run->poll flow),
 * an editable draft (subject/body) per follow-up with Copy/Mark done/Dismiss, and manual add.
 */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { Subscription, firstValueFrom, switchMap, timer } from 'rxjs';
import { FollowUpsService } from '../../api/services/follow-ups.service';
import { DraftingService } from '../../api/services/drafting.service';
import { ApplicationsService } from '../../api/services/applications.service';
import { FollowUp } from '../../api/models/follow-up';
import { FollowUpCreate } from '../../api/models/follow-up-create';
import { DraftEstimate } from '../../api/models/draft-estimate';
import { DraftRunProgress } from '../../api/models/draft-run-progress';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { ButtonComponent } from '../../ui/button/button.component';
import { TagComponent } from '../../ui/tag/tag.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { CostConfirmDialogComponent } from '../../ui/cost-confirm-dialog/cost-confirm-dialog.component';
import { SelectOption } from '../../ui/select/select.component';

const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const LOAD_ERROR_MESSAGE = 'Could not load follow-ups.';
const ESTIMATE_ERROR_MESSAGE = 'Could not load the draft cost estimate.';
const RUN_ERROR_MESSAGE = 'Could not start drafting.';
const POLL_ERROR_MESSAGE = 'Lost connection while checking drafting progress.';
const DRAFT_POLL_MS = 1500;
const COPY_RESET_MS = 2000;

const KIND_OPTIONS: SelectOption[] = [
  { value: 'nudge', label: 'Nudge' },
  { value: 'thank_you', label: 'Thank you' },
  { value: 'check_in', label: 'Check-in' },
  { value: 'custom', label: 'Custom' },
];

type Kind = Exclude<FollowUpCreate['kind'], undefined>;

type GroupKey = 'overdue' | 'today' | 'week' | 'later';

/** A due-date bucket of pending follow-ups, rendered under a quiet mono section label. */
interface FollowUpGroup {
  key: GroupKey;
  label: string;
  items: FollowUp[];
}

const DAY_MS = 24 * 60 * 60 * 1000;

@Component({
  selector: 'jae-followups',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ButtonComponent, TagComponent, SkeletonComponent, EmptyStateComponent, CostConfirmDialogComponent],
  templateUrl: './followups.component.html',
})
export class FollowUpsComponent implements OnDestroy {
  private readonly followUpsApi = inject(FollowUpsService);
  private readonly draftingApi = inject(DraftingService);
  private readonly applicationsApi = inject(ApplicationsService);

  readonly kindOptions = KIND_OPTIONS;

  readonly followUps = signal<FollowUp[]>([]);
  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);

  /** Total pending follow-ups — a mono figure in the header eyebrow. */
  readonly pendingCount = computed(() => this.followUps().length);

  /** Placeholder groups/rows rendered while the list loads. */
  readonly skeletonGroups = [0, 1];
  readonly skeletonRows = [0, 1];

  /** Pending follow-ups bucketed by due date (overdue → today → this week → later), each
   * bucket sorted soonest-first, so the list reads as a dated queue of what needs a nudge. */
  readonly groupedFollowUps = computed<FollowUpGroup[]>(() => {
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const startOfTomorrow = startOfToday + DAY_MS;
    const startOfNextWeek = startOfToday + 7 * DAY_MS;

    const overdue: FollowUp[] = [];
    const today: FollowUp[] = [];
    const week: FollowUp[] = [];
    const later: FollowUp[] = [];

    for (const f of this.followUps()) {
      const due = f.due_at ? new Date(f.due_at).getTime() : Number.NaN;
      if (Number.isNaN(due)) later.push(f);
      else if (due < startOfToday) overdue.push(f);
      else if (due < startOfTomorrow) today.push(f);
      else if (due < startOfNextWeek) week.push(f);
      else later.push(f);
    }

    const byDue = (a: FollowUp, b: FollowUp): number =>
      (a.due_at ? new Date(a.due_at).getTime() : Infinity) - (b.due_at ? new Date(b.due_at).getTime() : Infinity);

    const groups: FollowUpGroup[] = [];
    if (overdue.length) groups.push({ key: 'overdue', label: 'Overdue', items: overdue.sort(byDue) });
    if (today.length) groups.push({ key: 'today', label: 'Due today', items: today.sort(byDue) });
    if (week.length) groups.push({ key: 'week', label: 'This week', items: week.sort(byDue) });
    if (later.length) groups.push({ key: 'later', label: 'Later', items: later.sort(byDue) });
    return groups;
  });

  readonly applications = signal<ApplicationListItem[]>([]);
  readonly applicationOptions = computed<SelectOption[]>(() =>
    this.applications().map((a) => ({
      value: String(a.id),
      label: `${a.job?.company ?? ''} — ${a.job?.title ?? ''}`,
    })),
  );

  readonly newApplicationId = signal('');
  readonly newTitle = signal('');
  readonly newDueAt = signal('');
  readonly newKind = signal<Kind>('nudge');
  readonly adding = signal(false);

  readonly loadingEstimate = signal(false);
  readonly showCostConfirm = signal(false);
  readonly draftEstimate = signal<DraftEstimate | null>(null);
  readonly startingDraftRun = signal(false);
  readonly draftRunProgress = signal<DraftRunProgress | null>(null);
  readonly draftRunError = signal<string | null>(null);
  readonly draftRunning = computed(() => this.draftRunProgress()?.status === 'running');

  readonly copiedId = signal<number | null>(null);

  private pollSub: Subscription | null = null;
  private copyTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    this.load();
    this.applicationsApi.listApplications().subscribe({
      next: (apps) => {
        this.applications.set(apps);
        if (!this.newApplicationId() && apps.length > 0) {
          this.newApplicationId.set(String(apps[0].id));
        }
      },
      error: () => {
        // The manual-add application picker degrades to empty; the follow-ups list itself
        // still loads independently.
      },
    });
  }

  ngOnDestroy(): void {
    this.pollSub?.unsubscribe();
    clearTimeout(this.copyTimer);
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleDateString() : '—';
  }

  private load(): void {
    this.loading.set(true);
    this.loadError.set(null);
    this.followUpsApi.listFollowUps({ status: 'pending' }).subscribe({
      next: (list) => {
        this.followUps.set(list);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
  }

  onSubjectInput(followUp: FollowUp, value: string): void {
    this.followUps.update((list) => list.map((f) => (f.id === followUp.id ? { ...f, draft_subject: value } : f)));
  }

  onBodyInput(followUp: FollowUp, value: string): void {
    this.followUps.update((list) => list.map((f) => (f.id === followUp.id ? { ...f, draft_body: value } : f)));
  }

  copyDraft(followUp: FollowUp): void {
    const text = `${followUp.draft_subject ?? ''}\n\n${followUp.draft_body ?? ''}`;
    const id = followUp.id ?? null;
    navigator.clipboard?.writeText(text).then(
      () => {
        this.copiedId.set(id);
        clearTimeout(this.copyTimer);
        this.copyTimer = setTimeout(() => this.copiedId.set(null), COPY_RESET_MS);
      },
      () => {
        // Clipboard access can be denied by the browser; the draft text is still visible and
        // selectable in the field, so this is a silent no-op rather than a hard error.
      },
    );
  }

  async markDone(followUp: FollowUp): Promise<void> {
    await this.patchStatus(followUp, 'done');
  }

  async dismiss(followUp: FollowUp): Promise<void> {
    await this.patchStatus(followUp, 'dismissed');
  }

  private async patchStatus(followUp: FollowUp, status: 'done' | 'dismissed'): Promise<void> {
    if (followUp.id == null) return;
    const updated = await firstValueFrom(
      this.followUpsApi.updateFollowUp({
        followup_id: followUp.id,
        body: { status, draft_subject: followUp.draft_subject ?? '', draft_body: followUp.draft_body ?? '' },
      }),
    );
    this.followUps.update((list) => list.filter((f) => f.id !== updated.id));
  }

  async addFollowUp(): Promise<void> {
    const applicationId = Number(this.newApplicationId());
    const title = this.newTitle().trim();
    const dueAtRaw = this.newDueAt();
    if (!Number.isFinite(applicationId) || applicationId <= 0 || !title || !dueAtRaw) return;
    this.adding.set(true);
    try {
      const created = await firstValueFrom(
        this.followUpsApi.createFollowUp({
          application_id: applicationId,
          body: { title, due_at: new Date(dueAtRaw).toISOString(), kind: this.newKind() },
        }),
      );
      this.followUps.update((list) => [...list, created]);
      this.newTitle.set('');
      this.newDueAt.set('');
    } finally {
      this.adding.set(false);
    }
  }

  requestDraftRun(): void {
    if (this.draftRunning() || this.startingDraftRun()) return;
    this.draftRunError.set(null);
    this.loadingEstimate.set(true);
    this.draftingApi.getDraftEstimate().subscribe({
      next: (est) => {
        this.loadingEstimate.set(false);
        this.draftEstimate.set(est);
        this.showCostConfirm.set(true);
      },
      error: () => {
        this.loadingEstimate.set(false);
        this.draftRunError.set(ESTIMATE_ERROR_MESSAGE);
      },
    });
  }

  cancelDraftRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmDraftRun(): void {
    this.showCostConfirm.set(false);
    this.draftRunError.set(null);
    this.startingDraftRun.set(true);
    const expectedCount = this.draftEstimate()?.capped ?? 0;
    this.draftingApi.runDrafting({ body: { expected_count: expectedCount } }).subscribe({
      next: (res) => {
        this.startingDraftRun.set(false);
        this.draftRunProgress.set({ status: 'running', done: 0, total: 0, stage: 'starting' });
        this.pollDraftRun(res.token ?? '');
      },
      error: (err: HttpErrorResponse) => {
        this.startingDraftRun.set(false);
        this.draftRunError.set(err.status === 422 ? NO_KEY_MESSAGE : RUN_ERROR_MESSAGE);
      },
    });
  }

  private pollDraftRun(token: string): void {
    this.pollSub?.unsubscribe();
    this.pollSub = timer(0, DRAFT_POLL_MS)
      .pipe(switchMap(() => this.draftingApi.getDraftRunProgress({ token })))
      .subscribe({
        next: (progress) => {
          this.draftRunProgress.set(progress);
          if (progress.status === 'done' || progress.status === 'error') {
            this.pollSub?.unsubscribe();
            this.pollSub = null;
            this.load();
          }
        },
        error: () => {
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.draftRunProgress.set(null);
          this.draftRunError.set(POLL_ERROR_MESSAGE);
        },
      });
  }
}
