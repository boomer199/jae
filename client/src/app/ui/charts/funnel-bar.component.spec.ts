/** Unit test for FunnelBarComponent — checks one row per step, formatted pct, and the null dash. */
import { TestBed } from '@angular/core/testing';
import { FunnelBarComponent } from './funnel-bar.component';

describe('FunnelBarComponent', () => {
  it('renders one row per step with count and conversion pct', () => {
    const fixture = TestBed.createComponent(FunnelBarComponent);
    fixture.componentRef.setInput('steps', [
      { name: 'Tracked', count: 42, pct: null },
      { name: 'Applied', count: 30, pct: 0.714 },
      { name: 'Interview', count: 6, pct: 0.2 },
    ]);
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('Tracked');
    expect(text).toContain('42');
    expect(text).toContain('Applied');
    expect(text).toContain('30');
    expect(text).toContain('71%');
    expect(text).toContain('Interview');
    expect(text).toContain('20%');
  });

  it('shows a dash for a null conversion pct', () => {
    const fixture = TestBed.createComponent(FunnelBarComponent);
    fixture.componentRef.setInput('steps', [{ name: 'Tracked', count: 42, pct: null }]);
    fixture.detectChanges();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).toContain('—');
  });

  it('shows an empty state when there are no steps', () => {
    const fixture = TestBed.createComponent(FunnelBarComponent);
    fixture.componentRef.setInput('steps', []);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No applications yet.');
  });
});
