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

import moment from 'moment';
import { Pipe, PipeTransform } from '@angular/core';
import { DateSettingsService} from '../../settings/services/date-settings.service';

/** Impure so a value rendered before the date settings load picks them up; each binding caches its last result. */
@Pipe({
    name: 'dateFormatter',
    standalone: false,
    pure: false
})
export class DateFormatterPipe implements PipeTransform {

  private hasResult = false;
  private lastInput: unknown;
  private lastZone: 'utc' | undefined;
  private lastSettings: unknown;
  private lastResult: any;

  constructor(private dateSettingsService: DateSettingsService) {
  }

  /**
   * Converts input date string representation of the date according to the selected pattern.
   * `'utc'` keeps a date field's calendar day instead of moving it into the configured timezone.
   */
  transform(data: any, zone?: 'utc'): any {
    const settings = this.dateSettingsService.currentDateSettings;
    const input = data?.$date ?? data;

    if (this.hasResult && input === this.lastInput && zone === this.lastZone && settings === this.lastSettings) {
      return this.lastResult;
    }

    this.lastResult = this.format(data, zone, settings);
    this.lastInput = input;
    this.lastZone = zone;
    this.lastSettings = settings;
    this.hasResult = true;

    return this.lastResult;
  }


  private format(data: any, zone: 'utc' | undefined, settings: any): any {
    if (data && data.$date) {
      data = new Date(data.$date).toUTCString();
    }
    if (isNaN(data) && !isNaN(Date.parse(data))) {

      if (!settings) {
        const defaultDate = moment.utc(data);
        return defaultDate.isValid() ? moment.tz(defaultDate, "UTC").format("YYYY-MM-DDThh:mm:ssZ") : data;
      }

      const { timezone, date_format } = settings;
      const date = moment.utc(data);
      return date.isValid() ? moment.tz(date, zone === 'utc' ? 'UTC' : timezone).format(date_format) : data;
    }
    return data;
  }
}
