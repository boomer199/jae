/**
 * First-run setup wizard — a guided six-step flow (resume, about you, writing samples,
 * target roles, scoring preset, API key) that seeds a new user's profile/settings and explains
 * why JAE needs each piece, then hands off to the dashboard where the light tour takes over.
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AuthStore } from '../auth/auth.service';
import { MaterialsService } from '../api/services/materials.service';
import { ScoringService } from '../api/services/scoring.service';
import { SettingsConfigService } from '../api/services/settings-config.service';
import { SettingsCoreService } from '../api/services/settings-core.service';
import { ScoringPreset } from '../api/models/scoring-preset';
import { TextFieldComponent } from '../ui/text-field/text-field.component';
import { TextAreaComponent } from '../ui/text-area/text-area.component';
import { SelectComponent, SelectOption } from '../ui/select/select.component';
import { ButtonComponent } from '../ui/button/button.component';

export interface RoleSuggestion {
  key: string;
  label: string;
}

type StepKey = 'resume' | 'about' | 'letters' | 'roles' | 'scoring' | 'key';

interface StepMeta {
  key: StepKey;
  label: string;
  required: boolean;
}

const STEPS: StepMeta[] = [
  { key: 'resume', label: 'Résumé', required: true },
  { key: 'about', label: 'About you', required: false },
  { key: 'letters', label: 'Writing samples', required: false },
  { key: 'roles', label: 'Target roles', required: true },
  { key: 'scoring', label: 'Scoring', required: false },
  { key: 'key', label: 'API key', required: false },
];

// Common targets a new user can pick with one tap. Each becomes a RoleType (key + display_name)
// that JAE hunts for in discovery and scores every posting against (the role_match dimension +
// the AI prompt). Users can still add their own below.
const SUGGESTIONS: RoleSuggestion[] = [
  { key: 'swe_intern', label: 'Software Engineer — Internship' },
  { key: 'swe_newgrad', label: 'Software Engineer — New Grad' },
  { key: 'software_engineer', label: 'Software Engineer' },
  { key: 'frontend_engineer', label: 'Frontend Engineer' },
  { key: 'backend_engineer', label: 'Backend Engineer' },
  { key: 'fullstack_engineer', label: 'Full-Stack Engineer' },
  { key: 'ml_engineer', label: 'Machine Learning Engineer' },
  { key: 'data_scientist', label: 'Data Scientist' },
  { key: 'data_engineer', label: 'Data Engineer' },
  { key: 'data_analyst', label: 'Data Analyst' },
  { key: 'devops_sre', label: 'DevOps / SRE' },
  { key: 'mobile_engineer', label: 'Mobile Engineer' },
  { key: 'product_manager', label: 'Product Manager' },
  { key: 'security_engineer', label: 'Security Engineer' },
];

const DEGREE_OPTIONS: SelectOption[] = [
  { value: '', label: 'Select…' },
  { value: 'associate', label: "Associate's" },
  { value: 'bachelor', label: "Bachelor's" },
  { value: 'master', label: "Master's" },
  { value: 'phd', label: 'PhD' },
  { value: 'bootcamp', label: 'Bootcamp / self-taught' },
  { value: 'other', label: 'Other' },
];

const EXPERIENCE_OPTIONS: SelectOption[] = [
  { value: '', label: 'Select…' },
  { value: 'student', label: 'Student / seeking internship' },
  { value: 'new_grad', label: 'New grad (0–1 yr)' },
  { value: 'early', label: 'Early career (1–3 yr)' },
  { value: 'mid', label: 'Mid-level (3–6 yr)' },
  { value: 'senior', label: 'Senior (6+ yr)' },
];

const slugify = (label: string): string =>
  label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');

const asRecord = (value: unknown): Record<string, unknown> =>
  value != null && typeof value === 'object' ? (value as Record<string, unknown>) : {};

const toStr = (value: unknown): string => (typeof value === 'string' ? value : '');

@Component({
  selector: 'jae-welcome',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, TextAreaComponent, SelectComponent, ButtonComponent],
  templateUrl: './welcome.component.html',
})
export class WelcomeComponent {
  private readonly auth = inject(AuthStore);
  private readonly materialsApi = inject(MaterialsService);
  private readonly scoringApi = inject(ScoringService);
  private readonly configApi = inject(SettingsConfigService);
  private readonly coreApi = inject(SettingsCoreService);
  private readonly router = inject(Router);

  readonly steps = STEPS;
  readonly suggestions = SUGGESTIONS;
  readonly degreeOptions = DEGREE_OPTIONS;
  readonly experienceOptions = EXPERIENCE_OPTIONS;

  readonly step = signal<StepKey>('resume');
  readonly stepIndex = computed(() => STEPS.findIndex((s) => s.key === this.step()));

  // Preserved as-is on every profile save so a partial write never clears the other columns.
  private facts = '';
  private structuredProfile: Record<string, unknown> = {};

  // Step 1 — resume
  readonly resumeText = signal('');
  readonly resumeMode = signal<'paste' | 'upload'>('paste');
  readonly uploading = signal(false);
  readonly uploadError = signal('');
  readonly uploadedFilename = signal('');
  readonly savingResume = signal(false);

  // Step 2 — about you
  readonly university = signal('');
  readonly experienceLevel = signal('');
  readonly gradYear = signal('');
  readonly degreeLevel = signal('');
  // The Candidate Profile "Extra info" (facts) field, seeded here so it carries into Settings.
  readonly extraInfo = signal('');
  readonly savingAbout = signal(false);

  // Step 3 — cover letters
  readonly coverLettersText = signal('');
  readonly savingLetters = signal(false);
  readonly lettersSaved = signal(0);

  // Step 4 — roles
  readonly selected = signal<Set<string>>(new Set());
  readonly customLabel = signal('');
  readonly savingRoles = signal(false);
  readonly rolesError = signal('');

  // Step 5 — scoring preset (mirrors Settings → Scoring; a one-tap starting point)
  readonly presets = signal<ScoringPreset[]>([]);
  readonly selectedPreset = signal('balanced');
  readonly savingScoring = signal(false);

  // Step 5 — API key
  readonly apiKey = signal('');
  readonly validating = signal(false);
  readonly savingKey = signal(false);
  readonly validation = signal<{ ok: boolean; error: string | null } | null>(null);

  constructor() {
    this.scoringApi.listScoringPresets().subscribe((presets) => this.presets.set(presets));
    this.coreApi.getProfile().subscribe((profile) => {
      this.facts = profile.facts ?? '';
      this.structuredProfile = asRecord(profile.structured_profile);
      this.resumeText.set(profile.resume_text ?? '');
      this.extraInfo.set(this.facts);
      const identity = asRecord(this.structuredProfile['identity']);
      this.university.set(toStr(identity['university']));
      this.degreeLevel.set(toStr(identity['degree']));
      this.gradYear.set(toStr(identity['graduation_date']));
      this.experienceLevel.set(toStr(identity['experience_level']));
    });
  }

  goTo(step: StepKey): void {
    this.step.set(step);
  }

  // ----- Step 1: resume -------------------------------------------------------------------
  async onFileSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.uploadError.set('');
    this.uploading.set(true);
    try {
      const result = await firstValueFrom(this.materialsApi.importResume({ body: { file } }));
      this.resumeText.set(result.text ?? '');
      this.uploadedFilename.set(result.filename ?? file.name);
      this.resumeMode.set('paste');
      // A .docx doubles as the base résumé the Application Materials tab uses to ground tailored
      // drafts — store it too, best-effort, so that Settings tab is seeded from the same upload.
      if (file.name.toLowerCase().endsWith('.docx')) {
        this.materialsApi.uploadResume({ body: { file } }).subscribe({ error: () => undefined });
      }
    } catch {
      this.uploadError.set('Could not read that file. Upload a .docx or PDF, or paste the text.');
    } finally {
      this.uploading.set(false);
      input.value = '';
    }
  }

  private saveProfile(structured: Record<string, unknown>): Promise<unknown> {
    return firstValueFrom(
      this.coreApi.putProfile({
        body: {
          facts: this.extraInfo(),
          resume_text: this.resumeText(),
          structured_profile: structured,
        },
      }),
    );
  }

  async continueFromResume(): Promise<void> {
    if (!this.resumeText().trim()) return;
    this.savingResume.set(true);
    try {
      await this.saveProfile(this.structuredProfile);
      this.step.set('about');
    } finally {
      this.savingResume.set(false);
    }
  }

  // ----- Step 2: about you ----------------------------------------------------------------
  async continueFromAbout(): Promise<void> {
    this.savingAbout.set(true);
    try {
      const identity = {
        ...asRecord(this.structuredProfile['identity']),
        university: this.university().trim(),
        degree: this.degreeLevel(),
        graduation_date: this.gradYear().trim(),
        experience_level: this.experienceLevel(),
      };
      this.structuredProfile = { ...this.structuredProfile, identity };
      await this.saveProfile(this.structuredProfile);
      this.step.set('letters');
    } finally {
      this.savingAbout.set(false);
    }
  }

  // ----- Step 3: cover letters ------------------------------------------------------------
  async continueFromLetters(): Promise<void> {
    const text = this.coverLettersText().trim();
    this.savingLetters.set(true);
    try {
      if (text) {
        const created = await firstValueFrom(this.configApi.importCoverLetters({ body: { text } }));
        this.lettersSaved.set(created.length);
      }
      this.step.set('roles');
    } finally {
      this.savingLetters.set(false);
    }
  }

  // ----- Step 4: roles --------------------------------------------------------------------
  isSelected(key: string): boolean {
    return this.selected().has(key);
  }

  toggle(key: string): void {
    const next = new Set(this.selected());
    if (next.has(key)) next.delete(key);
    else next.add(key);
    this.selected.set(next);
  }

  async continueFromRoles(): Promise<void> {
    this.rolesError.set('');
    const chosen: RoleSuggestion[] = this.suggestions.filter((s) => this.isSelected(s.key));
    const custom = this.customLabel().trim();
    if (custom) chosen.push({ key: slugify(custom), label: custom });
    if (chosen.length === 0) {
      this.rolesError.set('Pick at least one role type to continue.');
      return;
    }
    this.savingRoles.set(true);
    try {
      for (const role of chosen) {
        try {
          await firstValueFrom(
            this.configApi.createRoleType({ body: { key: role.key, display_name: role.label } }),
          );
        } catch (err) {
          // A 409 means the user already has this role type (e.g. they revisited setup) — that's
          // the desired end state, so treat it as success. Anything else is a real failure.
          if ((err as { status?: number } | null)?.status !== 409) throw err;
        }
      }
      await this.auth.loadMe();
      this.step.set('scoring');
    } catch {
      this.rolesError.set('Could not save your roles. Try again.');
    } finally {
      this.savingRoles.set(false);
    }
  }

  // ----- Step 5: scoring preset -----------------------------------------------------------
  presetDescription(): string {
    return this.presets().find((p) => p.key === this.selectedPreset())?.description ?? '';
  }

  async continueFromScoring(): Promise<void> {
    this.savingScoring.set(true);
    try {
      await firstValueFrom(
        this.scoringApi.applyScoringPreset({ body: { preset: this.selectedPreset() } }),
      );
      this.step.set('key');
    } finally {
      this.savingScoring.set(false);
    }
  }

  // ----- Step 6: API key ------------------------------------------------------------------
  async validateKey(): Promise<void> {
    const key = this.apiKey().trim();
    if (!key) return;
    this.validating.set(true);
    this.validation.set(null);
    try {
      await firstValueFrom(this.coreApi.putApiKey({ body: { key } }));
      const result = await firstValueFrom(this.coreApi.validateApiKey());
      this.validation.set({ ok: !!result.ok, error: result.error ?? null });
    } catch {
      this.validation.set({ ok: false, error: 'Could not validate the key.' });
    } finally {
      this.validating.set(false);
    }
  }

  async finish(): Promise<void> {
    const key = this.apiKey().trim();
    if (key && !this.validation()) {
      this.savingKey.set(true);
      try {
        await firstValueFrom(this.coreApi.putApiKey({ body: { key } }));
      } catch {
        /* empty */
      } finally {
        this.savingKey.set(false);
      }
    }
    await this.router.navigateByUrl('/dashboard');
  }

  async skip(): Promise<void> {
    await this.router.navigateByUrl('/dashboard');
  }
}
