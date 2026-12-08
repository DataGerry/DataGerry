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
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { ReactiveFormsModule } from '@angular/forms';

import { CoreModule } from 'src/app/core/core.module';
import {
    RULE_WIZARD_DROPDOWN_HOST,
    RULE_WIZARD_FIELD_CHOICE_PROBLEM,
    RuleWizardStep
} from '../../models/rule-wizard.model';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Chooses which fields the group may change. */
@Component({
    selector: 'app-rule-wizard-fields-step',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './rule-wizard-fields-step.component.html',
    styleUrls: ['./rule-wizard-fields-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardFieldsStepComponent {
    private readonly state = inject(RuleWizardStateService);

    public readonly form = this.state.form;
    public readonly fieldClasses = this.state.fieldClasses;
    public readonly dropdownHost = RULE_WIZARD_DROPDOWN_HOST;

    public readonly fieldChoiceError = computed(() => {
        this.state.formVersion();

        return this.state.wasAttempted(RuleWizardStep.Fields) && this.state.missesFieldChoice()
            ? RULE_WIZARD_FIELD_CHOICE_PROBLEM
            : '';
    });
}
