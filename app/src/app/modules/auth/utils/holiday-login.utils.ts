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
    HolidayGreeting,
    HolidayScenePalette,
    HolidaySceneMood,
    ScenePine,
    SceneStar,
    SquirrelPlacement
} from '../models/holiday-login';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The scene artwork is drawn on a 700 x 800 canvas and anchored to the bottom centre. */
export const SCENE_WIDTH = 700;
export const SCENE_HEIGHT = 800;

const SEASON_START = { month: 11, day: 1 };
const SEASON_END = { month: 0, day: 1 };
const NEW_YEAR_FROM_DAY = 27;

/** Desktop only: wide screen with a mouse, so touch tablets in landscape are excluded too. */
export const HOLIDAY_SCENE_MEDIA = '(min-width: 992px) and (hover: hover) and (pointer: fine)';

export const SCENE_PALETTE: HolidayScenePalette = {
    sky: ['#2a3561', '#c86b5a', '#f3b07a'], snow: ['#fbe9e0', '#b9b4cf'],
    far: '#7e6f93', mid: '#3f4a6b', near: '#25304a', orb: '#ffe2b0', orbGlow: 0.9, stars: 0.35, lamp: 0.6
};

export const SQUIRREL_LINES: readonly string[] = [
    'Every object accounted for.',
    'No orphaned relations here.',
    'I documented all my nuts.',
    'Happy holidays!',
    'Psst… did you back up?'
];

const MOOD_GREETINGS: Record<HolidaySceneMood, string> = {
    day: 'Good morning!',
    dusk: 'Good evening!',
    night: 'Hello, night owl!'
};

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

/** True from 1 December up to and including 1 January. */
export function isHolidaySeason(date: Date): boolean {
    const month = date.getMonth();
    const day = date.getDate();

    return (month === SEASON_START.month && day >= SEASON_START.day)
        || (month === SEASON_END.month && day <= SEASON_END.day);
}


export function holidayGreeting(date: Date): HolidayGreeting {
    const isJanuary = date.getMonth() === 0;

    if (isJanuary || date.getDate() >= NEW_YEAR_FROM_DAY) {
        const year = isJanuary ? date.getFullYear() : date.getFullYear() + 1;
        return { eyebrow: `DATAGerry · ${year}`, lead: 'Happy', accent: 'New Year' };
    }

    return { eyebrow: 'Season’s greetings', lead: 'Merry', accent: 'Christmas' };
}


export function moodForHour(hour: number): HolidaySceneMood {
    if (hour >= 8 && hour < 15) {
        return 'day';
    }

    return hour >= 15 && hour < 17 ? 'dusk' : 'night';
}


export function moodGreeting(mood: HolidaySceneMood): string {
    return MOOD_GREETINGS[mood];
}


/** First part of a user name or e-mail address, shortened for the speech bubble. */
export function welcomeName(userName: string): string {
    return (userName ?? '').trim().split(/[@\s]/)[0].slice(0, 20);
}


/** Stands the squirrel on the artwork's ground line (`xMidYMax slice`), never wider than 80% of the panel. */
export function squirrelPlacement(width: number, height: number): SquirrelPlacement {
    const scale = Math.max(width / SCENE_WIDTH, height / SCENE_HEIGHT);
    const groundY = height - (SCENE_HEIGHT - 651) * scale;
    const squirrelWidth = Math.min(330 * scale, width * 0.8);

    return {
        left: width / 2 - squirrelWidth * 0.485,
        bottom: height - groundY,
        width: squirrelWidth
    };
}


export function buildPines(trees: ReadonlyArray<[number, number, number]>): ScenePine[] {
    return trees.map(([x, base, height]) => {
        const width = height * 0.42;
        let path = '';

        for (let tier = 0; tier < 4; tier++) {
            const y = base - height * tier * 0.22;
            const tierWidth = width * (1 - tier * 0.2);
            path += `M${x - tierWidth} ${y} L${x} ${y - height * 0.42} L${x + tierWidth} ${y}Z`;
        }

        const snowY = base - height * 0.58;
        const snowPath = `M${x - width * 0.62} ${snowY} L${x} ${base - height * 0.9} L${x + width * 0.62} ${snowY}`;

        return { x, base, height, path, snowPath };
    });
}


export function buildStars(count: number): SceneStar[] {
    return Array.from({ length: count }, () => ({
        x: Math.random() * SCENE_WIDTH,
        y: Math.random() * 420,
        radius: 0.4 + Math.random() * 1.2,
        phase: Math.random() * Math.PI * 2
    }));
}
