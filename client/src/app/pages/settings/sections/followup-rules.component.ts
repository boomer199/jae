/**
 * Settings > Follow-up rules section — CRUD UI for the rules that seed follow-ups on stage
 * entry (name, trigger stage, delay days, kind, active toggle).
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom, forkJoin } from 'rxjs';
import { FollowUpRulesService } from '../../../api/services/follow-up-rules.service';
import { StagesService } from '../../../api/services/stages.service';
import { FollowUpRule } from '../../../api/models/follow-up-rule';
import { PipelineStage } from '../../../api/models/pipeline-stage';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { SelectOption } from '../../../ui/select/select.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { CardComponent } from '../../../ui/card/card.component';
import { TagComponent } from '../../../ui/tag/tag.component';
import { SkeletonComponent } from '../../../ui/skeleton/skeleton.component';

type Kind = FollowUpRule['kind'];

const KIND_OPTIONS: SelectOption[] = [
  { value: 'nudge', label: 'Nudge' },
  { value: 'thank_you', label: 'Thank you' },
  { value: 'check_in', label: 'Check-in' },
  { value: 'custom', label: 'Custom' },
];

@Component({
  selector: 'jae-settings-followup-rules',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, ButtonComponent, CardComponent, TagComponent, SkeletonComponent],
  templateUrl: './followup-rules.component.html',
})
export class FollowUpRulesSectionComponent {
  private readonly api = inject(FollowUpRulesService);
  private readonly stagesApi = inject(StagesService);

  readonly kindOptions = KIND_OPTIONS;
  readonly rules = signal<FollowUpRule[]>([]);
  readonly stages = signal<PipelineStage[]>([]);
  readonly loading = signal(true);
  readonly stageOptions = computed<SelectOption[]>(() =>
    this.stages().map((s) => ({ value: String(s.id), label: s.display_name ?? '' })),
  );

  readonly newName = signal('');
  readonly newTriggerStageId = signal('');
  readonly newDelayDays = signal('5');
  readonly newKind = signal<Kind>('nudge');
  readonly newActive = signal(true);
  readonly adding = signal(false);

  readonly editingId = signal<number | null>(null);
  readonly editName = signal('');
  readonly editTriggerStageId = signal('');
  readonly editDelayDays = signal('5');
  readonly editKind = signal<Kind>('nudge');
  readonly editActive = signal(true);
  readonly savingEdit = signal(false);

  constructor() {
    forkJoin({ rules: this.api.listFollowUpRules(), stages: this.stagesApi.listPipelineStages() }).subscribe(
      ({ rules, stages }) => {
        this.rules.set(rules);
        this.stages.set(stages);
        if (!this.newTriggerStageId() && stages.length > 0) {
          this.newTriggerStageId.set(String(stages[0].id));
        }
        this.loading.set(false);
      },
    );
  }

  stageName(stageId: number | undefined): string {
    return this.stages().find((s) => s.id === stageId)?.display_name ?? `Stage ${stageId}`;
  }

  isSelected(a: number | string | undefined, b: string): boolean {
    return String(a) === b;
  }

  kindLabel(kind: string | undefined): string {
    return this.kindOptions.find((o) => o.value === kind)?.label ?? (kind ?? '');
  }

  async add(): Promise<void> {
    const name = this.newName().trim();
    const triggerStageId = Number(this.newTriggerStageId());
    if (!name || !Number.isFinite(triggerStageId) || triggerStageId <= 0) return;
    this.adding.set(true);
    try {
      const created = await firstValueFrom(
        this.api.createFollowUpRule({
          body: {
            name,
            trigger_stage_id: triggerStageId,
            delay_days: Math.max(0, Number(this.newDelayDays()) || 0),
            kind: this.newKind() as Exclude<Kind, undefined>,
            is_active: this.newActive(),
          },
        }),
      );
      this.rules.update((list) => [...list, created]);
      this.newName.set('');
      this.newDelayDays.set('5');
      this.newActive.set(true);
    } finally {
      this.adding.set(false);
    }
  }

  startEdit(rule: FollowUpRule): void {
    this.editingId.set(rule.id ?? null);
    this.editName.set(rule.name);
    this.editTriggerStageId.set(String(rule.trigger_stage_id));
    this.editDelayDays.set(String(rule.delay_days ?? 0));
    this.editKind.set(rule.kind);
    this.editActive.set(rule.is_active ?? true);
  }

  cancelEdit(): void {
    this.editingId.set(null);
  }

  async saveEdit(id: number): Promise<void> {
    const name = this.editName().trim();
    const triggerStageId = Number(this.editTriggerStageId());
    if (!name || !Number.isFinite(triggerStageId) || triggerStageId <= 0) return;
    this.savingEdit.set(true);
    try {
      const updated = await firstValueFrom(
        this.api.updateFollowUpRule({
          rule_id: id,
          body: {
            name,
            trigger_stage_id: triggerStageId,
            delay_days: Math.max(0, Number(this.editDelayDays()) || 0),
            kind: this.editKind() as Exclude<Kind, undefined>,
            is_active: this.editActive(),
          },
        }),
      );
      this.rules.update((list) => list.map((r) => (r.id === id ? updated : r)));
      this.editingId.set(null);
    } finally {
      this.savingEdit.set(false);
    }
  }

  async remove(id: number): Promise<void> {
    await firstValueFrom(this.api.deleteFollowUpRule({ rule_id: id }));
    this.rules.update((list) => list.filter((r) => r.id !== id));
  }
}
