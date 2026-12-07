"""Play scores using strikes taught on the physical xylophone."""

import math

from . import aim
from .motion import MAX_FRAMES
from .transport import send, start_frames, wait_done


COLORS = ("purple", "dark blue", "light blue", "green", "yellow", "orange", "red", "dark red")


def glide(start, end, duration):
    """Ramp velocity at each end of a hover move and preserve exact segment time."""
    if duration < 50:
        raise ValueError("Allow at least 50 ms for a hover move.")
    count = max(2, math.ceil(duration / 28))
    ramp = 0.16
    frames = [[0, *start]]
    last_ms = 0
    for i in range(1, count+1):
        ms = round(i * duration / count)
        u = ms / duration
        if u < ramp:
            distance = u*u / (2*ramp)
        elif u > 1-ramp:
            distance = 1-ramp - (1-u)**2 / (2*ramp)
        else:
            distance = u - ramp/2
        fraction = distance / (1-ramp)
        frames.append([ms-last_ms, *(round(a + fraction*(b-a)) for a,b in zip(start,end,strict=True))])
        last_ms = ms
    return frames


def note_travel(start, end, duration):
    """Spread the command over three staggered smooth ramps within the move."""
    if duration <= 120:
        raise ValueError("Hover travel must exceed the 120 ms ramp offset.")
    frames = [[0, *start]]
    count = max(2, round(duration/20))
    previous = 0
    for i in range(1, count+1):
        ms = round(i*duration/count)
        fraction = 0
        for weight, delay in ((.28, 0), (.50, 60), (.22, 120)):
            u = min(1.0, max(0.0, (ms-delay)/(duration-120)))
            fraction += weight*u*u*(3-2*u)
        frames.append([ms-previous, *(round(a+fraction*(b-a)) for a,b in zip(start,end,strict=True))])
        previous = ms
    return frames


def compact_travel(frames, tolerance=3):
    """Keep the curve within three microseconds of the tested ramp on all three axes."""
    times = [0]
    for frame in frames[1:]:
        times.append(times[-1] + frame[0])
    keep = {0, len(frames) - 1}
    pending = [(0, len(frames) - 1)]
    while pending:
        a, b = pending.pop()
        worst, pivot = tolerance, None
        for k in range(a + 1, b):
            t = (times[k] - times[a]) / (times[b] - times[a])
            err = max(abs(frames[k][j] - (frames[a][j] + t * (frames[b][j] - frames[a][j])))
                      for j in (1, 2, 3))
            if err > worst:
                worst, pivot = err, k
        if pivot is not None:
            keep.add(pivot)
            pending.extend(((a, pivot), (pivot, b)))
    result = [frames[0]]
    last = 0
    for k in sorted(keep - {0}):
        result.append([times[k] - times[last], *frames[k][1:]])
        last = k
    return result


def make_performance(notes, score, bpm, *, fit_travel=False, compact=False):
    """Schedule each downstroke on its beat, and traverse only after the rebound."""
    if not score or not math.isfinite(bpm) or bpm <= 0:
        raise ValueError("Choose a nonempty score and positive tempo.")
    frames = []
    beat = 0
    for i, (color, beats) in enumerate(score):
        if not math.isfinite(beats) or beats <= 0:
            raise ValueError("Each duration must be positive.")
        if color not in notes:
            raise ValueError(f"No taught stroke for {color}.")
        stroke = notes[color]["frames"]
        if (len(stroke) != 3
                or any(len(f) != 4 or any(type(v) is not int for v in f) for f in stroke)
                or stroke[0][0] != 0 or stroke[0][1:] != stroke[-1][1:]
                or stroke[0][1] != stroke[1][1]
                or any(not aim.MIN_PULSE_US <= p <= aim.MAX_PULSE_US for f in stroke for p in f[1:])
                or any(not 1 <= f[0] <= 65535 for f in stroke[1:])):
            raise ValueError(f"Invalid down-and-back stroke for {color}.")
        if i == 0:
            frames.append(stroke[0])
        frames.extend(stroke[1:])
        span = round((beat+beats)*60000/bpm) - round(beat*60000/bpm)
        beat += beats
        rest = span - sum(f[0] for f in stroke)
        if i+1 < len(score) and score[i+1][0] != color:
            next_color = score[i+1][0]
            if next_color not in notes:
                raise ValueError(f"No taught stroke for {next_color}.")
            destination = notes[next_color]["frames"][0][1:]
            # A short post-rebound pause separates vertical motion from lateral acceleration.
            # The physical 75-us transit trials used 360 ms and the remaining beat to settle.
            travel = max(300, round(360 * max(abs(a-b) for a,b in zip(destination,stroke[0][1:],strict=True))/75))
            recoil_pause = 125
            if fit_travel:
                rest = max(rest, recoil_pause + travel + 120)
            if recoil_pause + travel + 120 > rest:
                raise ValueError(f"At {bpm} BPM there is too little time to reach {next_color} from {color}.")
            frames.append([recoil_pause, *stroke[-1][1:]])
            curve = note_travel(stroke[0][1:], destination, travel)
            frames.extend((compact_travel(curve) if compact else curve)[1:])
            rest -= recoil_pause + travel
        if rest < 0 or rest > 65535:
            raise ValueError(f"The duration of {color} is outside this stroke's timing range.")
        if rest:
            frames.append([rest, *frames[-1][1:]])
    if len(frames) > MAX_FRAMES:
        raise ValueError("Score exceeds the Mega buffer.")
    return frames


def play(io, frames, camera_open):
    if not camera_open():
        raise ValueError("The elbow camera is closed.")
    try:
        start_frames(io, aim.CONFIG, frames)
        wait_done(io, sum(f[0] for f in frames), camera_open)
    except BaseException:
        try:
            send(io, "STOP")
        except OSError:
            pass
        raise
