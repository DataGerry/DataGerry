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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/

import { Component, inject, Input, OnChanges, OnDestroy, SimpleChanges, ChangeDetectionStrategy } from '@angular/core';
import { User } from '../../../models/user';
import { UserService } from '../../../services/user.service';
import { ReplaySubject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

@Component({
    selector: 'cmdb-user-compact',
    templateUrl: './user-compact.component.html',
    styleUrls: ['./user-compact.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class UserCompactComponent implements OnChanges, OnDestroy {

  private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

  @Input() public user: Partial<User> | null = null;
  @Input() public userID: number | null = null;
  @Input() public prefetchedUser: Partial<User> | null = null;

  /** Set when the user cannot be read, e.g. without the right to view other users. */
  public unavailable = false;

  private readonly userService = inject(UserService);

  public ngOnChanges(changes: SimpleChanges): void {
    if (changes.prefetchedUser && this.prefetchedUser) {
      this.user = this.prefetchedUser;
      return;
    }

    if (this.prefetchedUser) {
      return;
    }

    if (changes.userID && this.userID) {
      this.unavailable = false;
      this.userService.getUser(this.userID).pipe(takeUntil(this.subscriber)).subscribe({
        next: (user: User) => this.user = user,
        error: () => this.unavailable = true
      });
    }
  }

  public ngOnDestroy(): void {
    this.subscriber?.next();
    this.subscriber?.complete();
  }

}
