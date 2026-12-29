"""Exercise the independent audit with genuine events and in-memory corruptions."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import json
import unittest

import numpy as np

from reduce import ReduceSimulation
from tests.test_mesh import diagonal
from tests.verify_reduce import control, initial, merge, rounds


def pair(count=12):
    """Start the producer and the ordinary replay solver from the same seed."""
    sim = ReduceSimulation(diagonal(), count, 42, 'adam', .65)
    replay = initial(diagonal(), count, 42)
    for _ in range(4):
        sim.step()
        replay.step()
    return sim, replay


class ReduceAuditTests(unittest.TestCase):
    """Check contraction decisions, Adam continuity, scheduling and control matching."""

    def test_compaction_and_next_ordinary_step(self):
        """Replay consecutive deletions before taking another ordinary Adam step."""
        for mode in ('M1', 'M2'):
            with self.subTest(mode=mode):
                sim, replay = pair()
                stats = Counter()
                for _ in range(3):
                    event = sim.reduce_one(mode, 42)
                    replay = merge(replay, event, 42, stats, rank=True)
                    self.assertEqual(sim.faces, replay.faces)
                    for field in ('points', 'colors', 'fixed', 'gradient', '_m', '_v', '_t'):
                        np.testing.assert_array_equal(getattr(sim, field), getattr(replay, field))
                self.assertEqual(stats['merges'], 3)
                self.assertEqual(stats['full rankings'], 3)
                self.assertEqual(stats['merge trial states'], 3 if mode == 'M1' else 63)
                sim.step()
                replay.step()
                np.testing.assert_array_equal(sim.points, replay.points)

    def test_tampered_loser_and_decision(self):
        """A complete but misplaced intermediate state must fail even on a losing path."""
        sim, replay = pair()
        event = sim.reduce_one('M2', 42)
        loser = (event['winner']+1) % 3
        for field in ('before', 'ring', 'moved', 'painted', 'state', 'colors', 'loss',
                      'best', 'winner', 'missing'):
            with self.subTest(field=field):
                bad = deepcopy(event)
                item = bad['attempts'][loser]
                trace = item['trace']
                if field == 'before':
                    bad['before']['points'][0][0] += 1
                elif field == 'ring':
                    item['newFaces'][0].reverse()
                elif field in ('moved', 'painted'):
                    item[field].pop()
                elif field == 'state':
                    trace[1] = trace[0]
                elif field == 'colors':
                    trace[4]['colors'][0][0] += .01
                elif field == 'loss':
                    trace[2]['loss'] += .01
                elif field == 'best':
                    item['best'] = (item['best']+1) % 7
                elif field == 'winner':
                    bad['winner'] = loser
                else:
                    bad['attempts'].pop()
                with self.assertRaises(ValueError):
                    merge(replay, bad, 42, Counter())
        result = merge(replay, event, 42, Counter(), rank=True)
        np.testing.assert_array_equal(result.points, sim.points)

    def test_last_seam_and_failure(self):
        """Distinguish an impossible edit from an omitted legal one."""
        sim, replay = pair(2)
        sim.pinned[:] = replay.pinned[:] = True
        failure = sim.reduce_one('M2', 42)
        self.assertIs(merge(replay, failure, 42, Counter()), replay)
        sim.pinned[:] = replay.pinned[:] = False
        with self.assertRaisesRegex(ValueError, 'shortlist length'):
            merge(replay, failure, 42, Counter())
        event = sim.reduce_one('M2', 42)
        result = merge(replay, event, 42, Counter())
        self.assertEqual(len(result.faces), 1)
        self.assertTrue(result.fixed.all())
        self.assertGreater(result.loss, replay.loss)
        event['attempts'][0]['best'] = 6
        with self.assertRaisesRegex(ValueError, 'best step'):
            merge(replay, event, 42, Counter())

    def test_schedule_retry_and_counter(self):
        """After failing at step 22 the next opportunity is 23, with no immediate retry."""
        fields = ('t1_count', 'move_count', 'split_count', 'neutral_count', 'failed_rounds')
        lane = {k: np.zeros(201, int) for k in fields}
        due = [23, *range(24, 121, 2)]
        done = np.searchsorted(due, np.arange(201), side='right')
        lane.update(merge_count=done, merge_attempts=done.copy(), counts=80-done)
        lane['failed_rounds'][22:] = 1
        failure = dict(step=22, mode='M1', kind='merge', attempts=[], winner=-1)
        success = [dict(failure, step=k, attempts=[{}], winner=0) for k in due]
        events = [failure, *success]
        self.assertEqual(rounds('M1-80', 80, events, lane)[23], [success[0]])
        with self.assertRaisesRegex(ValueError, 'retried on failure'):
            rounds('M1-80', 80, [failure, *events], lane)
        lane['merge_attempts'][24] += 1
        with self.assertRaisesRegex(ValueError, 'merge_attempts'):
            rounds('M1-80', 80, events, lane)

    def test_baseline_and_padding(self):
        """Ignore extra padding and clock differences but detect an altered G control."""
        stream = BytesIO()
        image = np.zeros((3, 3, 3), np.uint8)
        history = [[], []]
        np.savez(stream, image=image, faces=json.dumps(history), events=json.dumps(history),
                 points=np.zeros((2, 5, 4, 2)), seconds=np.ones((2, 5)))
        data = dict(points=np.zeros((6, 5, 10, 2)), seconds=np.zeros((6, 5)))
        stream.seek(0)
        control(stream, data, image, history, history)
        data['points'][1, 3, 2, 0] = 1e-14
        stream.seek(0)
        with self.assertRaisesRegex(ValueError, 'R1/G1 mismatch points'):
            control(stream, data, image, history, history)


if __name__ == '__main__':
    unittest.main()
