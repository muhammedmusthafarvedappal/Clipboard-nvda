"""Generate the Clipboard NVDA cue sounds (44.1 kHz, 16-bit, stereo WAV).

Run:  python tools/generateSounds.py
Requires numpy. Output: addon/globalPlugins/clipboardNVDA/sounds/*.wav
"""
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "addon" / "globalPlugins" / "clipboardNVDA" / "sounds"
rng = np.random.default_rng(7)


def t(dur):
	return np.arange(int(SR * dur)) / SR


def bell(freq, dur, decay=6.0, harmonics=((1, 1.0), (2.0, 0.45), (3.01, 0.25), (4.2, 0.12))):
	x = t(dur)
	sig = sum(a * np.sin(2 * np.pi * freq * h * x) * np.exp(-decay * h ** 0.5 * x) for h, a in harmonics)
	attack = np.minimum(1, x / 0.006)
	return sig * attack


def place(buf, sig, start):
	i = int(start * SR)
	end = min(len(buf), i + len(sig))
	buf[i:end] += sig[: end - i]


def noise_burst(dur, lo, hi, decay):
	n = rng.standard_normal(int(SR * dur))
	spec = np.fft.rfft(n)
	f = np.fft.rfftfreq(len(n), 1 / SR)
	spec[(f < lo) | (f > hi)] = 0
	n = np.fft.irfft(spec, len(n))
	x = t(dur)
	return n / np.max(np.abs(n)) * np.exp(-decay * x) * np.minimum(1, x / 0.002)


def reverb(sig, mix=0.22):
	out = sig.copy()
	for d, g in ((0.031, 0.5), (0.047, 0.4), (0.071, 0.3), (0.097, 0.22), (0.13, 0.15)):
		k = int(d * SR)
		out[k:] += g * mix * sig[:-k]
	return out


def finish(sig, name, pan=0.0):
	sig = reverb(sig)
	fade = int(0.03 * SR)
	sig[-fade:] *= np.linspace(1, 0, fade)
	sig = sig / np.max(np.abs(sig)) * 0.79  # about -2 dBFS peak
	# Slight stereo width with a tiny delay on the right channel.
	d = int(0.0006 * SR)
	left = sig * (1 - pan * 0.3)
	right = np.concatenate([np.zeros(d), sig[:-d]]) * (1 + pan * 0.3)
	data = (np.stack([left, right], axis=1) * 32767).astype("<i2")
	OUT.mkdir(parents=True, exist_ok=True)
	with wave.open(str(OUT / name), "wb") as w:
		w.setnchannels(2)
		w.setsampwidth(2)
		w.setframerate(SR)
		w.writeframes(data.tobytes())
	print(name, f"{len(sig) / SR:.2f}s")


def select_sound():
	# Soft marimba-like rising pair (E5 -> B5): pleasant for frequent use.
	buf = np.zeros(int(SR * 0.42))
	place(buf, bell(659.25, 0.36, decay=9), 0.0)
	place(buf, 0.9 * bell(987.77, 0.30, decay=10), 0.09)
	place(buf, 0.35 * bell(164.8, 0.30, decay=12, harmonics=((1, 1.0), (2, 0.3))), 0.0)
	return buf


def copy_sound():
	# Bright rising major arpeggio (C6 E6 G6 C7) with a sustained shimmer: "captured".
	buf = np.zeros(int(SR * 0.85))
	for i, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)):
		place(buf, (1 - 0.12 * i) * bell(f, 0.6, decay=5.5), i * 0.07)
	place(buf, 0.4 * bell(523.25, 0.7, decay=4, harmonics=((1, 1.0), (2, 0.5), (3, 0.2))), 0.0)
	return buf


def cut_sound():
	# Two scissor "snips" followed by a descending swoosh tone: "removed".
	buf = np.zeros(int(SR * 0.8))
	place(buf, noise_burst(0.07, 2500, 9000, 45), 0.0)
	place(buf, noise_burst(0.07, 3000, 10000, 45), 0.11)
	x = t(0.5)
	freq = 1400 * np.exp(-3.2 * x) + 220
	phase = 2 * np.pi * np.cumsum(freq) / SR
	sweep = (np.sin(phase) + 0.35 * np.sin(2 * phase)) * np.exp(-4.5 * x) * np.minimum(1, x / 0.01)
	place(buf, 0.85 * sweep, 0.2)
	place(buf, 0.35 * noise_burst(0.45, 300, 3000, 7), 0.2)
	return buf


def paste_sound():
	# Warm "drop into place": falling chord (G5 D5 G4) landing on a soft low thump.
	buf = np.zeros(int(SR * 0.9))
	for i, f in enumerate((783.99, 587.33, 392.0)):
		place(buf, (0.8 + 0.1 * i) * bell(f, 0.65, decay=5), i * 0.08)
	x = t(0.35)
	thumpFreq = 140 * np.exp(-6 * x) + 70
	thump = np.sin(2 * np.pi * np.cumsum(thumpFreq) / SR) * np.exp(-9 * x) * np.minimum(1, x / 0.003)
	place(buf, 1.1 * thump, 0.24)
	place(buf, 0.5 * bell(196.0, 0.6, decay=5, harmonics=((1, 1.0), (2, 0.4), (3, 0.15))), 0.24)
	return buf


if __name__ == "__main__":
	finish(select_sound(), "select.wav", pan=0.0)
	finish(copy_sound(), "copy.wav", pan=-0.2)
	finish(cut_sound(), "cut.wav", pan=0.2)
	finish(paste_sound(), "paste.wav", pan=0.0)
