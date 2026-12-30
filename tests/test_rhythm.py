"""Cuts on the music, speed changes and zoom. Uses Python and FFmpeg only."""
import math
from array import array
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
import wave

import moves
import music
import rhythm
from app import Project, find_ffmpeg
from motion import Motion
from plan_store import joined
from planner import FPS, reused_frames
from project_files import check_options
from shorts import Shorts, variants

DEMOS = Path(__file__).resolve().parent.parent/'demos'
RATE = 22050


def write_track(path, bpm, seconds, pattern, quiet=0, silent=False):
    """Kicks (k), snares (s) and hats (h) on sixteenth notes. quiet: seconds without bass."""
    rng, step = random.Random(1), 15/bpm
    data = [0.0]*(seconds*RATE)
    sounds = {'k': [.8*math.sin(2*math.pi*60*i/RATE)*math.exp(-18*i/RATE) for i in range(RATE//7)],
              's': [.5*rng.uniform(-1, 1)*math.exp(-30*i/RATE) for i in range(RATE//7)],
              'h': [.1*rng.uniform(-1, 1)*math.exp(-80*i/RATE) for i in range(RATE//20)]}
    n = 0
    while not silent and n*step < seconds:
        kind = pattern[n % len(pattern)]
        if kind in sounds and not (kind == 'k' and n*step < quiet):
            at = int(n*step*RATE)
            for i, v in enumerate(sounds[kind][:len(data)-at]):
                data[at+i] += v
        n += 1
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, RATE, 0, 'NONE', ''))
        out.writeframes(array('h', [int(max(-1, min(1, v))*32000) for v in data]).tobytes())


class Listening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.ffmpeg = Project(DEMOS/'example', temp.name).ffmpeg

    def hear(self, *args, **options):
        path = self.root/'track.wav'
        write_track(path, *args, **options)
        return music.Music(*music.levels(self.ffmpeg, path))

    def test_tempo_hits_and_drop(self):
        heard = self.hear(128, 40, 'khshkhshkhshkhsh', quiet=15)
        self.assertEqual(heard.tempo, 128)
        beat = 60/128
        strong = [t for t, strength in heard.hits if strength > .6]
        self.assertGreater(len(strong), 60)
        for t in strong:
            self.assertLess(abs(t/(beat/2)-round(t/(beat/2)))*beat/2, .025)
        self.assertLess(abs(heard.drops[0]-15), .5)

    def test_silence_has_no_rhythm(self):
        heard = self.hear(120, 12, 'k', silent=True)
        self.assertEqual((heard.hits, heard.tempo, heard.drops), ([], None, []))
        self.assertEqual([energy for _, _, energy in heard.sections], [0])

    def test_energy_compares_tracks_and_ignores_their_volume(self):
        path = self.root/'track.wav'
        write_track(path, 174, 24, 'khshkkshkhshkksh')
        bands = music.levels(self.ffmpeg, path)
        fast = music.Music(*bands)
        quiet = music.Music(*([v/6 for v in band] for band in bands))
        slow = self.hear(80, 24, 'k-------s-------')
        self.assertGreater(fast.sections[0][2], slow.sections[0][2]+.3)
        self.assertAlmostEqual(fast.sections[0][2], quiet.sections[0][2], delta=.03)

    def test_parts_rise_and_fall(self):
        parts = [self.root/f'{n}.wav' for n in range(3)]
        for path, pattern in zip(parts, ('k-------s-------', 'khshkkshkhshkksh', 'k-------s-------')):
            write_track(path, 160, 15, pattern)
        data = b''
        for path in parts:
            with wave.open(str(path)) as f:
                data += f.readframes(f.getnframes())
        with wave.open(str(self.root/'all.wav'), 'wb') as out:
            out.setparams((1, 2, RATE, 0, 'NONE', ''))
            out.writeframes(data)
        heard = music.Music(*music.levels(self.ffmpeg, self.root/'all.wav'))
        self.assertEqual(len(heard.sections), 3)
        for at, (start, _, _) in zip((15, 30), heard.sections[1:]):
            self.assertLess(abs(start-at), 1)
        low, high, end = (energy for _, _, energy in heard.sections)
        self.assertGreater(high, max(low, end)+.2)
        self.assertTrue(any(heard.bass))

    def test_corrections(self):
        measured = [(0, 10, .2), (10, 30, .7)]
        self.assertEqual(music.corrected(measured, []), measured)
        self.assertEqual(music.corrected(measured, [[15, 20, 1]]), [(0, 10, .2), (10, 15, .7), (15, 20, .1), (20, 30, .7)])
        self.assertEqual(music.corrected(measured, [[0, 30, 3]]), [(0, 30, .42)])
        music.check_energy({'splits': [4.5], 'levels': [[0, 10, 5]]})
        for bad in ([], {'splits': 3}, {'splits': ['a']}, {'levels': [[5, 2, 1]]}, {'levels': [[0, 2, 6]]}, {'levels': [[0, 2]]}):
            with self.assertRaises(ValueError):
                music.check_energy(bad)


class Moves(unittest.TestCase):
    def test_a_shot_never_repeats_a_picture(self):
        for size, move in ((30, [20, 2.1, 1.5]), (12, [5, 1.4, 1]), (40, [39, 3, 1.5]), (20, [0, 1, 1.5]), (9, None)):
            steps = [round(2*moves.offset(n, size, move)) for n in range(size+1)]
            self.assertTrue(all(b-a >= 2 for a, b in zip(steps, steps[1:])))
            self.assertGreaterEqual(moves.span(size, move), size)

    def test_parts_of_a_shot_join_up(self):
        def shown(begin, frames):
            text, first, length = moves.picker(30, [20, 2.1, 1.5], begin, frames)
            check = eval('lambda n:'+text.replace('not(', 'int(not ').replace('mod(n-', '(n-').replace(',2))', ')%2)'),
                         dict(eq=lambda a, b: a == b, between=lambda n, a, b: a <= n <= b, int=int))
            return [first+n for n in range(length) if check(n)]
        self.assertEqual(shown(0, 30), shown(0, 13)+shown(13, 17))
        self.assertEqual(len(shown(0, 30)), 30)


    def test_ffmpeg_reads_long_shots(self):
        # FFmpeg 9, in the Windows application, refuses a sum of more than 100 terms.
        for frames in (170, 450, 1800):
            text, _, length = moves.picker(frames, [frames//2, 1.4, 2.7], 0, frames)
            done = subprocess.run([find_ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=r=60:s=16x16', '-frames:v', '1',
                                   '-vf', f"trim=end_frame={length},select='{text}',null", '-f', 'null', '-'],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-300:])
            depth, terms = 0, {0: 1}
            for c in text:
                depth += (c == '(')-(c == ')')
                if c == '(':
                    terms[depth] = 1
                if c == '+':
                    terms[depth] += 1
                    self.assertLessEqual(terms[depth], 100)


class FakeMusic:
    def __init__(self, seconds, drops=(), sections=None):
        self.sections = sections or [(0, seconds, .72)]
        self.hits = [(round(n*.35, 2), 1 if n % 2 == 0 else .6) for n in range(int(seconds/.35))]
        self.drops, self.tempo = list(drops), 171
        self.bass = [strength if n % 4 == 0 else 0 for n, (_, strength) in enumerate(self.hits)]


def waves(seconds):
    """Flying with a lively instant every four seconds."""
    return [5+4*math.exp(-((n % 40)-20)**2/20) for n in range(seconds*10)]


def simulate(marks, seconds=400, heard=None, beats=((30, 5), (60, 4), (120, 5), (150, 4)), scores=None, energy=(), **options):
    end = seconds*FPS
    names = sorted({m['name'] for m in marks} | {'C'})
    tracks = {name: Motion(scores or waves(seconds), end) for name in names}
    options = {'duration': 15, 'count': 1, 'pace': 4, 'structure': 'impact', **options}
    check_options(options)
    engine = Shorts(marks, [(round(m['t']*FPS), end) for m in marks], [dict(t=t, rating=r) for t, r in beats],
                    [round(t*FPS) for t, _ in beats], 200*FPS, tracks, options, {},
                    heard or FakeMusic(200, [60.2]), energy)
    return engine, engine.build()['plans']


def marks(count=16):
    return [dict(name='AB'[i % 2], t=20+20*i, rating=3+i % 3, tags=[f'Move {i}'], before=2, after=2) for i in range(count)]


class Cutting(unittest.TestCase):
    def check(self, engine, plan, clips):
        hits = set(engine.beat.times) | {engine.music_end}
        cursor = plan['start']
        self.assertEqual(reused_frames(plan['sources']), 0)
        self.assertTrue(moves.valid(plan['moves'], plan['segments']))
        landings = {}
        for k, (index, (name, start, size), move) in enumerate(zip(plan['order'], plan['segments'], plan['moves'])):
            if k:
                self.assertIn(cursor, hits)
            if index is not None:
                self.assertEqual(start+moves.landing(move), round(clips[index]['t']*FPS))
                landings[index] = cursor+move[0]
            cursor += size
        self.assertEqual(cursor, plan['start']+plan['frames'])
        for pair in plan['pairs']:
            self.assertEqual(landings[pair['clip']], round(pair['beat']*FPS))
        self.assertLessEqual(abs(plan['frames']-engine.target), engine.tolerance)

    def test_every_pace(self):
        shots = []
        for pace in (2, 3, 4, 5):
            engine, (plan,) = simulate(marks(), pace=pace)
            self.check(engine, plan, marks())
            self.assertFalse(plan.get('slower'))
            self.assertLessEqual(plan['moves'][0][0], FPS)
            shots.append(len(plan['segments']))
        self.assertEqual(shots, sorted(set(shots)))
        # Close to the reference edit: 15 shots in 14 s.
        self.assertTrue(12 <= shots[2] <= 19)

    def test_shots_follow_the_energy(self):
        def average(**options):
            engine, (plan,) = simulate(marks(), **options)
            self.check(engine, plan, marks())
            self.assertFalse(plan.get('slower'))
            return plan['frames']/len(plan['segments'])/FPS, plan
        peak, _ = average()
        calm, plan = average(heard=FakeMusic(200, sections=[(0, 200, .2)]))
        self.assertGreater(calm, 1.8*peak)
        # The same track, corrected by hand or asked not to follow.
        self.assertGreater(average(energy=[[0, 200, 1]])[0], 1.8*peak)
        steady = average(follow=False)[0]
        self.assertAlmostEqual(average(heard=FakeMusic(200, sections=[(0, 200, .2)]), follow=False)[0], steady, delta=.15)
        # One to two seconds on an energetic track, about four on a calm one.
        self.assertTrue(1 <= peak < 2 and 1 <= steady < 2)
        self.assertGreater(calm, 3)
        self.assertLess(moves.strength(plan, 0), .6)

    def test_a_fall_makes_shots_longer_inside_one_short(self):
        heard = FakeMusic(200, sections=[(0, 59.85, .75), (59.85, 200, .15)])
        engine, _ = simulate(marks(), heard=heard)
        fall = engine.beat.falls[0]
        shots, end = engine.beat.cut(fall-10*FPS, 20*FPS, 3*FPS)
        cuts = [shot[0] for shot in shots]+[end]
        fast = [b-a for a, b in zip(cuts, cuts[1:]) if b <= fall]
        slow = [b-a for a, b in zip(cuts, cuts[1:]) if a >= fall]
        self.assertGreater(sum(slow)/len(slow), 1.6*sum(fast)/len(fast))

    def test_each_short_has_its_own_music_and_tricks(self):
        engine, plans = simulate(marks(), count=3)
        spans = sorted((p['start'], p['start']+p['frames']) for p in plans)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))
        used = [i for p in plans for i in p['order'] if i is not None]
        self.assertEqual(len(used), len(set(used)))
        for plan in plans:
            self.check(engine, plan, marks())
        self.assertTrue(any(plan['drops'] for plan in plans))

    def test_speed_only_when_asked(self):
        _, (fast,) = simulate(marks())
        _, (plain,) = simulate(marks(), speed=False)
        self.assertTrue(any(move[1] > 1.3 for move in fast['moves']))
        self.assertTrue(all(move[1:] == [1, 1] for move in plain['moves']))
        self.assertEqual([s[2] for s in plain['sources']], [s[2] for s in plain['segments']])

    def test_structures_and_no_accents(self):
        for structure in ('build', 'free'):
            engine, (plan,) = simulate(marks(), structure=structure)
            self.check(engine, plan, marks())
        engine, (plan,) = simulate(marks(), beats=())
        self.check(engine, plan, marks())

    def test_limits_and_crashes_are_respected(self):
        clips = marks()
        clips[0].update(locked=True, before=.6, after=.6)
        clips[1].update(tags=['Crash'])
        engine, plans = simulate(clips, count=4)
        for plan in plans:
            self.assertNotIn(1, plan['order'])
            for index, (name, start, size) in zip(plan['order'], plan['sources']):
                if name == 'B':
                    self.assertTrue(start+size <= 38*FPS or start >= 42*FPS)
                if index == 0:
                    self.assertTrue(start >= 19.4*FPS-1 and start+size <= 20.6*FPS+1)

    def test_a_shot_never_needs_more_than_its_footage(self):
        engine, _ = simulate(marks())
        cutter = rhythm.Cutter(engine, 2.4)
        for energy in (.1, .4, 1):
            cutter.follow(energy)
            for pre in range(5, 30, 3):
                for post in range(5, 40, 3):
                    for extra in range(0, 25, 4):
                        before, after = pre+extra, post+extra//2
                        (_, start, size), move = cutter.place('A', 1000, pre, post, before, after)
                        self.assertEqual(start+moves.landing(move), 1000)
                        self.assertGreaterEqual(start, 1000-before)
                        self.assertLessEqual(start+moves.span(size, move), 1000+after)

    def test_too_little_footage_falls_back_to_longer_shots(self):
        clips = [dict(name='C', t=t, rating=5) for t in (6, 13)]
        _, (plan,) = simulate(clips, seconds=20, beats=((10, 5), (14, 4)))
        self.assertTrue(plan['slower'])
        self.assertTrue(any('longer' in w for w in plan['warnings']))

    def test_the_end_leads_into_the_start(self):
        heard = FakeMusic(200, [60.2])
        heard.bars = [(8*n, 1.4) for n in range(25)]
        for structure in ('impact', 'build', 'free'):
            for pace in (2, 4):
                engine, plans = simulate(marks(), count=3, heard=heard, structure=structure, pace=pace, loop=True)
                for plan in plans:
                    self.assertTrue(joined(plan), (structure, pace))
                    self.assertEqual(reused_frames(plan['sources']), 0)
                    self.assertTrue(moves.valid(plan['moves'], plan['segments']))
                    # A whole number of bars, to the nearest frame.
                    self.assertEqual(plan['loop'] % 4, 0)
                    self.assertAlmostEqual(plan['frames'], plan['loop']*.35*FPS, delta=.6)
                    self.assertLessEqual(abs(plan['frames']-engine.target), engine.tolerance)
                    # Same speed on both sides, and no zoom left at the end.
                    self.assertAlmostEqual(plan['moves'][-1][2], plan['moves'][0][1], delta=.15)
                    self.assertGreaterEqual(plan['segments'][-1][2]-plan['moves'][-1][0], rhythm.REST)
                    self.assertFalse(any('loop' in w for w in plan['warnings']))
                    self.assertIsNone(rhythm.swap(engine, plan, 0, []))

    def test_a_loop_respects_limits_and_says_when_it_fails(self):
        clips = [dict(name='A', t=20, rating=5, locked=True, before=.4, after=2)]+marks()[4:]
        clips[0]['tags'] = ['Hook']
        engine, (plan,) = simulate(clips, loop=True)
        self.assertEqual(plan['opening'], 0)
        self.assertNotIn('loop', plan)
        self.assertTrue(any('Does not loop' in w for w in plan['warnings']))
        clips[0]['before'] = 2
        engine, (plan,) = simulate(clips, loop=True)
        # No tempo known: the picture loops, on a hit of the track or not.
        self.assertEqual(plan['loop'], 0)
        name, start, size = plan['sources'][-1]
        self.assertGreaterEqual(start, 18*FPS)

    def test_ten_shorts_share_the_best_tricks(self):
        clips = [dict(name='ABC'[i % 3], t=12+15*i, rating=5 if i < 6 else 4 if i < 12 else 3, tags=[f'Move {i}'],
                      before=2, after=2) for i in range(22)]
        for structure in ('impact', 'build', 'free'):
            _, plans = simulate(clips, count=10, structure=structure, loop=True)
            self.assertEqual(len(plans), 10)
            self.assertEqual(variants(plans), [None]*10)
            for plan in plans:
                self.assertGreaterEqual(max(clips[i]['rating'] for i in plan['order'] if i is not None), 4)
            used = [i for plan in plans for i in plan['order'] if i is not None]
            self.assertEqual(len(used), len(set(used)))

    def test_variants_point_to_the_first_short(self):
        _, plans = simulate(marks(2), count=3)
        found = variants(plans)
        self.assertEqual(found[0], None)
        self.assertTrue(any(v is not None for v in found))
        self.assertTrue(all(v is None or found[v] is None for v in found))

    def test_replace_keeps_the_rhythm(self):
        engine, plans = simulate(marks(5))
        plan = plans[0]
        k = plan['order'].index(None)
        revised = engine.revise(plans, 0, swaps=[plan['segments'][k]])
        self.assertEqual(revised['replaced'], 1)
        self.assertNotEqual(revised['segments'][k], plan['segments'][k])
        self.assertEqual([s[2] for s in revised['segments']], [s[2] for s in plan['segments']])
        self.check(engine, revised, marks(5))

    def test_options(self):
        for bad in (dict(pace=0), dict(pace=6), dict(pace=2.5), dict(zoom=1), dict(contrast='yes'), dict(speed=None), dict(follow=1)):
            with self.assertRaises(ValueError):
                check_options(bad)


class Rendering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)/'media'
        cls.root.mkdir()
        cache = Path(temp.name)/'cache'
        cache.mkdir()
        ffmpeg = Project(DEMOS/'example', str(cache)).ffmpeg
        # Every picture of this 60 fps source has its own brightness.
        subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=160x120:r=60:d=3,format=yuv420p,'
                        "geq=lum='20+N':cb=128:cr=128", '-c:v', 'libx264', '-qp', '0', str(cls.root/'A.mp4')], check=True)
        write_track(cls.root/'m.wav', 120, 4, 'khsh')
        cls.p = Project(cls.root, str(cache))

    def brightness(self, path, size):
        raw = subprocess.run([self.p.ffmpeg, '-v', 'error', '-i', str(path), '-vf', 'crop=8:8,extractplanes=y',
                              '-f', 'rawvideo', 'pipe:1'], capture_output=True, check=True).stdout
        frames = [raw[i:i+64] for i in range(0, len(raw), 64)]
        self.assertEqual(len(frames), size)
        return [sum(f)/64 for f in frames]

    def test_exact_pictures_across_a_layout_change(self):
        move, size = [14, 2, 1.5], 24
        plan = dict(start=0, frames=size+10, mode='adaptive', order=[0, None], moves=[move, None],
                    segments=[('A.mp4', 10, size), ('A.mp4', 60, 10)])
        expected = [20+20+round(2*moves.offset(n, size, move)) for n in range(size)]+[20+120+2*n for n in range(10)]
        picture = dict(crop=[0, 0, 1, 1], ratio=4/3)
        for layout, passages in (('original', []), ('focus', []), ('triptych', [(6, 8)])):
            composition = dict(layout=layout, width=160 if layout == 'original' else 216, passages=passages, outer=[],
                               height=120 if layout == 'original' else 384, pictures={'A.mp4': picture},
                               effects=dict(zoom=True, contrast=False))
            out = self.root.parent/f'{layout}.mp4'
            self.p.render_plan(dict(music='m.wav'), False, plan, out, composition=composition)
            seen = self.brightness(out, size+10)
            for n, (a, b) in enumerate(zip(seen, expected)):
                self.assertLess(abs(a-b), 1.6, (layout, n))

    def test_a_rendered_loop(self):
        plan = dict(start=30, frames=45, loop=0, mode='adaptive', order=[0, None, None], moves=[[5, 2, 1.5], None, [6, 1, 2]],
                    segments=[('A.mp4', 60, 15), ('A.mp4', 5, 16), ('A.mp4', 60-moves.span(14, [6, 1, 2]), 14)])
        self.assertTrue(joined(plan))
        composition = dict(layout='focus', width=216, height=384, passages=[], outer=[], effects=dict(zoom=False, contrast=False),
                           pictures={'A.mp4': dict(crop=[0, 0, 1, 1], ratio=4/3)})
        out = self.root.parent/'loop.mp4'
        self.p.render_plan(dict(music='m.wav'), False, plan, out, composition=composition)
        seen = self.brightness(out, 45)
        # Each picture is a little brighter than the one before, across the loop too.
        turn = seen[-6:]+seen[:6]
        steps = [b-a for a, b in zip(turn, turn[1:])]
        self.assertTrue(all(1 <= step <= 6 for step in steps), steps)
        raw = subprocess.run([self.p.ffmpeg, '-v', 'error', '-i', str(out), '-map', '0:a', '-ac', '1', '-ar', '8000',
                              '-f', 's16le', 'pipe:1'], capture_output=True, check=True).stdout
        self.assertAlmostEqual(len(raw)/16000, 1.5, delta=.1)

    def test_sound_goes_on_when_the_video_starts_again(self):
        # A rising tone tells which second of the track is heard.
        track = self.root/'sweep.wav'
        with wave.open(str(track), 'wb') as out:
            out.setparams((1, 2, RATE, 0, 'NONE', ''))
            out.writeframes(array('h', [round(9000*math.sin(2*math.pi*(200+100*t/RATE)*t/RATE)) for t in range(6*RATE)]).tobytes())
        plan = dict(start=60, frames=45, loop=0)
        source, chosen = self.p.soundtrack(plan, track)
        raw = subprocess.run([self.p.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=black:d=0.1', *map(str, source), *chosen,
                              '-t', '1.5', '-ac', '1', '-ar', str(RATE), '-f', 's16le', 'pipe:1'], capture_output=True, check=True).stdout
        heard = array('h', raw)
        self.assertAlmostEqual(len(heard)/RATE, 1.5, delta=.002)

        def pitch(a, b):
            part = heard[round(a*RATE):round(b*RATE)]
            return sum((x < 0) != (y < 0) for x, y in zip(part, part[1:]))/2/(b-a)
        # Two seconds into the track: 600 Hz at the start, just below it at the end.
        self.assertAlmostEqual(pitch(0, .05), 605, delta=25)
        self.assertAlmostEqual(pitch(1.35, 1.4), 875, delta=25)
        self.assertAlmostEqual(pitch(1.48, 1.5), 598, delta=60)

    def test_zoom_on_the_landing_and_on_the_cut(self):
        def width(frame, move, opening):
            punch = moves.zoom(move, 0, opening) or 'null'
            raw = subprocess.run([self.p.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=200x120:r=30:d=1',
                                  '-vf', f"drawbox=50:30:100:60:white:fill,{punch},select='eq(n,{frame})',format=gray",
                                  '-frames:v', '1', '-f', 'rawvideo', 'pipe:1'], capture_output=True, check=True).stdout
            return sum(v > 128 for v in raw[60*200:61*200])
        move = [10, 2, 1.5]
        self.assertEqual(width(0, move, True), 100)
        self.assertEqual(width(9, move, True), 100)
        self.assertAlmostEqual(width(10, move, True), 112, delta=1)
        self.assertLess(width(16, move, True), 104)
        self.assertAlmostEqual(width(0, move, False), 105, delta=1)
        self.assertEqual(moves.zoom(None, 0, True), '')
        self.assertEqual((moves.push(.1), moves.push(.58), moves.strength({}, 0)), (.35, 1, 1))


if __name__ == '__main__':
    unittest.main()
