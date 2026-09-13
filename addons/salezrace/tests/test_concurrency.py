# -*- coding: utf-8 -*-
"""Concurrency-adjacent invariants for racer number assignment.

Real multi-connection concurrency is expensive to set up inside a
`TransactionCase`. Instead we exercise the code paths that the production
concurrency guards protect (LOCK TABLE / SELECT FOR UPDATE) with adversarial
sequences of manual number sets, gap-fill assignments, and next-max
assignments, and assert the invariants those guards must uphold:

- Positive numbers are globally unique.
- No sequence of legal operations produces a duplicate or overwrites an
  existing positive number.
- Every unnumbered racer that goes through an assign action ends up with a
  positive unique number.
"""
import random

from odoo.exceptions import ValidationError

from .common import SalezRaceCase


class TestNumberingUniqueness(SalezRaceCase):
    def _all_positive_numbers(self):
        return [
            n for n in self.Racer.search([]).mapped("racer_no")
            if n and n > 0
        ]

    def test_alternating_manual_and_smallest_assignment_stays_unique(self):
        rng = random.Random(2026)
        for round_no in range(8):
            # Add a batch of unnumbered
            batch = self.Racer.create(
                [self.racer_vals(round_no * 100 + i) for i in range(10)]
            )
            # Manually pre-number some
            pre = batch[:3]
            # Non-overlapping range per round so manual numbers stay unique.
            manual_numbers = rng.sample(range(10_000 + round_no * 1000,
                                              10_000 + (round_no + 1) * 1000), 3)
            for r, n in zip(pre, manual_numbers):
                r.racer_no = n
            # Fill the rest with smallest available
            (batch - pre).action_assign_smallest_numbers()

            positives = self._all_positive_numbers()
            self.assertEqual(len(positives), len(set(positives)),
                             "duplicate after round %d" % round_no)
            self.assertTrue(all(r.racer_no > 0 for r in batch))

    def test_next_max_batches_never_collide(self):
        # Pre-seed a manual high number to make next-max start from there
        self.make_racer(0, racer_no=42)
        for _ in range(5):
            batch = self.Racer.create(
                [self.racer_vals(1000) for _ in range(7)]
            )
            batch.action_assign_number()
            positives = self._all_positive_numbers()
            self.assertEqual(len(positives), len(set(positives)))

    def test_duplicate_write_fails_after_batch_assign(self):
        batch = self.Racer.create([self.racer_vals(i) for i in range(20)])
        batch.action_assign_smallest_numbers()
        # Any attempt to reassign an existing number must fail
        existing = batch[0].racer_no
        with self.assertRaises(ValidationError):
            batch[1].write({"racer_no": existing})

    def test_smallest_fill_ignores_already_numbered(self):
        preserved = self.make_racer(0, racer_no=7)
        newcomers = self.Racer.create(
            [self.racer_vals(i) for i in range(10)]
        )
        (preserved | newcomers).action_assign_smallest_numbers()
        self.assertEqual(preserved.racer_no, 7)
        # No newcomer got number 7
        self.assertNotIn(7, newcomers.mapped("racer_no"))
        # Every newcomer got positive unique
        nums = sorted(newcomers.mapped("racer_no"))
        self.assertEqual(len(set(nums)), len(nums))
        self.assertTrue(all(n > 0 for n in nums))

    def test_high_manual_number_does_not_leave_gap_open_for_smallest(self):
        self.make_racer(0, racer_no=10000)
        newcomer = self.make_racer(1)
        newcomer.action_assign_smallest_numbers()
        # Fills gap starting from 1, not from 10001
        self.assertEqual(newcomer.racer_no, 1)

    def test_high_manual_number_pushes_next_max_up(self):
        self.make_racer(0, racer_no=10000)
        newcomer = self.make_racer(1)
        newcomer.action_assign_number()
        self.assertEqual(newcomer.racer_no, 10001)
