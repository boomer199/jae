/** Unit test for TagComponent — verifies neutral/accent tones, pill shapes are never used, and the
 * optional hover-to-reveal remove button (used by removable chips like pipeline-card tags). */

import { Component } from '@angular/core';
import { vi } from 'vitest';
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

@Component({
  imports: [TagComponent],
  template: `<jae-tag [removable]="removable" (remove)="onRemove()">Remote</jae-tag>`,
})
class RemovableHostComponent {
  removable = false;
  removedCount = 0;
  onRemove(): void {
    this.removedCount++;
  }
}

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

  it('renders no remove button when not removable', async () => {
    const fixture = TestBed.createComponent(RemovableHostComponent);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('jae-tag button')).toBeNull();
  });

  it('when removable, renders an in-chip remove button that stays rounded-control, emits remove, and stops click propagation', async () => {
    const fixture = TestBed.createComponent(RemovableHostComponent);
    fixture.componentInstance.removable = true;
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const tag = el.querySelector('jae-tag') as HTMLElement;
    expect(tag.className).toContain('rounded-control');
    expect(tag.className).not.toContain('rounded-full');

    const button = tag.querySelector('button') as HTMLButtonElement;
    expect(button).toBeTruthy();

    const clickSpy = vi.fn();
    el.addEventListener('click', clickSpy);
    button.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.removedCount).toBe(1);
    expect(clickSpy).not.toHaveBeenCalled();
  });
});
