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
import { Component, ChangeDetectionStrategy } from '@angular/core';

import { RenderFieldComponent } from '../components.fields';
import { suggestedWebUrl } from 'src/app/core/utils/web-link.util';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    templateUrl: './link.component.html',
    styleUrls: ['./link.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class LinkComponent extends RenderFieldComponent {

    public get showErrors(): boolean {
        return this.controller.invalid && (this.controller.dirty || this.controller.touched);
    }


    /** A scheme-less entry the user most likely meant as https; offered, never applied silently. */
    public get suggestion(): string | null {
        return this.controller.errors?.webLink ? suggestedWebUrl(this.controller.value) : null;
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public applySuggestion(address: string, input: HTMLInputElement): void {
        this.controller.setValue(address);
        this.controller.markAsDirty();
        input.focus();
    }
}
