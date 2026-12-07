import unittest

from xylo import keyboard
from xylo.presentation import PROGRAM, calibration, piece, select_numbers


class PresentationTests(unittest.TestCase):
    def test_rehearsal_selection_matches_the_printed_set_list(self):
        expected = ("Ode to Joy (opening theme)", "Twinkle, Twinkle, Little Star",
                    "Mary Had a Little Lamb", "Amazing Grace")
        self.assertEqual(tuple(PROGRAM[i] for i in select_numbers("3-6")), expected)
        self.assertEqual(list(select_numbers(" play ")), list(range(6)))
        self.assertEqual(list(select_numbers("4")), [3])
        for command in ("0", "7", "4-2", "3-", "2-7", "3-4-6", "x"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                select_numbers(command)

    def test_every_program_fits_and_strikes_in_order(self):
        for orientation in ("original", "flipped"):
            notes = calibration(orientation)
            for i in range(len(PROGRAM)):
                number = piece(notes, i)
                frames = number["frames"]
                self.assertLessEqual(len(frames), 640)
                actual = []
                for before, contact, rebound in zip(frames, frames[1:], frames[2:]):
                    for color, note in notes.items():
                        taught = note["frames"]
                        if before[1:] == taught[0][1:] and [contact,rebound] == taught[1:]:
                            actual.append(color)
                self.assertEqual(actual, [color for color, _ in number["score"]])
                self.assertEqual(frames[0][1:], notes[actual[0]]["frames"][0][1:])
                self.assertEqual(frames[-1][1:], notes[actual[-1]]["frames"][0][1:])

    def test_compressed_travel_tracks_the_original_ramp(self):
        from itertools import accumulate
        from bisect import bisect_left
        for source, dest in (([1220,1002,720], [1700,1214,412]),
                             ([1400,1214,412], [1340,1214,412])):
            raw = keyboard.note_travel(source, dest, 1275)
            compact = keyboard.compact_travel(raw)
            times = list(accumulate(f[0] for f in compact))
            self.assertEqual(times[-1], 1275)
            self.assertEqual(compact[0][1:], source)
            self.assertEqual(compact[-1][1:], dest)
            t = 0
            for dt, *target in raw[1:]:
                t += dt
                j = bisect_left(times, t)
                u = (t - times[j-1]) / (times[j] - times[j-1])
                for a,b,n in zip(compact[j-1][1:], compact[j][1:], target):
                    self.assertLessEqual(abs(n - (a + u*(b-a))), 3.00001)

