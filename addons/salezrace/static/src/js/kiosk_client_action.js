/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onMounted, onWillUnmount } from "@odoo/owl";

const CHANNEL = "salezrace.kiosk";
const NOTIF_TYPE = "salezrace.kiosk";

// Phases:
//   idle       -> waiting for a racer to be broadcast
//   racer      -> racer loaded, ready
//   countdown  -> counting down
//   started    -> flash "START!" then show start time
//   cancelled  -> flash "Zrusene" then back to racer/idle
export class KioskClientAction extends Component {
    static template = "salezrace.KioskClientAction";

    setup() {
        this.orm = useService("orm");
        this.busService = null;

        this.state = useState({
            phase: "idle",
            racer: null,          // racer summary
            seconds: 0,           // integer seconds remaining
            deadline: 0,          // performance.now() deadline for tick precision
            startedAt: null,      // datetime string when server confirmed start
            lastStartedRacerId: null,
        });

        this._tickTimer = null;
        this._flashTimer = null;
        this._audioCtx = null;
        this._startInFlight = false;
        this._destroyed = false;

        this._onKioskNotif = (msg) => {
            if (this._destroyed) return;
            this._handleNotif(msg);
        };

        onMounted(async () => {
            this.busService = this.env.services.bus_service;
            await this.busService.addChannel(CHANNEL);
            this.busService.subscribe(NOTIF_TYPE, this._onKioskNotif);
        });

        onWillUnmount(() => {
            this._destroyed = true;
            if (this.busService) {
                this.busService.deleteChannel(CHANNEL);
            }
            this._clearTimers();
            if (this._audioCtx) {
                try { this._audioCtx.close(); } catch (_e) {}
            }
        });
    }

    // ---- helpers -------------------------------------------------------
    _clearTimers() {
        if (this._tickTimer) {
            clearInterval(this._tickTimer);
            this._tickTimer = null;
        }
        if (this._flashTimer) {
            clearTimeout(this._flashTimer);
            this._flashTimer = null;
        }
    }

    _ensureAudio() {
        if (this._audioCtx) return this._audioCtx;
        try {
            const AC = window.AudioContext || window.webkitAudioContext;
            if (AC) this._audioCtx = new AC();
        } catch (_e) {
            this._audioCtx = null;
        }
        return this._audioCtx;
    }

    _beep(freq, durationMs) {
        const ctx = this._ensureAudio();
        if (!ctx) return;
        try {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = "sine";
            osc.frequency.value = freq;
            gain.gain.value = 0.001;
            osc.connect(gain).connect(ctx.destination);
            const now = ctx.currentTime;
            gain.gain.linearRampToValueAtTime(0.4, now + 0.01);
            gain.gain.exponentialRampToValueAtTime(0.001, now + durationMs / 1000);
            osc.start(now);
            osc.stop(now + durationMs / 1000 + 0.02);
        } catch (_e) {
            // Audio can fail before first user interaction on some browsers.
        }
    }

    // ---- bus handling --------------------------------------------------
    _handleNotif(msg) {
        switch (msg?.type) {
            case "select":
                this._handleSelect(msg.racer);
                break;
            case "clear":
                this._handleClear();
                break;
            case "countdown":
                this._handleCountdown(msg);
                break;
            case "cancel":
                this._handleCancel();
                break;
            case "started":
                this._handleStarted(msg);
                break;
            default:
                break;
        }
    }

    _handleSelect(racer) {
        if (!racer) {
            this._handleClear();
            return;
        }
        this._clearTimers();
        this.state.racer = racer;
        this.state.startedAt = null;
        this.state.phase = "racer";
    }

    _handleClear() {
        this._clearTimers();
        this.state.racer = null;
        this.state.seconds = 0;
        this.state.startedAt = null;
        this.state.phase = "idle";
    }

    _handleCountdown(msg) {
        if (msg.racer) {
            this.state.racer = msg.racer;
        }
        if (!this.state.racer) return;
        this._clearTimers();
        const seconds = Math.max(1, parseInt(msg.seconds, 10) || 5);
        this.state.seconds = seconds;
        this.state.deadline = performance.now() + seconds * 1000;
        this.state.phase = "countdown";
        this._beep(660, 120);
        this._tickTimer = setInterval(() => this._tick(), 100);
    }

    _tick() {
        if (this._destroyed) return;
        if (this.state.phase !== "countdown") return;
        const remainingMs = this.state.deadline - performance.now();
        if (remainingMs <= 0) {
            // Go straight to START — never render a "0".
            this._clearTimers();
            this.state.phase = "started";
            this._fireStart();
            return;
        }
        const nextSeconds = Math.ceil(remainingMs / 1000);
        if (nextSeconds !== this.state.seconds) {
            this.state.seconds = nextSeconds;
            this._beep(660, 120);
        }
    }

    async _fireStart() {
        if (this._startInFlight) return;
        const racer = this.state.racer;
        if (!racer) return;
        this._startInFlight = true;
        this._beep(1320, 500);
        try {
            await this.orm.call("salezrace.racer", "action_start", [racer.id], {});
        } catch (_e) {
            // Most likely already started elsewhere; still fall through to
            // the "started" render below so the operator sees the flash.
        } finally {
            this._startInFlight = false;
        }
        if (this._destroyed) return;
        // The server-side hook will also broadcast a "started" event; reflect
        // immediately so the kiosk shows START! without waiting for the bus.
        this._handleStarted({ racer_id: racer.id });
    }

    _handleStarted(msg) {
        if (this._destroyed) return;
        // Ignore starts for other racers if we're mid-countdown for someone else.
        if (this.state.racer && msg.racer_id && this.state.racer.id !== msg.racer_id) {
            return;
        }
        if (this.state.lastStartedRacerId === msg.racer_id && this.state.phase === "started") {
            // idempotent
            return;
        }
        this._clearTimers();
        this.state.phase = "started";
        this.state.seconds = 0;
        this.state.lastStartedRacerId = msg.racer_id;
        // After a short flash, unload the racer and return to the waiting screen.
        this._flashTimer = setTimeout(() => {
            if (this._destroyed) return;
            if (this.state.phase === "started") {
                this._handleClear();
            }
        }, 3000);
    }

    _handleCancel() {
        if (this._destroyed) return;
        if (this.state.phase !== "countdown") return;
        this._clearTimers();
        this.state.phase = "cancelled";
        this._flashTimer = setTimeout(() => {
            if (this._destroyed) return;
            this.state.phase = this.state.racer ? "racer" : "idle";
        }, 1500);
    }

    // ---- UI handlers -----------------------------------------------------
    onHintClick() {
        // Tap on the waiting text: try to enter fullscreen (best-effort).
        // Also unlocks WebAudio, which needs a user gesture on iPad.
        try {
            const ctx = this._ensureAudio();
            if (ctx && ctx.state === "suspended") {
                ctx.resume().catch(() => {});
            }
            const el = document.documentElement;
            if (el.requestFullscreen) {
                const res = el.requestFullscreen();
                if (res && typeof res.catch === "function") {
                    res.catch(() => {});
                }
            }
        } catch (_e) {
            // Fullscreen is best-effort; users can also use F11 / browser UI.
        }
    }

    // ---- template helpers ---------------------------------------------
    get racerLabel() {
        const r = this.state.racer;
        if (!r) return "";
        const num = r.racer_no ? `#${r.racer_no}` : "";
        const name = `${r.first_name || ""} ${r.last_name || ""}`.trim();
        return `${num} ${name}`.trim();
    }
}

registry.category("actions").add("salezrace.kiosk_action", KioskClientAction);
