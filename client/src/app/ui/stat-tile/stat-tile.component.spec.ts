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
});
