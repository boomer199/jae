/**
 * Settings > Request a company section — a simple form to ask that a company be added to the
 * global catalog (company name + optional careers URL), plus a list of the user's past requests
 * with review status. Admins map each request to a real data source in the Admin panel.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { SourceSuggestionsService } from '../../../api/services/source-suggestions.service';
import { SourceSuggestion } from '../../../api/models/source-suggestion';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { ButtonComponent } from '../../../ui/button/button.component';

const STATUS_BADGE_BASE =
  'rounded-control px-2 py-0.5 font-mono text-[0.7rem] font-medium uppercase tracking-[0.1em]';
const STATUS_BADGE_TONE: Record<string, string> = {
  pending: 'bg-raised text-muted',
  approved: 'bg-accent-soft text-accent-text',
  rejected: 'bg-danger/10 text-danger',
};

@Component({
  selector: 'jae-settings-request-company',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent],
  templateUrl: './request-company.component.html',
})
export class RequestCompanySectionComponent {
  private readonly api = inject(SourceSuggestionsService);

  readonly companyName = signal('');
  readonly careersUrl = signal('');
  readonly submitting = signal(false);
  readonly submitError = signal<string | null>(null);
  readonly submitSuccess = signal(false);
  readonly canSubmit = computed(() => this.companyName().trim().length > 0 && !this.submitting());

  readonly requests = signal<SourceSuggestion[]>([]);
  readonly loading = signal(true);

  constructor() {
    this.loadRequests();
  }

  submit(): void {
    const company = this.companyName().trim();
    if (!company || this.submitting()) return;
    this.submitting.set(true);
    this.submitError.set(null);
    this.submitSuccess.set(false);
    this.api
      .createSourceSuggestion({
        body: { company_name: company, careers_url: this.careersUrl().trim() || undefined },
      })
      .subscribe({
        next: (created) => {
          this.requests.update((list) => [created, ...list]);
          this.companyName.set('');
          this.careersUrl.set('');
          this.submitSuccess.set(true);
          this.submitting.set(false);
        },
        error: (err: HttpErrorResponse) => {
          this.submitError.set(this.errorMessage(err));
          this.submitting.set(false);
        },
      });
  }

  statusBadgeClass(status: string | undefined): string {
    return `${STATUS_BADGE_BASE} ${STATUS_BADGE_TONE[status ?? ''] ?? 'bg-raised text-muted'}`;
  }

  formatStatus(status: string | undefined): string {
    return status ? status[0].toUpperCase() + status.slice(1) : 'Unknown';
  }

  private errorMessage(err: HttpErrorResponse): string {
    if (err.status === 409) return 'You already have a pending request for that company.';
    return 'Could not submit the request.';
  }

  private loadRequests(): void {
    this.loading.set(true);
    this.api.listMySourceSuggestions().subscribe({
      next: (list) => {
        this.requests.set(list);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }
}
