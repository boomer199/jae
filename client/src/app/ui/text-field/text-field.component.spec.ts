/** Unit test for TextFieldComponent — checks label, two-way value binding, and error rendering. */

import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { TextFieldComponent } from './text-field.component';

@Component({
  imports: [TextFieldComponent],
  template: `<jae-text-field label="Email" [error]="err()" [(value)]="val" />`,
})
class Host {
  err = signal('Required');
  val = 'x';
}

describe('TextFieldComponent', () => {
  it('renders label, input, and error; no pill radius', async () => {
    const fixture = TestBed.createComponent(Host);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('label')?.textContent).toContain('Email');
    const input = el.querySelector('input') as HTMLInputElement;
    expect(input.value).toBe('x');
    expect(input.className).toContain('rounded-control');
    expect(input.className).not.toContain('rounded-full');
    expect(el.textContent).toContain('Required');
  });
});
