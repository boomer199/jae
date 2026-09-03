/** Contact detail — one networking contact: editable fields + status, a touchpoint timeline
 * (log interaction / add reminder / mark reminder done), and a cost-gated outreach-draft panel
 * that fills the editable subject/body for local tweaking + copy. Route: /contacts/:id. */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ContactsService } from '../api/services/contacts.service';
import { ContactDetail } from '../api/models/contact-detail';
import { ContactInteraction } from '../api/models/contact-interaction';
import { ContactInteractionCreate } from '../api/models/contact-interaction-create';
import { ContactUpdate } from '../api/models/contact-update';
import { ButtonComponent } from '../ui/button/button.component';
import { TextAreaComponent } from '../ui/text-area/text-area.component';
import { SkeletonComponent } from '../ui/skeleton/skeleton.component';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';
import { TagComponent } from '../ui/tag/tag.component';
import { ContactOutreachPanelComponent } from './contact-outreach-panel.component';

const STATUSES = ['to_reach_out', 'reached_out', 'in_conversation', 'referred', 'closed'] as const;
const LOG_KINDS = ['note', 'reached_out', 'replied', 'call', 'meeting', 'referral_asked', 'referral_received'] as const;
const COPY_RESET_MS = 2000;

function label(value: string | undefined): string {
  return (value ?? '').replace(/_/g, ' ');
}

@Component({
  selector: 'jae-contact-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ButtonComponent, TextAreaComponent, SkeletonComponent, EmptyStateComponent, TagComponent, ContactOutreachPanelComponent],
  templateUrl: './contact-detail.component.html',
})
export class ContactDetailComponent implements OnDestroy {
  private readonly api = inject(ContactsService);
  private readonly route = inject(ActivatedRoute);

  readonly statuses = STATUSES;
  readonly logKinds = LOG_KINDS;

  readonly contact = signal<ContactDetail | null>(null);
  readonly loading = signal(true);
  readonly notFound = signal(false);

  // Log a touchpoint
  readonly newLogKind = signal<string>('note');
  readonly newLogBody = signal('');
  readonly loggingBusy = signal(false);

  // Add a reminder
  readonly newReminderBody = signal('');
  readonly newReminderDue = signal('');
  readonly reminderBusy = signal(false);

  // Editable draft (local only — draft_subject/draft_body are dump-only server-side, set by the
  // AI run and never persisted via PATCH; these signals exist so the user can tweak text before
  // copying it out).
  readonly draftSubject = signal('');
  readonly draftBody = signal('');
  readonly copied = signal(false);

  readonly interactions = computed<ContactInteraction[]>(() => this.contact()?.interactions ?? []);

  /** Bound to the outreach panel's `[contactId]` input, so kept protected (template-visible)
   * rather than private. */
  protected contactId = 0;
  private copyTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    const id = Number(this.route.snapshot.paramMap.get('id'));
    if (!id) {
      this.loading.set(false);
      this.notFound.set(true);
      return;
    }
    this.contactId = id;
    this.reload();
  }

  ngOnDestroy(): void {
    clearTimeout(this.copyTimer);
  }

  labelOf(value: string | undefined): string {
    return label(value);
  }

  formatDate(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString() : '—';
  }

  /** Bound to the outreach panel's `(drafted)` output, so kept protected (template-visible)
   * rather than private. */
  protected reload(): void {
    this.api.getContact({ contact_id: this.contactId }).subscribe({
      next: (c) => {
        this.contact.set(c);
        this.draftSubject.set(c.draft_subject ?? '');
        this.draftBody.set(c.draft_body ?? '');
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.notFound.set(true);
      },
    });
  }

  onStatusChange(value: string): void {
    this.api
      .updateContact({ contact_id: this.contactId, body: { status: value as ContactUpdate['status'] } })
      .subscribe((updated) => this.contact.update((c) => (c ? { ...c, status: updated.status } : c)));
  }

  onLogKind(value: string): void {
    this.newLogKind.set(value);
  }

  logTouchpoint(): void {
    this.loggingBusy.set(true);
    this.api
      .addContactInteraction({
        contact_id: this.contactId,
        body: { kind: this.newLogKind() as ContactInteractionCreate['kind'], body: this.newLogBody().trim() },
      })
      .subscribe({
        next: () => {
          this.newLogBody.set('');
          this.loggingBusy.set(false);
          this.reload();
        },
        error: () => this.loggingBusy.set(false),
      });
  }

  addReminder(): void {
    const due = this.newReminderDue();
    if (!due) return;
    this.reminderBusy.set(true);
    this.api
      .addContactInteraction({
        contact_id: this.contactId,
        body: { kind: 'reminder', body: this.newReminderBody().trim(), due_at: new Date(due).toISOString() },
      })
      .subscribe({
        next: () => {
          this.newReminderBody.set('');
          this.newReminderDue.set('');
          this.reminderBusy.set(false);
          this.reload();
        },
        error: () => this.reminderBusy.set(false),
      });
  }

  async markReminderDone(interaction: ContactInteraction): Promise<void> {
    if (interaction.id == null) return;
    await firstValueFrom(
      this.api.updateContactInteraction({
        contact_id: this.contactId,
        interaction_id: interaction.id,
        body: { status: 'done' },
      }),
    );
    this.reload();
  }

  async deleteInteraction(interaction: ContactInteraction): Promise<void> {
    if (interaction.id == null) return;
    await firstValueFrom(
      this.api.deleteContactInteraction({ contact_id: this.contactId, interaction_id: interaction.id }),
    );
    this.reload();
  }

  /** Copies the (possibly locally-edited) subject + body — there is no persist-draft endpoint,
   * so copy-to-clipboard is the terminal action for a generated draft (mirrors MaterialsPanel's
   * copyAnswer). */
  copyDraft(): void {
    const text = `${this.draftSubject()}\n\n${this.draftBody()}`;
    navigator.clipboard?.writeText(text).then(
      () => {
        this.copied.set(true);
        clearTimeout(this.copyTimer);
        this.copyTimer = setTimeout(() => this.copied.set(false), COPY_RESET_MS);
      },
      () => {
        // Clipboard access can be denied by the browser; the draft text is still visible and
        // selectable in the fields, so this is a silent no-op rather than a hard error.
      },
    );
  }
}
