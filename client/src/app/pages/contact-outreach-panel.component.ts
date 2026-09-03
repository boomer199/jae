/** Contact outreach panel — a cost-gated AI draft action (warm intro / referral ask) via the
 * estimate→confirm→run→poll pattern (mirrors MaterialsPanel). On completion it emits the fresh
 * draft so the detail page reloads the contact and shows the editable subject/body. */
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, input, output, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { Subscription, switchMap, timer } from 'rxjs';
import { ContactsService } from '../api/services/contacts.service';
import { OutreachEstimate } from '../api/models/outreach-estimate';
import { OutreachRunProgress } from '../api/models/outreach-run-progress';
import { OutreachRunRequest } from '../api/models/outreach-run-request';
import { ButtonComponent } from '../ui/button/button.component';
import { CostConfirmDialogComponent } from '../ui/cost-confirm-dialog/cost-confirm-dialog.component';

const NO_KEY_MESSAGE = 'Add your Anthropic key in Settings';
const RUN_ERROR_MESSAGE = 'Could not start drafting.';
const POLL_ERROR_MESSAGE = 'Lost connection while checking draft progress.';
const GENERATION_FAILED_MESSAGE = 'Drafting failed — please try again.';
const RUN_POLL_MS = 1500;

type Intent = OutreachRunRequest['intent'];

@Component({
  selector: 'jae-contact-outreach-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, ButtonComponent, CostConfirmDialogComponent],
  templateUrl: './contact-outreach-panel.component.html',
})
export class ContactOutreachPanelComponent implements OnDestroy {
  private readonly api = inject(ContactsService);

  readonly contactId = input.required<number>();
  /** Emitted when a draft completes, so the parent reloads the contact to show it. */
  readonly drafted = output<void>();

  readonly loadingEstimate = signal(false);
  readonly showCostConfirm = signal(false);
  readonly estimate = signal<OutreachEstimate | null>(null);
  readonly starting = signal(false);
  readonly progress = signal<OutreachRunProgress | null>(null);
  readonly runError = signal<string | null>(null);
  readonly noKeyError = computed(() => this.runError() === NO_KEY_MESSAGE);
  readonly running = computed(() => this.progress()?.status === 'running');
  readonly actionsDisabled = computed(() => this.loadingEstimate() || this.starting() || this.running());

  private pendingIntent: Intent | null = null;
  private pollSub: Subscription | null = null;

  ngOnDestroy(): void {
    this.pollSub?.unsubscribe();
  }

  requestEstimate(intent: Intent): void {
    if (this.actionsDisabled()) return;
    this.runError.set(null);
    this.pendingIntent = intent;
    this.loadingEstimate.set(true);
    this.api.getOutreachEstimate({ contact_id: this.contactId() }).subscribe({
      next: (est) => {
        this.loadingEstimate.set(false);
        this.estimate.set(est);
        this.showCostConfirm.set(true);
      },
      error: () => {
        this.loadingEstimate.set(false);
        this.runError.set('Could not load the draft cost estimate.');
      },
    });
  }

  cancelRun(): void {
    this.showCostConfirm.set(false);
  }

  confirmRun(): void {
    this.showCostConfirm.set(false);
    const intent = this.pendingIntent;
    if (!intent) return;
    this.runError.set(null);
    this.starting.set(true);
    this.api.runOutreach({ contact_id: this.contactId(), body: { intent } }).subscribe({
      next: (res) => {
        this.starting.set(false);
        this.progress.set({ status: 'running', stage: 'starting' });
        this.pollRun(res.token ?? '');
      },
      error: (err: HttpErrorResponse) => {
        this.starting.set(false);
        const message = (err.error as { message?: string } | null)?.message;
        this.runError.set(message ?? (err.status === 422 ? NO_KEY_MESSAGE : RUN_ERROR_MESSAGE));
      },
    });
  }

  private pollRun(token: string): void {
    this.pollSub?.unsubscribe();
    this.pollSub = timer(0, RUN_POLL_MS)
      .pipe(switchMap(() => this.api.getOutreachRunProgress({ token })))
      .subscribe({
        next: (p) => {
          this.progress.set(p);
          if (p.status === 'done' || p.status === 'error') {
            this.pollSub?.unsubscribe();
            this.pollSub = null;
            if (p.status === 'done') {
              this.drafted.emit();
            } else {
              this.runError.set(GENERATION_FAILED_MESSAGE);
            }
          }
        },
        error: () => {
          this.pollSub?.unsubscribe();
          this.pollSub = null;
          this.progress.set(null);
          this.runError.set(POLL_ERROR_MESSAGE);
        },
      });
  }
}
