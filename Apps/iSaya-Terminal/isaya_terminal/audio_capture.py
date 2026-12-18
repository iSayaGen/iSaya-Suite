"""iSaya audio helper: listens to what the computer is playing and prints its frequency bands.

Windows: WASAPI loopback (a copy of the sound going to your speakers/headphones; no driver, no setup).
macOS (future): the same output would come from ScreenCaptureKit instead; server.py and the page stay the same.

Started and stopped by server.py only while the music visualizer is on. Nothing is recorded or stored:
each block of sound is turned into 24 band levels (bass -> treble, 0..1) and then thrown away.
Output: one JSON line per block on stdout, about 47 per second: {"b": [24 levels], "l": overall level}.
"""
import json
import sys
import time
import warnings

import numpy as np
import soundcard as sc

warnings.simplefilter("ignore")  # soundcard warns when a block was silent; that is normal

RATE, BLOCK, BANDS = 48000, 1024, 24
FREQS = np.fft.rfftfreq(BLOCK, 1 / RATE)
EDGES = np.geomspace(40, 16000, BANDS + 1)  # log spacing, like hearing: many bands in the bass, fewer in the treble
SLICES = []
for lo, hi in zip(EDGES[:-1], EDGES[1:]):
    a = int(np.searchsorted(FREQS, lo))
    SLICES.append((a, max(int(np.searchsorted(FREQS, hi)), a + 1)))
WINDOW = np.hanning(BLOCK)


def run():
    speaker = sc.default_speaker()
    loopback = sc.get_microphone(id=str(speaker.name), include_loopback=True)
    peak = np.full(BANDS, 1e-3)  # each band's recent maximum, fading slowly: automatic gain per band
    checked = time.time()
    with loopback.recorder(samplerate=RATE, blocksize=BLOCK) as rec:
        while True:
            data = rec.record(numframes=BLOCK)
            mono = data.mean(axis=1) if data.ndim > 1 else data
            spec = np.abs(np.fft.rfft(mono * WINDOW))
            bands = np.array([spec[a:b].mean() for a, b in SLICES])
            peak = np.maximum(bands, peak * 0.995)
            levels = np.clip(bands / np.maximum(peak, 1e-3), 0, 1)
            level = min(1.0, float(np.sqrt((mono ** 2).mean())) * 4)
            sys.stdout.write(json.dumps({"b": [round(float(x), 3) for x in levels], "l": round(level, 3)}) + "\n")
            sys.stdout.flush()
            if time.time() - checked > 3:  # the default output changed (headphones plugged in, ...): start over on the new one
                checked = time.time()
                if sc.default_speaker().name != speaker.name:
                    return


if __name__ == "__main__":
    while True:
        try:
            run()
        except (BrokenPipeError, KeyboardInterrupt):
            break
        except Exception as e:  # no output device for a moment, driver hiccup, ...: wait and try again
            sys.stderr.write(f"{e}\n")
            time.sleep(2)
