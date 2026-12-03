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
import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { CoreModule } from 'src/app/core/core.module';
import { RuleWizardChoice } from '../../models/rule-wizard.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A two-way choice shown as option cards; each card is a core radio whose label covers the card. */
@Component({
    selector: 'app-rule-wizard-choice-group',
    imports: [CoreModule, FormsModule],
    templateUrl: './rule-wizard-choice-group.component.html',
    styleUrls: ['./rule-wizard-choice-group.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardChoiceGroupComponent {
    /** Radio group name; also prefixes the radio ids, so it must be unique in the dialog. */
    public readonly name = input.required<string>();
    public readonly ariaLabel = input.required<string>();
    public readonly choices = input.required<readonly RuleWizardChoice[]>();
    public readonly value = input.required<boolean>();
    public readonly valueChange = output<boolean>();

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onChoose(value: boolean): void {
        if (value !== this.value()) {
            this.valueChange.emit(value);
        }
    }
}
