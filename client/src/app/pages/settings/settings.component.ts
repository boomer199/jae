/**
 * Settings shell — renders the section-rail nav (Profile, Anthropic, Writing
 * samples, Resume, Role types, Stages & tags) with a routed outlet for each.
 */
import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

interface SettingsSection {
  label: string;
  path: string;
}

const SECTIONS: SettingsSection[] = [
  { label: 'Profile & facts', path: 'profile' },
  { label: 'Anthropic', path: 'anthropic' },
  { label: 'Writing samples', path: 'writing-samples' },
  { label: 'Resume', path: 'resume' },
  { label: 'Application materials', path: 'materials' },
  { label: 'Role types', path: 'role-types' },
  { label: 'Stages & tags', path: 'stages-tags' },
  { label: 'Scoring', path: 'scoring' },
  { label: 'Follow-up rules', path: 'followup-rules' },
  { label: 'Automation', path: 'automation' },
  { label: 'Notifications', path: 'notifications' },
  { label: 'Email intake', path: 'email-intake' },
  { label: 'Request a company', path: 'request-company' },
];

@Component({
  selector: 'jae-settings',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, RouterLinkActive, RouterOutlet],
  templateUrl: './settings.component.html',
})
export class SettingsComponent {
  protected readonly sections = SECTIONS;
}
