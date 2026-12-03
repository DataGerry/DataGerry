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
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { RuleWizardRailStep, RuleWizardStep } from '../../models/rule-wizard.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Lists the wizard steps with the answer given in each; narrow screens get a compact step count instead. */
@Component({
    selector: 'app-rule-wizard-rail',
    templateUrl: './rule-wizard-rail.component.html',
    styleUrls: ['./rule-wizard-rail.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardRailComponent {
    public readonly steps = input.required<RuleWizardRailStep[]>();
    public readonly stepSelect = output<RuleWizardStep>();

    public readonly currentIndex = computed(() => this.steps().findIndex(item => item.state === 'current'));
    public readonly currentLabel = computed(() => this.steps()[this.currentIndex()]?.label ?? '');

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSelect(item: RuleWizardRailStep): void {
        if (item.reachable && item.state !== 'current') {
            this.stepSelect.emit(item.step);
        }
    }
}
