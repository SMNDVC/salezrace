# -*- coding: utf-8 -*-
"""Golden-fixture regression test.

The scenario in `_run_scenario` was executed against commit
6473215302c62cc88fbbc21f59cbc9a15fa3f999 (the battle-tested version). The
resulting JSON snapshot was frozen under `tests/golden/scenario_6473215.json`.
Running the same scenario against HEAD must reproduce that exact JSON,
byte-for-byte, otherwise a regression has been introduced.

Only ID-free, deterministic outputs are captured: names, numbers, categories,
final times, dashboard structure, name_search results, cron effect on pause
logs, etc.
"""
import json
import os
from datetime import datetime, timedelta

from odoo import fields

from .common import SalezRaceCase

BASE = datetime(2026, 8, 19, 8, 0, 0)
GOLDEN_PATH = os.path.join(os.path.dirname(__file__), "golden",
                           "scenario_6473215.json")

# Same list used to build the golden fixture — do not change without
# regenerating the JSON from 6473215.
AGES = [3, 5, 6, 9, 10, 13, 14, 17, 18, 29, 30, 39, 40, 49, 50, 70, 100]


def _strip_id(dashboard):
    out = []
    for pair in dashboard:
        p = {}
        for side in ("male", "female"):
            s = dict(pair[side])
            s["racers"] = [
                {k: v for k, v in row.items() if k != "id"} if row else {}
                for row in s["racers"]
            ]
            p[side] = s
        out.append(p)
    return out


class TestGoldenScenario(SalezRaceCase):
    """Replay the frozen 6473215 scenario and assert byte-equal output."""

    def _run_scenario(self):
        Racer = self.Racer
        PauseLog = self.PauseLog
        FinishLog = self.FinishLog
        cp1, cp2 = self.cp1, self.cp2

        # --- Scenario A: category matrix
        category_probe = []
        for age in AGES:
            for gender in ("male", "female"):
                r = Racer.create({
                    "first_name": "Probe%d%s" % (age, gender[:1]),
                    "last_name": "Cat",
                    "age": age,
                    "gender": gender,
                })
                category_probe.append({
                    "age": age,
                    "gender": gender,
                    "category": r.category,
                })
        r0 = Racer.create({
            "first_name": "Zero", "last_name": "Cat",
            "age": 0, "gender": "male",
        })
        age0_category = r0.category or None

        # --- Scenario B: numbering
        num_batch = Racer.create([
            {"first_name": "N%d" % i, "last_name": "Num",
             "age": 25, "gender": "male"}
            for i in range(1, 8)
        ])
        num_batch[0].racer_no = 5
        num_batch[3].racer_no = 2
        rest = num_batch - (num_batch[0] | num_batch[3])
        rest.action_assign_smallest_numbers()
        numbering_result = [
            {"first_name": r.first_name, "racer_no": r.racer_no}
            for r in num_batch.sorted("id")
        ]

        solo = Racer.create({
            "first_name": "SoloMax", "last_name": "N",
            "age": 25, "gender": "male",
        })
        solo.action_assign_number()
        next_after_max = solo.racer_no

        batch2 = Racer.create([
            {"first_name": "B%d" % i, "last_name": "N",
             "age": 25, "gender": "male"}
            for i in range(3)
        ])
        batch2.action_assign_number()
        next_max_batch = sorted(batch2.mapped("racer_no"))

        # --- Scenario C: race with fixed durations & pauses
        race_batch = Racer.create([
            {
                "first_name": "R%02d" % i,
                "last_name": "Race",
                "age": AGES[i % len(AGES)],
                "gender": "male" if i % 2 == 0 else "female",
            }
            for i in range(20)
        ])
        race_batch.action_assign_smallest_numbers()
        sorted_race = race_batch.sorted("id")
        for i, r in enumerate(sorted_race):
            r.write({
                "start_time": BASE,
                "finish_time": BASE + timedelta(seconds=900 + i * 7),
            })

        for i, racer in enumerate(sorted_race[:5]):
            PauseLog.create({
                "racer_id": racer.id, "checkpoint_id": cp1.id,
                "start_time": BASE + timedelta(seconds=100),
                "end_time": BASE + timedelta(seconds=100 + 30 * (i + 1)),
            })
        PauseLog.create({
            "racer_id": sorted_race[5].id, "checkpoint_id": cp2.id,
            "start_time": BASE,
            "end_time": BASE + timedelta(seconds=999),
            "is_invalid": True,
        })
        for cp, secs in [(cp1, 10), (cp2, 20)]:
            PauseLog.create({
                "racer_id": sorted_race[6].id, "checkpoint_id": cp.id,
                "start_time": BASE,
                "end_time": BASE + timedelta(seconds=secs),
            })

        race_snapshot = [
            {
                "first_name": r.first_name,
                "racer_no": r.racer_no,
                "age": r.age,
                "gender": r.gender,
                "category": r.category,
                "final_time": r.final_time,
                "total_pause_time": r.total_pause_time,
                "search_key": r.search_key,
                "name_get": r.name_get()[0][1],
            }
            for r in sorted_race
        ]

        dashboard = _strip_id(Racer.get_dashboard_data())

        name_search_race = sorted(
            [n for _, n in Racer.name_search("Race", limit=200)]
        )
        some_no = sorted_race[0].racer_no
        name_search_num = sorted(
            [n for _, n in Racer.name_search(str(some_no))]
        )

        fl_racer = Racer.create({
            "first_name": "FL", "last_name": "One",
            "age": 25, "gender": "male", "racer_no": 999,
        })
        fl_racer.write({"start_time": BASE})
        fl_time = BASE + timedelta(minutes=17, seconds=45)
        fl = FinishLog.create({"time": fl_time, "racer_no_input": 999})
        finish_log_before = {
            "resolves_racer": fl.racer_id.id == fl_racer.id,
            "first_name": fl.first_name,
            "last_name": fl.last_name,
            "age": fl.age,
            "gender": fl.gender,
            "assigned": fl.assigned,
        }
        fl.action_assign()
        finish_log_after = {
            "assigned": fl.assigned,
            "racer_final_time": fl_racer.final_time,
            "racer_finish_time": str(fl_racer.finish_time),
        }
        fl_unknown = FinishLog.create({
            "time": fl_time, "racer_no_input": 424242,
        })
        finish_log_unknown_resolves = bool(fl_unknown.racer_id)

        stale = PauseLog.create({
            "racer_id": sorted_race[10].id, "checkpoint_id": cp1.id,
            "start_time": fields.Datetime.now() - timedelta(minutes=5),
        })
        fresh = PauseLog.create({
            "racer_id": sorted_race[11].id, "checkpoint_id": cp1.id,
            "start_time": fields.Datetime.now(),
        })
        closed_old = PauseLog.create({
            "racer_id": sorted_race[12].id, "checkpoint_id": cp1.id,
            "start_time": fields.Datetime.now() - timedelta(minutes=10),
            "end_time": fields.Datetime.now() - timedelta(minutes=9),
        })
        PauseLog._cron_revert_old_pauses()
        cron_result = {
            "stale_gone": not stale.exists(),
            "fresh_kept": bool(fresh.exists()),
            "closed_kept": bool(closed_old.exists()),
        }

        return {
            "category_probe": category_probe,
            "age0_category": age0_category,
            "numbering_result": numbering_result,
            "next_after_max": next_after_max,
            "next_max_batch": next_max_batch,
            "race_snapshot": race_snapshot,
            "dashboard": dashboard,
            "name_search_race": name_search_race,
            "name_search_num": name_search_num,
            "finish_log_before": finish_log_before,
            "finish_log_after": finish_log_after,
            "finish_log_unknown_resolves": finish_log_unknown_resolves,
            "cron_result": cron_result,
        }

    def _canonical(self, obj):
        return json.loads(json.dumps(obj, default=str, sort_keys=True))

    def test_replay_matches_golden_fixture(self):
        produced = self._canonical(self._run_scenario())
        regenerate = os.environ.get("SALEZRACE_REGEN_GOLDEN") == "1"
        if regenerate:
            with open(GOLDEN_PATH, "w", encoding="utf-8") as fh:
                json.dump(produced, fh, indent=2, sort_keys=True)
                fh.write("\n")
            return

        with open(GOLDEN_PATH, "r", encoding="utf-8") as fh:
            golden = json.load(fh)

        # Compare per-key first for readable failures, then whole blob.
        for key in sorted(golden.keys()):
            self.assertEqual(
                produced.get(key), golden[key],
                "Golden mismatch on key %r" % key,
            )
        self.assertEqual(produced, golden)
