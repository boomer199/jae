/**
 * First-visit tour — a lightweight, skippable one-screen intro to JAE's main areas, shown
 * once after setup and then suppressed via a localStorage flag. Mounted in the app shell.
 */
import { ChangeDetectionStrategy, Component, signal } from '@angular/core';
import { ButtonComponent } from '../ui/button/button.component';

const TOUR_SEEN_KEY = 'jae_tour_seen';

export interface TourStop {
  area: string;
  blurb: string;
}

const STOPS: TourStop[] = [
  { area: 'Inbox', blurb: 'Freshly discovered jobs, scored against your resume and target roles.' },
  { area: 'Pipeline', blurb: 'Track every application by stage, from applied through offer.' },
  { area: 'Materials', blurb: 'Generate tailored résumés and cover letters grounded in your voice.' },
  { area: 'Settings', blurb: 'Tune scoring, add sources, and manage your profile and API key.' },
];

@Component({
  selector: 'jae-tour',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ButtonComponent],
  templateUrl: './tour.component.html',
})
export class TourComponent {
  readonly stops = STOPS;
  readonly visible = signal(this.shouldShow());

  private shouldShow(): boolean {
    try {
      return localStorage.getItem(TOUR_SEEN_KEY) === null;
    } catch {
      return false;
    }
  }

  dismiss(): void {
    try {
      localStorage.setItem(TOUR_SEEN_KEY, '1');
    } catch {
      /* localStorage unavailable — just hide for this session */
    }
    this.visible.set(false);
  }
}
