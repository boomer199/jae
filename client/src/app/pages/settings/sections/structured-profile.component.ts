/**
 * Settings > candidate profile — structured form (identity, skills, domains/roles, location,
 * company, compensation, work style, projects, aspirations) bound to Profile.structured_profile.
 */
import { ChangeDetectionStrategy, Component, WritableSignal, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SettingsCoreService } from '../../../api/services/settings-core.service';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

interface ProjectRow {
  readonly id: number;
  readonly name: WritableSignal<string>;
  readonly date: WritableSignal<string>;
  readonly tags: WritableSignal<string>;
  readonly description: WritableSignal<string>;
}

interface ProjectInput {
  name?: unknown;
  date?: unknown;
  tags?: unknown;
  description?: unknown;
}

/** Serializes a string[] for display in a comma-or-newline list textarea. */
function toListText(value: unknown): string {
  return Array.isArray(value)
    ? value.filter((v): v is string => typeof v === 'string').join('\n')
    : '';
}

/** Parses a comma-or-newline list textarea back into a trimmed, empty-dropped string[]. */
function fromListText(text: string): string[] {
  return text
    .split(/[,\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function toStr(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function toNumText(value: unknown): string {
  return typeof value === 'number' && !Number.isNaN(value) ? String(value) : '';
}

function numOrUndefined(text: string): number | undefined {
  const trimmed = text.trim();
  if (trimmed === '') return undefined;
  const n = Number(trimmed);
  return Number.isNaN(n) ? undefined : n;
}

function toBool(value: unknown): boolean {
  return value === true;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value != null && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

@Component({
  selector: 'jae-structured-profile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, TextAreaComponent, ButtonComponent, CardComponent, SkeletonComponent],
  templateUrl: './structured-profile.component.html',
})
export class StructuredProfileComponent {
  private readonly api = inject(SettingsCoreService);
  private nextProjectId = 0;

  readonly loading = signal(true);
  readonly saving = signal(false);
  readonly saved = signal(false);

  // Identity
  readonly identityName = signal('');
  readonly identityUniversity = signal('');
  readonly identityMajor = signal('');
  readonly identityGradDate = signal('');
  readonly identityDegree = signal('');
  readonly identityGpa = signal('');
  // Contact (used verbatim in the cover-letter header, alongside the account email).
  readonly identityPhone = signal('');
  readonly identityLocation = signal('');

  // Skills — languages
  readonly langExpert = signal('');
  readonly langProficient = signal('');
  readonly langFamiliar = signal('');
  readonly langLearning = signal('');

  // Skills — frameworks & tools
  readonly toolsExpert = signal('');
  readonly toolsProficient = signal('');
  readonly toolsFamiliar = signal('');

  // Domains & roles
  readonly domainsInterested = signal('');
  readonly roleTypes = signal('');

  // Location
  readonly locCurrent = signal('');
  readonly locPreferred = signal('');
  readonly locAcceptable = signal('');
  readonly locRemote = signal(false);
  readonly locRelocation = signal(false);
  readonly locVisaRequired = signal(false);

  // Company
  readonly companyStage = signal('');
  readonly companySize = signal('');
  readonly companyIndustries = signal('');
  readonly companyAvoidIndustries = signal('');

  // Compensation
  readonly compRate = signal('');
  readonly compMinBase = signal('');
  readonly compTargetBase = signal('');
  readonly compEquityMatters = signal(false);

  // Work style
  readonly workEnjoy = signal('');
  readonly workAvoid = signal('');
  readonly workDealBreakers = signal('');

  // Projects
  readonly projects = signal<ProjectRow[]>([]);

  // Aspirations
  readonly aspShortTerm = signal('');
  readonly aspLongTerm = signal('');
  readonly aspLearningGoals = signal('');

  constructor() {
    this.api.getProfile().subscribe((profile) => {
      this.hydrate(asRecord(profile.structured_profile));
      this.loading.set(false);
    });
  }

  addProject(): void {
    this.projects.update((rows) => [...rows, this.newProjectRow()]);
  }

  removeProject(id: number): void {
    this.projects.update((rows) => rows.filter((r) => r.id !== id));
  }

  async save(): Promise<void> {
    this.saving.set(true);
    this.saved.set(false);
    try {
      // Partial update: only the structured profile — the Candidate Profile "facts" editor above
      // saves its own slice, so we never round-trip (and risk clobbering) facts/resume_text here.
      const profile = await firstValueFrom(
        this.api.putProfile({ body: { structured_profile: this.buildStructuredProfile() } }),
      );
      this.hydrate(asRecord(profile.structured_profile));
      this.saved.set(true);
    } finally {
      this.saving.set(false);
    }
  }

  private newProjectRow(p?: ProjectInput): ProjectRow {
    return {
      id: this.nextProjectId++,
      name: signal(toStr(p?.name)),
      date: signal(toStr(p?.date)),
      tags: signal(toListText(p?.tags)),
      description: signal(toStr(p?.description)),
    };
  }

  private hydrate(structured: Record<string, unknown>): void {
    const identity = asRecord(structured['identity']);
    this.identityName.set(toStr(identity['name']));
    this.identityUniversity.set(toStr(identity['university']));
    this.identityMajor.set(toListText(identity['major']));
    this.identityGradDate.set(toStr(identity['graduation_date']));
    this.identityDegree.set(toStr(identity['degree']));
    this.identityGpa.set(toNumText(identity['gpa']));
    this.identityPhone.set(toStr(identity['phone']));
    this.identityLocation.set(toStr(identity['location']));

    const languages = asRecord(structured['languages']);
    this.langExpert.set(toListText(languages['expert']));
    this.langProficient.set(toListText(languages['proficient']));
    this.langFamiliar.set(toListText(languages['familiar']));
    this.langLearning.set(toListText(languages['learning']));

    const tools = asRecord(structured['frameworks_and_tools']);
    this.toolsExpert.set(toListText(tools['expert']));
    this.toolsProficient.set(toListText(tools['proficient']));
    this.toolsFamiliar.set(toListText(tools['familiar']));

    const domains = asRecord(structured['domains']);
    this.domainsInterested.set(toListText(domains['interested']));
    this.roleTypes.set(toListText(structured['role_types']));

    const locations = asRecord(structured['locations']);
    this.locCurrent.set(toListText(locations['current']));
    this.locPreferred.set(toListText(locations['preferred']));
    this.locAcceptable.set(toListText(locations['acceptable']));
    this.locRemote.set(toBool(locations['remote']));
    this.locRelocation.set(toBool(locations['relocation']));
    this.locVisaRequired.set(toBool(locations['visa_required']));

    const company = asRecord(structured['company']);
    this.companyStage.set(toListText(company['preferred_stage']));
    this.companySize.set(toListText(company['preferred_size']));
    this.companyIndustries.set(toListText(company['industries']));
    this.companyAvoidIndustries.set(toListText(company['avoid_industries']));

    const compensation = asRecord(structured['compensation']);
    this.compRate.set(toNumText(compensation['rate']));
    this.compMinBase.set(toNumText(compensation['minimum_base']));
    this.compTargetBase.set(toNumText(compensation['target_base']));
    this.compEquityMatters.set(toBool(compensation['equity_matters']));

    const workStyle = asRecord(structured['work_style']);
    this.workEnjoy.set(toListText(workStyle['enjoy']));
    this.workAvoid.set(toListText(workStyle['avoid']));
    this.workDealBreakers.set(toListText(workStyle['deal_breakers']));

    const projects = Array.isArray(structured['projects']) ? (structured['projects'] as ProjectInput[]) : [];
    this.projects.set(projects.map((p) => this.newProjectRow(p)));

    const aspirations = asRecord(structured['aspirations']);
    this.aspShortTerm.set(toStr(aspirations['short_term']));
    this.aspLongTerm.set(toStr(aspirations['long_term']));
    this.aspLearningGoals.set(toListText(aspirations['learning_goals']));
  }

  private buildStructuredProfile(): Record<string, unknown> {
    return {
      identity: {
        name: this.identityName(),
        university: this.identityUniversity(),
        major: fromListText(this.identityMajor()),
        graduation_date: this.identityGradDate(),
        degree: this.identityDegree(),
        gpa: numOrUndefined(this.identityGpa()),
        phone: this.identityPhone(),
        location: this.identityLocation(),
      },
      languages: {
        expert: fromListText(this.langExpert()),
        proficient: fromListText(this.langProficient()),
        familiar: fromListText(this.langFamiliar()),
        learning: fromListText(this.langLearning()),
      },
      frameworks_and_tools: {
        expert: fromListText(this.toolsExpert()),
        proficient: fromListText(this.toolsProficient()),
        familiar: fromListText(this.toolsFamiliar()),
      },
      domains: { interested: fromListText(this.domainsInterested()) },
      role_types: fromListText(this.roleTypes()),
      locations: {
        current: fromListText(this.locCurrent()),
        preferred: fromListText(this.locPreferred()),
        acceptable: fromListText(this.locAcceptable()),
        remote: this.locRemote(),
        relocation: this.locRelocation(),
        visa_required: this.locVisaRequired(),
      },
      company: {
        preferred_stage: fromListText(this.companyStage()),
        preferred_size: fromListText(this.companySize()),
        industries: fromListText(this.companyIndustries()),
        avoid_industries: fromListText(this.companyAvoidIndustries()),
      },
      compensation: {
        rate: numOrUndefined(this.compRate()),
        minimum_base: numOrUndefined(this.compMinBase()),
        target_base: numOrUndefined(this.compTargetBase()),
        equity_matters: this.compEquityMatters(),
      },
      work_style: {
        enjoy: fromListText(this.workEnjoy()),
        avoid: fromListText(this.workAvoid()),
        deal_breakers: fromListText(this.workDealBreakers()),
      },
      projects: this.projects().map((p) => ({
        name: p.name(),
        date: p.date(),
        tags: fromListText(p.tags()),
        description: p.description(),
      })),
      aspirations: {
        short_term: this.aspShortTerm(),
        long_term: this.aspLongTerm(),
        learning_goals: fromListText(this.aspLearningGoals()),
      },
    };
  }
}
