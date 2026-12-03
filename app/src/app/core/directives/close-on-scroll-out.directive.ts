/*
* DATAGERRY - OpenSource Enterprise CMDB
* Copyright (C) 2026 becon GmbH
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU Affero General Public License as
* published by the Free Software Foundation, either version 3 of the
* License, or (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU Affero General Public License for more details.
*
* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { Directive, OnDestroy, inject } from '@angular/core';
import { DOCUMENT } from '@angular/common';
import { NgSelectComponent } from '@ng-select/ng-select';

import { isScrolledOutOfView } from '../utils/select-panel.util';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Closes an open list once a scrolling container has moved its select out of view. */
@Directive({
  selector: 'ng-select[dgCloseOnScrollOut]',
  standalone: true,
  host: {
    '(open)': 'watchScroll()',
    '(close)': 'unwatchScroll()'
  }
})
export class CloseOnScrollOutDirective implements OnDestroy {
  private readonly select = inject(NgSelectComponent);
  private readonly document = inject(DOCUMENT);

  /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

  ngOnDestroy(): void {
    this.unwatchScroll();
  }

  /* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

  watchScroll(): void {
    this.document.addEventListener('scroll', this.onScroll, { capture: true, passive: true });
  }

  unwatchScroll(): void {
    this.document.removeEventListener('scroll', this.onScroll, { capture: true });
  }

  /* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

  /** The list renders in an overlay outside the select, so scrolling the list itself never gets here. */
  private readonly onScroll = (event: Event): void => {
    const container = event.target;

    if (container instanceof Element && container.contains(this.select.element)
      && isScrolledOutOfView(this.select.element, container)) {
      this.select.close();
    }
  };
}
