/** One scoring-dimension editor — plain-language importance slider (with a qualitative word), a
 * must-have gate that skips failing jobs, human-labelled per-dimension config fields, and an
 * intent note; emits a full updated dimension to the parent. */
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { TextAreaComponent } from '../../ui/text-area/text-area.component';

export interface DimensionState {
  key: string;
  label: string;
  weight: number;
  intent_text: string;
  config: Record<string, unknown>;
}

type ConfigFieldKind = 'boolean' | 'number' | 'array' | 'text';

interface ConfigFieldSpec {
  key: string;
  kind: ConfigFieldKind;
  label: string;
  placeholder?: string;
  help?: string;
}

interface ConfigField extends ConfigFieldSpec {
  value: unknown;
}

// Mirrors jae.scoring.deterministic's default min_raw for a must-have (gate) dimension.
const DEFAULT_MIN_RAW = 50;
// Gate config keys get their own dedicated toggle + threshold controls, not the config grid.
const GATE_CONFIG_KEYS = new Set(['required', 'min_raw']);

// Plain-language schema per dimension: raw config key -> human label / example / hint. Dimensions
// with no knobs (recency, source_quality, application_friction) map to an empty list.
const CONFIG_SCHEMA: Record<string, ConfigFieldSpec[]> = {
  role_match: [
    { key: 'include_titles', kind: 'array', label: 'Job titles to match', placeholder: 'software engineer, swe, backend engineer' },
  ],
  seniority_fit: [
    { key: 'desired_levels', kind: 'array', label: 'Target levels', placeholder: 'mid, senior', help: 'Valid values: intern, mid, senior' },
  ],
  skills_match: [
    { key: 'include', kind: 'array', label: 'Skills to reward', placeholder: 'python, kubernetes, react' },
    { key: 'exclude', kind: 'array', label: 'Dealbreaker keywords', placeholder: 'php, wordpress' },
  ],
  location: [
    { key: 'remote_ok', kind: 'boolean', label: 'Remote is a match' },
    { key: 'preferred', kind: 'array', label: 'Preferred locations', placeholder: 'Berlin, Remote (EU)' },
    { key: 'acceptable', kind: 'array', label: 'Acceptable locations', placeholder: 'London, Amsterdam' },
  ],
  comp: [{ key: 'comp_floor', kind: 'number', label: 'Minimum total comp ($)', placeholder: '120000' }],
  company_fit: [
    { key: 'preferred', kind: 'array', label: 'Preferred companies/industries', placeholder: 'Stripe, fintech' },
    { key: 'avoid_industries', kind: 'array', label: 'Industries to avoid', placeholder: 'gambling, defense' },
  ],
  recency: [],
  source_quality: [],
  application_friction: [],
};

// One-line, plain-English purpose shown under each dimension title.
const DIMENSION_HELP: Record<string, string> = {
  role_match: 'Reward jobs whose title matches the roles you want.',
  seniority_fit: 'Match the seniority levels you are targeting.',
  skills_match: 'Reward matching skills and flag dealbreakers.',
  location: 'Match where you are willing to work.',
  comp: 'Prefer roles that clear your pay floor.',
  company_fit: 'Lean toward companies and industries you like.',
  recency: 'Prefer newly posted jobs.',
  source_quality: 'Prefer jobs with a full, detailed description.',
  application_friction: 'Prefer jobs that are quick and easy to apply to.',
};

function fieldKind(value: unknown): ConfigFieldKind {
  if (Array.isArray(value)) return 'array';
  if (typeof value === 'boolean') return 'boolean';
  if (typeof value === 'number' || value === null) return 'number';
  return 'text';
}

function humanizeKey(key: string): string {
  const spaced = key.replace(/_/g, ' ');
  return spaced.length > 0 ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : spaced;
}

// A qualitative word for the importance slider: 0 = Off, then Slight / Some / A lot / Most.
function describeWeight(weight: number): string {
  if (weight <= 0) return 'Off';
  if (weight <= 25) return 'Slight';
  if (weight <= 50) return 'Some';
  if (weight <= 75) return 'A lot';
  return 'Most';
}

@Component({
  selector: 'jae-dimension-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextAreaComponent],
  templateUrl: './dimension-card.component.html',
  host: { class: 'block p-5' },
})
export class DimensionCardComponent {
  readonly dimension = input.required<DimensionState>();
  readonly changed = output<DimensionState>();

  protected readonly help = computed(() => DIMENSION_HELP[this.dimension().key] ?? '');

  protected readonly configFields = computed<ConfigField[]>(() => {
    const dim = this.dimension();
    const schema = CONFIG_SCHEMA[dim.key];
    if (schema) {
      return schema.map((spec) => ({ ...spec, value: dim.config[spec.key] }));
    }
    // Unknown dimension: fall back to generic rendering so no config becomes un-editable.
    return Object.entries(dim.config)
      .filter(([key]) => !GATE_CONFIG_KEYS.has(key))
      .map(([key, value]) => ({ key, kind: fieldKind(value), label: humanizeKey(key), value }));
  });

  // The must-have gate: a required dimension must clear min_raw to pass; a failing job is pushed
  // to the bottom rather than contributing to the weighted average -- so weight is moot while on.
  protected readonly required = computed(() => this.dimension().config['required'] === true);
  protected readonly minRaw = computed(() => {
    const value = this.dimension().config['min_raw'];
    return typeof value === 'number' ? value : DEFAULT_MIN_RAW;
  });
  protected readonly weightWord = computed(() => describeWeight(this.dimension().weight));

  protected onWeight(raw: string): void {
    this.changed.emit({ ...this.dimension(), weight: Number(raw) });
  }

  protected onIntent(text: string): void {
    this.changed.emit({ ...this.dimension(), intent_text: text });
  }

  protected onRequiredToggle(checked: boolean): void {
    const config: Record<string, unknown> = { ...this.dimension().config, required: checked };
    // Turning the gate on for the first time needs a threshold to show/save -- default it rather
    // than leaving min_raw undefined until the user touches the number input.
    if (checked && typeof config['min_raw'] !== 'number') {
      config['min_raw'] = DEFAULT_MIN_RAW;
    }
    this.changed.emit({ ...this.dimension(), config });
  }

  protected onMinRawInput(raw: string): void {
    const value = Math.min(100, Math.max(0, Number(raw) || 0));
    this.emitConfig('min_raw', value);
  }

  protected onConfigBoolean(key: string, checked: boolean): void {
    this.emitConfig(key, checked);
  }

  protected onConfigNumber(key: string, raw: string): void {
    this.emitConfig(key, raw.trim() === '' ? null : Number(raw));
  }

  protected onConfigArray(key: string, raw: string): void {
    this.emitConfig(
      key,
      raw
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    );
  }

  protected onConfigText(key: string, value: string): void {
    this.emitConfig(key, value);
  }

  protected arrayToText(value: unknown): string {
    return Array.isArray(value) ? value.join(', ') : '';
  }

  private emitConfig(key: string, value: unknown): void {
    this.changed.emit({ ...this.dimension(), config: { ...this.dimension().config, [key]: value } });
  }
}
