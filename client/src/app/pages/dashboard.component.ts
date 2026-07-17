import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

@Component({
  selector: 'jae-dashboard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  template: `
    <h1 class="font-serif text-3xl font-semibold">Dashboard</h1>
    <jae-empty-state
      class="mt-6 block"
      title="Your morning briefing lands here"
      message="Pipeline snapshot, follow-ups due, flagged emails, and new high-scoring
        jobs — populated as Phases 2 through 6 come online."
    />
  `,
})
export class DashboardComponent {}
