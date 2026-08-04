/**
 * Settings > Automation section — scheduling on/off + run-times/timezone, the background AI
 * spend budget (cap, hard-stop, alert threshold), and a spend dashboard (month-to-date vs cap).
 */
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { firstValueFrom, forkJoin } from 'rxjs';
import { BudgetService } from '../../../api/services/budget.service';
import { PipelineAutomationService } from '../../../api/services/pipeline-automation.service';
import { ScheduleService } from '../../../api/services/schedule.service';
import { SpendService } from '../../../api/services/spend.service';
import { SpendStatus } from '../../../api/models/spend-status';
import { TextFieldComponent } from '../../../ui/text-field/text-field.component';
import { TextAreaComponent } from '../../../ui/text-area/text-area.component';
import { ButtonComponent } from '../../../ui/button/button.component';
import { StatTileComponent } from '../../../ui/stat-tile/stat-tile.component';

/** Serializes run_times (["07:00", ...]) for display in a comma-or-newline list textarea. */
function toListText(value: string[] | undefined): string {
  return (value ?? []).join('\n');
}

/** Parses a comma-or-newline list textarea back into a trimmed, empty-dropped string[]. */
function fromListText(text: string): string[] {
  return text
    .split(/[,\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function numText(value: number | undefined, fallback: number): string {
  return typeof value === 'number' && !Number.isNaN(value) ? String(value) : String(fallback);
}

function usd(value: number | undefined): string {
  return `$${(value ?? 0).toFixed(2)}`;
}

/** Curated IANA zones offered in the timezone select — common US zones + UTC + a few major
 * international ones, chosen to steer users away from fixed-offset zones (EST/PST) that drift
 * under DST. */
const TIMEZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'America/Anchorage',
  'Pacific/Honolulu',
  'Europe/London',
  'Europe/Paris',
  'Asia/Kolkata',
  'Asia/Tokyo',
  'Australia/Sydney',
];

@Component({
  selector: 'jae-settings-automation',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [TextFieldComponent, TextAreaComponent, ButtonComponent, StatTileComponent],
  templateUrl: './automation.component.html',
})
export class AutomationSectionComponent {
  private readonly budgetApi = inject(BudgetService);
  private readonly scheduleApi = inject(ScheduleService);
  private readonly spendApi = inject(SpendService);
  private readonly pipelineAutomationApi = inject(PipelineAutomationService);

  readonly loading = signal(true);

  // Scheduling
  readonly schedulingEnabled = signal(false);
  readonly runTimesText = signal('');
  readonly timezone = signal('UTC');
  readonly savingSchedule = signal(false);
  readonly savedSchedule = signal(false);

  // Background budget
  readonly monthlyBudget = signal('0');
  readonly hardStop = signal(true);
  readonly alertThreshold = signal('80');
  readonly savingBudget = signal(false);
  readonly savedBudget = signal(false);

  // Ghosting
  readonly ghostingEnabled = signal(false);
  readonly ghostingDaysText = signal('21');
  readonly savingGhosting = signal(false);
  readonly savedGhosting = signal(false);

  // Spend dashboard
  readonly status = signal<SpendStatus | null>(null);
  readonly budgetOff = computed(() => (this.status()?.budget_usd ?? 0) <= 0);
  readonly overThreshold = computed(() => this.status()?.over_threshold ?? false);
  readonly spentPct = computed(() => {
    const s = this.status();
    const budget = s?.budget_usd ?? 0;
    if (budget <= 0) return 0;
    return Math.min(100, Math.round(((s?.month_to_date_usd ?? 0) / budget) * 100));
  });
  readonly monthToDateLabel = computed(() => usd(this.status()?.month_to_date_usd));
  readonly budgetLabel = computed(() => usd(this.status()?.budget_usd));
  readonly remainingLabel = computed(() => usd(this.status()?.remaining_usd));
  readonly lastRunLabel = computed(() => {
    const s = this.status();
    if (!s?.last_run_at) return 'Never run yet';
    return `${s.last_status ?? 'unknown'} — ${new Date(s.last_run_at).toLocaleString()}`;
  });
  /** The curated zone list, with the currently-saved timezone prepended when it isn't already
   * in that list — so switching to the select never silently discards an off-list value. */
  readonly timezoneOptions = computed(() => {
    const current = this.timezone();
    return current && !TIMEZONES.includes(current) ? [current, ...TIMEZONES] : TIMEZONES;
  });

  constructor() {
    forkJoin({
      budget: this.budgetApi.getBudget(),
      schedule: this.scheduleApi.getSchedule(),
      status: this.spendApi.getSpendStatus(),
      pipelineAutomation: this.pipelineAutomationApi.getPipelineAutomation(),
    }).subscribe(({ budget, schedule, status, pipelineAutomation }) => {
      this.monthlyBudget.set(numText(budget.monthly_budget_usd, 0));
      this.hardStop.set(budget.hard_stop ?? true);
      this.alertThreshold.set(numText(budget.alert_threshold_pct, 80));
      this.schedulingEnabled.set(schedule.enabled ?? false);
      this.runTimesText.set(toListText(schedule.run_times));
      this.timezone.set(schedule.timezone ?? 'UTC');
      this.status.set(status);
      this.ghostingEnabled.set(pipelineAutomation.ghosting_enabled ?? false);
      this.ghostingDaysText.set(numText(pipelineAutomation.ghosting_days, 21));
      this.loading.set(false);
    });
  }

  async toggleScheduling(checked: boolean): Promise<void> {
    this.schedulingEnabled.set(checked);
    await this.saveSchedule();
  }

  async saveSchedule(): Promise<void> {
    this.savingSchedule.set(true);
    this.savedSchedule.set(false);
    try {
      const updated = await firstValueFrom(
        this.scheduleApi.updateSchedule({
          body: {
            enabled: this.schedulingEnabled(),
            run_times: fromListText(this.runTimesText()),
            timezone: this.timezone().trim() || 'UTC',
          },
        }),
      );
      this.schedulingEnabled.set(updated.enabled ?? false);
      this.runTimesText.set(toListText(updated.run_times));
      this.timezone.set(updated.timezone ?? 'UTC');
      this.savedSchedule.set(true);
      this.refreshStatus();
    } finally {
      this.savingSchedule.set(false);
    }
  }

  async saveBudget(): Promise<void> {
    this.savingBudget.set(true);
    this.savedBudget.set(false);
    try {
      const updated = await firstValueFrom(
        this.budgetApi.updateBudget({
          body: {
            monthly_budget_usd: Math.max(0, Number(this.monthlyBudget()) || 0),
            hard_stop: this.hardStop(),
            alert_threshold_pct: Math.max(0, Math.min(100, Number(this.alertThreshold()) || 0)),
          },
        }),
      );
      this.monthlyBudget.set(numText(updated.monthly_budget_usd, 0));
      this.hardStop.set(updated.hard_stop ?? true);
      this.alertThreshold.set(numText(updated.alert_threshold_pct, 80));
      this.savedBudget.set(true);
      this.refreshStatus();
    } finally {
      this.savingBudget.set(false);
    }
  }

  async saveGhosting(): Promise<void> {
    const days = Math.max(1, Math.round(Number(this.ghostingDaysText())) || 21);
    this.savingGhosting.set(true);
    this.savedGhosting.set(false);
    try {
      const updated = await firstValueFrom(
        this.pipelineAutomationApi.updatePipelineAutomation({
          body: { ghosting_enabled: this.ghostingEnabled(), ghosting_days: days },
        }),
      );
      this.ghostingEnabled.set(updated.ghosting_enabled ?? false);
      this.ghostingDaysText.set(numText(updated.ghosting_days, 21));
      this.savedGhosting.set(true);
    } finally {
      this.savingGhosting.set(false);
    }
  }

  private refreshStatus(): void {
    this.spendApi.getSpendStatus().subscribe((status) => this.status.set(status));
  }
}
