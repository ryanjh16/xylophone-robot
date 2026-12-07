"""Build a portable listening preview from the same scores sent to the Mega."""
import json
from pathlib import Path

import numpy as np
from scipy.io.wavfile import write

from .keyboard import COLORS
from .presentation import ROOT, PROGRAM, REHEARSAL_SONGS, calibration, piece, plan_song


DEST = ROOT / "examples/presentation-preview"
STEADY_BPM = {
    "scale": 80, "hot-cross-buns": 96, "ode-to-joy-theme": 96,
    "mary-had-a-little-lamb": 96, "twinkle-twinkle": 92, "amazing-grace": 84,
    "cougar-fight-song": 200, "uh-alma-mater": 86,
}
EARLIER_SONGS = (
    ("Cougar Fight Song", "cougar-fight-song", "uh-cougar-fight.csv", 85),
    ("UH Alma Mater", "uh-alma-mater", "uh-alma-mater.csv", 78),
)


def events_for(number, notes):
    elapsed = 0
    events = []
    fs = number["frames"]
    for before, down, up in zip(fs, fs[1:], fs[2:]):
        elapsed += before[0]
        if len(events) >= len(number["score"]):
            break
        color = number["score"][len(events)][0]
        stroke = notes[color]["frames"]
        if before[1:] == stroke[0][1:] and [down, up] == stroke[1:]:
            events.append([elapsed / 1000, COLORS.index(color)])
    if len(events) != len(number["score"]):
        raise ValueError("Preview could not match every scheduled strike.")
    return dict(events=events, duration=number["duration_ms"]/1000)


def render(path, take):
    rate = 22050
    audio = np.zeros(round((take["duration"]+.6)*rate))
    t = np.arange(round(.65*rate))/rate
    for onset, degree in take["events"]:
        hz = 523.251 * 2**((0,2,4,5,7,9,11,12)[degree]/12)
        ring = sum(a*np.exp(-t/d)*np.sin(2*np.pi*hz*r*t)
                   for r,a,d in ((1,.65,.18),(3.98,.24,.06),(7.7,.08,.022)))
        start = round(onset*rate)
        audio[start:start+len(t)] += ring * np.minimum(t/.003,1)
    write(path,rate,np.int16(np.clip(audio,-1,1)*30000))


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    show=[]
    slugs = ["scale", "hot-cross-buns", *(slug for _, slug, _ in REHEARSAL_SONGS)]
    tracks = [(title, slug, None, None) for title, slug in zip(PROGRAM, slugs, strict=True)]
    for i, (title, slug, filename, robot_bpm) in enumerate(tracks + list(EARLIER_SONGS)):
        entry = {"title": title, "id": slug, "group": "Rehearsal" if filename is None else "Earlier UH arrangements"}
        for d in ("flipped", "original"):
            notes = calibration(d)
            number = piece(notes, i) if filename is None else plan_song(notes, title, filename, robot_bpm)
            entry[d]=events_for(number,notes)
        sec=0
        events=[]
        for c,beats in number["score"]:
            events.append([sec,COLORS.index(c)])
            sec+=beats*60/STEADY_BPM[slug]
        entry["steady"]=dict(events=events,duration=sec)
        render(DEST/(slug+".wav"),entry["steady"])
        show.append(entry)
    template=Path(__file__).with_name("presentation-preview.html").read_text(encoding="utf-8-sig")
    (DEST/"listen.html").write_text(template.replace("__SHOW__",json.dumps(show)),encoding="utf-8")


if __name__=="__main__":
    main()

