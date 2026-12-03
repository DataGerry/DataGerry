import { Directive, inject } from '@angular/core';
import { NgSelectComponent } from '@ng-select/ng-select';

/**
 * Sends `null` to an ng-select typeahead when a typed search ends by closing or clearing,
 * so server-side pickers reload their unfiltered options.
 *
 *   <ng-select dgTypeaheadReset [typeahead]="searchTerms$"></ng-select>
 */
@Directive({
  selector: 'ng-select[dgTypeaheadReset]',
  standalone: true,
  host: {
    '(search)': 'onSearch($event.term)',
    '(close)': 'resetSearch()',
    '(clear)': 'resetSearch()'
  }
})
export class TypeaheadResetDirective {
  private readonly select = inject(NgSelectComponent);
  private hasSearchTerm = false;

  /* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

  onSearch(term: string): void {
    this.hasSearchTerm = !!term;
  }

  resetSearch(): void {
    if (!this.hasSearchTerm) {
      return;
    }

    this.hasSearchTerm = false;
    this.select.typeahead()?.next(null);
  }
}
