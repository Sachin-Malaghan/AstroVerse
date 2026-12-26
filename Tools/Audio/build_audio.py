# Synthesises every sound in AstroVerse (no samples, no third-party audio): numpy only.
#   "C:\Program Files\Blender Foundation\Blender 5.1\5.1\python\bin\python.exe" Tools/Audio/build_audio.py
# Output: SourceArt/Audio/*.wav (44.1 kHz, 16-bit), imported to /Game/Audio by setup_content.py.
# Names ending in _Loop are seamless loops. See CLAUDE.md "Sound".
import os
import wave

import numpy as np

SR = 44100
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "SourceArt", "Audio"))
rng = np.random.default_rng(1969)


def write(name, x, peak=0.89):
    x = np.atleast_2d(x)
    x = x / max(np.max(np.abs(x)), 1e-9) * peak
    data = (np.clip(x.T, -1, 1) * 32767).astype("<i2")
    with wave.open(os.path.join(OUT, name + ".wav"), "wb") as w:
        w.setnchannels(x.shape[0])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    print("%-22s %5.1f s  %d ch" % (name, x.shape[1] / SR, x.shape[0]))


def shaped(n, gain):
    """Noise with an arbitrary spectrum. Circular, so it loops without a seam."""
    f = np.fft.rfftfreq(n, 1 / SR)
    s = np.fft.rfft(rng.normal(size=n)) * gain(np.maximum(f, 1.0))
    return np.fft.irfft(s, n)


def band(lo, hi, slope=2.0, tilt=0.0):
    return lambda f: (f / 100.0) ** tilt / np.sqrt((1 + (lo / f) ** (2 * slope)) * (1 + (f / hi) ** (2 * slope)))


def unit(x):
    return x / np.std(x)


def t_of(seconds):
    return np.arange(int(seconds * SR)) / SR


def env(t, attack, decay):
    return np.minimum(t / attack, 1.0) * np.exp(-np.maximum(t - attack, 0) / decay)


# ------------------------------------------------------------------ engines

def rocket():
    n = 10 * SR
    out = []
    for _ in range(2):
        low = unit(shaped(n, band(18, 90, 2.0, -0.6)))
        mid = unit(shaped(n, band(90, 700, 1.5, -0.8)))
        # The crackle of a big rocket: shock-like pops with a sharp front and slow tail, thousands a second.
        pops = np.zeros(n)
        at = rng.integers(0, n, 5200)
        pops[at] = rng.pareto(2.2, at.size) * rng.choice([1.0, 1.0, -0.4], at.size)
        k = np.exp(-np.arange(int(0.012 * SR)) / (0.0022 * SR))
        crackle = unit(np.fft.irfft(np.fft.rfft(pops) * np.fft.rfft(k, n), n))
        # Slow swells: the plume is turbulent.
        swell = 1 + 0.22 * unit(shaped(n, band(0.15, 0.9)))
        out.append((low * 1.0 + mid * 0.55 + crackle * 0.55) * swell)
    write("RocketRoar_Loop", np.tanh(np.array(out) * 0.42))


def hum():
    n = 12 * SR
    t = np.arange(n) / SR
    out = []
    for c in range(2):
        x = np.zeros(n)
        # Partials at whole cycles per loop, so the seam is silent.
        for f, a in ((36, 1.0), (54, 0.8), (72, 0.42), (108, 0.35), (162, 0.16), (216, 0.09), (324, 0.05)):
            f = round((f + (c - 0.5) * 0.17) * 12) / 12
            x += a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * (1 + 0.15 * np.sin(2 * np.pi * t * round(rng.uniform(1, 5)) / 12))
        air = unit(shaped(n, band(120, 420, 1.0, -0.5))) * 0.22
        out.append(x + air)
    write("ShipHum_Loop", np.array(out), 0.8)


# ------------------------------------------------------------------ events

def tone(f, seconds, attack=0.004, release=0.012):
    t = t_of(seconds)
    return np.sin(2 * np.pi * f * t) * np.minimum(1, np.minimum(t / attack, (seconds - t) / release))


def events():
    write("CountBeep", tone(880, 0.12), 0.5)
    write("CountZero", tone(1318.5, 0.55), 0.55)
    write("RadioTone", np.concatenate([tone(1240, 0.09), np.zeros(int(0.03 * SR)), tone(1860, 0.07)]), 0.32)
    write("Click", tone(2100, 0.018, 0.001, 0.012) + 0.4 * tone(3400, 0.018, 0.001, 0.014), 0.28)

    t = t_of(2.6)
    thump = np.sin(2 * np.pi * (34 + 60 * np.exp(-t * 26)) * t) * env(t, 0.002, 0.28)
    crack = unit(shaped(t.size, band(300, 4000))) * env(t, 0.001, 0.035) * 0.8
    rattle = unit(shaped(t.size, band(120, 900))) * env(t, 0.01, 0.5) * 0.22
    write("Staging", thump * 1.6 + crack + rattle)

    t = t_of(3.2)
    clunk = np.zeros(t.size)
    for start, f, g in ((0.0, 72, 1.0), (0.34, 58, 0.8), (0.52, 95, 0.5)):
        u = np.maximum(t - start, 0)
        on = t >= start
        clunk += on * g * (np.sin(2 * np.pi * f * u) * np.exp(-u / 0.18) + 0.5 * np.sin(2 * np.pi * f * 3.76 * u) * np.exp(-u / 0.09)
                           + 0.16 * np.sin(2 * np.pi * f * 8.1 * u) * np.exp(-u / 0.32))
    hiss = unit(shaped(t.size, band(1500, 6000))) * np.clip((t - 0.7) / 0.2, 0, 1) * np.exp(-np.maximum(t - 0.9, 0) / 0.5) * 0.10
    write("Docking", clunk + hiss)


# ------------------------------------------------------------------ music (original)

def note(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def place(buf, start, x):
    """Adds x at start (s), wrapping round the loop."""
    n = buf.shape[-1]
    s = int(start * SR) % n
    k = 0
    while k < x.shape[-1]:
        m = min(n - s, x.shape[-1] - k)
        buf[:, s:s + m] += x[:, k:k + m]
        k += m
        s = 0


def pad_voice(f, seconds, bright, detune=0.0025):
    t = t_of(seconds)
    e = np.sin(np.pi * np.clip(t / seconds, 0, 1)) ** 1.3
    out = []
    for c in range(2):
        x = 0
        for v in (-1, 0, 1):
            ff = f * (1 + detune * v * (1 if c else -1) + 0.0006 * c)
            ph = rng.uniform(0, 6.28)
            for h in range(1, 7):
                x = x + np.sin(2 * np.pi * ff * h * t + ph * h) * bright ** (h - 1) / h
        out.append(x * e)
    return np.array(out)


def bell(f, seconds, pan):
    t = t_of(seconds)
    x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t / (seconds * d)) for r, a, d in ((1, 1, 0.30), (2.0, 0.45, 0.2), (3.01, 0.2, 0.12), (5.4, 0.07, 0.06)))
    x *= np.minimum(t / 0.006, 1) * np.clip((seconds - t) / 0.2, 0, 1)
    return np.array([x * (1 - pan), x * pan])


def reverb(buf, seconds, mix):
    """Circular convolution with decaying noise: the tail wraps, so the loop stays seamless."""
    n = buf.shape[1]
    t = np.arange(n) / SR
    out = []
    for ch in buf:
        ir = rng.normal(size=n) * np.exp(-t * 6.9 / seconds) * (t < seconds * 1.4)
        f = np.fft.rfftfreq(n, 1 / SR)
        s = np.fft.rfft(ir) / np.sqrt(1 + (f / 2600) ** 2) * (f / (f + 90))
        wet = np.fft.irfft(np.fft.rfft(ch) * s, n)
        out.append(ch * (1 - mix) + wet / np.std(wet) * np.std(ch) * mix)
    return np.array(out)


def ambience():
    """Quiet orbit music: slow wide chords and rare bells."""
    bar = 9.0
    chords = [(38, 57, 61, 64, 69), (35, 54, 57, 62, 66), (31, 55, 59, 62, 66), (33, 52, 59, 61, 64),
              (38, 57, 61, 66, 69), (30, 54, 57, 61, 64)]
    buf = np.zeros((2, int(bar * len(chords) * SR)))
    for i, ch in enumerate(chords):
        for j, m in enumerate(ch):
            place(buf, i * bar - 2.0, pad_voice(note(m), bar + 5.0, 0.30 if j else 0.42) * (0.9 if j == 0 else 0.42))
        for k in range(2):
            m = ch[1 + rng.integers(0, 4)] + 24
            place(buf, i * bar + rng.uniform(0.5, 8.0), bell(note(m), 5.0, rng.uniform(0.25, 0.75)) * 0.32)
    write("OrbitMusic_Loop", reverb(buf, 6.5, 0.5), 0.75)


def voyage():
    """Interstellar flight: a climbing figure in 6/8 over long bass notes, opening out and settling."""
    beat = 0.40
    bar = beat * 6
    prog = [(45, (57, 60, 64, 71)), (41, (57, 60, 65, 69)), (48, (55, 60, 64, 67)), (43, (55, 59, 62, 69)),
            (45, (57, 60, 64, 72)), (50, (57, 62, 65, 69)), (41, (57, 60, 64, 69)), (40, (56, 59, 64, 68))]
    bars_each = 3
    total = len(prog) * bars_each
    buf = np.zeros((2, int(bar * total * SR)))
    figure = (0, 1, 2, 3, 2, 1)
    for i, (root, ch) in enumerate(prog):
        start = i * bars_each * bar
        length = bars_each * bar
        place(buf, start - 0.8, pad_voice(note(root - 12), length + 2.2, 0.5) * 1.0)
        for m in ch[:3]:
            place(buf, start - 1.2, pad_voice(note(m), length + 3.0, 0.34) * 0.30)
        arc = np.sin(np.pi * (i + 0.5) / len(prog))
        for b in range(bars_each):
            for s in range(6):
                m = ch[figure[s]] + 12
                lift = 12 if (s == 3 and b == 2) else 0
                v = (0.24 + 0.22 * arc) * (1.0 if s % 3 == 0 else 0.7)
                place(buf, start + b * bar + s * beat, bell(note(m + lift), 2.4, 0.3 + 0.4 * (s / 5)) * v)
    write("VoyageMusic_Loop", reverb(buf, 5.0, 0.42), 0.8)


def arrival():
    buf = np.zeros((2, int(9 * SR)))
    for k, m in enumerate((57, 64, 69, 73, 76, 81)):
        x = bell(note(m), 6.0, 0.25 + 0.1 * k) * 0.6
        s = int(k * 0.22 * SR)
        buf[:, s:s + x.shape[1]] += x
        y = pad_voice(note(m), 7.0, 0.35) * 0.22
        buf[:, s:s + y.shape[1]] += y[:, :buf.shape[1] - s]
    write("Arrival", buf, 0.75)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for job in (rocket, hum, events, ambience, voyage, arrival):
        job()
