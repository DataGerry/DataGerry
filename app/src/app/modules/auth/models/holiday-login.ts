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

export type HolidaySceneMood = 'day' | 'dusk' | 'night';

export type LoginFieldFocus = 'none' | 'username' | 'password';

export type SquirrelReactionType = 'hop' | 'welcome' | 'shake';

/** `id` changes on every reaction so the same reaction can play twice in a row. */
export interface SquirrelReaction {
    type: SquirrelReactionType;
    id: number;
    name?: string;
}

export interface HolidayScenePalette {
    sky: [string, string, string];
    snow: [string, string];
    far: string;
    mid: string;
    near: string;
    orb: string;
    orbGlow: number;
    stars: number;
    lamp: number;
}

export interface HolidayGreeting {
    eyebrow: string;
    lead: string;
    accent: string;
}

/** Direction the squirrel looks in, each axis from -1 to 1. */
export interface LookDirection {
    x: number;
    y: number;
}

export interface Snowflake {
    x: number;
    y: number;
    depth: number;
    radius: number;
    speed: number;
    phase: number;
}

export interface SnowPuffParticle {
    x: number;
    y: number;
    vx: number;
    vy: number;
    life: number;
    radius: number;
}

export interface ScenePine {
    x: number;
    base: number;
    height: number;
    path: string;
    snowPath: string;
}

export interface SceneStar {
    x: number;
    y: number;
    radius: number;
    phase: number;
}

/** Squirrel placement inside the scene, in pixels. */
export interface SquirrelPlacement {
    left: number;
    bottom: number;
    width: number;
}
