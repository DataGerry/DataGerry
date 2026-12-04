import { ChangeDetectionStrategy, Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { NgSelectComponent, NgSelectModule } from '@ng-select/ng-select';
import { Subject } from 'rxjs';

import { TypeaheadResetDirective } from './typeahead-reset.directive';

describe('TypeaheadResetDirective', () => {
    let typeahead: Subject<string>;
    let emitted: (string | null)[];
    let directive: TypeaheadResetDirective;

    beforeEach(() => {
        typeahead = new Subject<string>();
        emitted = [];
        typeahead.subscribe((term) => emitted.push(term));

        TestBed.configureTestingModule({
            providers: [{ provide: NgSelectComponent, useValue: { typeahead: () => typeahead } }]
        });
        directive = TestBed.runInInjectionContext(() => new TypeaheadResetDirective());
    });

    it('resets the typeahead when a typed search is closed', () => {
        directive.onSearch('rack');
        directive.resetSearch();

        expect(emitted).toEqual([null]);
    });

    it('resets only once per typed search', () => {
        directive.onSearch('rack');
        directive.resetSearch();
        directive.resetSearch();

        expect(emitted).toEqual([null]);
    });

    it('does not emit when nothing was typed, so no extra request is made', () => {
        directive.resetSearch();

        expect(emitted).toEqual([]);
    });

    it('does not emit after the search was emptied by typing', () => {
        directive.onSearch('rack');
        directive.onSearch('');
        directive.resetSearch();

        expect(emitted).toEqual([]);
    });
});

@Component({
    template: '<ng-select dgTypeaheadReset [items]="[]" [typeahead]="searchTerms$"></ng-select>',
    imports: [NgSelectModule, TypeaheadResetDirective],
    changeDetection: ChangeDetectionStrategy.Eager
})
class TypeaheadHostComponent {
    public readonly searchTerms$ = new Subject<string>();
}

describe('TypeaheadResetDirective on an ng-select', () => {
    it('reloads the full list when a typed search is closed', () => {
        const fixture = TestBed.createComponent(TypeaheadHostComponent);
        fixture.detectChanges();
        const terms: (string | null)[] = [];
        fixture.componentInstance.searchTerms$.subscribe((term) => terms.push(term));
        const select = fixture.debugElement.query(By.directive(NgSelectComponent)).componentInstance as NgSelectComponent;

        select.filter('rack');
        select.close();

        expect(terms).toEqual(['rack', null]);
    });
});
