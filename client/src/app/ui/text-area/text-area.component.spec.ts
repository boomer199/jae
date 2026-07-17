/** Unit test for TextAreaComponent — checks label, two-way value binding, and error rendering. */

import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { TextAreaComponent } from './text-area.component';

@Component({
  imports: [TextAreaComponent],
  template: `<jae-text-area label="Facts" [error]="err()" [(value)]="val" />`,
})
class Host {
  err = signal('Required');
  val = 'x';
}

describe('TextAreaComponent', () => {
  it('renders label, textarea, and error; no pill radius', async () => {
    const fixture = TestBed.createComponent(Host);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('label')?.textContent).toContain('Facts');
    const textarea = el.querySelector('textarea') as HTMLTextAreaElement;
    expect(textarea.value).toBe('x');
    expect(textarea.className).toContain('rounded-control');
    expect(textarea.className).not.toContain('rounded-full');
    expect(el.textContent).toContain('Required');
  });
});
