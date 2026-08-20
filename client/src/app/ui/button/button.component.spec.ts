/** Unit test for ButtonComponent — checks default/variant styling per the Light-minimal design tokens. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ButtonComponent } from './button.component';

@Component({
  imports: [ButtonComponent],
  template: `
    <button jae-button>Track</button>
    <button jae-button variant="ghost">Reject</button>
  `,
})
class HostComponent {}

describe('ButtonComponent', () => {
  async function render() {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    return fixture.nativeElement.querySelectorAll('button') as NodeListOf<HTMLButtonElement>;
  }

  it('defaults to the primary variant', async () => {
    const [primary] = await render();
    expect(primary.className).toContain('bg-accent');
    expect(primary.className).toContain('rounded-control');
    expect(primary.textContent).toContain('Track');
  });

  it('applies the ghost variant', async () => {
    const [, ghost] = await render();
    expect(ghost.className).toContain('border-line');
    expect(ghost.className).not.toContain('bg-accent ');
  });
});
