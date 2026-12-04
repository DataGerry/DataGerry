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

import { Component, Input, OnDestroy, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';

import { finalize } from 'rxjs';

import { ToastService } from '../../../layout/toast/toast.service';

import { CmdbMode } from '../../modes.enum';

import { LoaderService } from 'src/app/core/services/loader.service';
import { CmdbRelation } from '../../models/relation.model';
import { RelationService } from '../../services/relaion.service';
import { ValidationService } from 'src/app/framework/builder/services/validation.service';
import { BuilderWizardBlockingState } from 'src/app/framework/builder/wizard/builder-wizard-blocking.state';

@Component({
    selector: 'cmdb-relation-builder',
    templateUrl: './relation-builder.component.html',
    styleUrls: ['./relation-builder.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class RelationBuilderComponent implements OnInit, OnDestroy {
  @Input() public relationInstance: CmdbRelation;
  @Input() public mode: CmdbMode = CmdbMode.Create;
  @Input() public stepIndex: number = 0;
  @Input() public availableTypes: any[] = [];
  public modes = CmdbMode;

  public types: any[] = [];

  /** Canvas states that block Save. */
  public readonly blocking = new BuilderWizardBlockingState(this.validationService);

  public basicValid: boolean = true;
  public contentValid: boolean = true;
  public metaValid: boolean = true;
  public accessValid: boolean = true;

  public isLoading$ = this.loaderService.isLoading$;
  public readonly isEditMode = this.route.snapshot.routeConfig?.path?.startsWith('edit') ?? false;

  constructor(
    private router: Router,
    private relationService: RelationService,
    private toast: ToastService,
    private validationService: ValidationService,
    private loaderService: LoaderService,
    private route: ActivatedRoute
  ) { 
    if(this.isEditMode){
      this.mode = CmdbMode.Edit
    }

  }

  ngOnInit(): void {
    if (this.mode === CmdbMode.Create) {
      this.relationInstance = new CmdbRelation();
    }
  }

  ngOnDestroy(): void {
    this.blocking.destroy();
  }



  /**
   * Flattens the sections for the API. A section's fields are field objects while the builder has
   * hydrated them and plain names otherwise, so both shapes have to survive the round trip.
   */
  private formatSections(sections: any[]): any[] {
    return (sections ?? []).map(section => ({
      type: section.type,
      name: section.name,
      label: section.label,
      fields: (section.fields ?? []).map(field =>
        typeof field === 'object' && field !== null ? field.name : field
      )
    }));
  }



  /**
   * Get type name by ID from available types
   */
  private getTypeNameById(typeId: number): string {
    // First try to look up the type in the passed availableTypes array
    if (this.availableTypes && this.availableTypes.length > 0) {
      const foundType = this.availableTypes.find(type => type.public_id === typeId);
      return foundType ? foundType.label : `Type ${typeId}`;
    }
    
    // Fallback to local types array if availableTypes is not passed
    if (this.types && this.types.length > 0) {
      const foundType = this.types.find(type => type.public_id === typeId);
      return foundType ? foundType.label : `Type ${typeId}`;
    }
    
    return `Type ${typeId}`;
  }

  /**
   * Get display text for types with ellipsis when space is limited
   */
  public getTypeDisplayText(typeIds: number[]): string {
    if (!typeIds || typeIds.length === 0) {
      return 'No types selected';
    }

    // Look up actual type names
    const typeNames = typeIds.map(id => this.getTypeNameById(id));
    
    if (typeNames.length === 1) {
      return typeNames[0];
    } else if (typeNames.length === 2) {
      return typeNames.join(', ');
    } else {
      return `${typeNames.slice(0, 2).join(', ')}...`;
    }
  }

  /**
   * Get tooltip text with all type names
   */
  public getTypeTooltipText(typeIds: number[]): string {
    if (!typeIds || typeIds.length === 0) {
      return 'No types selected';
    }

    // Look up actual type names
    const typeNames = typeIds.map(id => this.getTypeNameById(id));
    return typeNames.join(', ');
  }

  saveRelation(): void {
    if (!this.basicValid || !this.contentValid || this.blocking.blocked) {
      this.toast.error('Mandatory fields are missing. Please complete all required fields.');
      return;
  }



    const formattedInstance: CmdbRelation = {
      ...this.relationInstance,
      relation_name: this.relationInstance.relation_name,

      parent_type_ids: this.relationInstance.parent_type_ids,
      child_type_ids: this.relationInstance.child_type_ids,

      description: this.relationInstance.description || '',
      sections: this.formatSections(this.relationInstance.sections),
      fields: this.relationInstance.fields || []
    };

    if (this.mode === CmdbMode.Create) {
      this.loaderService.show();
      this.relationService.postRelation(formattedInstance)
        .pipe(finalize(() => this.loaderService.hide()))
        .subscribe({
          next: (createdRelation: CmdbRelation) => {
            this.toast.success(`Relation created with ID: ${createdRelation.public_id}`);
            this.router.navigate(['/framework/relation'], { queryParams: { created: createdRelation.public_id } });
          },
          error: (err) => {
            this.toast.error(err?.error?.message);
          }
        });
    } else {
      this.loaderService.show();
      this.relationService.putRelation(formattedInstance)
        .pipe(finalize(() => this.loaderService.hide()))
        .subscribe({
          next: (updated: CmdbRelation) => {
            this.toast.success(`Relation updated (ID: ${updated.public_id})`);
            this.router.navigate(['/framework/relation'], { queryParams: { edited: updated.public_id } });
          },
          error: (err) => {
            this.toast.error(err?.error?.message);
          }
        });
    }
  }
}
