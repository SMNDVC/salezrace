/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, useState, onWillStart, onMounted, onWillUnmount } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

const KIOSK_CHANNEL = "salezrace.kiosk";
const KIOSK_NOTIF = "salezrace.kiosk";

export class StartClientAction extends Component {
    static template = "salezrace.StartClientAction";

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.busService = null;

        this.state = useState({
            racerNo: "",
            racer: null,
            loading: false,
            error: null,
            recentStarted: [],
            nextToStart: [],
            // Countdown state (from the kiosk bus)
            countdownActive: false,
            countdownSeconds: 0,
            countdownRacerId: null,
            // Configured default countdown length (fetched from server)
            configuredCountdown: 5,
        });

        this._debounceTimer = null;
        this._countdownTimer = null;
        this._destroyed = false;
        this._onKioskNotif = (msg) => {
            if (this._destroyed) return;
            this._handleNotif(msg);
        };

        onWillStart(async () => {
            await this.fetchLists();
            await this.fetchConfig();
        });

        onMounted(async () => {
            this.busService = this.env.services.bus_service;
            await this.busService.addChannel(KIOSK_CHANNEL);
            this.busService.subscribe(KIOSK_NOTIF, this._onKioskNotif);
        });

        onWillUnmount(() => {
            this._destroyed = true;
            if (this.busService) {
                this.busService.deleteChannel(KIOSK_CHANNEL);
            }
            if (this._countdownTimer) {
                clearInterval(this._countdownTimer);
                this._countdownTimer = null;
            }
            if (this._debounceTimer) {
                clearTimeout(this._debounceTimer);
                this._debounceTimer = null;
            }
        });
    }

    // ---------- Derived ----------
    get canStart() {
        const r = this.state.racer;
        return !!(r && r.racer_no && r.racer_no !== 0 && !r.start_time);
    }

    get canCountdown() {
        return this.canStart && !this.state.countdownActive;
    }

    // ---------- Data fetch ----------
    async fetchConfig() {
        try {
            const seconds = await this.orm.call(
                "salezrace.kiosk",
                "get_countdown_seconds",
                [],
                {}
            );
            if (Number.isFinite(seconds) && seconds > 0) {
                this.state.configuredCountdown = seconds;
            }
        } catch (_e) {
            // Non-fatal; keep default.
        }
    }

    async fetchLists() {
        try {
            const started = await this.orm.searchRead(
                "salezrace.racer",
                [["start_time", "!=", false]],
                ["id", "racer_no", "first_name", "last_name", "start_time"],
                { order: "start_time desc", limit: 10 }
            );
            const waiting = await this.orm.searchRead(
                "salezrace.racer",
                [["start_time", "=", false], ["racer_no", "!=", 0]],
                ["id", "racer_no", "first_name", "last_name"],
                { order: "racer_no asc", limit: 10 }
            );
            this.state.recentStarted = started;
            this.state.nextToStart = waiting;
        } catch (e) {
            this.notification.add(e?.message || "Failed to load summary lists.", { type: "danger" });
        }
    }

    onInputChange(ev) {
        this.state.racerNo = ev.target.value;
        clearTimeout(this._debounceTimer);
        this._debounceTimer = setTimeout(() => this.fetchRacer(), 200);
    }

    async fetchRacer() {
        this.state.error = null;
        const noVal = parseInt(this.state.racerNo, 10);
        if (!Number.isFinite(noVal) || noVal <= 0) {
            this.state.racer = null;
            // Clear kiosk when the operator empties the input.
            this._broadcastClear();
            return;
        }
        this.state.loading = true;
        try {
            const res = await this.orm.searchRead(
                "salezrace.racer",
                [["racer_no", "=", noVal]],
                ["id", "first_name", "last_name", "age", "gender", "category", "racer_no", "start_time"]
            );
            this.state.racer = res.length ? res[0] : null;
            if (!this.state.racer) {
                this.state.error = "Racer not found.";
                this._broadcastClear();
            } else {
                this._broadcastSelect(this.state.racer.id);
            }
        } catch (e) {
            this.state.error = e?.message || "Failed to fetch racer.";
        } finally {
            this.state.loading = false;
        }
    }

    // ---------- Kiosk broadcast ----------
    async _broadcastSelect(racerId) {
        try {
            await this.orm.call("salezrace.kiosk", "broadcast_select", [racerId], {});
        } catch (_e) {
            // Non-fatal — kiosk is auxiliary.
        }
    }

    async _broadcastClear() {
        try {
            await this.orm.call("salezrace.kiosk", "broadcast_clear", [], {});
        } catch (_e) {}
    }

    // ---------- UI handlers ----------
    async onClickStart() {
        if (!this.state.racer) return;
        try {
            await this.orm.call("salezrace.racer", "action_start", [this.state.racer.id], {});
            await this.fetchRacer();
            await this.fetchLists();
        } catch (e) {
            this.notification.add(e?.message || "Cannot start.", { type: "danger" });
        }
    }

    async onClickCountdown() {
        if (!this.canCountdown) return;
        try {
            await this.orm.call(
                "salezrace.kiosk",
                "broadcast_countdown",
                [this.state.racer.id],
                {}
            );
        } catch (e) {
            this.notification.add(e?.message || "Failed to trigger countdown.", { type: "danger" });
        }
    }

    async onClickCancelCountdown() {
        try {
            await this.orm.call("salezrace.kiosk", "broadcast_cancel", [], {});
        } catch (e) {
            this.notification.add(e?.message || "Failed to cancel countdown.", { type: "danger" });
        }
    }

    onClickRevert(row) {
        this.dialog.add(ConfirmationDialog, {
            title: "Revert start?",
            body: `Remove start time for racer #${row.racer_no} ${row.first_name} ${row.last_name}?`,
            confirm: async () => {
                try {
                    await this.orm.write("salezrace.racer", [row.id], { start_time: false, finish_time: false });
                    if (this.state.racer && this.state.racer.id === row.id) {
                        this.state.racer.start_time = false;
                    }
                    await this.fetchLists();
                    this.notification.add("Start time removed.", { type: "warning" });
                } catch (e) {
                    this.notification.add(e?.message || "Failed to revert.", { type: "danger" });
                }
            },
        });
    }

    async onClickLoad(row) {
        try {
            this.state.racerNo = String(row.racer_no || "");
            await this.fetchRacer();
        } catch (e) {
            this.notification.add(e?.message || "Failed to load racer.", { type: "danger" });
        }
    }

    // ---------- Bus handling ----------
    _handleNotif(msg) {
        switch (msg?.type) {
            case "countdown":
                this._onBusCountdown(msg);
                break;
            case "cancel":
                this._onBusCancel();
                break;
            case "started":
                this._onBusStarted(msg);
                break;
            default:
                break;
        }
    }

    _onBusCountdown(msg) {
        const seconds = Math.max(1, parseInt(msg.seconds, 10) || 5);
        this.state.countdownActive = true;
        this.state.countdownSeconds = seconds;
        this.state.countdownRacerId = msg.racer_id;
        if (this._countdownTimer) clearInterval(this._countdownTimer);
        this._countdownTimer = setInterval(() => {
            if (this._destroyed) {
                this._clearCountdownTimer();
                return;
            }
            if (this.state.countdownSeconds <= 1) {
                this._clearCountdownTimer();
                // Fall back to zero; the "started" bus event will finalize state.
                this.state.countdownSeconds = 0;
                this.state.countdownActive = false;
            } else {
                this.state.countdownSeconds -= 1;
            }
        }, 1000);
    }

    _onBusCancel() {
        this._clearCountdownTimer();
        this.state.countdownActive = false;
        this.state.countdownSeconds = 0;
        this.state.countdownRacerId = null;
    }

    async _onBusStarted(msg) {
        this._clearCountdownTimer();
        this.state.countdownActive = false;
        this.state.countdownSeconds = 0;
        this.state.countdownRacerId = null;
        // Refresh lists & currently loaded racer if it matches.
        try {
            await this.fetchLists();
        } catch (_e) {}
        if (this._destroyed) return;
        if (this.state.racer && this.state.racer.id === msg.racer_id) {
            this.state.racer.start_time = msg.start_time || true;
        }
    }

    _clearCountdownTimer() {
        if (this._countdownTimer) {
            clearInterval(this._countdownTimer);
            this._countdownTimer = null;
        }
    }
}

registry.category("actions").add("salezrace.start_action", StartClientAction);
