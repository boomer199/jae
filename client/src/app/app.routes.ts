import { Routes } from '@angular/router';
import { DashboardComponent } from './pages/dashboard.component';
import { PlaceholderPageComponent } from './pages/placeholder-page.component';

const placeholder = (title: string, phase: string, description: string) => ({
  component: PlaceholderPageComponent,
  data: { title, phase, description },
});

export const routes: Routes = [
  { path: '', pathMatch: 'full' as const, redirectTo: 'dashboard' },
  { path: 'dashboard', component: DashboardComponent },
  {
    path: 'inbox',
    ...placeholder('Job Inbox', 'Phase 4', 'Keyboard-first triage of newly discovered jobs.'),
  },
  {
    path: 'sources',
    ...placeholder('Data Sources', 'Phase 2', 'Per-source health, yields, and run triggers.'),
  },
  {
    path: 'pipeline',
    ...placeholder('Pipeline', 'Phase 4', 'Kanban and list views of your applications.'),
  },
  {
    path: 'follow-ups',
    ...placeholder('Follow-ups', 'Phase 4', 'Rule-seeded and manual follow-ups, batch drafting.'),
  },
  {
    path: 'materials',
    ...placeholder('Materials', 'Phase 7', 'Tailored resumes, cover letters, and Q&A drafts.'),
  },
  {
    path: 'network',
    ...placeholder('Network', 'Phase 8', 'Your imported connections, matched to companies.'),
  },
  {
    path: 'insights',
    ...placeholder('Insights', 'Phase 9', 'Feedback themes, calibration, and funnel stats.'),
  },
  {
    path: 'settings',
    ...placeholder('Settings', 'Phase 1', 'API key, profile facts, writing samples, stages.'),
  },
  { path: '**', redirectTo: 'dashboard' },
];
