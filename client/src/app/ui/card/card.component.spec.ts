/** Unit test for CardComponent — verifies content projection into the bordered surface. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { CardComponent } from './card.component';

@Component({
  imports: [CardComponent],
  template: `<jae-card><p>Body</p></jae-card>`,
})
class HostComponent {}

describe('CardComponent', () => {
  it('projects content inside a bordered surface', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const card: HTMLElement = fixture.nativeElement.querySelector('jae-card');
    expect(card.textContent).toContain('Body');
    expect(card.className).toContain('rounded-card');
    expect(card.className).toContain('bg-surface');
  });
});
