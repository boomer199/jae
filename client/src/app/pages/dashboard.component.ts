/**
 * Dashboard page — post-login landing route; currently an empty-state
 * placeholder pending Phase 2 job-tracking features.
 */
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { EmptyStateComponent } from '../ui/empty-state/empty-state.component';

@Component({
  selector: 'jae-dashboard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [EmptyStateComponent],
  templateUrl: './dashboard.component.html',
})
export class DashboardComponent {}
