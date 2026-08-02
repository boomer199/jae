/** Unit test for LineChartComponent — checks one <polyline> per series, the legend, and the empty state. */
import { TestBed } from '@angular/core/testing';
import { LineChartComponent } from './line-chart.component';

describe('LineChartComponent', () => {
  it('renders an svg with one polyline per series and a legend entry per series', () => {
    const fixture = TestBed.createComponent(LineChartComponent);
    fixture.componentRef.setInput('weeks', ['W1', 'W2', 'W3']);
    fixture.componentRef.setInput('series', [
      { name: 'Applications', values: [2, 5, 3] },
      { name: 'Interviews', values: [0, 1, 2] },
    ]);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('svg')).toBeTruthy();
    expect(el.querySelectorAll('svg polyline').length).toBe(2);
    const text = el.textContent ?? '';
    expect(text).toContain('Applications');
    expect(text).toContain('Interviews');
  });

  it('shows an empty state when there are no weeks', () => {
    const fixture = TestBed.createComponent(LineChartComponent);
    fixture.componentRef.setInput('weeks', []);
    fixture.componentRef.setInput('series', []);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No activity yet.');
  });
});
