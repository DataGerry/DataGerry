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

import { Component, inject, OnDestroy, OnInit, TemplateRef, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { TableRowLinkService } from '../services/table-row-link.service';
import { ReplaySubject, Subject } from 'rxjs';
import { ObjectService } from '../services/object.service';
import { CmdbObject } from '../models/cmdb-object';
import { RenderResult } from '../models/cmdb-render';
import { APIGetMultiResponse } from '../../services/models/api-response';
import { Column, Sort, SortDirection } from '../../layout/table/table.types';
import { CollectionParameters } from '../../services/models/api-parameter';
import { debounceTime, distinctUntilChanged, finalize, takeUntil, tap } from 'rxjs/operators';
import { ToastService } from '../../layout/toast/toast.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { unmaskTableSearch } from 'src/app/core/utils/table-search.utils';
import { NOTHING_SHARED_MESSAGE } from 'src/app/core/models/user-group.model';
import { isAdministrator } from 'src/app/core/utils/administrator.util';
import { AuthService } from 'src/app/modules/auth/services/auth.service';

@Component({
    selector: 'cmdb-object',
    templateUrl: './object.component.html',
    styleUrls: ['./object.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ObjectComponent implements OnInit, OnDestroy {

  /**
   * Component un-subscriber.
   * @private
   */
  private subscriber: ReplaySubject<void>;

  /**
   * HTML ID of the table.
   */
  public readonly id: string = 'type-list-table';

  /**
   * Empty table info.
   */
  public readonly emptyTableInformation: string = 'No objects found!';

  /**
   * Default table info.
   */
  public readonly loadingTableInformation: string = 'Objects loading...';

  /**
   * Table info.
   */
  public tableInformation: string = this.emptyTableInformation;

  /**
   * Displayed objects.
   */
  public objects: Array<CmdbObject | RenderResult> = [];

  /**
   * API Response of the objects call.
   */
  public objectsAPIResponse: APIGetMultiResponse<CmdbObject | RenderResult>;

  /**
   * Total number of objects in the database.
   */
  public totalObjects: number = 0;

  /**
   * Columns at the beginning of the loading.
   */
  public initialVisibleColumns: Array<string> = [];

  /**
   * Table columns definition.
   */
  public columns: Array<Column> = [];

  /**
   * Begin with first page.
   */
  public readonly initPage: number = 1;
  public page: number = this.initPage;

  /**
   * Max number of types per site.
   * @private
   */
  public readonly rowLinkService = inject(TableRowLinkService);
  private readonly authService = inject(AuthService);
  private readonly initLimit: number = 25;
  public limit: number = this.initLimit;

  /**
   * Term from the table search input.
   */
  public searchTerm: string;

  /**
   * Default sort filter.
   */
  public sort: Sort = { name: 'public_id', order: SortDirection.DESCENDING } as Sort;

  /**
   * Loading indicator.
   */
  public loading: boolean = false;

  /**
   * Table Template: Active column.
   */
  @ViewChild('activeTemplate', { static: true }) activeTemplate: TemplateRef<any>;

  /**
   * Table Template: Type name column.
   */
  @ViewChild('typeNameTemplate', { static: true }) typeNameTemplate: TemplateRef<any>;

  /**
   * Table Template: Type date column.
   */
  @ViewChild('dateTemplate', { static: true }) dateTemplate: TemplateRef<any>;

  /**
   * Table Template: Last edit column.
   */
  @ViewChild('lastEditTemplate', { static: true }) lastEditTemplate: TemplateRef<any>;

  /**
   * Table Template: Action column.
   */
  @ViewChild('actionTemplate', { static: true }) actionTemplate: TemplateRef<any>;

  searchTerms$ = new Subject<string>();

  public isLoading$ = this.loaderService.isLoading$;


  constructor(private objectService: ObjectService<RenderResult>, 
              private toastService: ToastService, 
              private loaderService: LoaderService
) {
    this.subscriber = new ReplaySubject<void>();
  }

  public ngOnInit(): void {
    const columns = [
      {
        display: 'Active',
        name: 'active',
        data: 'object_information.active',
        searchable: false,
        sortable: true,
        template: this.activeTemplate,
        cssClasses: ['table-col-status'],
        cellClasses: ['table-col-status']
      },
      {
        display: 'Public ID',
        name: 'public_id',
        data: 'object_information.object_id',
        searchable: true,
        sortable: true
      },
      {
        display: 'Type',
        name: 'type.name',
        data: 'type_information',
        searchable: true,
        sortable: true,
        template: this.typeNameTemplate,
      },
      {
        display: 'Summary',
        name: 'summary_line',
        data: 'summary_line',
        searchable: false,
        sortable: false
      },
      {
        display: 'Author',
        name: 'author.user_name',
        data: 'object_information.author_name',
        searchable: true,
        sortable: true
      },
      {
        display: 'Creation',
        name: 'creation_time',
        data: 'object_information.creation_time',
        searchable: true,
        sortable: true,
        template: this.dateTemplate,
      },
      {
        display: 'Last editor',
        name: 'editor.user_name',
        data: 'object_information.editor_name',
        searchable: true,
        sortable: true
      },
      {
        display: 'Last modification',
        name: 'last_edit_time',
        data: 'object_information.last_edit_time',
        searchable: true,
        sortable: true,
        template: this.lastEditTemplate,
      },
      {
        display: 'Actions',
        name: 'actions',
        data: 'object_information.object_id',
        sortable: false,
        searchable: false,
        fixed: true,
        template: this.actionTemplate,
        cssClasses: ['text-center'],
        style: { width: '6em' }
      }
    ] as Array<Column>;
    this.initialVisibleColumns = columns.filter(c => !c.hidden).map(c => c.name);
    this.columns = [...columns];
    this.loadObjectsFromAPI();

    this.searchTerms$
      .pipe(
        debounceTime(300),
        distinctUntilChanged(),
        tap(term => {
          this.searchTerm = term || undefined;
          this.page = this.initPage;
          this.loadObjectsFromAPI();
        }),
        takeUntil(this.subscriber)
      )
      .subscribe();

  }

  private setLoadingState(isLoading: boolean) {
    this.loading = isLoading;
    this.tableInformation = this.loading ? this.loadingTableInformation : this.emptyMessage();
  }

  /** Without a search, an empty list means nothing is shared with a user outside the Administrator group. */
  private emptyMessage(): string {
    return this.searchTerm || isAdministrator(this.authService.currentUserValue?.group_ids)
      ? this.emptyTableInformation
      : NOTHING_SHARED_MESSAGE;
  }

  /**
   * Load/reload objects from the api.
   * @private
   */
  private loadObjectsFromAPI(): void {
    this.loaderService.show();
    this.setLoadingState(true);
    const params: CollectionParameters = {
      search: this.searchTerm, limit: this.limit,
      sort: this.sort.name, order: this.sort.order, page: this.page
    };
    this.objectService.getObjects(params).pipe(takeUntil(this.subscriber), finalize(() => this.loaderService.hide())).subscribe(
      (apiResponse: APIGetMultiResponse<RenderResult>) => {
        this.objectsAPIResponse = apiResponse;
        this.objects = apiResponse.results as Array<RenderResult>;
        this.totalObjects = apiResponse.total;
      },
      (error) => this.toastService.error(error?.error?.message),
      () => this.setLoadingState(false));
  }

  /**
   * On table sort change.
   * Reload all objects.
   *
   * @param sort
   */
  public onSortChange(sort: Sort): void {
    this.sort = sort;
    this.loadObjectsFromAPI();
  }

  /**
   * On table page change.
   * Reload all objects.
   *
   * @param page
   */
  public onPageChange(page: number) {
    this.page = page;
    this.loadObjectsFromAPI();
  }

  /**
   * On table page size change.
   * Reload all objects.
   *
   * @param limit
   */
  public onPageSizeChange(limit: number): void {
    this.limit = limit;
    this.page = this.initPage;
    this.loadObjectsFromAPI();
  }


  /**
   * On table search change.
   * Reload all objects.
   *
   * @param search
   */
  public onSearchChange(search: any): void {
    this.searchTerms$.next(typeof search === 'string' ? unmaskTableSearch(search).trim() : '');
  }

  /**
   * On delete object call.
   * @param objectID
   */
  public onObjectDelete(objectID: number) {
    this.loaderService.show();
    this.objectService.deleteObject(objectID).pipe(takeUntil(this.subscriber), finalize(() => this.loaderService.hide()))
      .subscribe(() => {
        this.toastService.success(`Object ${objectID} was deleted successfully`);
        this.loadObjectsFromAPI();
      },
        (error) => {
          this.toastService.error(error?.error?.message);
        });
  }

  /**
   * Destroy subscriptions after closed.
   */
  public ngOnDestroy(): void {
    this.subscriber?.next();
    this.subscriber?.complete();
  }

}
