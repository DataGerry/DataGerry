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
import { RULE_WIZARD_DROPDOWN_HOST } from '../../models/rule-wizard.model';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { describeMembers } from '../../utils/rule-wizard-form.utils';
import { matchesGroupSearch } from '../../utils/rule-wizard.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Picks the user group and shows who gets the rights. */
@Component({
    selector: 'app-rule-wizard-group-step',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './rule-wizard-group-step.component.html',
    styleUrls: ['./rule-wizard-group-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardGroupStepComponent {
    private readonly state = inject(RuleWizardStateService);

    public readonly form = this.state.form;
    public readonly groupOptions = this.state.groupOptions;
    public readonly dropdownHost = RULE_WIZARD_DROPDOWN_HOST;
    public readonly groupSearch = matchesGroupSearch;

    public readonly selectedGroup = computed(() => {
        this.state.formVersion();
        const groupId = this.form.controls.group_id.value;

        return this.groupOptions().find(group => group.public_id === groupId) ?? null;
    });

    public readonly membersNote = computed(() => describeMembers(this.selectedGroup()?.members));

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public groupError(): string {
        this.state.formVersion();
        const control = this.form.controls.group_id;

        return control.touched && control.invalid ? 'Select a user group.' : '';
    }
}
