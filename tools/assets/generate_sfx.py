"""Synthesize all 8 mono game SFX clips for Komplek D (project_duri) per PRD §14.

Outputs 48 kHz mono 16-bit PCM WAV masters into tools/assets/_sfx_wav/,
ready for encoding to mono AAC .m4a (48 kbps) via tools/assets/encode_sfx.ps1.

Event IDs (crates/sim/src/audio.rs & PRD §14):
  1: step_skate     (max 0.25 s, 2D)
  2: coin_bank      (max 0.40 s, 2D)
  3: monkey_chatter (max 0.70 s, 3D)
  4: hit_screech    (max 0.60 s, 3D)
  5: tool_fire      (max 0.80 s, 2D)
  6: court_bell     (max 1.50 s, 3D maxDist 200 m)
  7: boss_slam      (max 1.10 s, 3D)
  8: shop_chime     (max 0.50 s, 2D)
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
REPO_ROOT = Path(__file__).resolve().parents[2]
WAV_DIR = Path(__file__).resolve().parent / "_sfx_wav"


def bandpass(x: np.ndarray, lo: float, hi: float, order: int = 3) -> np.ndarray:
    sos = butter(order, [lo / (SR * 0.5), min(hi / (SR * 0.5), 0.98)], btype="bandpass", output="sos")
    return sosfilt(sos, x).astype(np.float32)


def lowpass(x: np.ndarray, cutoff: float, order: int = 3) -> np.ndarray:
    sos = butter(order, min(cutoff / (SR * 0.5), 0.98), btype="lowpass", output="sos")
    return sosfilt(sos, x).astype(np.float32)


def highpass(x: np.ndarray, cutoff: float, order: int = 3) -> np.ndarray:
    sos = butter(order, cutoff / (SR * 0.5), btype="highpass", output="sos")
    return sosfilt(sos, x).astype(np.float32)


def normalize_peak(x: np.ndarray, peak: float = 0.88) -> np.ndarray:
    m = float(np.max(np.abs(x)))
    if m > 1e-6:
        x = x * (peak / m)
    # Soft saturation glue
    return np.tanh(x * 1.15).astype(np.float32) * (peak / np.tanh(1.15))


def apply_fade(x: np.ndarray, fade_in_ms: float = 3.0, fade_out_ms: float = 18.0) -> np.ndarray:
    out = x.copy()
    fi = min(int(SR * fade_in_ms / 1000.0), len(out) // 4)
    fo = min(int(SR * fade_out_ms / 1000.0), len(out) // 2)
    if fi > 0:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        out[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return out


def save_wav(name: str, data: np.ndarray) -> Path:
    WAV_DIR.mkdir(parents=True, exist_ok=True)
    path = WAV_DIR / f"{name}.wav"
    pcm = np.clip(data * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


def sfx_step_skate() -> np.ndarray:
    """ID 1: crisp rubber-sole asphalt tap + light skate bearing click (0.20 s)."""
    dur = 0.20
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(len(t)).astype(np.float32)
    # Heel thump
    thump = np.sin(math.tau * (135.0 * np.exp(-t * 28.0) + 55.0) * t) * np.exp(-t * 36.0)
    # Asphalt grit crunch
    grit = bandpass(noise, 700.0, 3200.0) * np.exp(-t * 42.0) * 0.75
    # Subtle skate wheel roll click tail
    roll = bandpass(noise, 1800.0, 5200.0) * (0.25 * np.exp(-((t - 0.075) ** 2) / (2 * 0.025 ** 2)))
    return apply_fade(normalize_peak(thump * 0.85 + grit + roll, 0.82), 2.0, 22.0)


def sfx_coin_bank() -> np.ndarray:
    """ID 2: sparkling two-tone brass coin pickup/bank chime (0.36 s)."""
    dur = 0.36
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    sig = np.zeros_like(t)
    # Note 1: B5 (987.8 Hz) at 0.00 s
    e1 = np.exp(-t * 14.0)
    sig += (np.sin(math.tau * 987.77 * t) * 0.65 + np.sin(math.tau * 1975.53 * t) * 0.28 + np.sin(math.tau * 2963.3 * t) * 0.12) * e1
    # Note 2: E6 (1318.5 Hz) at 0.065 s
    t2 = np.maximum(t - 0.065, 0.0)
    mask2 = (t >= 0.065).astype(np.float32)
    e2 = np.exp(-t2 * 10.5) * mask2
    sig += (np.sin(math.tau * 1318.51 * t2) * 0.78 + np.sin(math.tau * 2637.02 * t2) * 0.32 + np.sin(math.tau * 3955.5 * t2) * 0.14) * e2
    # Bright metallic shimmer sparkle
    rng = np.random.default_rng(2)
    spark = highpass(rng.standard_normal(len(t)).astype(np.float32), 6000.0) * np.exp(-t * 45.0) * 0.14
    return apply_fade(normalize_peak(sig + spark, 0.86), 1.5, 35.0)


def sfx_monkey_chatter() -> np.ndarray:
    """ID 3: playful-feisty macaque bark/chatter formant burst (0.64 s)."""
    dur = 0.64
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(3)
    sig = np.zeros_like(t)
    # Three rapid nasal "ekk-ekk-aak!" syllables
    bursts = [(0.02, 0.13, 620.0, 1180.0), (0.19, 0.11, 740.0, 1340.0), (0.35, 0.21, 560.0, 1080.0)]
    for start, width, f0_lo, f0_hi in bursts:
        lt = t - start
        env = np.where((lt >= 0.0) & (lt <= width), np.maximum(np.sin(np.clip(lt / width, 0.0, 1.0) * math.pi), 0.0) ** 0.75, 0.0).astype(np.float32)
        u = np.clip(lt / width, 0.0, 1.0)
        f0 = f0_lo + (f0_hi - f0_lo) * np.sin(u * math.pi * 0.85) + 45.0 * np.sin(math.tau * 22.0 * u)
        phase = np.cumsum(f0) / SR * math.tau
        glottal = (
            0.55 * np.sin(phase)
            + 0.42 * np.sin(phase * 2.0)
            + 0.25 * np.sin(phase * 3.0)
            + 0.12 * np.sin(phase * 4.0)
            + 0.18 * rng.standard_normal(len(t)).astype(np.float32)
        )
        formant = bandpass(glottal.astype(np.float32), 950.0, 2900.0)
        sig += formant * env
    return apply_fade(normalize_peak(sig, 0.85), 3.0, 30.0)


def sfx_hit_screech() -> np.ndarray:
    """ID 4: player hit thump + startled screech + spilled coin tinkle (0.56 s)."""
    dur = 0.56
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(4)
    # Body impact punch
    punch = np.sin(math.tau * np.cumsum(190.0 * np.exp(-t * 22.0) + 48.0) / SR) * np.exp(-t * 18.0) * 0.95
    # Short sharp startled screech
    u = np.clip(t / 0.26, 0.0, 1.0)
    f_sc = 1150.0 - 520.0 * u + 80.0 * np.sin(math.tau * 34.0 * u)
    ph = np.cumsum(f_sc) / SR * math.tau
    screech = bandpass((np.sin(ph) + 0.5 * np.sin(ph * 2.0) + 0.35 * rng.standard_normal(len(t))).astype(np.float32), 800.0, 3800.0)
    screech *= np.exp(-t * 10.0) * np.clip(t / 0.015, 0.0, 1.0) * 0.55
    # Coin scatter tinkle pings
    coins = np.zeros_like(t)
    for delay, freq in [(0.09, 2840.0), (0.14, 3420.0), (0.21, 2610.0), (0.28, 3780.0), (0.35, 3120.0)]:
        lt = np.maximum(t - delay, 0.0)
        m = (t >= delay).astype(np.float32)
        coins += np.sin(math.tau * freq * lt) * np.exp(-lt * 28.0) * m * 0.22
    return apply_fade(normalize_peak(punch + screech + coins, 0.88), 2.0, 32.0)


def sfx_tool_fire() -> np.ndarray:
    """ID 5: versatile tool action burst — crisp pop + pressurized spray/horn sweep (0.58 s)."""
    dur = 0.58
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(5)
    # Initial tactile pop/toss transient
    pop = np.sin(math.tau * np.cumsum(380.0 * np.exp(-t * 30.0) + 120.0) / SR) * np.exp(-t * 28.0) * 0.72
    # Pressurized water/air hiss envelope
    noise = rng.standard_normal(len(t)).astype(np.float32)
    spray = bandpass(noise, 1400.0, 6800.0) * np.exp(-t * 5.2) * np.clip(t / 0.025, 0.0, 1.0) * 0.65
    # Subtle pneumatic horn harmonic accent
    horn = (np.sin(math.tau * 520.0 * t) * 0.22 + np.sin(math.tau * 780.0 * t) * 0.14) * np.exp(-t * 11.0)
    return apply_fade(normalize_peak(pop + spray + horn, 0.85), 2.0, 40.0)


def sfx_court_bell() -> np.ndarray:
    """ID 6: heavy resonant brass court bell clang, carries 200 m (1.45 s)."""
    dur = 1.45
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    # Classic bell inharmonic partial ratios (hum, prime, tierce, quint, nominal, super)
    f0 = 440.0
    partials = [
        (0.50, 0.55, 1.7),
        (1.00, 0.90, 2.2),
        (1.19, 0.68, 2.9),
        (1.50, 0.42, 3.8),
        (2.00, 0.75, 4.4),
        (2.74, 0.38, 6.2),
        (3.00, 0.28, 7.1),
        (3.76, 0.20, 9.5),
    ]
    sig = np.zeros_like(t)
    for ratio, amp, decay in partials:
        freq = f0 * ratio
        # Subtle twin-detune beating makes brass bell sound authentically huge!
        sig += amp * (0.65 * np.sin(math.tau * freq * t) + 0.35 * np.sin(math.tau * (freq * 1.004) * t)) * np.exp(-t * decay)
    # Hard metal clapper strike transient
    rng = np.random.default_rng(6)
    strike = bandpass(rng.standard_normal(len(t)).astype(np.float32), 1800.0, 7500.0) * np.exp(-t * 58.0) * 0.75
    return apply_fade(normalize_peak(sig + strike, 0.90), 1.0, 80.0)


def sfx_boss_slam() -> np.ndarray:
    """ID 7: seismic Giant Monkey leap slam / shockwave thud (1.02 s)."""
    dur = 1.02
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(7)
    # Sub-bass pitch drop impact
    sub_f = 132.0 * np.exp(-t * 14.0) + 34.0
    sub = np.sin(math.tau * np.cumsum(sub_f) / SR) * np.exp(-t * 4.2) * 1.15
    # Mid chest/asphalt body boom
    boom = lowpass(rng.standard_normal(len(t)).astype(np.float32), 420.0) * np.exp(-t * 5.0) * 0.90
    # Concrete crack / gravel debris scatter
    crack = bandpass(rng.standard_normal(len(t)).astype(np.float32), 550.0, 3800.0) * np.exp(-t * 14.0) * 0.72
    # Secondary shockwave rumble pulse
    t2 = np.maximum(t - 0.14, 0.0)
    m2 = (t >= 0.14).astype(np.float32)
    rumble = lowpass(rng.standard_normal(len(t)).astype(np.float32), 180.0) * np.exp(-t2 * 3.8) * m2 * 0.55
    return apply_fade(normalize_peak(sub + boom + crack + rumble, 0.92), 1.5, 65.0)


def sfx_shop_chime() -> np.ndarray:
    """ID 8: warm cheerful Rock'an Cafe register bell / major triad confirm (0.46 s)."""
    dur = 0.46
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False, dtype=np.float32)
    # Warm C6-E6-G6 arpeggiated cafe bell chime
    notes = [(0.0, 523.25 * 2, 0.70), (0.06, 659.25 * 2, 0.72), (0.12, 783.99 * 2, 0.85)]
    sig = np.zeros_like(t)
    for delay, freq, amp in notes:
        lt = np.maximum(t - delay, 0.0)
        m = (t >= delay).astype(np.float32)
        env = np.exp(-lt * 9.5) * m
        sig += amp * (np.sin(math.tau * freq * lt) * 0.72 + np.sin(math.tau * freq * 2.0 * lt) * 0.24 + np.sin(math.tau * freq * 3.0 * lt) * 0.08) * env
    return apply_fade(normalize_peak(sig, 0.84), 2.0, 45.0)


def main() -> None:
    clips = [
        ("step_skate", sfx_step_skate),
        ("coin_bank", sfx_coin_bank),
        ("monkey_chatter", sfx_monkey_chatter),
        ("hit_screech", sfx_hit_screech),
        ("tool_fire", sfx_tool_fire),
        ("court_bell", sfx_court_bell),
        ("boss_slam", sfx_boss_slam),
        ("shop_chime", sfx_shop_chime),
    ]
    for name, fn in clips:
        data = fn()
        p = save_wav(name, data)
        print(f"wrote {p.name}: {len(data)/SR:.3f}s, peak={np.max(np.abs(data)):.3f}")


if __name__ == "__main__":
    main()
