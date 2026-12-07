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
    computed,
    effect,
    inject,
    input,
    signal,
    untracked,
    viewChild
} from '@angular/core';

import { HolidaySquirrelComponent } from '../holiday-squirrel/holiday-squirrel.component';
import {
    LoginFieldFocus,
    SnowPuffParticle,
    Snowflake,
    SquirrelPlacement,
    SquirrelReaction
} from '../../models/holiday-login';
import {
    SCENE_PALETTE,
    SQUIRREL_LINES,
    buildPines,
    buildStars,
    holidayGreeting,
    moodForHour,
    moodGreeting,
    squirrelPlacement,
    welcomeName
} from '../../utils/holiday-login.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const SNOWFLAKE_COUNT = 110;
const BUBBLE_DURATION = 2600;
const FAR_HILLS = 'M-40 520 L80 400 L170 470 L280 360 L380 455 L470 380 L580 470 L700 390 L760 450 L760 620 L-40 620Z';


/** Seasonal login artwork: a winter scene with the logo squirrel that reacts to the login form. */
@Component({
    selector: 'app-holiday-login-scene',
    imports: [HolidaySquirrelComponent],
    templateUrl: './holiday-login-scene.component.html',
    styleUrls: ['./holiday-login-scene.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class HolidayLoginSceneComponent {
    public readonly focus = input<LoginFieldFocus>('none');
    public readonly passwordVisible = input(false);
    public readonly typingTick = input(0);
    public readonly reaction = input<SquirrelReaction | null>(null);

    public readonly reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
    public readonly palette = SCENE_PALETTE;
    public readonly greeting = holidayGreeting(new Date());
    public readonly placement = signal<SquirrelPlacement>({ left: 0, bottom: 0, width: 0 });
    public readonly sceneWidth = signal(0);
    /** Anchored by its right edge just left of the squirrel's head, clear of the moon. */
    public readonly bubblePosition = computed(() => {
        const place = this.placement();
        const anchor = place.left + place.width * 0.52;
        return {
            left: Math.min(Math.max(anchor, 170), this.sceneWidth() - 12),
            bottom: place.bottom + place.width * 0.7
        };
    });
    public readonly squirrelReaction = signal<SquirrelReaction | null>(null);
    public readonly bubbleText = signal('');
    public readonly bubbleVisible = signal(false);

    public readonly farHills = FAR_HILLS;
    public readonly midPines = buildPines([[40, 600, 120], [110, 612, 90], [600, 606, 130], [660, 620, 95], [540, 615, 80]]);
    public readonly nearPines = buildPines([[-10, 700, 230], [70, 720, 170], [640, 705, 240], [720, 730, 180]]);
    public readonly stars = buildStars(90);

    private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
    private readonly zone = inject(NgZone);
    private readonly destroyRef = inject(DestroyRef);
    private readonly canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('snow');

    private flakes: Snowflake[] = [];
    private puff: SnowPuffParticle[] = [];
    private pointer = { x: 0.5, y: 0.5, smoothX: 0.5, smoothY: 0.5 };
    private size = { width: 0, height: 0 };
    private frameId = 0;
    private bubbleTimer = 0;
    private reactionId = 0;
    private lineIndex = 0;
    private toldNotLooking = false;
    private readonly timers = new Set<number>();

    private readonly onPointerMove = (event: PointerEvent): void => {
        const rect = this.host.nativeElement.getBoundingClientRect();
        this.pointer.x = (event.clientX - rect.left) / (rect.width || 1);
        this.pointer.y = (event.clientY - rect.top) / (rect.height || 1);
    };

    constructor() {
        effect(() => {
            const reaction = this.reaction();
            if (reaction) {
                untracked(() => this.onLoginReaction(reaction));
            }
        });

        effect(() => {
            const focus = this.focus();
            const visible = this.passwordVisible();
            untracked(() => this.onFocusChange(focus, visible));
        });

        afterNextRender(() => this.start());
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSquirrelPoked(): void {
        this.playReaction({ type: 'hop', id: 0 });
        this.say(SQUIRREL_LINES[this.lineIndex++ % SQUIRREL_LINES.length]);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private start(): void {
        const resizeObserver = new ResizeObserver(() => this.resize());
        resizeObserver.observe(this.host.nativeElement);
        this.resize();

        this.zone.runOutsideAngular(() => {
            window.addEventListener('pointermove', this.onPointerMove, { passive: true });
            this.frameId = requestAnimationFrame(() => this.frame());
        });

        this.later(() => {
            this.playReaction({ type: 'hop', id: 0 });
            this.showGreeting();
        }, 900);

        this.destroyRef.onDestroy(() => {
            resizeObserver.disconnect();
            window.removeEventListener('pointermove', this.onPointerMove);
            cancelAnimationFrame(this.frameId);
            clearTimeout(this.bubbleTimer);
            this.timers.forEach(timer => clearTimeout(timer));
        });
    }


    private onLoginReaction(reaction: SquirrelReaction): void {
        this.playReaction(reaction);

        if (reaction.type === 'welcome') {
            const name = welcomeName(reaction.name ?? '');
            this.say(name ? `Welcome back, ${name}!` : 'Welcome back!');
        } else if (reaction.type === 'shake') {
            this.say('That didn’t work. Try again?');
        }
    }


    private onFocusChange(focus: LoginFieldFocus, passwordVisible: boolean): void {
        if (focus !== 'password') {
            return;
        }

        if (passwordVisible) {
            this.say('Just a tiny peek…');
        } else if (!this.toldNotLooking) {
            this.toldNotLooking = true;
            this.say('I’m not looking!');
        }
    }


    private playReaction(reaction: SquirrelReaction): void {
        this.squirrelReaction.set({ ...reaction, id: ++this.reactionId });

        if (reaction.type !== 'shake' && !this.reducedMotion) {
            this.later(() => this.spawnPuff(), 380);
        }
    }


    /** Reaction lines show briefly, then the bubble returns to the greeting. */
    private say(text: string): void {
        this.bubbleText.set(text);
        this.bubbleVisible.set(true);
        clearTimeout(this.bubbleTimer);
        this.bubbleTimer = window.setTimeout(() => this.showGreeting(), BUBBLE_DURATION);
    }


    private showGreeting(): void {
        clearTimeout(this.bubbleTimer);
        this.bubbleText.set(moodGreeting(moodForHour(new Date().getHours())));
        this.bubbleVisible.set(true);
    }


    private resize(): void {
        const rect = this.host.nativeElement.getBoundingClientRect();
        const canvas = this.canvas().nativeElement;
        const ratio = Math.min(window.devicePixelRatio || 1, 2);

        this.size = { width: rect.width, height: rect.height };
        canvas.width = rect.width * ratio;
        canvas.height = rect.height * ratio;
        canvas.getContext('2d')?.setTransform(ratio, 0, 0, ratio, 0, 0);

        this.flakes = Array.from({ length: SNOWFLAKE_COUNT }, () => {
            const depth = Math.random();
            return {
                x: Math.random() * rect.width,
                y: Math.random() * rect.height,
                depth,
                radius: 0.6 + depth * 2.6,
                speed: 0.3 + depth * 1.1,
                phase: Math.random() * Math.PI * 2
            };
        });

        this.zone.run(() => {
            this.sceneWidth.set(rect.width);
            this.placement.set(squirrelPlacement(rect.width, rect.height));
        });
    }


    private later(callback: () => void, delay: number): void {
        const timer = window.setTimeout(() => {
            this.timers.delete(timer);
            callback();
        }, delay);
        this.timers.add(timer);
    }


    private spawnPuff(): void {
        const place = this.placement();
        const x = place.left + place.width * 0.43;
        const y = this.size.height - place.bottom;

        for (let i = 0; i < 34; i++) {
            const angle = -Math.PI * Math.random();
            const speed = 1 + Math.random() * 3.2;
            this.puff.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed * 0.7, life: 1, radius: 1 + Math.random() * 2.4 });
        }
    }


    private frame(): void {
        const context = this.canvas().nativeElement.getContext('2d');
        const { width, height } = this.size;
        const pointer = this.pointer;

        pointer.smoothX += (pointer.x - pointer.smoothX) * 0.05;
        pointer.smoothY += (pointer.y - pointer.smoothY) * 0.05;
        const offsetX = this.reducedMotion ? 0 : pointer.smoothX - 0.5;
        const offsetY = this.reducedMotion ? 0 : pointer.smoothY - 0.5;
        this.host.nativeElement.style.setProperty('--parallax-x', offsetX.toFixed(4));
        this.host.nativeElement.style.setProperty('--parallax-y', offsetY.toFixed(4));

        if (context) {
            context.clearRect(0, 0, width, height);
            context.fillStyle = '#fff';

            for (const flake of this.flakes) {
                if (!this.reducedMotion) {
                    flake.y += flake.speed;
                    flake.phase += 0.012;
                    flake.x += Math.sin(flake.phase) * 0.35 * flake.depth;
                    if (flake.y > height + 4) {
                        flake.y = -4;
                        flake.x = Math.random() * width;
                    }
                }
                context.globalAlpha = 0.35 + flake.depth * 0.55;
                context.beginPath();
                context.arc(flake.x - offsetX * 60 * flake.depth, flake.y, flake.radius, 0, Math.PI * 2);
                context.fill();
            }

            this.puff = this.puff.filter(particle => {
                particle.vy += 0.07;
                particle.x += particle.vx;
                particle.y += particle.vy;
                particle.life -= 0.02;
                context.globalAlpha = Math.max(0, particle.life);
                context.beginPath();
                context.arc(particle.x, particle.y, particle.radius, 0, Math.PI * 2);
                context.fill();
                return particle.life > 0;
            });
            context.globalAlpha = 1;
        }

        this.frameId = requestAnimationFrame(() => this.frame());
    }
}
