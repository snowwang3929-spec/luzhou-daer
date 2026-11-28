"""生成泸州大贰本地音效包（sounds/*.wav）。

特点:
  - 选牌 / 摸牌 / 出牌 / 过牌：物理声学建模合成拟真纸牌摩擦与红木拍桌声
  - 吃 / 碰 / 招 / 隆 / 爆牌 / 胡牌：微软神经语音人声喊牌 + 清脆拍牌/民乐和弦叠加
  - 输出标准 24kHz 16-bit 单声道 PCM .wav，游戏运行时零第三方依赖直接播放
  - 支持随时替换 sounds/ 下任意同名 .wav，或重跑本脚本切换男声/女声/语速

用法:
  python build_sounds.py                 # 默认生成活力男声版 (zh-CN-YunjianNeural)
  python build_sounds.py --voice female  # 切换清脆女声版 (zh-CN-XiaoxiaoNeural)
"""

import argparse
import asyncio
import math
from pathlib import Path
import random
import struct
import wave

SAMPLE_RATE = 24000
SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"

VOICE_PRESETS = {
    "male": "zh-CN-YunjianNeural",     # 洪亮带劲的中文男声，适合棋牌喊牌
    "female": "zh-CN-XiaoxiaoNeural",  # 清脆活力的中文女声
    "lively": "zh-CN-YunxiNeural",     # 年轻自然男声
}

# 喊牌台词（偏川渝牌桌口吻）与语速
VOICE_LINES = {
    "chi": ("吃！", "+15%", "+4Hz"),
    "peng": ("碰！", "+15%", "+2Hz"),
    "zhao": ("招！", "+12%", "+0Hz"),
    "long": ("隆！", "+10%", "-2Hz"),
    "baopai": ("爆牌！", "+10%", "+2Hz"),
    "hu": ("胡咯！", "+8%", "+4Hz"),
}


def _clamp(v):
    return max(-1.0, min(1.0, v))


def _write_wav(path: Path, samples, sample_rate=SAMPLE_RATE):
    path.parent.mkdir(parents=True, exist_ok=True)
    # 轻微峰值归一化防止破音
    peak = max((abs(s) for s in samples), default=0.0)
    scale = min(1.0, 0.92 / peak) if peak > 1e-6 else 1.0
    pcm = bytearray()
    for s in samples:
        val = int(_clamp(s * scale) * 32767)
        pcm.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))


def _mix(base, overlay, offset_sec=0.0, gain=1.0):
    offset = int(offset_sec * SAMPLE_RATE)
    total_len = max(len(base), offset + len(overlay))
    out = [0.0] * total_len
    for i, v in enumerate(base):
        out[i] += v
    for i, v in enumerate(overlay):
        idx = offset + i
        if 0 <= idx < total_len:
            out[idx] += v * gain
    return out


def _synth_wood_slap(duration=0.11, body_hz=230.0, snap_gain=0.65, seed=7):
    """拟真红木牌桌拍牌声：木质共振体 + 清脆纸牌瞬态敲击。"""
    rng = random.Random(seed)
    n = int(duration * SAMPLE_RATE)
    out = []
    lp = 0.0
    hp_prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        # 一阶低通滤出纸面摩擦质感
        lp = 0.72 * lp + 0.28 * white
        hp = white - hp_prev
        hp_prev = white

        # 纸牌接触瞬态 (极短 18ms)
        snap = (0.6 * lp + 0.4 * hp) * math.exp(-t * 145.0) * snap_gain
        # 红木桌面共振 (基频 + 泛音，带轻微频率下坠更真实)
        f = body_hz * (1.0 + 0.35 * math.exp(-t * 90.0))
        wood = (
            0.55 * math.sin(2 * math.pi * f * t)
            + 0.28 * math.sin(2 * math.pi * f * 2.13 * t)
            + 0.14 * math.sin(2 * math.pi * f * 3.41 * t)
        ) * math.exp(-t * 46.0)
        env_attack = min(1.0, i / (0.002 * SAMPLE_RATE))
        out.append((snap + wood) * env_attack)
    return out


def _synth_card_slide(duration=0.135, seed=19):
    """拟真摸牌纸面滑动“刷”声。"""
    rng = random.Random(seed)
    n = int(duration * SAMPLE_RATE)
    out = []
    b1 = b2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        # 简单带通滤波模拟纸牌边缘摩擦高频空气感
        b1 = 0.65 * b1 + 0.35 * white
        b2 = 0.88 * b2 + 0.12 * b1
        band = b1 - b2
        # 淡入再快速淡出 + 尾端极轻一触
        env = math.sin(math.pi * min(1.0, t / duration)) ** 1.35
        tail_click = 0.25 * math.sin(2 * math.pi * 620.0 * t) * math.exp(-max(0.0, t - 0.085) * 180.0) if t > 0.085 else 0.0
        out.append(band * env * 1.15 + tail_click)
    return out


def _synth_select_tap():
    """轻巧清脆的选牌轻叩声。"""
    return _synth_wood_slap(duration=0.06, body_hz=420.0, snap_gain=0.45, seed=3)


def _synth_pass_flick():
    """轻柔不刺耳的过牌纸响。"""
    return [s * 0.45 for s in _synth_card_slide(duration=0.075, seed=29)]


def _synth_pentatonic_chime(notes, note_step=0.075, decay=5.5, gain=0.45):
    """古筝/编钟风格五声音阶提示音。"""
    total = int((len(notes) * note_step + 0.55) * SAMPLE_RATE)
    out = [0.0] * total
    for idx, freq in enumerate(notes):
        start = int(idx * note_step * SAMPLE_RATE)
        dur = int(0.5 * SAMPLE_RATE)
        for j in range(dur):
            if start + j >= total:
                break
            t = j / SAMPLE_RATE
            attack = min(1.0, t / 0.006)
            env = attack * math.exp(-t * decay)
            tone = (
                0.65 * math.sin(2 * math.pi * freq * t)
                + 0.24 * math.sin(2 * math.pi * freq * 2.0 * t) * math.exp(-t * 4.0)
                + 0.11 * math.sin(2 * math.pi * freq * 3.0 * t) * math.exp(-t * 9.0)
            )
            out[start + j] += tone * env * gain
    return out


def _decode_mp3_to_float(mp3_bytes):
    import miniaudio
    decoded = miniaudio.decode(
        mp3_bytes,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=1,
        sample_rate=SAMPLE_RATE,
    )
    samples = [s / 32768.0 for s in decoded.samples]
    return _trim_silence(samples)


def _trim_silence(samples, threshold=0.018, pad_ms=25):
    """裁剪语音首尾静音，让喊牌触发零延迟。"""
    if not samples:
        return samples
    start = 0
    while start < len(samples) and abs(samples[start]) < threshold:
        start += 1
    end = len(samples) - 1
    while end > start and abs(samples[end]) < threshold:
        end -= 1
    pad = int(pad_ms * SAMPLE_RATE / 1000)
    start = max(0, start - pad)
    end = min(len(samples), end + pad + 1)
    return samples[start:end]


async def _tts_samples(text, voice, rate="+10%", pitch="+0Hz"):
    import edge_tts
    comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
    buf = bytearray()
    async for chunk in comm.stream():
        if chunk["type"] == "audio":
            buf.extend(chunk["data"])
    if not buf:
        raise RuntimeError(f"语音合成未返回音频: {voice} / {text}")
    return _decode_mp3_to_float(bytes(buf))


async def build_all(voice_key="male"):
    voice = VOICE_PRESETS.get(voice_key, voice_key)
    SOUNDS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 基础拟真纸牌 / 木桌音效
    _write_wav(SOUNDS_DIR / "select.wav", _synth_select_tap())
    _write_wav(SOUNDS_DIR / "draw.wav", _synth_card_slide())
    _write_wav(SOUNDS_DIR / "discard.wav", _synth_wood_slap(duration=0.115, body_hz=215.0, snap_gain=0.72, seed=11))
    _write_wav(SOUNDS_DIR / "pass.wav", _synth_pass_flick())
    print("已生成基础拍牌/摸牌音效: select, draw, discard, pass")

    # 2. 动作人声喊牌 + 清脆物理牌声/民乐点缀
    for key, (text, rate, pitch) in VOICE_LINES.items():
        voice_pcm = await _tts_samples(text, voice=voice, rate=rate, pitch=pitch)
        if key == "chi":
            slap = _synth_wood_slap(duration=0.09, body_hz=260.0, snap_gain=0.65, seed=12)
            mixed = _mix(slap, voice_pcm, offset_sec=0.03, gain=1.05)
        elif key == "peng":
            s1 = _synth_wood_slap(duration=0.09, body_hz=210.0, snap_gain=0.75, seed=13)
            s2 = _synth_wood_slap(duration=0.09, body_hz=250.0, snap_gain=0.6, seed=14)
            clack = _mix(s1, s2, offset_sec=0.045, gain=0.8)
            mixed = _mix(clack, voice_pcm, offset_sec=0.03, gain=1.1)
        elif key in ("zhao", "long"):
            s1 = _synth_wood_slap(duration=0.12, body_hz=175.0, snap_gain=0.8, seed=15)
            chime = _synth_pentatonic_chime((392.0, 523.25), note_step=0.055, decay=7.5, gain=0.3)
            base = _mix(s1, chime, offset_sec=0.02, gain=0.85)
            mixed = _mix(base, voice_pcm, offset_sec=0.035, gain=1.12)
        elif key == "baopai":
            chime = _synth_pentatonic_chime((330.0, 440.0, 659.25), note_step=0.06, decay=6.0, gain=0.35)
            mixed = _mix(chime, voice_pcm, offset_sec=0.04, gain=1.1)
        elif key == "hu":
            # 喜庆五声和弦（宫商角徵羽上行）+ 洪亮「胡咯！」
            chime = _synth_pentatonic_chime((523.25, 587.33, 659.25, 783.99, 1046.5),
                                            note_step=0.065, decay=4.2, gain=0.42)
            mixed = _mix(chime, voice_pcm, offset_sec=0.05, gain=1.15)
        else:
            mixed = voice_pcm
        _write_wav(SOUNDS_DIR / f"{key}.wav", mixed)
        print(f"已生成动作音效: {key}.wav  ({text}, {voice})")

    # 生成简洁说明文件，方便用户随时自助替换
    readme = (
        "# 自定义音效说明\n\n"
        "把任意 `.wav` 文件按以下文件名放入本目录即可自动生效（无需改代码）：\n\n"
        "- `select.wav`  选牌轻响\n"
        "- `draw.wav`    摸底牌滑牌声\n"
        "- `discard.wav` 出牌拍桌声\n"
        "- `pass.wav`    过牌轻响\n"
        "- `chi.wav`     吃牌语音/音效\n"
        "- `peng.wav`    碰牌语音/音效\n"
        "- `zhao.wav`    招牌语音/音效\n"
        "- `long.wav`    隆牌语音/音效\n"
        "- `baopai.wav`  爆牌语音/音效\n"
        "- `hu.wav`      胡牌语音/音效\n\n"
        "运行 `python preview_sounds.py` 可一键试听所有音效；\n"
        "运行 `python build_sounds.py --voice female` 可一键切换女声重生成。\n"
    )
    (SOUNDS_DIR / "README.md").write_text(readme, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成泸州大贰本地音效包")
    parser.add_argument("--voice", default="male", choices=list(VOICE_PRESETS),
                        help="人声预设: male(活力男声) / female(清脆女声) / lively(年轻男声)")
    args = parser.parse_args()
    asyncio.run(build_all(args.voice))
