/**
 * Settings shell — renders a grouped section-rail nav (Profile, Resume, Writing
 * samples, Scoring, Pipeline, AI & alerts…) with a routed outlet for each section.
 */
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

interface SettingsLink {
  label: string;
  path: string;
}

interface SettingsGroup {
  heading: string;
  links: SettingsLink[];
}

const GROUPS: SettingsGroup[] = [
  {
    heading: 'You',
    links: [
      { label: 'Candidate Profile', path: 'resume' },
      { label: 'Writing samples', path: 'writing-samples' },
      { label: 'Application materials', path: 'materials' },
    ],
  },
  {
    heading: 'Scoring & roles',
    links: [
      { label: 'Role types', path: 'role-types' },
      { label: 'Scoring', path: 'scoring' },
    ],
  },
  {
    heading: 'Pipeline',
    links: [
      { label: 'Stages & tags', path: 'stages-tags' },
      { label: 'Follow-up rules', path: 'followup-rules' },
      { label: 'Automation', path: 'automation' },
    ],
  },
  {
    heading: 'AI & alerts',
    links: [
      { label: 'AI provider', path: 'anthropic' },
      { label: 'Notifications', path: 'notifications' },
      { label: 'Email intake', path: 'email-intake' },
    ],
  },
  {
    heading: 'Job catalog',
    links: [{ label: 'Request a company', path: 'request-company' }],
  },
  {
    heading: 'Account',
    links: [{ label: 'Account', path: 'account' }],
  },
];

@Component({
  selector: 'jae-settings',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, RouterLinkActive, RouterOutlet],
  templateUrl: './settings.component.html',
})
export class SettingsComponent {
  protected readonly groups = GROUPS;
}
