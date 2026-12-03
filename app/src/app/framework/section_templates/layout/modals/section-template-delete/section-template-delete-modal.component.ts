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
import { Component, inject, Input, ChangeDetectionStrategy } from '@angular/core';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { CmdbSectionTemplate } from 'src/app/framework/models/cmdb-section-template';
import { GlobalTemplateCounts } from '../../../section-template.component';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-section-template-delete-modal',
    templateUrl: './section-template-delete-modal.component.html',
    styleUrls: ['./section-template-delete-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class SectionTemplateDeleteModalComponent {

  @Input() 
  public sectionTemplate: CmdbSectionTemplate;

  /** Null when the template is not global, so no counts were fetched. */
  @Input()
  public templateCounts: GlobalTemplateCounts | null = null;

  public readonly activeModal = inject(NgbActiveModal);
}