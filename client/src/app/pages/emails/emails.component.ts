/**
 * Email inbox (/emails) — a calm triage reading list over ingested EmailMessages: unread weight +
 * accent dot, an urgent (high-importance) warn marker, classification label, matched-application
 * link, auto-closed indicator, a status filter, and per-email Apply/Dismiss/Undo against
 * `PATCH /api/emails/:id`.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { EmailsService } from '../../api/services/emails.service';
import { EmailSummary } from '../../api/models/email-summary';
import { EmailClassification } from '../../api/models/email-classification';
import { EmailApplicationSummary } from '../../api/models/email-application-summary';
import { EmailAction } from '../../api/models/email-action';
import { ListEmails$Params } from '../../api/fn/emails/list-emails';
import { ButtonComponent } from '../../ui/button/button.component';
import { SkeletonComponent } from '../../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../ui/empty-state/empty-state.component';
import { EmailsUnreadStore } from '../emails-unread.store';

type StatusFilter = NonNullable<ListEmails$Params['status']>;
type ViewFilter = StatusFilter | 'urgent';

const STATUS_OPTIONS: { value: ViewFilter; label: string }[] = [
  { value: 'new', label: 'New' },
  { value: 'urgent', label: 'Urgent' },
  { value: 'classified', label: 'Classified' },
  { value: 'actioned', label: 'Actioned' },
  { value: 'dismissed', label: 'Dismissed' },
  { value: 'all', label: 'All' },
];

const LOAD_ERROR_MESSAGE = 'Could not load emails.';
const ACTION_ERROR_MESSAGE = 'Could not update this email.';

@Component({
  selector: 'jae-emails',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ButtonComponent, SkeletonComponent, EmptyStateComponent],
  templateUrl: './emails.component.html',
})
export class EmailsComponent {
  private readonly api = inject(EmailsService);
  private readonly unread = inject(EmailsUnreadStore);

  readonly statusOptions = STATUS_OPTIONS;
  readonly statusFilter = signal<ViewFilter>('new');

  readonly emails = signal<EmailSummary[]>([]);
  readonly loading = signal(true);
  readonly loadError = signal<string | null>(null);

  /** Under the "Urgent" tab, narrows the classified list down to the action-needed set
   * (those with a proposed_action) rather than issuing a separate server-side filter. */
  readonly displayEmails = computed(() => {
    const list = this.emails();
    return this.statusFilter() === 'urgent' ? list.filter((e) => e.proposed_action != null) : list;
  });

  readonly actingId = signal<number | null>(null);
  readonly actionError = signal<string | null>(null);

  /** Placeholder rows for the loading skeleton — mirrors the shape of the inbox list. */
  readonly skeletonRows = [0, 1, 2];

  /** Contextual copy for the empty state, so an empty filter reads intentionally. */
  readonly emptyMessage = computed(() => {
    switch (this.statusFilter()) {
      case 'urgent':
        return 'Nothing needs urgent action right now.';
      case 'actioned':
        return 'No emails have been actioned yet.';
      case 'dismissed':
        return "You haven't dismissed any emails.";
      default:
        return 'Inbound email JAE ingests will show up here for triage.';
    }
  });

  constructor() {
    this.load();
  }

  /** Unread = still awaiting triage (new or classified); read = already actioned or dismissed. */
  isUnread(email: EmailSummary): boolean {
    return email.status === 'new' || email.status === 'classified';
  }

  /** Urgent affordance — a high-importance classification warrants the warn treatment. */
  isUrgent(email: EmailSummary): boolean {
    return this.classificationOf(email)?.importance === 'high';
  }

  retry(): void {
    this.load();
  }

  /** `classification` is generated as `EmailClassification | {} | null` (a nullable-object
   * union) — `{}` structurally satisfies EmailClassification since every field is optional. */
  classificationOf(email: EmailSummary): EmailClassification | null {
    return (email.classification ?? null) as EmailClassification | null;
  }

  matchedApplicationOf(email: EmailSummary): EmailApplicationSummary | null {
    return (email.matched_application ?? null) as EmailApplicationSummary | null;
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  onStatusChange(value: ViewFilter): void {
    if (this.statusFilter() === value) return;
    this.statusFilter.set(value);
    this.load();
  }

  apply(email: EmailSummary): void {
    this.act(email, 'apply');
  }

  dismiss(email: EmailSummary): void {
    this.act(email, 'dismiss');
  }

  undo(email: EmailSummary): void {
    this.act(email, 'undo');
  }

  private load(): void {
    this.loading.set(true);
    this.loadError.set(null);
    const view = this.statusFilter();
    const status: StatusFilter = view === 'urgent' ? 'classified' : view;
    this.api.listEmails({ status }).subscribe({
      next: (list) => {
        this.emails.set(list);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.loadError.set(LOAD_ERROR_MESSAGE);
      },
    });
  }

  private act(email: EmailSummary, action: EmailAction['action']): void {
    if (email.id == null || this.actingId() != null) return;
    this.actingId.set(email.id);
    this.actionError.set(null);
    this.api.updateEmail({ email_id: email.id, body: { action } }).subscribe({
      next: () => {
        this.actingId.set(null);
        this.load();
        this.unread.refresh();
      },
      error: () => {
        this.actingId.set(null);
        this.actionError.set(ACTION_ERROR_MESSAGE);
      },
    });
  }
}
