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

import { TourDefinition } from 'src/app/layout/onboarding-tour/models/onboarding-tour.model';
import { ACCESS_DATA_RULES_URL } from './access-data-rules-tab.model';
import { ACCESS_VIEW_RIGHT } from './access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const GUIDE_CHAPTER = 'Access & Data Rules guide';
const FIELD_CLASSES_ROUTE = `${ACCESS_DATA_RULES_URL}/field-classes`;
const FIELD_PROTECTION_ROUTE = `${ACCESS_DATA_RULES_URL}/field-protection`;
const SCOPE_ROLES_ROUTE = `${ACCESS_DATA_RULES_URL}/scope-roles`;
const ASSIGNMENTS_ROUTE = `${ACCESS_DATA_RULES_URL}/assignments`;
const FIELD_RULES_ROUTE = `${ACCESS_DATA_RULES_URL}/field-rules`;
const EXPLANATION_ROUTE = `${ACCESS_DATA_RULES_URL}/explanation`;

/** One example runs through every step: the service desk edits Berlin servers, only finance changes the price. */
export const ACCESS_RULES_TOUR: TourDefinition = {
    duration: 'About 3 minutes',
    chapters: [
        { title: 'The basics', text: 'Four words, and how a team gets access', icon: 'fas fa-book-open' },
        { title: 'Protect details', text: 'Choose what only a few may change', icon: 'fas fa-shield-halved' },
        { title: 'Give access', text: 'Decide which team may do what', icon: 'fas fa-user-shield' },
        { title: 'Automate and check', text: 'Fill details for you, then test it', icon: 'fas fa-circle-check' }
    ],
    // A tab step matches its tab only while current, so a tab scrolled out of a narrow tab bar is not skipped.
    steps: [
        {
            id: 'access-welcome',
            kind: 'intro',
            chapter: GUIDE_CHAPTER,
            icon: 'fas fa-user-shield',
            title: 'Who may change what?',
            text: 'Your CMDB lists everything your company runs, like servers and laptops. Here you decide which '
                + 'team may see or change which of them. You will learn:',
            route: FIELD_CLASSES_ROUTE
        },
        {
            id: 'access-words',
            kind: 'spotlight',
            chapter: 'The basics',
            icon: 'fas fa-book-open',
            title: 'Four words you will see',
            text: 'Everything on this page is built from them.',
            features: [
                { icon: 'fas fa-cubes', title: 'Type', text: 'A kind of thing, e.g. Server' },
                { icon: 'fas fa-cube', title: 'Object', text: 'One real thing, e.g. server web-01' },
                { icon: 'fas fa-tag', title: 'Field', text: 'One detail of it, e.g. its purchase price' },
                { icon: 'fas fa-users', title: 'User group', text: 'A team of users, e.g. Service desk' }
            ],
            route: FIELD_CLASSES_ROUTE
        },
        {
            id: 'access-how',
            kind: 'spotlight',
            chapter: 'The basics',
            icon: 'fas fa-route',
            title: 'How a team gets access',
            text: 'You never give access to one person. You describe a job once and give it to a team. Everyone in '
                + 'the team can then do that job.',
            flow: [
                { icon: 'fas fa-users', caption: 'Team', label: 'Service desk' },
                { icon: 'fas fa-id-badge', caption: 'Job', label: 'View and edit servers' },
                { icon: 'fas fa-server', caption: 'Where', label: 'Servers in Berlin' }
            ],
            tip: 'This guide follows that example, plus one more wish: only finance may change the price.',
            route: FIELD_CLASSES_ROUTE
        },
        {
            id: 'access-tabs',
            kind: 'spotlight',
            chapter: 'The basics',
            icon: 'fas fa-list-ol',
            title: 'Five tabs, in this order',
            text: 'Each tab is one step. Work from left to right; each one uses what the one before created.',
            flow: [
                { icon: 'fas fa-shield-halved', caption: 'Tabs 1–2', label: 'Protect details' },
                { icon: 'fas fa-user-shield', caption: 'Tabs 3–4', label: 'Give access' },
                { icon: 'fas fa-bolt', caption: 'Tab 5', label: 'Fill details (optional)' }
            ],
            tip: 'Careful: once a rule covers servers, teams without a rule cannot open them anymore, not even admins.',
            target: '[data-tour="access-rules-tabs"]',
            route: FIELD_CLASSES_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-field-classes',
            kind: 'spotlight',
            chapter: 'Protect details',
            icon: 'fas fa-layer-group',
            title: 'Group your sensitive details',
            text: 'Some details, like a price, should only be changed by a few people. Give them one shared name so '
                + 'you can protect them together.',
            example: {
                title: 'Field Classes › New field class',
                icon: 'fas fa-layer-group',
                rows: [
                    { label: 'Name', hint: 'Short ID', value: 'finance' },
                    { label: 'Label', hint: 'What people see', value: 'Finance data', tone: 'highlight' },
                    { label: 'Description', hint: 'Optional', value: 'Purchase price, cost center' }
                ]
            },
            tip: 'Everyone can still see these details. Only changing them is limited.',
            target: '[data-tour="access-tab-field-classes"][aria-current="page"]',
            route: FIELD_CLASSES_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-field-protection',
            kind: 'spotlight',
            chapter: 'Protect details',
            icon: 'fas fa-lock',
            title: 'Add details to that name',
            text: 'A name alone protects nothing. Give it to each detail it should protect.',
            example: {
                title: 'Field Protection › Purchase price',
                icon: 'fas fa-shield-halved',
                rows: [
                    {
                        label: 'Field class', hint: 'Who may change it', value: 'Finance data',
                        icon: 'fas fa-lock', tone: 'highlight'
                    },
                    { label: 'Required', hint: 'Never empty', value: 'On' },
                    { label: 'Audit relevant', hint: 'Matters in an audit', value: 'On' }
                ]
            },
            target: '[data-tour="access-tab-field-protection"][aria-current="page"]',
            route: FIELD_PROTECTION_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-scope-roles',
            kind: 'spotlight',
            chapter: 'Give access',
            icon: 'fas fa-id-badge',
            title: 'Describe a job',
            text: 'A scope role says what a job may do. It gives nobody access yet; that is the next step.',
            example: {
                title: 'Scope Roles › New scope role',
                icon: 'fas fa-id-badge',
                rows: [
                    { label: 'Name', value: 'Server editor' },
                    { label: 'Types', hint: 'Which things', value: 'Server' },
                    { label: 'Operations', hint: 'What it may do', value: 'View, Edit' },
                    { label: 'Write all regular fields', hint: 'Unprotected details', value: 'On' },
                    {
                        label: 'Field classes it may write', hint: 'Protected details', value: 'None',
                        tone: 'highlight'
                    }
                ]
            },
            tip: 'No field class, so this job can never change the price.',
            target: '[data-tour="access-tab-scope-roles"][aria-current="page"]',
            route: SCOPE_ROLES_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-assignments',
            kind: 'spotlight',
            chapter: 'Give access',
            icon: 'fas fa-user-plus',
            title: 'Give the job to a team',
            text: 'This is the step that grants access: pick a team, a job and which things it covers.',
            example: {
                title: 'Assignments › New assignment',
                icon: 'fas fa-user-plus',
                rows: [
                    { label: 'User group', hint: 'Who', value: 'Service desk' },
                    { label: 'Scope role', hint: 'What', value: 'Server editor' },
                    { label: 'Objects', hint: 'Where', value: 'Only matching: location Berlin', tone: 'highlight' }
                ]
            },
            tip: 'Use Preview to see which things it reaches before you save.',
            target: '[data-tour="access-tab-assignments"][aria-current="page"]',
            route: ASSIGNMENTS_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-wizard',
            kind: 'spotlight',
            chapter: 'Give access',
            icon: 'fas fa-wand-magic-sparkles',
            title: 'Shortcut: answer four questions',
            text: 'The Rule wizard does the last two steps in one go. It creates the job and gives it to the team.',
            example: {
                title: 'Rule wizard',
                icon: 'fas fa-wand-magic-sparkles',
                rows: [
                    { label: 'Who gets access?', value: 'Service desk' },
                    { label: 'What may they do?', value: 'View and edit servers' },
                    { label: 'On which objects?', value: 'Servers in Berlin' },
                    { label: 'Which fields may they change?', value: 'All except Finance data', tone: 'highlight' }
                ]
            },
            tip: 'Create your field classes first, so the wizard can offer them.',
            target: '[data-tour="access-rules-wizard"]',
            route: ASSIGNMENTS_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-field-rules',
            kind: 'spotlight',
            chapter: 'Automate and check',
            icon: 'fas fa-bolt',
            title: 'Let details fill themselves',
            text: 'Optional. A field rule fills in a detail whenever another one changes, so nobody forgets it.',
            example: {
                title: 'Field Rules › New Field Rule',
                icon: 'fas fa-bolt',
                rows: [
                    { label: 'Types', hint: 'Where', value: 'Server' },
                    { label: 'Trigger', hint: 'When', value: 'A Finance data field changes' },
                    { label: 'Fill', hint: 'What', value: 'Price checked on = time of change', tone: 'highlight' }
                ]
            },
            tip: 'Check rule shows how many things it would change before you save.',
            target: '[data-tour="access-tab-field-rules"][aria-current="page"]',
            route: FIELD_RULES_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-explanation',
            kind: 'spotlight',
            chapter: 'Automate and check',
            icon: 'fas fa-circle-info',
            title: 'Check it before you rely on it',
            text: 'Pick a person and a thing to see exactly what they may do, and why. You find it under '
                + 'Info & settings.',
            example: {
                title: 'Info & settings › Explanation',
                icon: 'fas fa-circle-info',
                rows: [
                    { label: 'User', value: 'Alex, Service desk' },
                    { label: 'Object', value: 'Server in Hamburg' },
                    { label: 'View', value: 'Not allowed', icon: 'fas fa-xmark', tone: 'denied' },
                    { label: 'Edit', value: 'Not allowed', icon: 'fas fa-xmark', tone: 'denied' }
                ]
            },
            tip: 'Why? Their job only covers servers in Berlin.',
            target: '[data-tour="access-rules-info"]',
            route: FIELD_RULES_ROUTE,
            placement: 'bottom'
        },
        {
            id: 'access-done',
            kind: 'outro',
            chapter: GUIDE_CHAPTER,
            icon: 'fas fa-flag-checkered',
            title: 'You are ready',
            text: 'Start small: one team and one kind of thing. Check it, then add the next.',
            actions: [
                {
                    icon: 'fas fa-layer-group',
                    title: 'Group sensitive details',
                    text: 'Start with Field Classes',
                    route: FIELD_CLASSES_ROUTE,
                    right: ACCESS_VIEW_RIGHT
                },
                {
                    icon: 'fas fa-id-badge',
                    title: 'Describe a job',
                    text: 'Open Scope Roles',
                    route: SCOPE_ROLES_ROUTE,
                    right: ACCESS_VIEW_RIGHT
                },
                {
                    icon: 'fas fa-circle-info',
                    title: 'Check a user\'s access',
                    text: 'Open Explanation',
                    route: EXPLANATION_ROUTE,
                    right: ACCESS_VIEW_RIGHT
                }
            ]
        }
    ]
};
