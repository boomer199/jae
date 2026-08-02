/** Unit test for StatTileComponent — checks the mono value and muted label render. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { StatTileComponent } from './stat-tile.component';

@Component({
  imports: [StatTileComponent],
  template: `<jae-stat-tile value="14" label="New today" />`,
})
class HostComponent {}

describe('StatTileComponent', () => {
  it('shows a mono value and a muted label', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.font-mono')?.textContent).toContain('14');
    expect(el.querySelector('.text-muted')?.textContent).toContain('New today');
  });

  it('renders an optional hint line when set', () => {
    const fixture = TestBed.createComponent(StatTileComponent);
    fixture.componentRef.setInput('value', '31%');
    fixture.componentRef.setInput('label', 'Response rate');
    fixture.componentRef.setInput('hint', 'of 42 applications');
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('of 42 applications');
  });

  it('omits the hint line when not set', () => {
    const fixture = TestBed.createComponent(StatTileComponent);
    fixture.componentRef.setInput('value', '14');
    fixture.componentRef.setInput('label', 'New today');
    fixture.detectChanges();
    const divs = (fixture.nativeElement as HTMLElement).querySelectorAll('div');
    expect(divs.length).toBe(2);
  });
});
