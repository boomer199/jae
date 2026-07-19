/** One scoring-dimension editor — weight slider, intent textarea, and a structured config
 * editor (rendered per config-value type); emits a full updated dimension to the parent. */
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
    Object.entries(this.dimension().config).map(([key, value]) => ({ key, type: fieldType(value), value })),
  );

  protected onWeight(raw: string): void {
    this.changed.emit({ ...this.dimension(), weight: Number(raw) });
  }

  protected onIntent(text: string): void {
    this.changed.emit({ ...this.dimension(), intent_text: text });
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
