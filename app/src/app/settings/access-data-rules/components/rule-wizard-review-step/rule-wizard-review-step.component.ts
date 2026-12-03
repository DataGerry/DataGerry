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
import { ChangeDetectionStrategy, Component, computed, inject, output } from '@angular/core';

import { ButtonSize, ButtonVariant } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
import { RuleWizardReviewRow, RuleWizardStep } from '../../models/rule-wizard.model';
import { RuleWizardCheckService } from '../../services/rule-wizard-check.service';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { AssignmentSimulationComponent } from '../assignment-simulation/assignment-simulation.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Sums up the rule and previews what it reaches before it is created. */
@Component({
    selector: 'app-rule-wizard-review-step',
    imports: [CoreModule, AssignmentSimulationComponent],
    templateUrl: './rule-wizard-review-step.component.html',
    styleUrls: ['./rule-wizard-review-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardReviewStepComponent {
    public readonly changeStep = output<RuleWizardStep>();

    private readonly state = inject(RuleWizardStateService);
    public readonly check = inject(RuleWizardCheckService);

    public readonly isSaving = this.state.isSaving;
    public readonly typeLabels = this.state.typeLabels;
    /** Touch screens get 44px targets; a link button stays 24px tall, so they get the ghost one. */
    private readonly isTouch = isTouchScreen();
    public readonly inlineButtonSize: ButtonSize = this.isTouch ? 'lg' : 'sm';
    public readonly changeButtonVariant: ButtonVariant = this.isTouch ? 'ghost' : 'link';
    public readonly changeButtonSize: ButtonSize = this.isTouch ? 'lg' : 'sm';

    public readonly rows = computed<RuleWizardReviewRow[]>(() => {
        this.state.formVersion();
        this.state.fieldClasses();

        return [
            { label: 'User group', value: this.state.groupLabel(), step: RuleWizardStep.Group },
            { label: 'Members may', value: this.state.operationsText(), step: RuleWizardStep.Access },
            { label: 'Types', value: this.state.typesText(), step: RuleWizardStep.Access },
            { label: 'Objects', value: this.state.scopeText(), step: RuleWizardStep.Objects },
            { label: 'Fields they may change', value: this.state.fieldsText(), step: RuleWizardStep.Fields },
            { label: 'Scope role', value: this.state.form.controls.role_name.value.trim(), step: RuleWizardStep.Details }
        ];
    });

    public readonly idleMessage = computed(() => {
        this.state.formVersion();

        return this.state.form.controls.role_name.valid
            ? 'The rule is checked when this step opens.'
            : 'Enter a scope role name to check the rule.';
    });

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onChange(step: RuleWizardStep): void {
        this.changeStep.emit(step);
    }


    public onRetryCheck(): void {
        this.check.retry();
    }
}
