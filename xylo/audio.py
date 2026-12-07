"""Compare recorded impacts and decay with score times and hand-played references."""

import math
import re

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, find_peaks, hilbert, sosfilt


def wav(path):
    fs, data = wavfile.read(path)
    if fs < 8000 or len(data) < fs / 4:
        raise ValueError("Use a PCM or float WAV of at least 0.25 s and 8 kHz")
    if np.issubdtype(data.dtype, np.unsignedinteger):
        data = (data.astype(float) - 128) / 128
    elif np.issubdtype(data.dtype, np.integer):
        data = data.astype(float) / (float(np.iinfo(data.dtype).max) + 1)
    else:
        data = data.astype(float)
    if data.ndim == 2:
        data = data.mean(axis=1)
    if data.ndim != 1 or not np.isfinite(data).all() or np.max(abs(data)) < 1e-6:
        raise ValueError("Recording has no usable audio")
    return int(fs), data


def envelope(sound, fs, hz=None):
    if hz is not None and not 40 < hz < fs / 2 / 1.12:
        raise ValueError("Fundamental frequency outside the recording bandwidth")
    filt = (
        butter(3, [0.9 * hz, 1.1 * hz], btype="bandpass", fs=fs, output="sos")
        if hz
        else butter(2, 100, btype="highpass", fs=fs, output="sos")
    )
    y = sosfilt(filt, sound)
    hop = max(1, round(fs * 0.004))
    count = len(y) // hop
    analytic = abs(hilbert(y[: count * hop]))
    env = analytic.reshape(count, hop).mean(axis=1)
    return uniform_filter1d(env, size=3, mode="nearest"), hop / fs


def attacks(sound, fs, min_gap_s):
    env, dt = envelope(sound, fs)
    before = np.r_[np.repeat(env[0], 3), env[:-3]]
    novelty = np.maximum(0, env - before)
    threshold = max(1e-6, 0.055 * max(novelty), 7 * np.median(novelty))
    idx, _ = find_peaks(
        novelty, height=threshold, prominence=0.65 * threshold, distance=max(1, round(min_gap_s / dt))
    )
    return idx * dt


def fundamental(note):
    match = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", note)
    if not match:
        raise ValueError(f"Supply measured_hz in the bench configuration for note {note}")
    letter, accidental, octave = match.groups()
    step = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter.upper()]
    midi = (int(octave) + 1) * 12 + step + {"": 0, "#": 1, "b": -1}[accidental]
    return 440 * 2 ** ((midi - 69) / 12)


def pitch_of(sound, fs, start, stop, frequencies):
    segment = sound[round((start + 0.012) * fs) : round(min(start + 0.14, stop - 0.004) * fs)]
    if len(segment) < 0.023 * fs:
        return None, None
    n = 1 << (len(segment) * 4 - 1).bit_length()
    spectrum = abs(np.fft.rfft((segment - segment.mean()) * np.hanning(len(segment)), n))
    bins = np.fft.rfftfreq(n, 1 / fs)
    band = np.flatnonzero(
        (bins >= min(frequencies.values()) * 0.88) & (bins <= max(frequencies.values()) * 1.12)
    )
    if len(band) < 3:
        return None, None
    i = band[np.argmax(spectrum[band])]
    hz = float(bins[i])
    if hz <= 0 or spectrum[i] < 2 * np.median(spectrum[band]):
        return None, None
    note = min(frequencies, key=lambda k: abs(math.log2(hz / frequencies[k])))
    cents = abs(1200 * math.log2(hz / frequencies[note]))
    return (note if cents <= 70 else None), round(hz, 2)


def match_times(expected, observed, window):
    # Dynamic programming preserves order through a missed note or an extra attack.
    n, m = len(expected), len(observed)
    cost = np.full((n + 1, m + 1), np.inf)
    prev = np.zeros((n + 1, m + 1), np.int8)
    cost[:, 0] = np.arange(n + 1)
    cost[0, :] = np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            delta = abs(expected[i - 1] - observed[j - 1])
            pair = cost[i - 1, j - 1] + delta / window if delta <= window else np.inf
            options = (pair, cost[i - 1, j] + 1, cost[i, j - 1] + 1)
            prev[i, j] = int(np.argmin(options))
            cost[i, j] = options[prev[i, j]]
    pairs = {}
    i, j = n, m
    while i and j:
        op = prev[i, j]
        if op == 0:
            pairs[i - 1] = j - 1
            i -= 1
            j -= 1
        elif op == 1:
            i -= 1
        else:
            j -= 1
    return pairs


def timing_report(rig, plan, recording):
    if plan["rig_id"] != rig.name or plan["hover_only"]:
        raise ValueError("Use the played strike trajectory and its matching rig configuration")
    fs, sound = wav(recording)
    observed = attacks(sound, fs, 0.055)
    if len(observed) == 0:
        raise ValueError("No acoustic attacks detected")
    frequencies = {
        note: float(b["measured_hz"] if "measured_hz" in b else fundamental(note))
        for note, b in rig.bars.items()
    }
    if not all(math.isfinite(f) and 40 < f < fs / 2 for f in frequencies.values()):
        raise ValueError("Check measured_hz and recording sample rate")
    cues = plan["cues"]
    expected = np.array([c["impact_ms"] for c in cues], float)
    expected -= expected[0]
    relative = (observed - observed[0]) * 1000
    gate = min(180, max(65, 0.48 * min(np.diff(expected)))) if len(expected) > 1 else 180
    pairs = match_times(expected, relative, gate)
    details = []
    for i, cue in enumerate(cues):
        note, hz, error, when = None, None, None, None
        if i in pairs:
            j = pairs[i]
            stop = observed[j + 1] if j + 1 < len(observed) else len(sound) / fs
            note, hz = pitch_of(sound, fs, observed[j], stop, frequencies)
            error = round(float(relative[j] - expected[i]), 2)
            when = round(float(observed[j]), 4)
        details.append(
            {"expected": cue["note"], "heard": note, "hz": hz, "audio_s": when, "error_ms": error}
        )
    correct = sum(d["expected"] == d["heard"] for d in details)
    timely = sum(d["error_ms"] is not None and abs(d["error_ms"]) <= 50 for d in details)
    matched = sorted(pairs)
    measured_bpm = None
    if len(matched) >= 2:
        beats = [cues[i]["beat"] for i in matched]
        heard_s = [observed[pairs[i]] for i in matched]
        seconds_per_beat = float(np.polyfit(beats, heard_s, 1)[0])
        if seconds_per_beat > 0:
            measured_bpm = round(60 / seconds_per_beat, 2)
    intervals = {"repeat": [], "adjacent": [], "leap": []}
    for i in matched:
        if i + 1 not in pairs or pairs[i + 1] != pairs[i] + 1:
            continue
        steps = abs(rig.notes.index(cues[i]["note"]) - rig.notes.index(cues[i + 1]["note"]))
        kind = "repeat" if steps == 0 else "adjacent" if steps == 1 else "leap"
        intervals[kind].append(round(float((observed[pairs[i + 1]] - observed[pairs[i]]) * 1000), 2))
    return {
        "expected": len(cues),
        "detected": len(observed),
        "missing": len(cues) - len(pairs),
        "planned_bpm": plan["bpm"],
        "measured_bpm": measured_bpm,
        "matched_for_tempo": len(matched),
        "median_interval_ms": {k: round(float(np.median(v)), 2) for k, v in intervals.items() if v},
        "extra_attacks": len(observed) - len(pairs),
        "correct_percent": round(correct * 100 / len(cues), 2),
        "pitch_precision_percent": round(correct * 100 / len(observed), 2),
        "within_50ms_percent": round(timely * 100 / len(cues), 2),
        "first_attack_aligned": True,
        "details": details,
    }


def isolated_taps(path, hz=None):
    fs, sound = wav(path)
    events = attacks(sound, fs, 0.018)
    env, dt = envelope(sound, fs, hz)
    groups = []
    for t in events:
        if not groups or t - groups[-1][0] >= 0.4:
            groups.append([t])
        else:
            groups[-1].append(t)
    if not groups:
        raise ValueError("No isolated taps detected")
    noise = max(float(np.median(env[: max(1, round(min(0.2, groups[0][0] * 0.7) / dt))])), 1e-8)
    taps = []
    for i, group in enumerate(groups):
        start = max(0, int(group[0] / dt) - 2)
        end = int(groups[i + 1][0] / dt) - 3 if i + 1 < len(groups) else len(env)
        peak_idx = start + int(np.argmax(env[start : min(end, start + round(0.065 / dt))]))
        peak = float(env[peak_idx])
        under = env[peak_idx:end] <= peak * 0.1
        # A sustained crossing avoids reporting a single trough in a beating tone.
        hold = max(2, round(0.020 / dt))
        crossings = (
            np.flatnonzero(np.convolve(under.astype(int), np.ones(hold, int), "valid") == hold)
            if len(under) >= hold and peak * 0.1 > 2 * noise
            else []
        )
        decay = round(float(crossings[0]) * dt * 1000, 2) if len(crossings) else None
        taps.append(
            {
                "onset_s": round(float(group[0]), 4),
                "attacks": len(group),
                "peak_dbfs": round(20 * math.log10(max(peak, 1e-10)), 2),
                "decay_20db_ms": decay,
            }
        )
    return taps


def ring_report(hand_path, robot_path, hz=None):
    hand, robot = isolated_taps(hand_path, hz), isolated_taps(robot_path, hz)
    refs = [t for t in hand if t["attacks"] == 1 and t["decay_20db_ms"] is not None]
    reference_db = float(np.median([t["peak_dbfs"] for t in refs])) if refs else None

    def matched(taps):
        return [
            t["decay_20db_ms"]
            for t in taps
            if t["attacks"] == 1
            and t["decay_20db_ms"] is not None
            and reference_db is not None
            and abs(t["peak_dbfs"] - reference_db) <= 3
        ]

    h, r = matched(hand), matched(robot)
    ratio = float(np.median(r) / np.median(h)) if h and r and np.median(h) > 0 else None
    singles = sum(t["attacks"] == 1 for t in robot)
    enough = len(h) >= 5 and len(robot) >= 10 and len(r) >= math.ceil(0.9 * len(robot))
    return {
        "hand_count": len(hand),
        "robot_count": len(robot),
        "robot_single_attack_candidates": singles,
        "matched_hand": len(h),
        "matched_robot": len(r),
        "median_hand_ms": float(np.median(h)) if h else None,
        "median_robot_ms": float(np.median(r)) if r else None,
        "decay_ratio": round(ratio, 3) if ratio is not None else None,
        "audio_target_met": bool(
            enough and singles >= 0.9 * len(robot) and ratio is not None and ratio >= 0.8
        ),
        "hand_taps": hand,
        "robot_taps": robot,
        "video_check": "Confirm tip separation and close double hits in side-view footage.",
    }
