/** Sources page — suggest a new catalog source, track your own suggestions' review status, and
 * (admin-only, silently omitted on a 403) approve/reject others' pending suggestions. */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { SourceSuggestionsService } from '../../api/services/source-suggestions.service';
import { SourceSuggestion } from '../../api/models/source-suggestion';
import { TextFieldComponent } from '../../ui/text-field/text-field.component';
import { SelectComponent, SelectOption } from '../../ui/select/select.component';
import { ButtonComponent } from '../../ui/button/button.component';
import { TagComponent } from '../../ui/tag/tag.component';

const SOURCE_TYPE_OPTIONS: SelectOption[] = [
  { value: 'greenhouse', label: 'Greenhouse' },
  { value: 'lever', label: 'Lever' },
  { value: 'ashby', label: 'Ashby' },
  { value: 'workday', label: 'Workday' },
  { value: 'smartrecruiters', label: 'SmartRecruiters' },
  { value: 'gem', label: 'Gem' },
];

/** Per-ATS guidance for finding the board slug, shown for the selected source type. */
interface SlugHelp {
  pattern: string;
  example?: string;
  note?: string;
}

const SLUG_HELP: Record<string, SlugHelp> = {
  greenhouse: { pattern: 'boards.greenhouse.io/{slug}', example: 'boards.greenhouse.io/stripe → slug is stripe' },
  lever: { pattern: 'jobs.lever.co/{slug}', example: 'jobs.lever.co/stripe → slug is stripe' },
  ashby: { pattern: 'jobs.ashbyhq.com/{slug}', example: 'jobs.ashbyhq.com/ramp → slug is ramp' },
  smartrecruiters: {
    pattern: 'careers.smartrecruiters.com/{slug}',
    example: 'The company token in the URL, e.g. Square',
  },
  gem: { pattern: 'The board token in the Gem careers URL' },
  workday: {
    pattern: 'Tenant host + path (advanced)',
    note: 'Workday sources are more complex — include the full careers URL in the company/label field and an admin will configure it.',
  },
};

const STATUS_BADGE_BASE = 'rounded-control px-2 py-0.5 text-xs font-semibold';
const STATUS_BADGE_TONE: Record<string, string> = {
  pending: 'bg-warn text-bg',
  approved: 'bg-ok text-on-accent',
  rejected: 'bg-danger text-on-accent',
};

@Component({
  selector: 'jae-source-suggestions',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, SelectComponent, ButtonComponent, TagComponent],
  templateUrl: './source-suggestions.component.html',
})
export class SourceSuggestionsComponent {
  private readonly api = inject(SourceSuggestionsService);

  readonly sourceTypeOptions: SelectOption[] = SOURCE_TYPE_OPTIONS;

  // Suggest-a-source form
  readonly newSourceType = signal(SOURCE_TYPE_OPTIONS[0].value);
  readonly newKey = signal('');
  readonly newLabel = signal('');
  readonly submitting = signal(false);
  readonly submitError = signal<string | null>(null);
  readonly submitSuccess = signal(false);
  readonly canSubmit = computed(() => this.newKey().trim().length > 0 && !this.submitting());
  readonly slugHelp = computed<SlugHelp>(() => SLUG_HELP[this.newSourceType()] ?? SLUG_HELP['greenhouse']);

  // My suggestions
  readonly mySuggestions = signal<SourceSuggestion[]>([]);
  readonly mySuggestionsLoading = signal(true);

  // Admin review (pending queue) — showAdminSection stays false unless GET /pending succeeds.
  readonly pendingSuggestions = signal<SourceSuggestion[]>([]);
  readonly showAdminSection = signal(false);
  readonly adminLoading = signal(true);
  readonly reviewingId = signal<number | null>(null);

  constructor() {
    this.loadMySuggestions();
    this.loadPending();
  }

  submit(): void {
    const key = this.newKey().trim();
    if (!key || this.submitting()) return;
    this.submitting.set(true);
    this.submitError.set(null);
    this.submitSuccess.set(false);
    this.api
      .createSourceSuggestion({
        body: {
          source_type: this.newSourceType(),
          key,
          label: this.newLabel().trim() || undefined,
        },
      })
      .subscribe({
        next: (created) => {
          this.mySuggestions.update((list) => [created, ...list]);
          this.newKey.set('');
          this.newLabel.set('');
          this.submitSuccess.set(true);
          this.submitting.set(false);
        },
        error: (err: HttpErrorResponse) => {
          this.submitError.set(this.submitErrorMessage(err));
          this.submitting.set(false);
        },
      });
  }

  approve(suggestion: SourceSuggestion): void {
    const id = suggestion.id;
    if (id == null || this.reviewingId() != null) return;
    this.reviewingId.set(id);
    this.api.approveSourceSuggestion({ suggestion_id: id }).subscribe({
      next: () => {
        this.reviewingId.set(null);
        this.loadPending();
      },
      error: () => this.reviewingId.set(null),
    });
  }

  reject(suggestion: SourceSuggestion): void {
    const id = suggestion.id;
    if (id == null || this.reviewingId() != null) return;
    const promptResult = window.prompt('Optional note for the rejection (leave blank to skip):');
    if (promptResult === null) return;
    this.reviewingId.set(id);
    this.api.rejectSourceSuggestion({ suggestion_id: id, body: { note: promptResult.trim() || undefined } }).subscribe({
      next: () => {
        this.reviewingId.set(null);
        this.loadPending();
      },
      error: () => this.reviewingId.set(null),
    });
  }

  statusBadgeClass(status: string | undefined): string {
    return `${STATUS_BADGE_BASE} ${STATUS_BADGE_TONE[status ?? ''] ?? 'bg-raised text-muted'}`;
  }

  formatStatus(status: string | undefined): string {
    return status ? status[0].toUpperCase() + status.slice(1) : 'Unknown';
  }

  private submitErrorMessage(err: HttpErrorResponse): string {
    if (err.status === 409) return 'Already in the catalog or suggested.';
    if (err.status === 422) return 'Unknown source type.';
    return 'Could not submit the suggestion.';
  }

  private loadMySuggestions(): void {
    this.mySuggestionsLoading.set(true);
    this.api.listMySourceSuggestions().subscribe({
      next: (list) => {
        this.mySuggestions.set(list);
        this.mySuggestionsLoading.set(false);
      },
      error: () => this.mySuggestionsLoading.set(false),
    });
  }

  private loadPending(): void {
    this.adminLoading.set(true);
    this.api.listPendingSourceSuggestions().subscribe({
      next: (list) => {
        this.pendingSuggestions.set(list);
        this.showAdminSection.set(true);
        this.adminLoading.set(false);
      },
      error: () => {
        // Non-admin (403) or any other failure: quietly omit the admin section, no error banner.
        this.showAdminSection.set(false);
        this.adminLoading.set(false);
      },
    });
  }
}
