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
import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-content-header',
    templateUrl: './content-header.component.html',
    styleUrls: ['./content-header.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ContentHeaderComponent {
    @Input() public title: string;
    @Input() public separator: boolean = true;

    public currentIcon: string;

    @Input()
    public set faIcon(value: string) {
        this.currentIcon = value === undefined ? 'cube' : value;
    }

    public get faIcon(): string {
        return this.currentIcon === undefined ? 'cube' : this.currentIcon;
    }
}
