/**
 * In-progress display for a live discovery run — stage label, done/total
 * counts, and a bar; rendered by SourcesComponent while polling getRunProgress.
 */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { RunProgress } from '../../api/models/run-progress';

const STAGE_LABEL: Record<string, string> = {
  starting: 'Starting…',
  fetching: 'Fetching sources…',
  normalizing: 'Normalizing & deduping…',
  enriching: 'Enriching descriptions…',
  persisting: 'Saving results…',
};

@Component({
  selector: 'jae-run-progress',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './run-progress.component.html',
  host: { class: 'block rounded-card border border-line bg-surface p-4' },
})
export class RunProgressComponent {
  readonly progress = input.required<RunProgress>();

  protected readonly stageLabel = computed(
    () => STAGE_LABEL[this.progress().stage ?? ''] ?? this.progress().stage ?? 'Working…',
  );

  protected readonly pct = computed(() => {
    const p = this.progress();
    const total = p.total ?? 0;
    if (total <= 0) return p.status === 'running' ? 8 : 0;
    return Math.min(100, Math.round(((p.done ?? 0) / total) * 100));
  });

  protected readonly statusTone = computed(() => {
    switch (this.progress().status) {
      case 'done':
        return 'text-ok';
      case 'error':
        return 'text-danger';
      default:
        return 'text-accent-text';
    }
  });
}
