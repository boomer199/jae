/** Unit test for SkeletonComponent — verifies configured width/height and pulse animation. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { SkeletonComponent } from './skeleton.component';

@Component({
  imports: [SkeletonComponent],
  template: `<jae-skeleton width="8rem" height="2rem" />`,
})
class HostComponent {}

describe('SkeletonComponent', () => {
  it('applies the requested dimensions and pulse', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement.querySelector('jae-skeleton');
    expect(el.style.width).toBe('8rem');
    expect(el.style.height).toBe('2rem');
    expect(el.className).toContain('animate-pulse');
  });
});
