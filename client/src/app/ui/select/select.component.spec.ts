/** Unit test for SelectComponent — verifies label, options, two-way value binding, and styling. */

import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { SelectComponent } from './select.component';

@Component({
  imports: [SelectComponent],
  template: `<jae-select label="Model" [options]="options()" [(value)]="val" />`,
})
class Host {
  options = signal([
    { value: 'a', label: 'Alpha' },
    { value: 'b', label: 'Beta' },
  ]);
  val = 'b';
}

describe('SelectComponent', () => {
  it('renders label, options, and the bound value; no pill radius', async () => {
    const fixture = TestBed.createComponent(Host);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('label')?.textContent).toContain('Model');
    const select = el.querySelector('select') as HTMLSelectElement;
    expect(select.value).toBe('b');
    expect(select.className).toContain('rounded-control');
    expect(select.className).not.toContain('rounded-full');
    expect(el.textContent).toContain('Alpha');
    expect(el.textContent).toContain('Beta');
  });
});
