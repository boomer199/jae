/**
 * Top-level route table for JAE — public auth/onboarding pages plus the
 * authenticated shell (dashboard, settings sections) behind authGuard.
 */

import { Routes } from '@angular/router';
import { ShellComponent } from './shell/shell.component';
import { DashboardComponent } from './pages/dashboard.component';
import { PlaceholderPageComponent } from './pages/placeholder-page.component';
import { LoginComponent } from './auth/login.component';
import { RegisterComponent } from './auth/register.component';
import { ForgotPasswordComponent } from './auth/forgot-password.component';
import { ResetPasswordComponent } from './auth/reset-password.component';
import { VerifyEmailComponent } from './auth/verify-email.component';
import { OauthCallbackComponent } from './auth/oauth-callback.component';
import { HomeComponent } from './pages/home/home.component';
import { WelcomeComponent } from './pages/welcome.component';
import { SettingsComponent } from './pages/settings/settings.component';
import { ProfileSectionComponent } from './pages/settings/sections/profile.component';
import { AnthropicSectionComponent } from './pages/settings/sections/anthropic.component';
import { ResumeSectionComponent } from './pages/settings/sections/resume.component';
import { WritingSamplesSectionComponent } from './pages/settings/sections/writing-samples.component';
import { MaterialsSectionComponent } from './pages/settings/sections/materials.component';
import { RoleTypesSectionComponent } from './pages/settings/sections/role-types.component';
import { StagesTagsSectionComponent } from './pages/settings/sections/stages-tags.component';
import { ScoringSettingsComponent } from './pages/scoring-settings/scoring-settings.component';
import { FollowUpRulesSectionComponent } from './pages/settings/sections/followup-rules.component';
import { AutomationSectionComponent } from './pages/settings/sections/automation.component';
import { NotificationsSectionComponent } from './pages/settings/sections/notifications.component';
import { EmailIntakeSectionComponent } from './pages/settings/sections/email-intake.component';
import { SourcesComponent } from './pages/sources/sources.component';
import { InboxComponent } from './pages/inbox.component';
import { FavoritesComponent } from './pages/favorites/favorites.component';
import { JobDetailComponent } from './pages/job-detail/job-detail.component';
import { PipelineComponent } from './pages/pipeline/pipeline.component';
import { ApplicationDetailComponent } from './pages/application-detail/application-detail.component';
import { FollowUpsComponent } from './pages/followups/followups.component';
import { EmailsComponent } from './pages/emails/emails.component';
import { InsightsComponent } from './pages/insights/insights.component';
import { AdminComponent } from './pages/admin/admin.component';
import { authGuard } from './auth/auth.guard';
import { adminGuard } from './auth/admin.guard';
import { publicHomeGuard } from './auth/public-home.guard';

const placeholder = (title: string, phase: string, description: string) => ({
  component: PlaceholderPageComponent,
  data: { title, phase, description },
});

export const routes: Routes = [
  { path: 'login', component: LoginComponent },
  { path: 'register', component: RegisterComponent },
  { path: 'forgot-password', component: ForgotPasswordComponent },
  { path: 'reset-password', component: ResetPasswordComponent },
  { path: 'verify-email', component: VerifyEmailComponent },
  { path: 'auth/callback', component: OauthCallbackComponent },
  { path: 'welcome', component: WelcomeComponent },
  { path: '', component: HomeComponent, canMatch: [publicHomeGuard] },
  {
    path: '',
    component: ShellComponent,
    canActivate: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'dashboard', component: DashboardComponent },
      { path: 'inbox', component: InboxComponent },
      { path: 'favorites', component: FavoritesComponent },
      { path: 'jobs/:id', component: JobDetailComponent },
      { path: 'sources', component: SourcesComponent },
      { path: 'pipeline', component: PipelineComponent },
      { path: 'applications/:id', component: ApplicationDetailComponent },
      { path: 'follow-ups', component: FollowUpsComponent },
      { path: 'emails', component: EmailsComponent },
      { path: 'materials', ...placeholder('Materials', 'Phase 7', 'Tailored resumes, cover letters, and Q&A drafts.') },
      { path: 'insights', component: InsightsComponent },
      { path: 'admin', component: AdminComponent, canActivate: [adminGuard] },
      {
        path: 'settings',
        component: SettingsComponent,
        children: [
          { path: '', pathMatch: 'full', redirectTo: 'profile' },
          { path: 'profile', component: ProfileSectionComponent },
          { path: 'anthropic', component: AnthropicSectionComponent },
          { path: 'writing-samples', component: WritingSamplesSectionComponent },
          { path: 'resume', component: ResumeSectionComponent },
          { path: 'materials', component: MaterialsSectionComponent },
          { path: 'role-types', component: RoleTypesSectionComponent },
          { path: 'stages-tags', component: StagesTagsSectionComponent },
          { path: 'scoring', component: ScoringSettingsComponent },
          { path: 'followup-rules', component: FollowUpRulesSectionComponent },
          { path: 'automation', component: AutomationSectionComponent },
          { path: 'notifications', component: NotificationsSectionComponent },
          { path: 'email-intake', component: EmailIntakeSectionComponent },
        ],
      },
    ],
  },
  { path: '**', redirectTo: '' },
];
