import { ComponentRef } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { KanbanColumnComponent } from './kanban-column.component';
import { PipelinePrefsService } from './pipeline-prefs.service';
import { PipelineStage } from '../../api/models/pipeline-stage';

const STAGE: PipelineStage = { id: 2, key: 'applied', display_name: 'Applied', group: 'open', order: 0 };

describe('KanbanColumnComponent compact toggle', () => {
  let fixture: ComponentFixture<KanbanColumnComponent>;
  let ref: ComponentRef<KanbanColumnComponent>;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      imports: [KanbanColumnComponent],
      providers: [provideRouter([]), PipelinePrefsService],
    });
    fixture = TestBed.createComponent(KanbanColumnComponent);
    ref = fixture.componentRef;
    ref.setInput('stage', STAGE);
    ref.setInput('applications', []);
    ref.setInput('stages', [STAGE]);
    ref.setInput('allTags', []);
    ref.setInput('dropListId', 'stage-2');
    ref.setInput('connectedListIds', []);
    fixture.detectChanges();
  });

  it('header toggle flips compact() and aria-pressed for that stage', () => {
    const prefs = TestBed.inject(PipelinePrefsService);
    const button: HTMLButtonElement = fixture.nativeElement.querySelector('header button');
    expect(button.getAttribute('aria-pressed')).toBe('false');
    button.click();
    fixture.detectChanges();
    expect(prefs.isCompact(2)).toBe(true);
    expect(button.getAttribute('aria-pressed')).toBe('true');
    expect(button.outerHTML).not.toMatch(/rounded-full|999px/);
  });
});
