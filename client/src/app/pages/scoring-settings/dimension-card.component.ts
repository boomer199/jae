/** One scoring-dimension editor — weight slider, intent textarea, a required-dimension gate
 * toggle + min-raw threshold, and a structured config editor (rendered per config-value type);
 * emits a full updated dimension to the parent. */
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { TextAreaComponent } from '../../ui/text-area/text-area.component';

export interface DimensionState {
  key: string;
  label: string;
  weight: number;
  intent_text: string;
  config: Record<string, unknown>;
}

type ConfigFieldType = 'boolean' | 'number' | 'array' | 'text';

interface ConfigField {
  key: string;
  type: ConfigFieldType;
  value: unknown;
}

// Mirrors jae.scoring.deterministic's default min_raw for a required (gate) dimension.
const DEFAULT_MIN_RAW = 50;
// Gate config keys get their own dedicated toggle + threshold controls below, not the generic
// per-value config editor -- keep them out of the free-form config grid.
const GATE_CONFIG_KEYS = new Set(['required', 'min_raw']);

function fieldType(value: unknown): ConfigFieldType {
  if (Array.isArray(value)) return 'array';
  if (typeof value === 'boolean') return 'boolean';
  if (typeof value === 'number' || value === null) return 'number';
  return 'text';
}

@Component({
  selector: 'jae-dimension-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextAreaComponent],
  templateUrl: './dimension-card.component.html',
  host: { class: 'block rounded-card border border-line bg-surface p-4' },
})
export class DimensionCardComponent {
  readonly dimension = input.required<DimensionState>();
  readonly changed = output<DimensionState>();

  protected readonly configFields = computed<ConfigField[]>(() =>
    Object.entries(this.dimension().config)
      .filter(([key]) => !GATE_CONFIG_KEYS.has(key))
      .map(([key, value]) => ({ key, type: fieldType(value), value })),
  );

  // The gate: a required dimension must clear min_raw to pass, and gates the whole score rather
  // than contributing to the weighted average -- see scoring-math.ts's recomputeFromBreakdown.
  protected readonly required = computed(() => this.dimension().config['required'] === true);
  protected readonly minRaw = computed(() => {
    const value = this.dimension().config['min_raw'];
    return typeof value === 'number' ? value : DEFAULT_MIN_RAW;
  });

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
