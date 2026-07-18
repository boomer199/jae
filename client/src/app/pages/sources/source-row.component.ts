/**
 * One data-source line within a tier group — health dot, key, method badge,
 * and fetched/new/dupes/errors yield columns from the source's latest run.
 */
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { Source } from '../../api/models/source';
import { SourceLatest } from '../../api/models/source-latest';
import { TagComponent } from '../../ui/tag/tag.component';

const DAY_MS = 24 * 60 * 60 * 1000;

@Component({
  selector: 'jae-source-row',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TagComponent],
  templateUrl: './source-row.component.html',
  host: {
    class:
      'grid grid-cols-[auto_1fr_repeat(4,3.5rem)_8rem] items-center gap-3 border-b ' +
      'border-line px-3 py-2.5 last:border-b-0',
  },
})
export class SourceRowComponent {
  readonly source = input.required<Source>();

  protected readonly latest = computed<SourceLatest>(() => (this.source().latest ?? {}) as SourceLatest);

  protected readonly dotClass = computed(() => {
    switch (this.source().last_status) {
      case 'ok':
        return 'bg-ok';
      case 'partial':
        return 'bg-warn';
      case 'error':
        return 'bg-danger';
      default:
        return 'bg-muted';
    }
  });

  protected readonly statusLabel = computed(() => {
    const status = this.source().last_status;
    if (!status) return 'Never run';
    return status[0].toUpperCase() + status.slice(1);
  });

  protected readonly isStale = computed(() => {
    const lastRunAt = this.source().last_run_at;
    if (!lastRunAt) return true;
    return Date.now() - new Date(lastRunAt).getTime() > DAY_MS;
  });

  protected readonly lastRunLabel = computed(() => {
    const lastRunAt = this.source().last_run_at;
    return lastRunAt ? new Date(lastRunAt).toLocaleString() : 'Never run';
  });
}
