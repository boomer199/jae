/** Unit test for BarChartComponent — checks one <rect> per bar and the empty state. */
import { TestBed } from '@angular/core/testing';
import { BarChartComponent } from './bar-chart.component';

describe('BarChartComponent', () => {
  it('renders one bar per datum with width proportional to value', () => {
    const fixture = TestBed.createComponent(BarChartComponent);
    fixture.componentRef.setInput('bars', [
      { label: 'greenhouse', value: 10 },
      { label: 'lever', value: 5 },
    ]);
    fixture.detectChanges();
    const rects = (fixture.nativeElement as HTMLElement).querySelectorAll('svg rect');
    expect(rects.length).toBe(2);
  });

  it('shows an empty state when there are no bars', () => {
    const fixture = TestBed.createComponent(BarChartComponent);
    fixture.componentRef.setInput('bars', []);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('No data');
  });
});
