/** Unit tests for ApplicationCardComponent's inline "+" tag picker -- opens on click, lists only
 * tags not already on the card, emits addTagRequested/createTagRequested on selection/creation,
 * and never lets its clicks/mousedowns propagate to the draggable card (no navigation/drag trigger). */
import { vi } from 'vitest';
import { ComponentRef } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ApplicationCardComponent } from './application-card.component';
import { ApplicationListItem } from '../../api/models/application-list-item';
import { Tag } from '../../api/models/tag';

const TAG_A: Tag = { id: 1, name: 'Remote' };
const TAG_B: Tag = { id: 2, name: 'Dream job' };

function appItem(overrides: Partial<ApplicationListItem> = {}): ApplicationListItem {
  return {
    id: 7,
    stage: { id: 1, key: 'applied', display_name: 'Applied', order: 1, group: 'open' },
    days_in_stage: 2,
    tags: [],
    job: { id: 100, company: 'Acme', title: 'Engineer', location: 'Remote', deterministic_score: 80, ai_score: null },
    ...overrides,
  };
}

function render(application: ApplicationListItem, allTags: Tag[] = [TAG_A, TAG_B]) {
  TestBed.configureTestingModule({ providers: [provideRouter([{ path: '**', children: [] }])] });
  const fixture = TestBed.createComponent(ApplicationCardComponent);
  fixture.componentRef.setInput('application', application);
  fixture.componentRef.setInput('stages', []);
  fixture.componentRef.setInput('allTags', allTags);
  fixture.detectChanges();
  return fixture;
}

function plusButton(fixture: ReturnType<typeof render>): HTMLButtonElement {
  return (fixture.nativeElement as HTMLElement).querySelector('button[aria-label="Add tag"]') as HTMLButtonElement;
}

describe('ApplicationCardComponent tag picker', () => {
  it('is closed by default and opens on clicking "+"', () => {
    const fixture = render(appItem());
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[aria-label="New tag name"]')).toBeNull();

    plusButton(fixture).click();
    fixture.detectChanges();

    expect(el.querySelector('[aria-label="New tag name"]')).toBeTruthy();
  });

  it('lists only tags not already applied to the card', () => {
    const fixture = render(appItem({ tags: [TAG_A] }));
    plusButton(fixture).click();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    // TAG_A ("Remote") is still shown as an already-applied tag outside the picker...
    expect(el.querySelector('jae-tag')?.textContent).toContain('Remote');
    // ...but the picker's addable-tag list must exclude it and only offer TAG_B.
    const addableLabels = Array.from(el.querySelectorAll('li button')).map((b) => b.textContent?.trim());
    expect(addableLabels).toEqual(['Dream job']);
  });

  it('emits addTagRequested with the application and tag ids on selection, and closes the picker', () => {
    const fixture = render(appItem({ id: 7, tags: [] }));
    const emitted: { applicationId: number; tagId: number }[] = [];
    fixture.componentInstance.addTagRequested.subscribe((e) => emitted.push(e));

    plusButton(fixture).click();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const tagButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Dream job')!;
    tagButton.click();
    fixture.detectChanges();

    expect(emitted).toEqual([{ applicationId: 7, tagId: 2 }]);
    expect(el.querySelector('[aria-label="New tag name"]')).toBeNull();
  });

  it('emits createTagRequested with the trimmed new tag name', () => {
    const fixture = render(appItem({ id: 7 }));
    const emitted: { applicationId: number; name: string }[] = [];
    fixture.componentInstance.createTagRequested.subscribe((e) => emitted.push(e));

    plusButton(fixture).click();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const input = el.querySelector('[aria-label="New tag name"]') as HTMLInputElement;
    input.value = '  Follow-up  ';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    const addButton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.trim() === 'Add')!;
    addButton.click();

    expect(emitted).toEqual([{ applicationId: 7, name: 'Follow-up' }]);
  });

  it('closes the picker on Escape', () => {
    const fixture = render(appItem());
    plusButton(fixture).click();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[aria-label="New tag name"]')).toBeTruthy();

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();

    expect(el.querySelector('[aria-label="New tag name"]')).toBeNull();
  });

  it('does not let "+" clicks/mousedowns propagate to the card (no navigation/drag trigger)', () => {
    const fixture = render(appItem());
    const el = fixture.nativeElement as HTMLElement;
    const clickSpy = vi.fn();
    const mousedownSpy = vi.fn();
    el.addEventListener('click', clickSpy);
    el.addEventListener('mousedown', mousedownSpy);

    const button = plusButton(fixture);
    button.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
    button.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    expect(mousedownSpy).not.toHaveBeenCalled();
    expect(clickSpy).not.toHaveBeenCalled();
  });
});

describe('ApplicationCardComponent tag removal', () => {
  function removeButton(fixture: ReturnType<typeof render>, tagName: string): HTMLButtonElement {
    return (fixture.nativeElement as HTMLElement).querySelector(
      `button[aria-label="Remove tag ${tagName}"]`,
    ) as HTMLButtonElement;
  }

  it('renders the remove button INSIDE the tag chip, collapsed by default and revealed on hover', () => {
    const fixture = render(appItem({ tags: [TAG_A] }));
    const button = removeButton(fixture, 'Remote');

    expect(button).toBeTruthy();
    // The × lives inside the jae-tag chip itself (no separate external button next to it).
    const chip = button.closest('jae-tag') as HTMLElement;
    expect(chip).toBeTruthy();
    expect(chip.className).toContain('rounded-control');
    expect(chip.className).not.toContain('rounded-full');
    // Collapsed (width/opacity animated to 0) until the chip is hovered/focused.
    expect(button.className).toContain('w-0');
    expect(button.className).toContain('opacity-0');
    expect(button.className).toMatch(/group-hover/);
  });

  it('emits removeTagRequested with the application and tag ids on click', () => {
    const fixture = render(appItem({ id: 7, tags: [TAG_A, TAG_B] }));
    const emitted: { applicationId: number; tagId: number }[] = [];
    fixture.componentInstance.removeTagRequested.subscribe((e) => emitted.push(e));

    removeButton(fixture, 'Dream job').click();
    fixture.detectChanges();

    expect(emitted).toEqual([{ applicationId: 7, tagId: 2 }]);
  });

  it('does not let remove-button clicks/mousedowns propagate to the card (no navigation/drag trigger)', () => {
    const fixture = render(appItem({ tags: [TAG_A] }));
    const el = fixture.nativeElement as HTMLElement;
    const clickSpy = vi.fn();
    const mousedownSpy = vi.fn();
    el.addEventListener('click', clickSpy);
    el.addEventListener('mousedown', mousedownSpy);

    const button = removeButton(fixture, 'Remote');
    button.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
    button.dispatchEvent(new MouseEvent('click', { bubbles: true }));

    expect(mousedownSpy).not.toHaveBeenCalled();
    expect(clickSpy).not.toHaveBeenCalled();
  });
});

const APP: ApplicationListItem = {
  id: 1,
  stage: { id: 2, key: 'applied', display_name: 'Applied', group: 'open', order: 0 },
  days_in_stage: 14,
  tags: [],
  job: { id: 9, company: 'Acme', title: 'Systems Engineer', deterministic_score: 85 },
} as unknown as ApplicationListItem;

describe('ApplicationCardComponent compact', () => {
  let fixture: ComponentFixture<ApplicationCardComponent>;
  let ref: ComponentRef<ApplicationCardComponent>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [ApplicationCardComponent],
      providers: [provideRouter([])],
    });
    fixture = TestBed.createComponent(ApplicationCardComponent);
    ref = fixture.componentRef;
    ref.setInput('application', APP);
    ref.setInput('stages', [APP.stage]);
    ref.setInput('allTags', []);
  });

  it('full card shows the Move-to select and Add-tag button', () => {
    ref.setInput('compact', false);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('select')).not.toBeNull();
    expect(el.querySelector('[aria-label="Add tag"]')).not.toBeNull();
    expect(el.textContent).toContain('Acme');
  });

  it('compact card hides the select + picker but keeps company/title/days', () => {
    ref.setInput('compact', true);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('select')).toBeNull();
    expect(el.querySelector('[aria-label="Add tag"]')).toBeNull();
    expect(el.textContent).toContain('Acme');
    expect(el.textContent).toContain('Systems Engineer');
    expect(el.textContent).toContain('14d');
    expect(el.innerHTML).not.toMatch(/rounded-full|999px/);
  });
});
