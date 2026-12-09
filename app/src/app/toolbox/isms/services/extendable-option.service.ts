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
import { Injectable } from '@angular/core';
import { HttpHeaders, HttpParams, HttpResponse } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map, catchError } from 'rxjs/operators';

import { ApiServicePrefix, resp, ApiCallService } from 'src/app/services/api-call.service';

import {
  APIGetMultiResponse,
  APIInsertSingleResponse,
  APIDeleteSingleResponse,
  APIUpdateSingleResponse
} from 'src/app/services/models/api-response';
import { ExtendableOption } from 'src/app/framework/models/object-group.model';
import { fallbackOnForbidden } from 'src/app/core/utils/forbidden-fallback.util';

@Injectable({
  providedIn: 'root'
})
export class ExtendableOptionService<T = any> implements ApiServicePrefix {

  public servicePrefix: string = 'extendable_options';
  public options = {
    headers: new HttpHeaders({ 'Content-Type': 'application/json' }),
    params: {},
    observe: resp
  };

  constructor(
    private api: ApiCallService  ) {}

  /**
   * Get extendable options
   */
  public getExtendableOptionsByType(
    optionType: string
  ): Observable<APIGetMultiResponse<ExtendableOption>> {
    const options = { ...this.options };
    let httpParams = new HttpParams();

    const filterObj = { option_type: optionType };
    const filter = JSON.stringify(filterObj);
    httpParams = httpParams
      .set('filter', filter)
      .set('limit', '0')
      .set('page', '1')
      .set('sort', 'public_id')
      .set('order', '1');
    options.params = httpParams;

    return this.api.callGet<APIGetMultiResponse<ExtendableOption>>(`${this.servicePrefix}/`, options)
      .pipe(
        map((res: HttpResponse<APIGetMultiResponse<ExtendableOption>>) => res.body),
        catchError((error) => {
          throw error;
        })
      );
  }

  /** Options only label values here, so a missing view right yields an empty list instead of an error. */
  public getOptionLabelsByType(optionType: string): Observable<ExtendableOption[]> {
    return this.getExtendableOptionsByType(optionType).pipe(
      map(res => res?.results ?? []),
      fallbackOnForbidden<ExtendableOption[]>([])
    );
  }

  /**
   * Get extendable options of several types in one request. A single type keeps the plain filter.
   */
  public getExtendableOptionsByTypes(
    optionTypes: readonly string[]
  ): Observable<APIGetMultiResponse<ExtendableOption>> {
    const options = { ...this.options };
    const criteria = optionTypes.length === 1
      ? { option_type: optionTypes[0] }
      : { option_type: { $in: [...optionTypes] } };

    options.params = new HttpParams()
      .set('filter', JSON.stringify(criteria))
      .set('limit', '0')
      .set('page', '1')
      .set('sort', 'public_id')
      .set('order', '1');

    return this.api.callGet<APIGetMultiResponse<ExtendableOption>>(`${this.servicePrefix}/`, options)
      .pipe(
        map((res: HttpResponse<APIGetMultiResponse<ExtendableOption>>) => res.body)
      );
  }

  /**
   * Create a new extendable option
   */
  public createExtendableOption(
    value: string,
    optionType: string,
    predefined: boolean
  ): Observable<APIInsertSingleResponse<T>> {
    const options = { ...this.options };
    const payload = { value, option_type: optionType, predefined };

    return this.api.callPost<APIInsertSingleResponse<T>>(
      `${this.servicePrefix}/`,
      payload,
      options
    ).pipe(
      map((res: HttpResponse<APIInsertSingleResponse<T>>) => res.body),
      catchError((error) => {
        throw error;
      })
    );
  }

  /**
   * Update an existing extendable option by ID
   */
  public updateExtendableOption(
    public_id: number,
    data: Partial<ExtendableOption>
    ): Observable<APIUpdateSingleResponse<T>> {
    const options = { ...this.options };
    return this.api.callPut<APIUpdateSingleResponse<T>>(
      `${this.servicePrefix}/${public_id}`,
      data,
      options
    ).pipe(
      map((res: HttpResponse<APIUpdateSingleResponse<T>>) => res.body),
      catchError((error) => {
        throw error;
      })
    );
  }

  /**
   * Delete an extendable option by ID
   */
  public deleteExtendableOption(
    public_id: number
  ): Observable<APIDeleteSingleResponse<T>> {
    const options = { ...this.options };
    options.params = new HttpParams();

    return this.api.callDelete<APIDeleteSingleResponse<T>>(
      `${this.servicePrefix}/${public_id}`,
      options
    ).pipe(
      map((res: HttpResponse<APIDeleteSingleResponse<T>>) => res.body),
      catchError((error) => {
        throw error;
      })
    );
  }
}
