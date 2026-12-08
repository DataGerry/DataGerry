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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

import { ChangeDetectionStrategy, Component, input } from '@angular/core';

import { TourFlowNode } from '../../models/onboarding-tour.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A short left-to-right diagram; it stacks top to bottom in a narrow card. */
@Component({
    selector: 'cmdb-onboarding-tour-flow',
    templateUrl: './onboarding-tour-flow.component.html',
    styleUrls: ['./onboarding-tour-flow.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class OnboardingTourFlowComponent {
    public readonly nodes = input.required<TourFlowNode[]>();
    public readonly label = input.required<string>();
}
