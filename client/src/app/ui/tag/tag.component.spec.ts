/** Unit test for TagComponent — verifies neutral/accent tones and that pill shapes are never used. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { TagComponent } from './tag.component';

@Component({
  imports: [TagComponent],
  template: `
    <jae-tag>Workday</jae-tag>
    <jae-tag tone="accent">SWE Intern</jae-tag>
  `,
})
class HostComponent {}

describe('TagComponent', () => {
  it('renders neutral and accent tones, never pill-shaped', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const tags: NodeListOf<HTMLElement> = fixture.nativeElement.querySelectorAll('jae-tag');
    expect(tags[0].className).toContain('bg-raised');
    expect(tags[1].className).toContain('bg-accent-soft');
    for (const tag of tags) {
      expect(tag.className).toContain('rounded-control');
      expect(tag.className).not.toContain('rounded-full');
    }
  });
});
