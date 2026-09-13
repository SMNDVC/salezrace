# SalezRace — Battle-Tested Behavior Contract

Purpose: describe **how the app worked** (and must keep working) so automated tests can assert behavior on an updated codebase.

Sources: live event (~200 racers, hours-long, concurrent stations), manual verification, and the approved functional description below. This is a **what** document. Implementation details are out of scope.

Scale target for tests: **~200 expected**, stress at **400**.

---

## Context

Single-day sports event. Multiple operator stations at once:

- Registration desk
- Start line
- Finish line
- Several checkpoint tablets (pause)
- Manager

Concurrent use must stay correct: no duplicate race numbers; no lost start/finish/pause data.

Odoo 17 + Postgres. Operator UI uses Slovak labels where noted. Fresh empty dataset each event (no migration / reverse compatibility required).

---

## App layout (preserved)

Top-level app **SalezRace**, menu order and visibility:


| Menu         | Seq | Visible to                          |
| ------------ | --- | ----------------------------------- |
| Registration | 10  | Registration, Start/Finish, Manager |
| Start        | 20  | Start/Finish, Manager               |
| Finish       | 30  | Start/Finish, Manager               |
| Pause        | 40  | Pause, Manager                      |
| Dashboard    | 50  | Manager only                        |


Non-managers: Discuss and technical Apps menu hidden (Manager only).

---

## Race rules (must preserve)

### Identity

Required: first name, last name, age, gender (Male/Female). Optional: email, race number.

### Race number

- Positive integer = assigned; unique among assigned numbers.
- Unassigned allowed (many at once). Unassigned is “no number” / zero.

### Category (14 values)

Derived from age + gender.

Age buckets (defaults; display labels):


| Bucket code | Ages    | Label   |
| ----------- | ------- | ------- |
| U6          | under 6 | `< 6`   |
| 6           | 6–9     | `6-9`   |
| 10          | 10–13   | `10-13` |
| 14          | 14–17   | `14-17` |
| 18          | 18–30   | `18-30` |
| 31          | 31–44   | `31-44` |
| 45          | 45+     | `45+`   |


Prefix `M` / `F` → `MU6, M6, M10, M14, M18, M31, M45` and `FU6, F6, F10, F14, F18, F31, F45`.

### Timing

- Start time and finish time recorded as server “now” by operators.
- Valid pause time subtracted from elapsed.
- **Net final time** = `finish − start − valid pauses`, shown as `mm:ss`.
- Official result; ranking = fastest net time ascending.
- Ranking must use **numeric** duration (not text sort of `mm:ss`).

### Display name

`First Last (#number)`.

---

## Racer lifecycle

```
Registered → (assign number) → Numbered → (Start) → Started
  ↔ (Prestoj / Pokračovať) Paused
  → (Finish) → Finished

Revert start: Started → Numbered (clears start and any finish)
Revert finish: Finished → Started (clears finish only)
```

Rules:

- Cannot start without a positive race number.
- Cannot start twice.
- Cannot finish if not started.
- Cannot finish twice.

---

## Screens

### Registration list

- Editable list; newest on top; inline create/edit.
- Fields: race number, first/last name, age, gender, category, email.
- Required on entry: first, last, age, gender.
- Combined free-text search (“Dataset”) across name, age, gender, number.
- Filters: Unassigned, Started, Finished. Group by Gender. Category side panel (Start/Finish + Manager).
- **Assign Number** (per row / selection): next available number for unnumbered.
- **Assign Numbers** (Action menu bulk): smallest unused positives for selected unnumbered; keep existing; fill gaps; deterministic.
- Manager: **Edit Times**, **Show Pause Logs**.

### Start screen

- Number lookup → show name, number, age, gender, category, started flag.
- **Start**: start time = now. Only if positive number and not started.
- **Last 10 started** + **Revert** (clears start and finish).
- **Next to start**: numbered, not started, ordered by race number **ascending (lowest first)**. Race number **is** start order. **Load** fills the lookup.
- Large-font / touch-friendly.

### Finish screen

- **On Track**: started, not finished → **Finish now** (finish = now).
- **Finishers**: start, finish, net time → **Revert** (confirm) clears finish.
- Live sync via **Odoo bus only** (no periodic polling).

### Pause screen

- Pick checkpoint (by sequence). **Späť** back to list.
- On-track racers for that checkpoint; pause time at checkpoint + live counter.
- **Prestoj** — start pause.
- **Pokračovať** — end pause; **only the operator who started** may end.
- **Korekcia** — set pause seconds for this checkpoint (supersedes prior logs there).
- If paused by another operator elsewhere → show lock / other checkpoint.
- Live list via **bus** (no polling). Only local per-second tick for open pause counter (display only).
- Abandoned open pauses auto-cleared after a timeout (open only; not properly ended history).
- Valid pause total feeds net final time.

Slovak labels to keep: Bežec, Prestoj, Korekcia, Späť, Pokračovať.

### Dashboard + PDF (Manager)

- Male/female category pairs in fixed order:  
`(MU6,FU6), (M6,F6), (M10,F10), (M14,F14), (M18,F18), (M31,F31), (M45,F45)`.
- Per category: top 3 by fastest net time (age, name, time).
- Overall top-3 across all finishers annotated `(top N)`.
- Age-range label in header. Hide empty pairs.
- Refresh; Print → PDF matching layout:
  - A4 portrait, tight margins, 90 dpi, no header line.
  - Two cards/row: male header `#6B8BA4`, female `#C97B84`.

### Manager time wizard

- From Registration: view/set start & finish; live net preview; apply.

### Checkpoints (seed defaults)

1. Šplhanie
2. Beh cez pneumatiky
3. Podliezanie pod sieť
4. Beh cez auto
5. Prenos závažia
6. Sieť
7. Švihadlo
8. Ručkovanie

---

## Access rights (intended roles)

Clean Odoo groups under category **SalezRace** (no custom `salezrace_role` on users).


| Role             | Can do                                                                                                                                                     |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Manager**      | Full CRUD; all screens; Apps + Discuss                                                                                                                     |
| **Registration** | Registration only (reduced fields); create/read/update; **no delete** (archive instead); no Start/Finish/Pause/Dashboard; no start/finish/net/pause fields |
| **Start/Finish** | Registration **read-only**; full Start + Finish                                                                                                            |
| **Pause**        | Pause screen only                                                                                                                                          |


---

## Non-functional

- Concurrent number assignment never duplicates.
- Parallel start/finish/pause never loses/corrupts data.
- All cross-station refreshes: **bus only**, no polling.
- Fresh data each event.
- Module name `salezrace`; depends `base`, `web`, `mail`.

---

## Explicitly out of scope (for this contract)

- Penalties (TODO leftover).
- Old unused finish-log-then-assign UX as primary finish path (Finish screen is the workflow).
- Custom user “role” field (replaced by native groups).

---



