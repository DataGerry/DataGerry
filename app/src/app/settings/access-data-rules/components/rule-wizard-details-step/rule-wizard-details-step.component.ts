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
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { FormControl, ReactiveFormsModule } from '@angular/forms';

import { CoreModule } from 'src/app/core/core.module';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import { SCOPE_ROLE_NAME_MAX_LENGTH } from '../../models/scope-role.model';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { ACCESS_COMMENT_HINT, commentError } from '../../utils/access-comment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Names the scope role and takes the optional notes. */
@Component({
    selector: 'app-rule-wizard-details-step',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './rule-wizard-details-step.component.html',
    styleUrls: ['./rule-wizard-details-step.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardDetailsStepComponent {
    private readonly state = inject(RuleWizardStateService);

    public readonly form = this.state.form;
    public readonly commentHint = ACCESS_COMMENT_HINT;

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** An empty name is allowed; it is filled in from the answers before the review. */
    public nameError(): string {
        this.state.formVersion();
        const control = this.form.controls.role_name;

        if (!control.touched || control.valid || !control.value.trim()) {
            return '';
        }

        return control.hasError('maxlength') ? `Use at most ${SCOPE_ROLE_NAME_MAX_LENGTH} characters.` : 'Enter a name.';
    }


    public lengthError(control: FormControl<string>): string {
        this.state.formVersion();

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }


    public commentError(): string {
        this.state.formVersion();

        return commentError(this.form.controls.comment);
    }
}
