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
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import {
    SimulationMemberRow,
    SimulationState,
    SimulationTypeRow
} from '../../models/assignment-simulation.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** What an assignment would reach, as POST /access/assignments/simulate answers it. */
@Component({
    selector: 'app-assignment-simulation',
    templateUrl: './assignment-simulation.component.html',
    styleUrls: ['./assignment-simulation.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentSimulationComponent {
    public readonly state = input.required<SimulationState>();
    public readonly typeLabels = input<ReadonlyMap<number, string>>(new Map());

    public readonly result = computed(() => this.state().result);

    public readonly typeRows = computed<SimulationTypeRow[]>(() => (this.result()?.by_type ?? []).map(entry => ({
        type_id: entry.type_id,
        label: this.typeLabel(entry.type_id),
        count: entry.count
    })));

    /** Per-member counts when the scope holds a user token, else the listed members. */
    public readonly memberRows = computed<SimulationMemberRow[]>(() => {
        const members = this.result()?.members;
        const names = new Map((members?.members ?? []).map(member => [member.user_id, member.user_name]));

        if (members?.simulated_members) {
            return members.simulated_members.map(member => ({
                user_id: member.user_id,
                label: names.get(member.user_id) ?? `User ${member.user_id}`,
                count: member.count
            }));
        }

        return (members?.members ?? []).map(member => ({ user_id: member.user_id, label: member.user_name, count: null }));
    });

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public typeLabel(typeId: number): string {
        return this.typeLabels().get(typeId) ?? `Type ${typeId}`;
    }
}
