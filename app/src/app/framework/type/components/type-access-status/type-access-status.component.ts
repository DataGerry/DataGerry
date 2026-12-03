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
import {
    ChangeDetectionStrategy,
    Component,
    ElementRef,
    OnDestroy,
    computed,
    inject,
    input,
    signal
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { CoreModule } from 'src/app/core/core.module';
import { ACCESS_OPERATIONS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { TYPE_ACCESS_OPERATION_LABELS, TypeAccessEntry, TypeAccessSummary } from '../../models/type-access-status.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Lets the pointer cross the gap between the chip and the card. */
const CLOSE_DELAY_MS = 200;

let nextId = 0;

@Component({
    selector: 'cmdb-type-access-status',
    imports: [CoreModule, RouterLink],
    templateUrl: './type-access-status.component.html',
    styleUrls: ['./type-access-status.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush,
    host: {
        '(mouseenter)': 'onPointerEnter()',
        '(mouseleave)': 'onPointerLeave()',
        '(focusin)': 'onFocusIn()',
        '(focusout)': 'onFocusOut($event)',
        '(document:click)': 'onDocumentClick($event)',
        '(document:keydown.escape)': 'onEscape()'
    }
})
export class TypeAccessStatusComponent implements OnDestroy {
    private readonly elementRef = inject(ElementRef<HTMLElement>);

    /** What the current user may do with the objects of the Type. */
    public readonly allowedOperations = input.required<AccessOperation[]>();
    public readonly canManageAssignments = input(false);
    /** The assignments reaching the Type; null hides the section. */
    public readonly typeAccess = input<TypeAccessEntry[] | null>(null);

    public readonly operations = ACCESS_OPERATIONS;
    public readonly operationLabels = TYPE_ACCESS_OPERATION_LABELS;
    public readonly assignmentsUrl = '/settings/access-data-rules/assignments';
    public readonly cardId = `type-access-card-${nextId++}`;

    public readonly open = signal(false);
    public readonly allowed = computed(() => new Set(this.allowedOperations()));
    public readonly summary = computed(() => this.summarize(this.allowed()));

    /** Opened by a click; stays open until clicked again, Escape or a click outside. */
    private pinned = false;
    private closeTimer?: ReturnType<typeof setTimeout>;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnDestroy(): void {
        clearTimeout(this.closeTimer);
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPointerEnter(): void {
        clearTimeout(this.closeTimer);
        this.open.set(true);
    }


    public onPointerLeave(): void {
        if (this.pinned) {
            return;
        }

        clearTimeout(this.closeTimer);
        this.closeTimer = setTimeout(() => this.open.set(false), CLOSE_DELAY_MS);
    }


    public onFocusIn(): void {
        this.open.set(true);
    }


    public onTriggerClick(): void {
        this.pinned = !this.pinned;
        this.open.set(this.pinned);
    }


    public onFocusOut(event: FocusEvent): void {
        if (!this.contains(event.relatedTarget)) {
            this.close();
        }
    }


    public onDocumentClick(event: MouseEvent): void {
        if (this.open() && !this.contains(event.target)) {
            this.close();
        }
    }


    public onEscape(): void {
        if (!this.open()) {
            return;
        }

        // Focusing the chip reopens the card, so it moves before the close.
        if (this.contains(document.activeElement)) {
            this.elementRef.nativeElement.querySelector('app-button button')?.focus();
        }

        this.close();
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private close(): void {
        clearTimeout(this.closeTimer);
        this.pinned = false;
        this.open.set(false);
    }


    private contains(target: EventTarget | null): boolean {
        return target instanceof Node && this.elementRef.nativeElement.contains(target);
    }


    private summarize(allowed: Set<AccessOperation>): TypeAccessSummary {
        if (ACCESS_OPERATIONS.every(operation => allowed.has(operation))) {
            return { label: 'Full access', tone: 'success', icon: 'fas fa-check-circle' };
        }

        if (allowed.size === 0) {
            return { label: 'No access', tone: 'neutral', icon: 'fas fa-ban' };
        }

        if (allowed.size === 1 && allowed.has('view')) {
            return { label: 'View only', tone: 'warning', icon: 'fas fa-eye' };
        }

        return { label: 'Partial access', tone: 'warning', icon: 'fas fa-adjust' };
    }
}
