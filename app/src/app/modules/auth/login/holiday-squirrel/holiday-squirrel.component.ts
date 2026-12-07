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
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    NgZone,
    afterNextRender,
    effect,
    inject,
    input,
    output,
    untracked,
    viewChild
} from '@angular/core';

import { LoginFieldFocus, LookDirection, SquirrelReaction } from '../../models/holiday-login';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Eye centre in the squirrel's own SVG units. */
const EYE = { x: 163.2, y: 42.3 };
const VIEW_BOX = { x: 88, y: -12, width: 106 };
const TAIL_COVER_ANGLE = 96;
const TAIL_PEEK_ANGLE = 62;


/** The logo squirrel, animated: it follows the pointer and reacts to the login form. */
@Component({
    selector: 'app-holiday-squirrel',
    templateUrl: './holiday-squirrel.component.html',
    styleUrls: ['./holiday-squirrel.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class HolidaySquirrelComponent {
    public readonly focus = input<LoginFieldFocus>('none');
    public readonly passwordVisible = input(false);
    public readonly typingTick = input(0);
    public readonly reaction = input<SquirrelReaction | null>(null);
    public readonly reducedMotion = input(false);
    public readonly poked = output<void>();

    private readonly squirrel = viewChild.required<ElementRef<SVGGElement>>('squirrel');
    private readonly tail = viewChild.required<ElementRef<SVGGElement>>('tail');
    private readonly head = viewChild.required<ElementRef<SVGGElement>>('head');
    private readonly eye = viewChild.required<ElementRef<SVGCircleElement>>('eye');
    private readonly hat = viewChild.required<ElementRef<SVGGElement>>('hat');

    private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
    private readonly zone = inject(NgZone);
    private readonly destroyRef = inject(DestroyRef);

    private look: LookDirection = { x: 0, y: 0 };
    private eyeOffset: LookDirection = { x: 0, y: 0 };
    private tilt = 0;
    private tailAngle = 0;
    private tailVelocity = 0;
    private wag = 0;
    private shakeAmount = 0;
    private lift = 0;
    private liftVelocity = 0;
    private squash = 0;
    private hatAngle = 0;
    private blink = 0;
    private nextBlinkAt = 0;
    private lastPointerAt = 0;
    private nextGlanceAt = 0;
    private frameId = 0;
    private readonly timers = new Set<number>();

    private readonly onPointerMove = (event: PointerEvent): void => {
        this.lastPointerAt = performance.now();
        if (this.focus() === 'none') {
            this.lookAt(event.clientX, event.clientY);
        }
    };

    constructor() {
        effect(() => {
            const reaction = this.reaction();
            if (reaction) {
                untracked(() => this.react(reaction));
            }
        });

        effect(() => {
            this.typingTick();
            untracked(() => this.wag = Math.min(10, this.wag + 2.5));
        });

        afterNextRender(() => this.start());
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private start(): void {
        this.zone.runOutsideAngular(() => {
            window.addEventListener('pointermove', this.onPointerMove, { passive: true });
            this.frameId = requestAnimationFrame(time => this.frame(time));
        });

        this.destroyRef.onDestroy(() => {
            window.removeEventListener('pointermove', this.onPointerMove);
            cancelAnimationFrame(this.frameId);
            this.timers.forEach(timer => clearTimeout(timer));
        });
    }


    private react(reaction: SquirrelReaction): void {
        if (reaction.type === 'shake') {
            this.shakeAmount = this.reducedMotion() ? 0 : 7;
            return;
        }

        this.look = { x: 0, y: -0.4 };
        this.hop(reaction.type === 'welcome');
        if (reaction.type === 'welcome') {
            this.later(() => this.hop(false), 620);
        }
    }


    private hop(big: boolean): void {
        this.wag = 16;
        if (this.reducedMotion() || this.lift < 0) {
            return;
        }

        this.squash = 0.18;
        this.later(() => {
            this.liftVelocity = big ? -13 : -9;
            this.squash = -0.08;
        }, 110);
    }


    private later(callback: () => void, delay: number): void {
        const timer = window.setTimeout(() => {
            this.timers.delete(timer);
            callback();
        }, delay);
        this.timers.add(timer);
    }


    private lookAt(x: number, y: number): void {
        const rect = this.host.nativeElement.getBoundingClientRect();
        const scale = rect.width / VIEW_BOX.width;
        const dx = x - (rect.left + (EYE.x - VIEW_BOX.x) * scale);
        const dy = y - (rect.top + (EYE.y - VIEW_BOX.y) * scale);
        const distance = Math.hypot(dx, dy) || 1;
        const strength = Math.min(1, distance / 220);

        this.look = { x: dx / distance * strength, y: dy / distance * strength };
    }


    /** The form sits to the right on wide screens and below on phones. */
    private lookAtForm(): void {
        const formBelow = window.innerWidth < 768;
        const reading = Math.sin(performance.now() / 260) * 0.15;
        this.look = formBelow ? { x: 0.2 + reading, y: 1 } : { x: 0.95, y: 0.3 + reading };
    }


    private frame(now: number): void {
        const reduce = this.reducedMotion();
        const focus = this.focus();
        const covered = focus === 'password' && !this.passwordVisible();
        const peeking = focus === 'password' && this.passwordVisible();

        if (focus === 'username' || peeking) {
            this.lookAtForm();
        } else if (focus === 'none' && !reduce && now - this.lastPointerAt > 4000 && now > this.nextGlanceAt) {
            this.look = { x: Math.random() * 2 - 1, y: Math.random() * 0.9 - 0.6 };
            this.nextGlanceAt = now + 2500 + Math.random() * 2500;
        }

        this.eyeOffset.x += (this.look.x * 1.7 - this.eyeOffset.x) * 0.18;
        this.eyeOffset.y += (this.look.y * 1.4 - this.eyeOffset.y) * 0.18;
        this.tilt += ((covered ? -4 : this.look.x * 6 + this.look.y * 4) - this.tilt) * 0.08;

        if (now > this.nextBlinkAt) {
            this.blink = 1;
            this.nextBlinkAt = now + 2400 + Math.random() * 3400;
        }
        const eyeScale = this.blink > 0 ? Math.max(0.08, 1 - Math.sin(this.blink * Math.PI)) : 1;
        this.blink = Math.max(0, this.blink - 0.12);

        const tailTarget = covered ? TAIL_COVER_ANGLE : peeking ? TAIL_PEEK_ANGLE : 0;
        this.tailVelocity = (this.tailVelocity + (tailTarget - this.tailAngle) * 0.06) * 0.78;
        this.tailAngle += this.tailVelocity;

        this.wag *= 0.93;
        this.shakeAmount *= 0.88;
        this.liftVelocity += 0.8;
        this.lift = Math.min(0, this.lift + this.liftVelocity);
        if (this.lift === 0 && this.liftVelocity > 0) {
            this.squash = this.liftVelocity > 3 ? 0.12 : this.squash;
            this.liftVelocity = 0;
        }
        this.squash *= 0.82;

        const idle = reduce ? 0 : Math.sin(now / 800) * 2.2;
        const wag = covered || peeking ? Math.sin(now / 220) * 1.5 : idle + this.wag * Math.sin(now / 50);
        const shake = Math.sin(now / 32) * this.shakeAmount;
        const breathe = reduce ? 0 : Math.sin(now / 1100) * 0.012;
        this.hatAngle += ((covered ? -6 : this.lift < -1 ? -10 : 0) - this.hatAngle) * 0.12;

        this.squirrel().nativeElement.style.transform =
            `translateY(${this.lift * 0.3}px) scale(${1 + this.squash * 0.6}, ${1 - this.squash + breathe})`;
        this.tail().nativeElement.style.transform = `rotate(${this.tailAngle + wag}deg)`;
        this.head().nativeElement.style.transform = `rotate(${this.tilt + shake}deg)`;
        this.eye().nativeElement.style.transform =
            `translate(${this.eyeOffset.x}px, ${this.eyeOffset.y}px) scaleY(${eyeScale})`;
        this.hat().nativeElement.style.transform = `rotate(${this.hatAngle}deg)`;

        this.frameId = requestAnimationFrame(time => this.frame(time));
    }
}
