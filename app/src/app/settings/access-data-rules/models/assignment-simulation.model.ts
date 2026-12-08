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
import { AssignmentScope } from './assignment.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** POST /access/assignments/check; the answer has the same shape, its scope cast and canonical. */
export interface AssignmentScopeCheck {
    role_id: number;
    scope: AssignmentScope;
}

export interface AssignmentSimulationRequest {
    group_id: number;
    role_id: number;
    scope: AssignmentScope;
    /** The stored assignment a change is compared with. */
    assignment_id?: number;
}

export interface SimulationSample {
    public_id: number;
    type_id: number;
    summary: string;
}

export interface SimulationTypeCount {
    type_id: number;
    count: number;
}

export interface SimulationDelta {
    count: number;
    samples: SimulationSample[];
}

export interface SimulationMember {
    user_id: number;
    user_name: string;
}

export interface SimulatedMember {
    user_id: number;
    count: number;
}

export interface SimulationMembers {
    member_count: number;
    /** Only for callers holding base.user-management.user.view. */
    members?: SimulationMember[];
    /** Only for a scope with a user token, and for callers holding base.user-management.user.view. */
    simulated_members?: SimulatedMember[];
    /** True when a user-token scope was counted for the first active members only. */
    truncated: boolean;
}

export interface SimulationWarning {
    code: string;
    message: string;
}

/** Short names shown before a warning's message; a code without one shows the message alone. */
export const SIMULATION_WARNING_LABELS: Readonly<Record<string, string>> = {
    stored_scope_stale: 'Stored scope out of date'
};

/** What an assignment would reach; every number counts only objects the caller may view. */
export interface AssignmentSimulation {
    group_id: number;
    role_id: number;
    scope: AssignmentScope;
    within_callers_view: boolean;
    total: number;
    by_type: SimulationTypeCount[];
    samples: SimulationSample[];
    members: SimulationMembers;
    newly_restricted_types: number[];
    warnings: SimulationWarning[];
    gained?: SimulationDelta;
    lost?: SimulationDelta;
}

export type SimulationStatus = 'idle' | 'counting' | 'done' | 'invalid' | 'timeout' | 'failed';

export interface SimulationState {
    status: SimulationStatus;
    result: AssignmentSimulation | null;
    /** The request the result answers, serialised; a save reuses a result only for the same request. */
    requestKey: string;
    error: string;
}

export interface SimulationTypeRow {
    type_id: number;
    label: string;
    count: number;
    /** Share of the largest Type, 0 to 100, for the bar. */
    share: number;
}

export interface SimulationMemberRow {
    user_id: number;
    label: string;
    count: number | null;
}

export type SimulationDetailTab = 'types' | 'samples' | 'members';

export interface SimulationDetailTabOption {
    id: SimulationDetailTab;
    label: string;
}

export const SIMULATION_DETAIL_TABS: readonly SimulationDetailTabOption[] = [
    { id: 'types', label: 'By Type' },
    { id: 'samples', label: 'Examples' },
    { id: 'members', label: 'Members' }
];
