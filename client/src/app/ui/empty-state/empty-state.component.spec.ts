/** Unit test for EmptyStateComponent — checks title, message, and projected action render. */

import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { EmptyStateComponent } from './empty-state.component';

@Component({
  imports: [EmptyStateComponent],
  template: `
    <jae-empty-state title="No jobs yet" message="Run a discovery to fill the inbox.">
      <button>Run discovery</button>
    </jae-empty-state>
  `,
})
class HostComponent {}

describe('EmptyStateComponent', () => {
  it('renders title, message and the projected action', async () => {
    const fixture = TestBed.createComponent(HostComponent);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('h2')?.textContent).toContain('No jobs yet');
    expect(el.textContent).toContain('Run a discovery');
    expect(el.querySelector('button')?.textContent).toContain('Run discovery');
  });
});
