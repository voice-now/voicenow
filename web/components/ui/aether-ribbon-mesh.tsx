'use client';

import React, { useEffect, useRef } from 'react';
import { cn } from '@/lib/utils';

class Particle {
    x: number;
    y: number;
    vx: number;
    vy: number;
    life: number;
    maxLife: number;
    size: number;
    color: string;

    constructor(x: number, y: number, color: string) {
        this.x = x;
        this.y = y;
        this.vx = (Math.random() - 0.5) * 2;
        this.vy = (Math.random() - 0.5) * 2;
        this.maxLife = 80 + Math.random() * 60;
        this.life = this.maxLife;
        this.size = 1 + Math.random() * 2;
        this.color = color;
    }

    update() {
        this.x += this.vx;
        this.y += this.vy;
        this.life -= 1;
        this.vx *= 0.98;
        this.vy *= 0.98;
    }

    draw(ctx: CanvasRenderingContext2D) {
        if (this.life <= 0) return;
        ctx.globalAlpha = this.life / this.maxLife;
        ctx.fillStyle = this.color;
        ctx.beginPath();
        ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1.0;
    }
}

export interface AetherRibbonMeshProps {
    className?: string;
    /** Centered overlay content (e.g. hero copy). Falls back to the stencil title. */
    children?: React.ReactNode;
}

/**
 * Aether ribbon mesh — animated trigonometric ribbons reactive to cursor
 * deflection, noise modulation, and click impulse ripples.
 *
 * Adapted for Voice Now: container-sized (not window), light theme on the zinc
 * canvas, with the locked VoiceNow teal (#14B8A6 primary, #0F766E deep teal)
 * instead of the earlier docs/16 green.
 */
export default function AetherRibbonMesh({ className, children }: AetherRibbonMeshProps) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const canvasRef = useRef<HTMLCanvasElement | null>(null);
    const mouseRef = useRef({ x: 0, y: 0, targetX: 0, targetY: 0, active: false });
    const rippleRef = useRef({ x: 0, y: 0, radius: 0, maxRadius: 400, speed: 14 });
    const particlesRef = useRef<Particle[]>([]);

    const toLocal = (clientX: number, clientY: number) => {
        const rect = containerRef.current!.getBoundingClientRect();
        return [clientX - rect.left, clientY - rect.top] as const;
    };

    const handlePointerMove = (e: React.MouseEvent | React.TouchEvent) => {
        const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX;
        const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY;
        const [lx, ly] = toLocal(clientX, clientY);
        const rect = containerRef.current!.getBoundingClientRect();
        mouseRef.current.targetX = lx - rect.width / 2;
        mouseRef.current.targetY = ly - rect.height / 2;
        mouseRef.current.active = true;
    };

    const handlePointerLeave = () => {
        mouseRef.current.targetX = 0;
        mouseRef.current.targetY = 0;
        mouseRef.current.active = false;
    };

    const handlePointerDown = (e: React.MouseEvent | React.TouchEvent) => {
        const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX;
        const clientY = 'touches' in e ? e.touches[0].clientY : e.clientY;
        const [lx, ly] = toLocal(clientX, clientY);

        rippleRef.current.x = lx;
        rippleRef.current.y = ly;
        rippleRef.current.radius = 0;

        const pColor = 'rgba(45, 212, 191, 0.85)';
        for (let i = 0; i < 30; i++) {
            particlesRef.current.push(new Particle(lx, ly, pColor));
        }
    };

    useEffect(() => {
        const container = containerRef.current;
        const canvas = canvasRef.current;
        if (!container || !canvas) return;

        const ctx = canvas.getContext('2d', { alpha: false });
        if (!ctx) return;

        // Warna dasar canvas mengikuti background container (mis. bg-card hero), bukan
        // hardcode #F9FAFB — sejak hero memakai kartu putih, kanvas lama menutupinya
        // dengan abu-abu. Fallback ke #F4F4F5 (zinc canvas) bila container transparan.
        const computedBg = getComputedStyle(container).backgroundColor;
        const bgColor =
            computedBg && computedBg !== 'rgba(0, 0, 0, 0)' ? computedBg : '#F4F4F5';

        const prefersReducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

        let animationFrameId = 0;
        let width = 0;
        let height = 0;

        const mouse = mouseRef.current;
        const particles = particlesRef.current;
        const clickRipple = rippleRef.current;

        const handleResize = () => {
            const rect = container.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) return;
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            width = rect.width;
            height = rect.height;
            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            canvas.style.width = `${width}px`;
            canvas.style.height = `${height}px`;
            ctx.setTransform(1, 0, 0, 1, 0, 0);
            ctx.scale(dpr, dpr);
        };

        handleResize();

        let lastTime = performance.now();
        let time = 0;

        const noise = (x: number, t: number, o: number) =>
            (Math.sin(x * 0.0012 + t * 0.25 + o) + Math.cos(x * 0.0028 - t * 0.4 + o * 2)) / 2;

        const render = (now: number) => {
            const dt = Math.min((now - lastTime) / 1000, 0.1);
            lastTime = now;
            time += dt * 0.85;

            // Interpolate mouse position
            const lerpFactor = 1 - Math.exp(-9 * dt);
            mouse.x += (mouse.targetX - mouse.x) * lerpFactor;
            mouse.y += (mouse.targetY - mouse.y) * lerpFactor;

            ctx.fillStyle = bgColor;
            ctx.fillRect(0, 0, width, height);

            // Render and update active particles
            for (let i = particles.length - 1; i >= 0; i--) {
                const p = particles[i];
                p.update();
                p.draw(ctx);
                if (p.life <= 0) particles.splice(i, 1);
            }

            if (clickRipple.radius < clickRipple.maxRadius) {
                clickRipple.radius += clickRipple.speed;
            }

            const layers = [
                { ribbonCount: 16, step: 4, offsetMod: 0, freqScale: 0.0035, ampScale: 55, speedScale: 1.1, primary: true },
                { ribbonCount: 10, step: 6, offsetMod: 1.2, freqScale: 0.0075, ampScale: 30, speedScale: 0.7, primary: false },
            ];

            layers.forEach((layer) => {
                // both layers composite normally — on a light bg 'screen' washes to white
                ctx.globalCompositeOperation = 'source-over';

                    const gradient = ctx.createLinearGradient(0, 0, width, 0);
                    // VoiceNow teal: deep teal edges, primary teal centre
                    gradient.addColorStop(0, `rgba(15, 118, 110, ${layer.primary ? 0.18 : 0.05})`);
                    gradient.addColorStop(0.5, `rgba(20, 184, 166, ${layer.primary ? 0.5 : 0.22})`);
                    gradient.addColorStop(1, `rgba(15, 118, 110, ${layer.primary ? 0.18 : 0.05})`);

                for (let r = 0; r < layer.ribbonCount; r++) {
                    const ribbonProgress = r / layer.ribbonCount;
                    const yOffset = height * 0.22 + r * (height * 0.032) + layer.offsetMod * 35;
                    const baseAlpha = (1 - ribbonProgress * 0.75) * 0.7;

                    const rippleDistort =
                        clickRipple.radius < clickRipple.maxRadius
                            ? Math.sin((time * 2 + ribbonProgress * Math.PI) * 2) *
                            ((clickRipple.maxRadius / Math.max(clickRipple.radius, 1)) * 2.5)
                            : 0;

                    ctx.beginPath();

                    for (let x = 0; x <= width + layer.step; x += layer.step) {
                        const edgeEnvelope = Math.sin((x / width) * Math.PI);

                        const nFreq = 1 + noise(x, time, ribbonProgress) * 0.18;
                        const nAmp = 1 + noise(x * 2, -time, ribbonProgress * 0.5) * 0.15;

                        const wave1 =
                            Math.sin(x * (layer.freqScale * nFreq) + time * layer.speedScale + r * 0.18) *
                            (layer.ampScale * edgeEnvelope * nAmp);
                        const wave2 =
                            Math.cos(x * 0.008 - time * 0.7 + r * 0.1) * (20 * edgeEnvelope);
                        const wave3 =
                            Math.sin(x * 0.018 + time * 1.4) * (8 * edgeEnvelope);

                        const cursorXWorld = width / 2 + mouse.x;
                        const distToMouseX = Math.abs(x - cursorXWorld);
                        const mouseRadius = layer.primary ? 380 : 220;
                        const mouseFactor = Math.exp(-Math.pow(distToMouseX / mouseRadius, 2));
                        const mouseDisplacement =
                            Math.sin(x * 0.015 + time * 2.6) *
                            (mouseFactor * (layer.primary ? 50 : 25) * edgeEnvelope);

                        const rippleFactor = Math.exp(
                            -Math.pow(Math.abs(distToMouseX - clickRipple.radius) / (25 + rippleDistort), 2)
                        );
                        const rippleDisplacement = rippleFactor * rippleDistort * (1.8 - ribbonProgress);

                        const y =
                            yOffset +
                            wave1 +
                            wave2 +
                            wave3 +
                            mouseDisplacement +
                            rippleDisplacement +
                            mouse.y * (ribbonProgress * 0.1);

                        if (x === 0) ctx.moveTo(x, y);
                        else ctx.lineTo(x, y);

                        // Small accent node markings
                        if (layer.primary && x % 48 === 0) {
                            ctx.fillStyle = 'rgba(15, 118, 110, 0.4)';
                            ctx.fillRect(x - 1, y - 1, 2, 2);
                        }
                    }

                    ctx.globalAlpha = baseAlpha;
                    ctx.strokeStyle = gradient;
                    ctx.lineWidth = (layer.primary ? 1.4 : 0.8) + (1 - ribbonProgress) * 0.5;
                    ctx.stroke();
                }
            });

            ctx.globalAlpha = 1.0;
            ctx.globalCompositeOperation = 'source-over';

            // Reduced motion: paint one frame and stop, keeping the artwork without the movement.
            if (!prefersReducedMotion) animationFrameId = requestAnimationFrame(render);
        };

        animationFrameId = requestAnimationFrame(render);

        // Resize resets an alpha:false canvas to opaque black. The animated loop repaints on the
        // next frame, but reduced motion paints once — so repaint after every resize (LANDING-V2).
        const ro = new ResizeObserver(() => {
            handleResize();
            if (prefersReducedMotion) {
                cancelAnimationFrame(animationFrameId);
                animationFrameId = requestAnimationFrame(render);
            }
        });
        ro.observe(container);

        return () => {
            cancelAnimationFrame(animationFrameId);
            ro.disconnect();
        };
    }, []);

    return (
        <div
            ref={containerRef}
            onMouseMove={handlePointerMove}
            onMouseDown={handlePointerDown}
            onMouseLeave={handlePointerLeave}
            onTouchStart={handlePointerDown}
            onTouchMove={handlePointerMove}
            className={cn(
                'relative h-full w-full select-none overflow-hidden bg-background',
                className
            )}
        >
            <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 block opacity-25 sm:opacity-100" />

            {/* Center content — children (e.g. hero copy) or stencil title */}
            <div className={cn("relative z-10 flex h-full flex-col items-center justify-center text-center", !children && "px-6")}>
                {children ?? (
                    <h1 className="font-mono text-7xl md:text-9xl font-black tracking-tighter uppercase leading-none text-white">
                        AETHER
                    </h1>
                )}
            </div>
        </div>
    );
}
