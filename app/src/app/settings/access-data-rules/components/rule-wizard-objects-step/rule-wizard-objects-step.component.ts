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

import { RULE_WIZARD_DROPDOWN_HOST, RULE_WIZARD_OBJECT_CHOICES } from '../../models/rule-wizard.model';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { RuleWizardChoiceGroupComponent } from '../rule-wizard-choice-group/rule-wizard-choice-group.component';
import { ScopeBuilderComponent } from '../scope-builder/scope-builder.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Narrows the rule to every object or to the objects that match conditions. */
@Component({
    selector: 'app-rule-wizard-objects-step',
    imports: [RuleWizardChoiceGroupComponent, ScopeBuilderComponent],
    templateUrl: './rule-wizard-objects-step.component.html',
    styleUrls: ['./rule-wizard-objects-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardObjectsStepComponent {
    private readonly state = inject(RuleWizardStateService);

    public readonly scopeRows = this.state.scopeRows;
    public readonly catalogue = this.state.catalogue;
    public readonly fieldOptions = this.state.fieldOptions;
    public readonly scopeError = this.state.scopeError;
    public readonly dropdownHost = RULE_WIZARD_DROPDOWN_HOST;
    public readonly objectChoices = RULE_WIZARD_OBJECT_CHOICES;

    public readonly allObjects = computed(() => {
        this.state.formVersion();

        return this.state.form.controls.allObjects.value;
    });

    public readonly hasRows = computed(() => {
        this.state.formVersion();

        return this.scopeRows.length > 0;
    });

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onScopeModeChange(allObjects: boolean): void {
        this.state.setAllObjects(allObjects);
    }
}
