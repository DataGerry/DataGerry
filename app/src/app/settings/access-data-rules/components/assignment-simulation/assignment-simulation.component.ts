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
import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';

import { CoreModule } from 'src/app/core/core.module';
import {
    SIMULATION_DETAIL_TABS,
    SIMULATION_WARNING_LABELS,
    SimulationDetailTab,
    SimulationMemberRow,
    SimulationState,
    SimulationTypeRow
} from '../../models/assignment-simulation.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A compact summary of what an assignment would reach; the details scroll inside a fixed-height box. */
@Component({
    selector: 'app-assignment-simulation',
    imports: [CoreModule],
    templateUrl: './assignment-simulation.component.html',
    styleUrls: ['./assignment-simulation.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentSimulationComponent {
    public readonly state = input.required<SimulationState>();
    public readonly typeLabels = input<ReadonlyMap<number, string>>(new Map());
    /** What is missing before the assignment can be counted. */
    public readonly idleMessage = input('Pick a user group and a scope role to see which objects they would reach.');
    /** A stored assignment moved to another group: the new group gains and the old group loses. */
    public readonly groupChanged = input(false);

    public readonly detailTabs = SIMULATION_DETAIL_TABS;
    public readonly activeTab = signal<SimulationDetailTab>('types');

    public readonly result = computed(() => this.state().result);
    public readonly isCounting = computed(() => this.state().status === 'counting');

    public readonly typeRows = computed<SimulationTypeRow[]>(() => {
        const entries = this.result()?.by_type ?? [];
        const largest = Math.max(1, ...entries.map(entry => entry.count));

        return entries.map(entry => ({
            type_id: entry.type_id,
            label: this.typeLabels().get(entry.type_id) ?? `Type ${entry.type_id}`,
            count: entry.count,
            share: Math.round((entry.count / largest) * 100)
        }));
    });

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

    public readonly tabCounts = computed<Record<SimulationDetailTab, number>>(() => ({
        types: this.typeRows().length,
        samples: this.result()?.samples.length ?? 0,
        members: this.result()?.members.member_count ?? 0
    }));

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onTabChange(tab: SimulationDetailTab): void {
        this.activeTab.set(tab);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public typeLabel(typeId: number): string {
        return this.typeLabels().get(typeId) ?? `Type ${typeId}`;
    }


    public warningLabel(code: string): string {
        return SIMULATION_WARNING_LABELS[code] ?? '';
    }
}
