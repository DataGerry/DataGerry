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

import { Component, Input, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { BaseSectionComponent } from '../base-section/base-section.component';
import { TypeService } from '../../../services/type.service';
import { CmdbMode } from '../../../modes.enum';
import { CmdbType, CmdbTypeSection } from '../../../models/cmdb-type';
import { ReplaySubject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { ToastService } from '../../../../layout/toast/toast.service';

@Component({
    selector: 'cmdb-reference-section',
    templateUrl: './reference-section.component.html',
    styleUrls: ['./reference-section.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ReferenceSectionComponent extends BaseSectionComponent implements OnDestroy {

  private subscriber: ReplaySubject<void> = new ReplaySubject<void>();
  public referencedType: CmdbType;

  @Input('section')
  public set Section(section: CmdbTypeSection) {
    this.section = section;
    if (this.section?.reference?.type_id) {
      this.loadRefType();
    }
  }

  constructor(private typeService: TypeService, private toast: ToastService) {
    super();
  }




  public loadRefType(): void {
    if (this.mode === CmdbMode.View) {
      this.typeService.getType(this.section.reference.type_id).pipe(takeUntil(this.subscriber))
        .subscribe({
          next: (apiResponse: CmdbType) => {
            this.referencedType = apiResponse;
          },
          error: (error) => {
            this.toast.error(error.error.message, { headerName: 'Error when setting the reference' });
          }
        }
        );
    }
  }

  public get referenceField(): any {
    return this.fields?.find(f => f.name === `${ this.section.name }-field`);
  }

  public getFieldByName(name: string) {
    const field: any = this.referencedFields.find(f => f?.name === name);
    if (!field) {
      return null;
    }
    switch (field.type) {
      case 'ref': {
        field.default = parseInt(field.default, 10);
        break;
      }
      default: {
        field.default = field?.value;
        break;
      }
    }
    return field;
  }

  public getValueByName(name: string) {
    const fieldFound = this.referencedFields.find(field => field?.name === name);
    if (fieldFound === undefined) {
      return {};
    }
    return fieldFound.value;
  }


  /** A change log entry may leave out the referenced object's fields. */
  private get referencedFields(): any[] {
    return this.referenceField?.references?.fields ?? [];
  }


  public ngOnDestroy(): void {
    this.subscriber?.next();
    this.subscriber?.complete();
  }


}
