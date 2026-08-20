/** Public marketing landing for JAE — the logged-out front door: hero, feature grid, and CTAs
 * routing to /register and /login. Static, standalone, within the light/minimal token system. */
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

interface Feature {
  readonly label: string;
  readonly title: string;
  readonly body: string;
}

@Component({
  selector: 'jae-home',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  templateUrl: './home.component.html',
})
export class HomeComponent {
  /** The search, as JAE runs it — a truthful sequence used as the hero's signature strip. */
  protected readonly pipeline = ['Discover', 'Score', 'Track', 'Draft', 'Follow up'];

  protected readonly features: readonly Feature[] = [
    {
      label: 'Discover',
      title: 'Roles across hiring systems',
      body: 'JAE crawls company career sites and applicant-tracking systems on a schedule, so new openings surface without you searching each one by hand.',
    },
    {
      label: 'Score',
      title: 'A free pass, then optional AI',
      body: 'Every role gets a free, deterministic score against your criteria. Add an AI pass for a closer read — always shown with its cost, never charged without your say-so.',
    },
    {
      label: 'Track',
      title: 'A tags pipeline, not rigid stages',
      body: 'Move applications through flexible tags that fit how you actually work, from first sighting to offer, all on one board.',
    },
    {
      label: 'Draft',
      title: 'Materials in your own words',
      body: 'Draft resumes, cover letters, and application answers grounded in your real writing samples — so they sound like you and stay truthful.',
    },
    {
      label: 'Watch',
      title: 'Favorite companies, watched',
      body: 'Star the companies you care about and keep an eye on their openings as they appear.',
    },
    {
      label: 'Inbox',
      title: 'A dedicated inbox for the search',
      body: 'Point a dedicated email address at your job search and read replies and follow-ups right inside JAE.',
    },
  ];
}
