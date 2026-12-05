# -*- coding: utf-8 -*-
"""
Кошка против Кругликов — мобильная игра на Python + Kivy.

Запуск на ПК:   pip install kivy   →   python main.py
(на ПК можно играть стрелками/WASD, пробел — удар, Esc — пауза)

Игра горизонтальная (landscape). Звуки и музыка создаются самой игрой
при первом запуске — отдельных аудиофайлов не нужно.

Сборка на Android: buildozer (рядом лежит готовый buildozer.spec).
"""
import json
import math
import hashlib
import os
import random
import threading
import wave
from array import array

from kivy.config import Config
from kivy.utils import platform

# --- Горизонтальный режим -----------------------------------------------------
# На ПК открываем окно 800x360 (как телефон в ландшафте). На Android
# ориентация задаётся в buildozer.spec (orientation = landscape) и ещё раз
# принудительно в CatGameApp.on_start().
if platform not in ('android', 'ios'):
    Config.set('graphics', 'width', '800')
    Config.set('graphics', 'height', '360')
Config.set('input', 'mouse', 'mouse,disable_multitouch')
Config.set('kivy', 'exit_on_escape', '0')

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.audio import SoundLoader  # noqa: E402
from kivy.core.window import Window
from kivy.graphics import (Color, Ellipse, Line, PopMatrix, PushMatrix,
                           Rectangle, Rotate, RoundedRectangle, Scale,
                           Translate, Triangle)
from kivy.graphics.texture import Texture
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

# ----------------------------------------------------------------------------
#  Константы
# ----------------------------------------------------------------------------
CHUNK_SIZE = 480       # размер одного процедурного участка
CHUNK_CACHE_LIMIT = 49  # максимум сохранённых участков рядом с игроком
VIEW_MIN = 320         # сколько единиц мира помещается по короткой стороне экрана
PLAYER_SPEED = 135.0
PLAYER_R = 11
ENEMY_R = 12
DAMAGE_PRICES = [100, 200, 350, 550, 750, 950, 1200, 1450, 1700, 1999]
HP_PRICES = [10, 25, 45, 70, 100, 140, 180, 220, 260, 300]
DIFFICULTIES = {
    'Лёгкая': {'speed': 0.78, 'spawn': 1.35, 'hp': 1, 'max': 10},
    'Нормальная': {'speed': 1.0, 'spawn': 1.0, 'hp': 2, 'max': 16},
    'Сложная': {'speed': 1.25, 'spawn': 0.78, 'hp': 3, 'max': 20},
    'Кошмар': {'speed': 1.40, 'spawn': 0.62, 'hp': 4, 'max': 24},
}
BAT_DURABILITY = 10    # сколько кругликов можно убить одной битой
SWING_TIME = 0.25
ATTACK_COOLDOWN = 0.40
SWING_REACH = 58

QUALITY_FPS = {'low': 25, 'medium': 35, 'high': 50}
QUALITY_NAMES = {'low': 'Низкое', 'medium': 'Среднее', 'high': 'Высокое'}

C_BG = (0.10, 0.13, 0.18, 1)
C_BTN = (0.96, 0.62, 0.22, 1)
C_BTN_DARK = (0.30, 0.36, 0.46, 1)
C_TEXT_DARK = (0.12, 0.08, 0.04, 1)

# ----------------------------------------------------------------------------
#  Настройки (сохраняются в файл)
# ----------------------------------------------------------------------------
SETTINGS = {
    'quality': 'medium',
    'ctrl_scale': 1.0,
    'show_fps': False,
    'show_minimap': True,
    'sfx_vol': 0.8,        # громкость звуков 0..1
    'music_vol': 0.5,      # громкость музыки 0..1
    'best': 0,
    'coins': 0,
    'damage_level': 1,
    'hp_level': 1,
    'difficulty': 'Нормальная',
    'map_seed': '',
}
_settings_path = None


def load_settings(user_dir):
    global _settings_path
    _settings_path = os.path.join(user_dir, 'settings.json')
    try:
        with open(_settings_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        for k in SETTINGS:
            if k in data:
                SETTINGS[k] = data[k]
        if SETTINGS.get('quality') not in QUALITY_FPS:
            SETTINGS['quality'] = 'medium'
        if SETTINGS.get('difficulty') not in DIFFICULTIES:
            SETTINGS['difficulty'] = 'Нормальная'
        SETTINGS['ctrl_scale'] = max(0.7, min(1.5, float(SETTINGS.get('ctrl_scale', 1.0))))
        SETTINGS['sfx_vol'] = max(0.0, min(1.0, float(SETTINGS.get('sfx_vol', 0.8))))
        SETTINGS['music_vol'] = max(0.0, min(1.0, float(SETTINGS.get('music_vol', 0.5))))
        SETTINGS['coins'] = max(0, int(SETTINGS.get('coins', 0)))
        SETTINGS['damage_level'] = max(1, min(10, int(SETTINGS.get('damage_level', 1))))
        SETTINGS['hp_level'] = max(1, min(10, int(SETTINGS.get('hp_level', 1))))
    except Exception:
        # Повреждённый файл настроек не должен мешать запуску игры.
        pass


def save_settings():
    if not _settings_path:
        return
    try:
        with open(_settings_path, 'w', encoding='utf-8') as f:
            json.dump(SETTINGS, f)
    except Exception:
        pass


# ----------------------------------------------------------------------------
#  Звуки и музыка (синтезируются при первом запуске и кэшируются в файлы)
# ----------------------------------------------------------------------------
SR = 22050
AUDIO_VERSION = 'v1'          # поменяй, чтобы звуки сгенерировались заново


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def _osc(kind, ph):
    ph -= math.floor(ph)
    if kind == 'sq':
        return 1.0 if ph < 0.5 else -1.0
    if kind == 'sq25':
        return 1.0 if ph < 0.25 else -1.0
    if kind == 'tri':
        return 4.0 * abs(ph - 0.5) - 1.0
    if kind == 'saw':
        return 2.0 * ph - 1.0
    return math.sin(6.283185307 * ph)


def _tone(dur, f0, f1=None, kind='sq', vol=0.5, power=1.5, attack=0.004):
    """Нота: частота плавно идёт от f0 к f1, громкость затухает."""
    n = max(1, int(SR * dur))
    f1 = f0 if f1 is None else f1
    att = max(1, int(attack * SR))
    out = [0.0] * n
    ph = 0.0
    for i in range(n):
        t = i / n
        ph += (f0 + (f1 - f0) * t) / SR
        env = (1.0 - t) ** power
        if i < att:
            env *= i / att
        out[i] = _osc(kind, ph) * vol * env
    return out


def _noise(dur, vol=0.5, power=2.0, lp0=1.0, lp1=1.0, bell=False):
    """Шум с фильтром (lp 0..1: меньше — глуше). bell — «взмах» (нарастает и стихает)."""
    n = max(1, int(SR * dur))
    out = [0.0] * n
    y = 0.0
    rnd = random.random
    for i in range(n):
        t = i / n
        y += (lp0 + (lp1 - lp0) * t) * ((rnd() * 2.0 - 1.0) - y)
        env = math.sin(math.pi * t) if bell else (1.0 - t) ** power
        out[i] = y * vol * env
    return out


def _meow():
    """Кошачье «мяу»: тон идёт вверх и вниз, плюс гармоники."""
    dur = 0.5
    n = int(SR * dur)
    out = [0.0] * n
    ph = 0.0
    for i in range(n):
        t = i / n
        if t < 0.35:
            f = 480 + 400 * (t / 0.35)
        else:
            f = 880 - 460 * ((t - 0.35) / 0.65)
        f *= 1.0 + 0.02 * math.sin(t * dur * 45.0)
        ph += f / SR
        v = (math.sin(6.2832 * ph) + 0.55 * math.sin(12.5664 * ph)
             + 0.35 * math.sin(18.8496 * ph) + 0.2 * math.sin(25.1327 * ph))
        out[i] = v * 0.22 * min(1.0, t / 0.06) * (1.0 - t) ** 0.8
    return out


def _mix(*tracks):
    out = [0.0] * max(len(t) for t in tracks)
    for t in tracks:
        for i, v in enumerate(t):
            out[i] += v
    return out


def _cat(*tracks):
    out = []
    for t in tracks:
        out.extend(t)
    return out


def _add(buf, start, samples):
    s0 = int(start * SR)
    end = min(len(buf), s0 + len(samples))
    for i in range(s0, end):
        buf[i] += samples[i - s0]


def _save(path, samples):
    peak = max(1e-9, max(abs(v) for v in samples))
    k = 0.92 / peak if peak > 0.92 else 1.0
    data = array('h', [int(v * k * 32767) for v in samples])
    tmp = path + '.tmp'
    with wave.open(tmp, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    os.replace(tmp, path)


def _build_music(kind):
    """Зацикленная мелодия на 4 такта. 'game' — бодрая, 'menu' — спокойная."""
    if kind == 'game':
        bpm = 140
        roots = [45, 41, 48, 43]                         # Am  F  C  G
        chords = [(69, 72, 76), (65, 69, 72), (72, 76, 79), (67, 71, 74)]
        pattern = [0, 2, 1, 2, 0, 2, 1, None]
        mel_kind, mel_vol, bass_vol, drums = 'sq25', 0.15, 0.30, True
    else:
        bpm = 90
        roots = [48, 45, 41, 43]                         # C  Am  F  G
        chords = [(60, 64, 67), (57, 60, 64), (53, 57, 60), (55, 59, 62)]
        pattern = [0, 1, 2, 1, 0, 1, 2, 1]
        mel_kind, mel_vol, bass_vol, drums = 'tri', 0.22, 0.30, False
    step = 60.0 / bpm / 2.0                              # восьмая нота
    buf = [0.0] * int(step * 32 * SR)
    cache = {}

    def note(key, dur, midi, knd, vol, power):
        k = (key, midi)
        if k not in cache:
            cache[k] = _tone(dur, _hz(midi), None, knd, vol, power)
        return cache[k]

    kick = _tone(0.13, 150, 45, 'sin', 0.55, 1.6)
    snare = _mix(_noise(0.11, 0.28, 1.6, 0.7, 0.4), _tone(0.08, 220, 150, 'tri', 0.2, 1.5))
    hat = _noise(0.04, 0.12, 2.0, 1.0, 1.0)
    for bar in range(4):
        for k in range(8):
            t0 = (bar * 8 + k) * step
            if drums:
                m = roots[bar] + (12 if k % 4 == 2 else 0)
                _add(buf, t0, note('b', step * 0.92, m, 'tri', bass_vol, 0.7))
                if k in (0, 4):
                    _add(buf, t0, kick)
                if k in (2, 6):
                    _add(buf, t0, snare)
                if k % 2 == 1:
                    _add(buf, t0, hat)
            elif k in (0, 4):
                _add(buf, t0, note('B', step * 3.8, roots[bar], 'tri', bass_vol, 0.6))
            idx = pattern[k]
            if idx is not None:
                _add(buf, t0, note('m', step * 0.9, chords[bar][idx], mel_kind, mel_vol, 1.3))
    return buf


SFX_MAKERS = {
    'click': lambda: _tone(0.06, 900, 600, 'sq', 0.28, 1.0),
    'pause': lambda: _tone(0.09, 500, 350, 'tri', 0.40, 1.0),
    'start': lambda: _cat(*[_tone(0.07, _hz(m), None, 'sq25', 0.30, 1.0) for m in (60, 64, 67, 72)]),
    'pickup': lambda: _cat(*[_tone(0.075, _hz(m), None, 'sq25', 0.32, 0.8) for m in (72, 76, 79, 84)]),
    'swing': lambda: _noise(0.20, 0.55, bell=True, lp0=0.15, lp1=0.60),
    'kill': lambda: _mix(_tone(0.13, 420, 110, 'sq', 0.35, 1.5), _noise(0.09, 0.30, 2.0, 0.5, 0.2)),
    'meow': _meow,
    'break': lambda: _mix(_noise(0.35, 0.50, 1.5, 0.6, 0.1), _tone(0.30, 200, 60, 'saw', 0.30, 1.2)),
    'newbat': lambda: _cat(_tone(0.10, _hz(79), None, 'sin', 0.30, 1.0),
                           _tone(0.18, _hz(86), None, 'sin', 0.30, 1.2)),
    'gameover': lambda: _cat(*[_tone(0.20, _hz(m), None, 'tri', 0.40, 0.6) for m in (67, 64, 60)],
                             _tone(0.50, _hz(55), None, 'tri', 0.40, 1.0)),
}
MUSIC_NAMES = ('menu', 'game')


class Audio:
    """Звуки (по одному вызову Audio.play('имя')) и фоновая музыка."""
    dir = None
    sfx = {}
    sfx_idx = {}
    music = {}
    current = None        # какая музыка играет прямо сейчас
    wanted = None         # какую просили включить (даже если ещё не загрузилась)
    ducked = False        # приглушить музыку (на паузе)
    suspended = False     # приложение свёрнуто

    @classmethod
    def init(cls, user_dir):
        cls.dir = os.path.join(user_dir, 'audio_' + AUDIO_VERSION)
        threading.Thread(target=cls._worker, daemon=True).start()

    @classmethod
    def _path(cls, kind, name):
        return os.path.join(cls.dir, '%s_%s.wav' % (kind, name))

    @classmethod
    def _worker(cls):
        """Фоновый поток: создаёт недостающие wav-файлы, чтобы игра не зависала."""
        try:
            os.makedirs(cls.dir, exist_ok=True)
            for name, maker in SFX_MAKERS.items():
                if not os.path.exists(cls._path('sfx', name)):
                    _save(cls._path('sfx', name), maker())
            Clock.schedule_once(cls._load_sfx, 0)
            for name in MUSIC_NAMES:
                if not os.path.exists(cls._path('music', name)):
                    _save(cls._path('music', name), _build_music(name))
            Clock.schedule_once(cls._load_music, 0)
        except Exception:
            pass

    @classmethod
    def _load_sfx(cls, *_):
        for name in SFX_MAKERS:
            pool = []
            for _i in range(2):               # 2 копии — чтобы звуки могли накладываться
                snd = SoundLoader.load(cls._path('sfx', name))
                if snd:
                    pool.append(snd)
            if pool:
                cls.sfx[name] = pool

    @classmethod
    def _load_music(cls, *_):
        for name in MUSIC_NAMES:
            snd = SoundLoader.load(cls._path('music', name))
            if snd:
                snd.loop = True
                snd.bind(on_stop=cls._on_music_stop)
                cls.music[name] = snd
        if cls.wanted:
            cls._start_music(cls.wanted)

    @classmethod
    def _on_music_stop(cls, snd):
        # запасной вариант зацикливания, если звуковой движок не умеет loop
        if cls.current and cls.music.get(cls.current) is snd and not cls.suspended:
            snd.play()

    # --- звуки
    @classmethod
    def play(cls, name):
        pool = cls.sfx.get(name)
        vol = SETTINGS['sfx_vol']
        if not pool or vol <= 0 or cls.suspended:
            return
        cls.sfx_idx[name] = (cls.sfx_idx.get(name, 0) + 1) % len(pool)
        snd = pool[cls.sfx_idx[name]]
        try:
            snd.volume = vol
            snd.play()
        except Exception:
            pass

    # --- музыка
    @classmethod
    def _music_volume(cls):
        return SETTINGS['music_vol'] * (0.35 if cls.ducked else 1.0)

    @classmethod
    def play_music(cls, name):
        cls.wanted = name
        if cls.current != name:
            cls._start_music(name)

    @classmethod
    def _start_music(cls, name):
        old = cls.music.get(cls.current) if cls.current else None
        cls.current = None
        if old:
            old.stop()
        snd = cls.music.get(name)
        if snd is None or cls.suspended:
            return
        cls.current = name
        try:
            snd.volume = cls._music_volume()
            snd.play()
        except Exception:
            pass

    @classmethod
    def stop_music(cls):
        cls.wanted = None
        snd = cls.music.get(cls.current) if cls.current else None
        cls.current = None
        if snd:
            snd.stop()

    @classmethod
    def duck(cls, flag):
        cls.ducked = bool(flag)
        cls.apply_volume()

    @classmethod
    def apply_volume(cls):
        snd = cls.music.get(cls.current) if cls.current else None
        if snd:
            snd.volume = cls._music_volume()

    @classmethod
    def suspend(cls):
        cls.suspended = True
        snd = cls.music.get(cls.current) if cls.current else None
        cls.current = None
        if snd:
            snd.stop()

    @classmethod
    def resume(cls):
        cls.suspended = False
        if cls.wanted:
            cls._start_music(cls.wanted)


# ----------------------------------------------------------------------------
#  Пиксель-арт спрайты
# ----------------------------------------------------------------------------
def _mirror(half):
    return half + half[::-1]


def _build_cat():
    half = [
        ".d....",
        ".dod..",
        ".doooo",
        ".dokoo",
        ".dooww",
        ".doowp",
        "..dddd",
        "..dooo",
        "..doww",
        "..dooo",
        "..dood",
        "...ddd",
    ]
    rows = [list(_mirror(r)) for r in half]
    for r, c, ch in [(9, 10, 'o'), (9, 11, 'd'), (8, 11, 'd'),
                     (7, 11, 'd'), (10, 10, 'd')]:      # хвост
        rows[r][c] = ch
    return [''.join(r) for r in rows]


def _build_bat(n=14):
    g = [['.'] * n for _ in range(n)]
    for y in range(n):
        for x in range(n):
            s = x + (n - 1 - y)
            k = x - (n - 1 - y)
            if s <= 2:
                w = 2
            elif s < 11:
                w = 1
            elif s < 23:
                w = 3
            else:
                w = 2
            if abs(k) <= w:
                if abs(k) == w or s <= 1 or s >= 2 * (n - 1) - 1:
                    ch = 'a'
                elif k < 0 and s >= 11:
                    ch = 'c'
                else:
                    ch = 'b'
                g[y][x] = ch
    return [''.join(r) for r in g]


CAT_ROWS = _build_cat()
BAT_ROWS = _build_bat()
HEART_ROWS = [".rr.rr.", "rrrrrrr", "rrrrrrr", ".rrrrr.", "..rrr..", "...r..."]

CAT_PAL = {'d': (106, 59, 20, 255), 'o': (243, 156, 61, 255),
           'w': (255, 241, 214, 255), 'k': (20, 20, 30, 255),
           'p': (240, 120, 140, 255)}
BAT_PAL = {'a': (110, 70, 35, 255), 'b': (200, 145, 80, 255),
           'c': (240, 200, 125, 255)}
HEART_PAL = {'r': (230, 60, 70, 255)}


class Assets:
    cat_r = None
    cat_l = None
    bat = None
    heart = None
    ready = False

    @staticmethod
    def make_texture(rows, pal, flip_x=False):
        h, w = len(rows), len(rows[0])
        buf = bytearray()
        for row in reversed(rows):          # у текстуры начало внизу
            if flip_x:
                row = row[::-1]
            for ch in row:
                buf.extend(pal.get(ch, (0, 0, 0, 0)))
        tex = Texture.create(size=(w, h), colorfmt='rgba')
        tex.blit_buffer(bytes(buf), colorfmt='rgba', bufferfmt='ubyte')
        tex.mag_filter = 'nearest'
        tex.min_filter = 'nearest'
        return tex

    @classmethod
    def load(cls):
        if cls.ready:
            return
        cls.cat_r = cls.make_texture(CAT_ROWS, CAT_PAL)
        cls.cat_l = cls.make_texture(CAT_ROWS, CAT_PAL, flip_x=True)
        cls.bat = cls.make_texture(BAT_ROWS, BAT_PAL)
        cls.heart = cls.make_texture(HEART_ROWS, HEART_PAL)
        cls.ready = True


# ----------------------------------------------------------------------------
#  Общие элементы интерфейса
# ----------------------------------------------------------------------------
def set_bg(widget, color):
    with widget.canvas.before:
        Color(*color)
        rect = Rectangle(pos=widget.pos, size=widget.size)

    def upd(*_):
        rect.pos = widget.pos
        rect.size = widget.size
    widget.bind(pos=upd, size=upd)


class PButton(Button):
    def __init__(self, **kw):
        click = kw.pop('click', True)
        kw.setdefault('background_normal', '')
        kw.setdefault('background_down', '')
        kw.setdefault('background_color', C_BTN)
        kw.setdefault('color', C_TEXT_DARK)
        kw.setdefault('font_size', sp(20))
        kw.setdefault('bold', True)
        super().__init__(**kw)
        self._base = tuple(self.background_color)
        self.bind(state=self._on_state)
        if click:
            self.bind(on_press=lambda *_: Audio.play('click'))

    def _on_state(self, *_):
        r, g, b, a = self._base
        self.background_color = (r * .75, g * .75, b * .75, a) if self.state == 'down' else self._base


class PToggle(ToggleButton):
    def __init__(self, **kw):
        kw.setdefault('background_normal', '')
        kw.setdefault('background_down', '')
        kw.setdefault('font_size', sp(17))
        kw.setdefault('bold', True)
        super().__init__(**kw)
        self.bind(state=self._upd)
        self.bind(on_press=lambda *_: Audio.play('click'))
        self._upd()

    def _upd(self, *_):
        if self.state == 'down':
            self.background_color = C_BTN
            self.color = C_TEXT_DARK
        else:
            self.background_color = C_BTN_DARK
            self.color = (1, 1, 1, 1)


class Overlay(FloatLayout):
    """Полупрозрачный слой поверх игры; не пропускает касания вниз."""

    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            Color(0, 0, 0, 0.68)
            self._r = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._u, size=self._u)

    def _u(self, *_):
        self._r.pos = self.pos
        self._r.size = self.size

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class CatPreview(Widget):
    """Большая пиксельная кошка для главного меню."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        if not Assets.ready:
            return
        side = min(self.width, self.height)
        with self.canvas:
            Color(1, 1, 1, 1)
            Rectangle(texture=Assets.cat_r,
                      pos=(self.center_x - side / 2, self.center_y - side / 2),
                      size=(side, side))


# ----------------------------------------------------------------------------
#  Игровое поле
# ----------------------------------------------------------------------------
class GameWidget(Widget):
    def __init__(self, on_game_over=None, **kw):
        super().__init__(**kw)
        self.on_game_over = on_game_over
        self.paused = False
        self.game_over = False
        self._ev = None
        self.dpad_touch = None
        self.dir_x = 0
        self.dir_y = 0
        self.keys = set()
        self.cs = 1.0
        self.u = dp(54)
        self.dp_cx = dp(100)
        self.dp_cy = dp(100)

        self.map_seed = 0
        self.chunk_cache = {}
        self.requested_seed = ''
        self.generate_map()

        self.bind(size=self._on_size, pos=self._on_size)
        Window.bind(on_key_down=self._key_down, on_key_up=self._key_up)
        self.reset()

    # --------------------------------------------------------- генерация мира
    def _chunk_random(self, cx, cy):
        raw = "%s:%s:%s" % (self.map_seed, cx, cy)
        digest = hashlib.sha256(raw.encode("utf-8")).digest()
        return random.Random(int.from_bytes(digest[:8], "big"))

    def _make_chunk(self, cx, cy):
        """Генерирует участок только один раз; одинаковый seed даёт тот же мир."""
        rnd = self._chunk_random(cx, cy)
        ox, oy = cx * CHUNK_SIZE, cy * CHUNK_SIZE
        roads = []
        # Две главные дороги и случайные ответвления внутри участка.
        roads.append(('v', ox + rnd.uniform(150, CHUNK_SIZE - 150),
                      rnd.uniform(25, 38)))
        roads.append(('h', oy + rnd.uniform(150, CHUNK_SIZE - 150),
                      rnd.uniform(25, 38)))
        for _ in range(rnd.randint(1, 3)):
            if rnd.random() < 0.5:
                roads.append(('v', ox + rnd.uniform(45, CHUNK_SIZE - 45),
                              rnd.uniform(12, 20)))
            else:
                roads.append(('h', oy + rnd.uniform(45, CHUNK_SIZE - 45),
                              rnd.uniform(12, 20)))

        decor = []
        tries = 0
        target = 42
        while len(decor) < target and tries < target * 9:
            tries += 1
            x = ox + rnd.uniform(12, CHUNK_SIZE - 12)
            y = oy + rnd.uniform(12, CHUNK_SIZE - 12)
            on_road = any(
                (orient == 'v' and abs(x - pos) < width * 0.5 + 13) or
                (orient == 'h' and abs(y - pos) < width * 0.5 + 13)
                for orient, pos, width in roads
            )
            if on_road:
                continue
            roll = rnd.random()
            kind = 0 if roll < 0.30 else (1 if roll < 0.72 else 2)
            decor.append((x, y, kind))

        clearings = []
        for _ in range(rnd.randint(2, 4)):
            clearings.append((ox + rnd.uniform(35, CHUNK_SIZE - 35),
                              oy + rnd.uniform(35, CHUNK_SIZE - 35),
                              rnd.uniform(15, 30)))
        flowers = []
        for _ in range(5):
            flowers.append((ox + rnd.uniform(15, CHUNK_SIZE - 15),
                            oy + rnd.uniform(15, CHUNK_SIZE - 15),
                            rnd.randint(3, 6)))
        return {'roads': roads, 'decor': decor,
                'clearings': clearings, 'flowers': flowers}

    def _get_chunk(self, cx, cy):
        key = (int(cx), int(cy))
        chunk = self.chunk_cache.get(key)
        if chunk is None:
            chunk = self._make_chunk(*key)
            self.chunk_cache[key] = chunk
        return chunk

    def _visible_chunks(self, cam_x, cam_y, vw, vh):
        x0 = math.floor((cam_x - 20) / CHUNK_SIZE)
        x1 = math.floor((cam_x + vw + 20) / CHUNK_SIZE)
        y0 = math.floor((cam_y - 20) / CHUNK_SIZE)
        y1 = math.floor((cam_y + vh + 20) / CHUNK_SIZE)
        visible = []
        for cy in range(y0, y1 + 1):
            for cx in range(x0, x1 + 1):
                visible.append((cx, cy, self._get_chunk(cx, cy)))
        # Ограничиваем кэш ближайшими к камере чанками.
        if len(self.chunk_cache) > CHUNK_CACHE_LIMIT:
            pcx = math.floor(self.px / CHUNK_SIZE)
            pcy = math.floor(self.py / CHUNK_SIZE)
            keep = sorted(self.chunk_cache,
                          key=lambda k: (k[0] - pcx) ** 2 + (k[1] - pcy) ** 2)
            self.chunk_cache = {k: self.chunk_cache[k]
                                for k in keep[:CHUNK_CACHE_LIMIT]}
        return visible

    def generate_map(self):
        """Задаёт seed мира; содержимое чанков строится по мере исследования."""
        requested = str(getattr(self, "requested_seed", "") or "").strip()
        if requested:
            self.map_seed = int(hashlib.sha256(requested.encode("utf-8")).hexdigest()[:12], 16)
        else:
            self.map_seed = random.SystemRandom().randint(1, 2 ** 48 - 1)
        self.chunk_cache = {}

    # ------------------------------------------------------------- состояние
    def reset(self):
        self.generate_map()
        self.px = 0.0
        self.py = 0.0
        self.lives = 3 + max(0, int(SETTINGS.get('hp_level', 1)) - 1)
        self.kills = 0
        self.time_alive = 0.0
        self.invuln = 0.0
        self.has_bat = False
        self.bat_dur = 0
        self.bat_pos = None
        self.bat_timer = 0.0
        self.enemies = []
        self.particles = []
        self.swing = 0.0
        self.attack_cd = 0.0
        self.face = 1
        self.walk_t = 0.0
        self.spawn_t = 1.5
        self.anim_t = 0.0
        self.hint = "Найди биту на карте — она светится!"
        self.hint_t = 5.0
        self.paused = False
        self.game_over = False
        self.dpad_touch = None
        self.dir_x = self.dir_y = 0
        self.cam_x = self.cam_y = None
        self.fps = 0.0
        self._fps_t = 0.0
        self._place_bat()
        for _ in range(4):
            self._spawn_enemy(min_dist=200)

    @property
    def score(self):
        return self.kills * 10 + int(self.time_alive)

    # ------------------------------------------------------------ управление
    def apply_settings(self):
        self.cs = float(SETTINGS['ctrl_scale'])
        self._layout_controls()
        self.redraw()

    def _on_size(self, *_):
        self._layout_controls()
        self.redraw()

    def _layout_controls(self):
        u = dp(54) * self.cs
        margin = dp(18)
        self.u = u
        self.dp_cx = self.x + margin + 1.5 * u
        self.dp_cy = self.y + margin + 1.5 * u

    def start(self):
        self.stop()
        fps = QUALITY_FPS.get(SETTINGS['quality'], 45)
        self._ev = Clock.schedule_interval(self.update, 1.0 / fps)

    def stop(self):
        if self._ev is not None:
            self._ev.cancel()
            self._ev = None

    def _set_dir_from_touch(self, touch):
        dx = touch.x - self.dp_cx
        dy = touch.y - self.dp_cy
        thr = self.u * 0.45
        self.dir_x = 1 if dx > thr else (-1 if dx < -thr else 0)
        self.dir_y = 1 if dy > thr else (-1 if dy < -thr else 0)

    def on_touch_down(self, touch):
        if self.paused or self.game_over:
            return False
        dx = touch.x - self.dp_cx
        dy = touch.y - self.dp_cy
        lim = self.u * 1.9
        if abs(dx) <= lim and abs(dy) <= lim and self.dpad_touch is None:
            self.dpad_touch = touch.uid
            touch.grab(self)
            self._set_dir_from_touch(touch)
            return True
        return False

    def on_touch_move(self, touch):
        if touch.grab_current is self and touch.uid == self.dpad_touch:
            self._set_dir_from_touch(touch)
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            if touch.uid == self.dpad_touch:
                self.dpad_touch = None
                self.dir_x = self.dir_y = 0
            touch.ungrab(self)
            return True
        return False

    def release_controls(self):
        self.dpad_touch = None
        self.dir_x = self.dir_y = 0
        self.keys.clear()

    # клавиатура (для проверки на ПК)
    def _key_down(self, win, key, scancode=None, codepoint=None, modifier=None, *a):
        if self._ev is None:
            return
        if key == 32:
            self.attack()
        k = self._norm_key(key)
        if k:
            self.keys.add(k)

    def _key_up(self, win, key, *a):
        self.keys.discard(self._norm_key(key))

    @staticmethod
    def _norm_key(key):
        return {276: 'l', 275: 'r', 273: 'u', 274: 'd',
                97: 'l', 100: 'r', 119: 'u', 115: 'd'}.get(key)

    # ---------------------------------------------------------------- логика
    def _place_bat(self):
        for _ in range(20):
            x = self.px + random.uniform(-260, 260)
            y = self.py + random.uniform(-260, 260)
            if math.hypot(x - self.px, y - self.py) > 150:
                break
        self.bat_pos = (x, y)

    def _spawn_enemy(self, min_dist=170):
        x = y = 0
        for _ in range(12):
            side = random.randint(0, 3)
            if side == 0:
                x, y = self.px + random.uniform(-260, 260), self.py - 260
            elif side == 1:
                x, y = self.px + random.uniform(-260, 260), self.py + 260
            elif side == 2:
                x, y = self.px - 260, self.py + random.uniform(-260, 260)
            else:
                x, y = self.px + 260, self.py + random.uniform(-260, 260)
            if math.hypot(x - self.px, y - self.py) > min_dist:
                break
        diff = DIFFICULTIES.get(SETTINGS.get('difficulty', 'Нормальная'),
                                DIFFICULTIES['Нормальная'])
        base = min(100.0, 52.0 + self.time_alive * 0.55)
        self.enemies.append({'x': x, 'y': y, 'r': ENEMY_R,
                             'sp': base * diff['speed'] * random.uniform(0.85, 1.15),
                             'hp': diff['hp'], 'ph': random.random() * 6.28})

    def _particles(self, x, y, color, n):
        q = SETTINGS['quality']
        if q == 'low':
            return
        if q == 'medium':
            n = max(3, n // 2)
        for _ in range(n):
            a = random.random() * 6.283
            sp_ = random.uniform(40, 120)
            self.particles.append({'x': x, 'y': y, 'vx': math.cos(a) * sp_,
                                   'vy': math.sin(a) * sp_, 'life': 0.45,
                                   'c': color})
        if len(self.particles) > 85:
            del self.particles[:len(self.particles) - 85]

    def attack(self):
        if (self._ev is None or self.paused or self.game_over
                or not self.has_bat or self.attack_cd > 0):
            return
        self.attack_cd = ATTACK_COOLDOWN
        self.swing = SWING_TIME
        Audio.play('swing')
        hit = []
        for e in self.enemies:
            d = math.hypot(e['x'] - self.px, e['y'] - self.py)
            if d < SWING_REACH + e['r'] * 0.5:
                hit.append((d, e))
        hit.sort(key=lambda t: t[0])
        damage = max(1, int(SETTINGS.get('damage_level', 1)))
        for _, e in hit:
            e['hp'] -= damage
            self._particles(e['x'], e['y'], (0.7, 1.0, 0.5), 4)
            if e['hp'] <= 0:
                if e in self.enemies:
                    self.enemies.remove(e)
                self.kills += 1
                self.bat_dur -= 1
                SETTINGS['coins'] = int(SETTINGS.get('coins', 0)) + 5
                save_settings()
                self._particles(e['x'], e['y'], (0.4, 1.0, 0.4), 10)
                if self.bat_dur <= 0:
                    break
        if hit:
            Audio.play('kill')
        if self.bat_dur <= 0 and self.has_bat:
            Audio.play('break')
            self.has_bat = False
            self.bat_pos = None
            self.bat_timer = 4.0
            self.hint = "Бита сломалась! Скоро появится новая."
            self.hint_t = 3.0

    def _hurt(self, enemy):
        self.lives -= 1
        self.invuln = 1.5
        if self.lives > 0:
            Audio.play('meow')
        self._particles(self.px, self.py, (1.0, 0.5, 0.3), 10)
        dx = self.px - enemy['x']
        dy = self.py - enemy['y']
        d = math.hypot(dx, dy) or 1.0
        self.px += dx / d * 30
        self.py += dy / d * 30
        for e in self.enemies:            # отталкиваем ближайших
            ex = e['x'] - self.px
            ey = e['y'] - self.py
            dd = math.hypot(ex, ey) or 1.0
            if dd < 80:
                e['x'] += ex / dd * 60
                e['y'] += ey / dd * 60
        if self.lives <= 0:
            self.game_over = True
            if self.score > SETTINGS['best']:
                SETTINGS['best'] = self.score
                save_settings()
            self.stop()
            Audio.stop_music()
            Audio.play('gameover')
            self.release_controls()
            self.redraw()
            if self.on_game_over:
                self.on_game_over()

    def update(self, dt):
        dt = max(0.0, min(float(dt), 0.04))
        self.anim_t += dt
        self._fps_t += dt
        if self._fps_t >= 0.5:
            self.fps = Clock.get_fps()
            self._fps_t = 0.0
        self.time_alive += dt
        if self.invuln > 0:
            self.invuln -= dt
        if self.swing > 0:
            self.swing -= dt
        if self.attack_cd > 0:
            self.attack_cd -= dt
        if self.hint_t > 0:
            self.hint_t -= dt

        # --- движение кошки
        dx, dy = self.dir_x, self.dir_y
        if 'l' in self.keys:
            dx -= 1
        if 'r' in self.keys:
            dx += 1
        if 'u' in self.keys:
            dy += 1
        if 'd' in self.keys:
            dy -= 1
        dx = max(-1, min(1, dx))
        dy = max(-1, min(1, dy))
        if dx or dy:
            ln = math.hypot(dx, dy)
            self.px += dx / ln * PLAYER_SPEED * dt
            self.py += dy / ln * PLAYER_SPEED * dt
            self.walk_t += dt
            if dx > 0:
                self.face = 1
            elif dx < 0:
                self.face = -1

        # --- бита
        if self.bat_pos is not None and not self.has_bat:
            if math.hypot(self.bat_pos[0] - self.px, self.bat_pos[1] - self.py) < 26:
                Audio.play('pickup')
                self.has_bat = True
                self.bat_dur = BAT_DURABILITY
                self.bat_pos = None
                self.hint = "Ты нашла биту! Жми «УДАР»."
                self.hint_t = 3.5
        elif self.bat_pos is None and not self.has_bat:
            self.bat_timer -= dt
            if self.bat_timer <= 0:
                self._place_bat()
                Audio.play('newbat')
                self.hint = "Появилась новая бита!"
                self.hint_t = 3.0

        # --- кругляши
        self.spawn_t -= dt
        diff = DIFFICULTIES.get(SETTINGS.get('difficulty', 'Нормальная'),
                                DIFFICULTIES['Нормальная'])
        max_e = min(diff['max'], 5 + int(self.time_alive / 12))
        if self.spawn_t <= 0:
            self.spawn_t = max(0.65, (2.2 - self.time_alive / 60.0) * diff['spawn'])
            if len(self.enemies) < max_e:
                self._spawn_enemy()
        for e in self.enemies:
            ex = self.px - e['x']
            ey = self.py - e['y']
            d = math.hypot(ex, ey) or 1.0
            e['x'] += ex / d * e['sp'] * dt
            e['y'] += ey / d * e['sp'] * dt
        if SETTINGS['quality'] != 'low':
            n = len(self.enemies)
            for i in range(n):
                a = self.enemies[i]
                for j in range(i + 1, n):
                    b = self.enemies[j]
                    ox = b['x'] - a['x']
                    oy = b['y'] - a['y']
                    dd = math.hypot(ox, oy)
                    mind = a['r'] + b['r']
                    if 0 < dd < mind:
                        push = (mind - dd) * 0.5
                        ox /= dd
                        oy /= dd
                        a['x'] -= ox * push
                        a['y'] -= oy * push
                        b['x'] += ox * push
                        b['y'] += oy * push

        # Удаляем противников, которые слишком далеко от камеры/игрока.
        # Это держит стоимость обновления постоянной при долгой игре.
        self.enemies = [e for e in self.enemies
                        if (e['x'] - self.px) ** 2 + (e['y'] - self.py) ** 2 < 900 ** 2]

        # --- столкновение с кругляшами
        if self.invuln <= 0 and not self.game_over:
            for e in self.enemies:
                if math.hypot(e['x'] - self.px, e['y'] - self.py) < PLAYER_R + e['r'] - 3:
                    self._hurt(e)
                    break

        # --- частицы
        for p in self.particles:
            p['x'] += p['vx'] * dt
            p['y'] += p['vy'] * dt
            p['life'] -= dt
        self.particles = [p for p in self.particles if p['life'] > 0]

        if not self.game_over:
            self.redraw(dt)

    # -------------------------------------------------------------- рисование
    def redraw(self, dt=0.0):
        W, H = self.size
        if W < 10 or H < 10:
            return
        q = SETTINGS['quality']
        s = min(W, H) / float(VIEW_MIN)
        vw, vh = W / s, H / s

        # камера (плавно следует за кошкой)
        tx = self.px - vw / 2.0
        ty = self.py - vh / 2.0
        if self.cam_x is None:
            self.cam_x, self.cam_y = tx, ty
        else:
            k = min(1.0, dt * 8.0) if dt else 1.0
            self.cam_x += (tx - self.cam_x) * k
            self.cam_y += (ty - self.cam_y) * k
        cam_x = self.cam_x
        cam_y = self.cam_y

        t = self.anim_t
        self.canvas.clear()
        with self.canvas:
            Color(0.06, 0.08, 0.11, 1)
            Rectangle(pos=self.pos, size=self.size)

            PushMatrix()
            Scale(s, s, 1)
            Translate(-cam_x + self.x / s, -cam_y + self.y / s)

            # Бесконечный мир: рисуем только чанки в области камеры.
            visible_chunks = self._visible_chunks(cam_x, cam_y, vw, vh)
            for ccx, ccy, chunk in visible_chunks:
                ox, oy = ccx * CHUNK_SIZE, ccy * CHUNK_SIZE
                Color(0.105, 0.245, 0.16, 1)
                Rectangle(pos=(ox, oy), size=(CHUNK_SIZE, CHUNK_SIZE))
                if q != 'low':
                    tile = 48
                    for ix in range(10):
                        for iy in range(10):
                            if (ix + iy) % 2 == 0:
                                Color(0.12, 0.275, 0.175, 1)
                                Rectangle(pos=(ox + ix * tile, oy + iy * tile),
                                          size=(tile, tile))
                for orient, road_pos, road_width in chunk['roads']:
                    if orient == 'v':
                        Color(0.34, 0.27, 0.19, 1)
                        Rectangle(pos=(road_pos - road_width / 2 - 3, oy),
                                  size=(road_width + 6, CHUNK_SIZE))
                        Color(0.52, 0.42, 0.29, 1)
                        Rectangle(pos=(road_pos - road_width / 2, oy),
                                  size=(road_width, CHUNK_SIZE))
                    else:
                        Color(0.34, 0.27, 0.19, 1)
                        Rectangle(pos=(ox, road_pos - road_width / 2 - 3),
                                  size=(CHUNK_SIZE, road_width + 6))
                        Color(0.52, 0.42, 0.29, 1)
                        Rectangle(pos=(ox, road_pos - road_width / 2),
                                  size=(CHUNK_SIZE, road_width))
                for cx, cy, radius in chunk['clearings']:
                    Color(0.15, 0.30, 0.17, 0.75)
                    Ellipse(pos=(cx - radius, cy - radius * 0.72),
                            size=(radius * 2, radius * 1.44))
                for dx_, dy_, kind in chunk['decor']:
                    if not (cam_x - 28 < dx_ < cam_x + vw + 28 and
                            cam_y - 28 < dy_ < cam_y + vh + 28):
                        continue
                    if kind == 0:
                        if q == 'high':
                            Color(0.015, 0.06, 0.025, 0.25)
                            Ellipse(pos=(dx_ - 15, dy_ - 13), size=(36, 14))
                        Color(0.30, 0.16, 0.075, 1)
                        Rectangle(pos=(dx_ - 3, dy_ - 13), size=(7, 20))
                        Color(0.035, 0.22, 0.09, 1)
                        Ellipse(pos=(dx_ - 17, dy_ - 1), size=(34, 27))
                        Color(0.07, 0.39, 0.13, 1)
                        Ellipse(pos=(dx_ - 14, dy_ + 5), size=(28, 25))
                    elif kind == 1:
                        Color(0.98, 0.78, 0.22, 1)
                        Ellipse(pos=(dx_ - 3, dy_ + 1), size=(6, 6))
                    else:
                        Color(0.035, 0.12, 0.06, 0.25)
                        Ellipse(pos=(dx_ - 7, dy_ - 5), size=(17, 8))
                        Color(0.16, 0.39, 0.19, 1)
                        Ellipse(pos=(dx_ - 7, dy_ - 1), size=(14, 10))
                if q != 'low':
                    for fx, fy, count in chunk['flowers']:
                        if cam_x - 20 < fx < cam_x + vw + 20 and cam_y - 20 < fy < cam_y + vh + 20:
                            for j in range(count):
                                ox2 = ((j * 7) % 17) - 8
                                oy2 = ((j * 11) % 15) - 7
                                Color(0.96, 0.78, 0.30, 0.9)
                                Ellipse(pos=(fx + ox2, fy + oy2), size=(3, 3))


            # бита на земле
            if self.bat_pos is not None and not self.has_bat:
                bx, by = self.bat_pos
                pulse = math.sin(t * 4.0)
                r = 24 + 3 * pulse
                Color(1.0, 0.9, 0.3, 0.22 + 0.10 * pulse)
                Ellipse(pos=(bx - r, by - r), size=(2 * r, 2 * r))
                Color(1, 1, 1, 1)
                Rectangle(texture=Assets.bat,
                          pos=(bx - 17, by - 17 + 3 * math.sin(t * 3.0)),
                          size=(34, 34))

            # Круглики: объёмное тело, блик, выразительные глаза и полоска HP
            for e in self.enemies:
                r = e['r'] * (1.0 + 0.07 * math.sin(t * 6.0 + e['ph']))
                x, y = e['x'], e['y']
                if q != 'low':
                    Color(0.015, 0.07, 0.025, 0.30)
                    Ellipse(pos=(x - r - 2, y - r - 7), size=(2 * r + 4, r * 0.9))
                Color(0.025, 0.24, 0.075, 1)
                Ellipse(pos=(x - r - 2.5, y - r - 2.5), size=(2 * r + 5, 2 * r + 5))
                Color(0.10, 0.62, 0.19, 1)
                Ellipse(pos=(x - r, y - r), size=(2 * r, 2 * r))
                if q != 'low':
                    Color(0.34, 0.91, 0.36, 1)
                    Ellipse(pos=(x - r * 0.68, y + r * 0.05), size=(r * 1.0, r * 0.78))
                    Color(0.65, 1.0, 0.62, 0.75)
                    Ellipse(pos=(x - r * 0.52, y + r * 0.42), size=(r * 0.38, r * 0.22))
                    lx = max(-1.0, min(1.0, (self.px - x) / 60.0)) * 1.5
                    ly = max(-1.0, min(1.0, (self.py - y) / 60.0)) * 1.5
                    Color(1, 1, 1, 1)
                    Ellipse(pos=(x - 7, y - 1), size=(6, 7))
                    Ellipse(pos=(x + 1, y - 1), size=(6, 7))
                    Color(0.015, 0.04, 0.02, 1)
                    Ellipse(pos=(x - 5 + lx, y + 1 + ly), size=(3, 4))
                    Ellipse(pos=(x + 3 + lx, y + 1 + ly), size=(3, 4))
                    Color(0.02, 0.12, 0.03, 1)
                    Line(points=[x - 4, y - 6, x, y - 8, x + 4, y - 6], width=1.1)
                if q == 'high' and e.get('hp', 1) > 1:
                    bar_w = 25
                    ratio = max(0.0, min(1.0, e['hp'] / float(DIFFICULTIES.get(
                        SETTINGS.get('difficulty', 'Нормальная'), DIFFICULTIES['Нормальная'])['hp'])))
                    Color(0.02, 0.05, 0.02, 0.75)
                    RoundedRectangle(pos=(x - bar_w / 2, y + r + 5),
                                     size=(bar_w, 4), radius=[2])
                    Color(0.95, 0.28, 0.22, 1)
                    RoundedRectangle(pos=(x - bar_w / 2 + 1, y + r + 6),
                                     size=(max(0.5, (bar_w - 2) * ratio), 2), radius=[1])

            # частицы
            for p in self.particles:
                Color(p['c'][0], p['c'][1], p['c'][2], min(1.0, p['life'] * 3))
                Rectangle(pos=(p['x'] - 1.5, p['y'] - 1.5), size=(3, 3))

            # кошка
            moving = bool(self.dir_x or self.dir_y or self.keys)
            bob = abs(math.sin(self.walk_t * 12.0)) * 2.5 if moving else 0.0
            blink_off = self.invuln > 0 and int(self.invuln * 12) % 2 == 0
            if q == 'high':
                Color(0, 0, 0, 0.3)
                Ellipse(pos=(self.px - 17, self.py - 20), size=(34, 10))
                Color(1.0, 0.75, 0.28, 0.10)
                Ellipse(pos=(self.px - 23, self.py - 17), size=(46, 42))
            if not blink_off:
                Color(1, 1, 1, 1)
                Rectangle(texture=Assets.cat_r if self.face >= 0 else Assets.cat_l,
                          pos=(self.px - 21, self.py - 19 + bob), size=(42, 42))

            # бита в руках / удар
            if self.has_bat:
                if self.swing > 0:
                    p = 1.0 - self.swing / SWING_TIME
                    ang = 100 - 170 * p                    # вправо: сверху вниз
                    if self.face < 0:
                        ang = 180 - ang
                    size = 46
                else:
                    ang = 70 if self.face >= 0 else 110
                    size = 30
                PushMatrix()
                Rotate(angle=ang - 45, origin=(self.px, self.py))
                Color(1, 1, 1, 1)
                Rectangle(texture=Assets.bat, pos=(self.px, self.py), size=(size, size))
                PopMatrix()
                if self.swing > 0:
                    Color(1, 1, 1, 0.25 * (self.swing / SWING_TIME))
                    Ellipse(pos=(self.px - SWING_REACH, self.py - SWING_REACH),
                            size=(SWING_REACH * 2, SWING_REACH * 2))

            PopMatrix()

            # ------------------------------------------------ интерфейс (экран)
            self._draw_hearts()
            if SETTINGS['show_minimap']:
                self._draw_minimap()
            self._draw_dpad()

    def _draw_hearts(self):
        # Число сердечек соответствует купленному уровню здоровья.
        hs = dp(3.0)
        w, h = 7 * hs, 6 * hs
        x = self.x + dp(112)
        y = self.top - dp(12) - h
        total = 3 + max(0, int(SETTINGS.get('hp_level', 1)) - 1)
        for i in range(total):
            Color(1, 1, 1, 1.0 if i < self.lives else 0.22)
            Rectangle(texture=Assets.heart,
                      pos=(x + i * (w + dp(3)), y), size=(w, h))

    def _draw_minimap(self):
        # Локальный радар: центр всегда соответствует коту, работает и в бесконечном мире.
        m = dp(86)
        x0 = self.right - m - dp(10)
        y0 = self.top - m - dp(10)
        radius = 260.0
        k = m / (radius * 2.0)
        Color(0.025, 0.045, 0.035, 0.86)
        RoundedRectangle(pos=(x0 - dp(3), y0 - dp(3)),
                         size=(m + dp(6), m + dp(6)), radius=[dp(7)])
        Color(0.18, 0.30, 0.20, 0.92)
        Rectangle(pos=(x0, y0), size=(m, m))
        Color(0.85, 0.94, 0.82, 0.85)
        Line(rectangle=(x0, y0, m, m), width=1.2)
        for e in self.enemies:
            rx = (e['x'] - self.px) * k
            ry = (e['y'] - self.py) * k
            if abs(rx) < m / 2 and abs(ry) < m / 2:
                Color(0.3, 1.0, 0.3, 1)
                Rectangle(pos=(x0 + m / 2 + rx - dp(1.5),
                               y0 + m / 2 + ry - dp(1.5)), size=(dp(3), dp(3)))
        if self.bat_pos is not None and not self.has_bat:
            bx = (self.bat_pos[0] - self.px) * k
            by = (self.bat_pos[1] - self.py) * k
            if abs(bx) < m / 2 and abs(by) < m / 2 and int(self.anim_t * 3) % 2 == 0:
                Color(1.0, 0.85, 0.2, 1)
                Rectangle(pos=(x0 + m / 2 + bx - dp(3),
                               y0 + m / 2 + by - dp(3)), size=(dp(6), dp(6)))
        Color(1.0, 0.6, 0.15, 1)
        Ellipse(pos=(x0 + m / 2 - dp(2.5), y0 + m / 2 - dp(2.5)),
               size=(dp(5), dp(5)))

    def _draw_dpad(self):
        u = self.u
        gap = u * 0.06
        buttons = [((0, 1), self.dir_y > 0), ((0, -1), self.dir_y < 0),
                   ((-1, 0), self.dir_x < 0), ((1, 0), self.dir_x > 0)]
        for (ax, ay), active in buttons:
            cx = self.dp_cx + ax * u
            cy = self.dp_cy + ay * u
            Color(1, 1, 1, 0.42 if active else 0.17)
            RoundedRectangle(pos=(cx - u / 2 + gap, cy - u / 2 + gap),
                             size=(u - 2 * gap, u - 2 * gap), radius=[dp(9)])
            Color(1, 1, 1, 0.9 if active else 0.65)
            px_, py_ = -ay, ax
            tip = (cx + ax * u * 0.24, cy + ay * u * 0.24)
            b1 = (cx - ax * u * 0.14 + px_ * u * 0.22, cy - ay * u * 0.14 + py_ * u * 0.22)
            b2 = (cx - ax * u * 0.14 - px_ * u * 0.22, cy - ay * u * 0.14 - py_ * u * 0.22)
            Triangle(points=[tip[0], tip[1], b1[0], b1[1], b2[0], b2[1]])
        Color(1, 1, 1, 0.12)
        Ellipse(pos=(self.dp_cx - u * 0.3, self.dp_cy - u * 0.3), size=(u * 0.6, u * 0.6))


# ----------------------------------------------------------------------------
#  Экраны
# ----------------------------------------------------------------------------
class MenuScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        set_bg(self, C_BG)
        root = BoxLayout(orientation='horizontal', padding=dp(24), spacing=dp(20))

        self.preview = CatPreview(size_hint=(0.4, 1))
        root.add_widget(self.preview)

        right = BoxLayout(orientation='vertical', spacing=dp(12), size_hint=(0.6, 1))
        right.add_widget(Label(text="КОШКА vs КРУГЛИКИ", font_size=sp(30), bold=True,
                               color=(1.0, 0.75, 0.35, 1), size_hint_y=None, height=dp(56)))
        self.best_lbl = Label(text="", font_size=sp(16), color=(0.8, 0.85, 0.9, 1),
                              size_hint_y=None, height=dp(24))
        right.add_widget(self.best_lbl)
        right.add_widget(Label(text="Сид карты (пусто = случайный мир)",
                               font_size=sp(13), size_hint_y=None, height=dp(22)))
        self.seed_input = TextInput(
            text=str(SETTINGS.get('map_seed', '')),
            hint_text="Например: KOT-2026",
            multiline=False, size_hint_y=None, height=dp(42),
            font_size=sp(16), padding=(dp(10), dp(8)))
        right.add_widget(self.seed_input)
        play = PButton(text="Играть")
        play.bind(on_release=lambda *_: App.get_running_app().start_game())
        shop = PButton(text="Магазин", background_color=(0.25, 0.58, 0.38, 1),
                       color=(1, 1, 1, 1))
        shop.bind(on_release=lambda *_: setattr(App.get_running_app().sm, 'current', 'shop'))
        sett = PButton(text="Настройки", background_color=C_BTN_DARK, color=(1, 1, 1, 1))
        sett.bind(on_release=lambda *_: App.get_running_app().open_settings('menu'))
        ex = PButton(text="Выйти", background_color=(0.75, 0.30, 0.30, 1), color=(1, 1, 1, 1))
        ex.bind(on_release=lambda *_: App.get_running_app().stop())
        for b in (play, shop, sett, ex):
            right.add_widget(b)
        root.add_widget(right)
        self.add_widget(root)

    def on_pre_enter(self, *a):
        self.preview.redraw()
        self.best_lbl.text = "Рекорд: %d" % SETTINGS['best']

    def on_enter(self, *a):
        Audio.play_music('menu')



class ShopScreen(Screen):
    """Магазин постоянных улучшений котика."""
    def __init__(self, **kw):
        super().__init__(**kw)
        set_bg(self, C_BG)
        root = BoxLayout(orientation='vertical', padding=dp(18), spacing=dp(10))
        root.add_widget(Label(text="Магазин улучшений", font_size=sp(27), bold=True,
                              color=(1.0, 0.75, 0.35, 1),
                              size_hint_y=None, height=dp(42)))
        self.coins_lbl = Label(text="", font_size=sp(19),
                               size_hint_y=None, height=dp(30))
        root.add_widget(self.coins_lbl)
        self.damage_lbl = Label(text="", font_size=sp(17),
                                size_hint_y=None, height=dp(28))
        root.add_widget(self.damage_lbl)
        self.damage_btn = PButton(text="Улучшить урон")
        self.damage_btn.bind(on_release=self.buy_damage)
        root.add_widget(self.damage_btn)
        self.hp_lbl = Label(text="", font_size=sp(17),
                            size_hint_y=None, height=dp(28))
        root.add_widget(self.hp_lbl)
        self.hp_btn = PButton(text="Улучшить здоровье")
        self.hp_btn.bind(on_release=self.buy_hp)
        root.add_widget(self.hp_btn)
        back = PButton(text="Назад", background_color=C_BTN_DARK, color=(1, 1, 1, 1))
        back.bind(on_release=lambda *_: setattr(self.manager, 'current', 'menu'))
        root.add_widget(back)
        self.add_widget(root)

    def on_pre_enter(self, *_):
        self.refresh()

    def refresh(self):
        coins = int(SETTINGS.get('coins', 0))
        dl = max(1, min(10, int(SETTINGS.get('damage_level', 1))))
        hl = max(1, min(10, int(SETTINGS.get('hp_level', 1))))
        self.coins_lbl.text = "Монеты: %d" % coins
        self.damage_lbl.text = "Урон биты: уровень %d/10" % dl
        self.hp_lbl.text = "Здоровье: уровень %d/10" % hl
        if dl >= 10:
            self.damage_btn.text = "Урон максимальный"
            self.damage_btn.disabled = True
        else:
            price = DAMAGE_PRICES[dl - 1]
            self.damage_btn.text = "Улучшить урон — %d монет" % price
            self.damage_btn.disabled = coins < price
        if hl >= 10:
            self.hp_btn.text = "Здоровье максимальное"
            self.hp_btn.disabled = True
        else:
            price = HP_PRICES[hl - 1]
            self.hp_btn.text = "Улучшить здоровье — %d монет" % price
            self.hp_btn.disabled = coins < price

    def buy_damage(self, *_):
        level = int(SETTINGS.get('damage_level', 1))
        if level < 10:
            price = DAMAGE_PRICES[level - 1]
            if SETTINGS.get('coins', 0) >= price:
                SETTINGS['coins'] -= price
                SETTINGS['damage_level'] = level + 1
                save_settings()
        self.refresh()

    def buy_hp(self, *_):
        level = int(SETTINGS.get('hp_level', 1))
        if level < 10:
            price = HP_PRICES[level - 1]
            if SETTINGS.get('coins', 0) >= price:
                SETTINGS['coins'] -= price
                SETTINGS['hp_level'] = level + 1
                save_settings()
        self.refresh()


class SettingsScreen(Screen):
    return_to = 'menu'

    def __init__(self, **kw):
        super().__init__(**kw)
        set_bg(self, C_BG)
        root = BoxLayout(orientation='vertical', padding=dp(16), spacing=dp(8))
        root.add_widget(Label(text="Настройки", font_size=sp(26), bold=True,
                              color=(1.0, 0.75, 0.35, 1), size_hint_y=None, height=dp(40)))

        sv = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=1, spacing=dp(10), size_hint_y=None, padding=(0, dp(4)))
        grid.bind(minimum_height=grid.setter('height'))

        # --- качество графики
        grid.add_widget(Label(text="Качество графики", font_size=sp(17), size_hint_y=None,
                              height=dp(26), halign='left'))
        row = BoxLayout(spacing=dp(8), size_hint_y=None, height=dp(46))
        self.q_buttons = {}
        for key in ('low', 'medium', 'high'):
            b = PToggle(text=QUALITY_NAMES[key], group='quality', allow_no_selection=False)
            b.bind(on_release=lambda w, k=key: self._set_quality(k))
            self.q_buttons[key] = b
            row.add_widget(b)
        grid.add_widget(row)
        grid.add_widget(Label(text="Низкое — быстрее, Высокое — тени, декор и частицы",
                              font_size=sp(13), color=(0.7, 0.75, 0.8, 1),
                              size_hint_y=None, height=dp(20)))

        grid.add_widget(Label(text="Сложность игры", font_size=sp(17),
                              size_hint_y=None, height=dp(28)))
        self.diff_row = BoxLayout(spacing=dp(8), size_hint_y=None, height=dp(46))
        self.diff_buttons = {}
        for diff_name in ('Лёгкая', 'Нормальная', 'Сложная', 'Кошмар'):
            db = PToggle(text=diff_name, group='difficulty', allow_no_selection=False)
            db.bind(on_release=lambda w, name=diff_name: self._set_difficulty(name))
            self.diff_buttons[diff_name] = db
            self.diff_row.add_widget(db)
        grid.add_widget(self.diff_row)

        # --- размер кнопок
        self.scale_lbl = Label(text="", font_size=sp(17), size_hint_y=None, height=dp(26))
        grid.add_widget(self.scale_lbl)
        self.slider = Slider(min=0.7, max=1.5, step=0.05, value=SETTINGS['ctrl_scale'],
                             size_hint_y=None, height=dp(40))
        self.slider.bind(value=self._set_scale)
        grid.add_widget(self.slider)

        # --- громкость
        self.sfx_lbl = Label(text="", font_size=sp(17), size_hint_y=None, height=dp(26))
        grid.add_widget(self.sfx_lbl)
        self.sfx_slider = Slider(min=0, max=1, step=0.05, value=SETTINGS['sfx_vol'],
                                 size_hint_y=None, height=dp(40))
        self.sfx_slider.bind(value=self._set_sfx)
        self.sfx_slider.bind(on_touch_up=self._sfx_feedback)
        grid.add_widget(self.sfx_slider)
        self.music_lbl = Label(text="", font_size=sp(17), size_hint_y=None, height=dp(26))
        grid.add_widget(self.music_lbl)
        self.music_slider = Slider(min=0, max=1, step=0.05, value=SETTINGS['music_vol'],
                                   size_hint_y=None, height=dp(40))
        self.music_slider.bind(value=self._set_music)
        grid.add_widget(self.music_slider)

        # --- переключатели
        self.fps_btn = PToggle(size_hint_y=None, height=dp(46))
        self.fps_btn.bind(on_release=self._toggle_fps)
        grid.add_widget(self.fps_btn)
        self.map_btn = PToggle(size_hint_y=None, height=dp(46))
        self.map_btn.bind(on_release=self._toggle_map)
        grid.add_widget(self.map_btn)

        reset = PButton(text="Сбросить рекорд", background_color=C_BTN_DARK, color=(1, 1, 1, 1),
                        size_hint_y=None, height=dp(46), font_size=sp(17))
        reset.bind(on_release=self._reset_best)
        grid.add_widget(reset)

        sv.add_widget(grid)
        root.add_widget(sv)

        back = PButton(text="Назад", size_hint_y=None, height=dp(52))
        back.bind(on_release=lambda *_: App.get_running_app().close_settings())
        root.add_widget(back)
        self.add_widget(root)

    def on_pre_enter(self, *a):
        self.q_buttons[SETTINGS['quality']].state = 'down'
        self.diff_buttons.get(SETTINGS.get('difficulty', 'Нормальная'),
                              self.diff_buttons['Нормальная']).state = 'down'
        self.slider.value = SETTINGS['ctrl_scale']
        self.sfx_slider.value = SETTINGS['sfx_vol']
        self.music_slider.value = SETTINGS['music_vol']
        self._refresh()

    def _refresh(self):
        self.sfx_lbl.text = "Громкость звуков: %d%%" % int(round(SETTINGS['sfx_vol'] * 100))
        self.music_lbl.text = "Громкость музыки: %d%%" % int(round(SETTINGS['music_vol'] * 100))
        self.scale_lbl.text = "Размер кнопок управления: %d%%" % int(round(SETTINGS['ctrl_scale'] * 100))
        self.fps_btn.text = "Показывать FPS: " + ("Вкл" if SETTINGS['show_fps'] else "Выкл")
        self.fps_btn.state = 'down' if SETTINGS['show_fps'] else 'normal'
        self.map_btn.text = "Миникарта: " + ("Вкл" if SETTINGS['show_minimap'] else "Выкл")
        self.map_btn.state = 'down' if SETTINGS['show_minimap'] else 'normal'

    def _set_quality(self, key):
        SETTINGS['quality'] = key
        save_settings()

    def _set_difficulty(self, name):
        SETTINGS['difficulty'] = name
        save_settings()

    def _set_scale(self, _w, value):
        SETTINGS['ctrl_scale'] = round(float(value), 2)
        save_settings()
        self.scale_lbl.text = "Размер кнопок управления: %d%%" % int(round(value * 100))

    def _set_sfx(self, _w, value):
        SETTINGS['sfx_vol'] = round(float(value), 2)
        save_settings()
        self.sfx_lbl.text = "Громкость звуков: %d%%" % int(round(value * 100))

    def _set_music(self, _w, value):
        SETTINGS['music_vol'] = round(float(value), 2)
        save_settings()
        Audio.apply_volume()
        self.music_lbl.text = "Громкость музыки: %d%%" % int(round(value * 100))

    def _sfx_feedback(self, widget, touch):
        if touch.grab_current is widget:      # отпустили ползунок — звук для проверки
            Audio.play('pickup')

    def _toggle_fps(self, *_):
        SETTINGS['show_fps'] = not SETTINGS['show_fps']
        save_settings()
        self._refresh()

    def _toggle_map(self, *_):
        SETTINGS['show_minimap'] = not SETTINGS['show_minimap']
        save_settings()
        self._refresh()

    def _reset_best(self, *_):
        SETTINGS['best'] = 0
        save_settings()


class GameScreen(Screen):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.overlay = None
        self.game = GameWidget(on_game_over=self.show_game_over)
        root = FloatLayout()
        root.add_widget(self.game)

        # кнопка «Стоп» (слева вверху)
        self.stop_btn = PButton(text="Стоп", size_hint=(None, None), size=(dp(90), dp(46)),
                                pos_hint={'x': 0.01, 'top': 0.985}, font_size=sp(18),
                                background_color=(0.85, 0.35, 0.35, 1), color=(1, 1, 1, 1))
        self.stop_btn.bind(on_release=lambda *_: self.pause_game())

        # кнопка «Удар»
        self.atk_btn = PButton(text="УДАР", click=False, size_hint=(None, None), size=(dp(92), dp(92)),
                               pos_hint={'right': 0.97, 'y': 0.07}, font_size=sp(22))
        self.atk_btn.bind(on_press=lambda *_: self.game.attack())

        self.score_lbl = Label(text="", font_size=sp(20), bold=True, size_hint=(None, None),
                               size=(dp(200), dp(30)), pos_hint={'center_x': 0.5, 'top': 0.985})
        self.hint_lbl = Label(text="", font_size=sp(16), color=(1.0, 0.9, 0.5, 1),
                              size_hint=(None, None), size=(dp(420), dp(28)),
                              pos_hint={'center_x': 0.5, 'top': 0.90})
        self.fps_lbl = Label(text="", font_size=sp(13), color=(0.8, 1, 0.8, 1),
                             size_hint=(None, None), size=(dp(90), dp(20)),
                             pos_hint={'center_x': 0.5, 'y': 0.01})
        for w in (self.stop_btn, self.atk_btn, self.score_lbl, self.hint_lbl, self.fps_lbl):
            root.add_widget(w)
        self.add_widget(root)
        self._hud_ev = None

    # --- жизненный цикл
    def new_game(self):
        self.hide_overlay()
        Audio.duck(False)
        self.game.reset()

    def on_pre_enter(self, *a):
        self.game.apply_settings()
        s = SETTINGS['ctrl_scale']
        self.atk_btn.size = (dp(92) * s, dp(92) * s)

    def on_enter(self, *a):
        self._hud_ev = Clock.schedule_interval(self.update_hud, 0.1)
        if self.game.game_over:
            self.show_game_over()
        elif self.game.paused:
            Audio.play_music('game')
            Audio.duck(True)
            self.show_pause()
        else:
            Audio.play_music('game')
            self.game.start()

    def on_leave(self, *a):
        self.game.stop()
        if self._hud_ev:
            self._hud_ev.cancel()
            self._hud_ev = None

    def update_hud(self, *_):
        g = self.game
        bat = "   Бита: %d/%d" % (g.bat_dur, BAT_DURABILITY) if g.has_bat else ""
        self.score_lbl.text = "Счёт: %d   Монеты: %d%s" % (
            g.score, int(SETTINGS.get('coins', 0)), bat)
        self.atk_btn.opacity = 1.0 if g.has_bat else 0.35
        if g.hint_t > 0:
            self.hint_lbl.text = g.hint
        elif not g.has_bat and g.bat_pos is not None:
            self.hint_lbl.text = "Найди биту (жёлтая точка на миникарте)"
        else:
            self.hint_lbl.text = ""
        self.fps_lbl.text = ("FPS: %d" % g.fps) if SETTINGS['show_fps'] else ""

    # --- меню паузы
    def _panel(self, title, height):
        ov = Overlay()
        box = BoxLayout(orientation='vertical', spacing=dp(10), size_hint=(None, None),
                        size=(dp(340), height), pos_hint={'center_x': 0.5, 'center_y': 0.5})
        box.add_widget(Label(text=title, font_size=sp(28), bold=True,
                             color=(1.0, 0.75, 0.35, 1), size_hint_y=None, height=dp(44)))
        ov.add_widget(box)
        return ov, box

    def show_pause(self):
        if self.overlay is not None:
            return
        ov, box = self._panel("Пауза", dp(290))
        b1 = PButton(text="Продолжить")
        b1.bind(on_release=lambda *_: self.resume())
        b2 = PButton(text="Настройки", background_color=C_BTN_DARK, color=(1, 1, 1, 1))
        b2.bind(on_release=lambda *_: App.get_running_app().open_settings('game'))
        b3 = PButton(text="Вернуться в главное меню", background_color=(0.75, 0.30, 0.30, 1),
                     color=(1, 1, 1, 1), font_size=sp(17))
        b3.bind(on_release=lambda *_: self.to_menu())
        for b in (b1, b2, b3):
            box.add_widget(b)
        self.overlay = ov
        self.add_widget(ov)

    def show_game_over(self):
        if self.overlay is not None:
            return
        ov, box = self._panel("Игра окончена", dp(290))
        box.add_widget(Label(text="Счёт: %d    Рекорд: %d" % (self.game.score, SETTINGS['best']),
                             font_size=sp(18), size_hint_y=None, height=dp(30)))
        b1 = PButton(text="Играть снова")
        b1.bind(on_release=lambda *_: self.restart())
        b2 = PButton(text="Главное меню", background_color=C_BTN_DARK, color=(1, 1, 1, 1))
        b2.bind(on_release=lambda *_: self.to_menu())
        box.add_widget(b1)
        box.add_widget(b2)
        self.overlay = ov
        self.add_widget(ov)

    def hide_overlay(self):
        if self.overlay is not None:
            self.remove_widget(self.overlay)
            self.overlay = None

    def pause_game(self):
        if self.game.game_over or self.game.paused:
            return
        self.game.paused = True
        self.game.stop()
        self.game.release_controls()
        Audio.duck(True)
        Audio.play('pause')
        self.show_pause()

    def resume(self):
        self.hide_overlay()
        Audio.duck(False)
        self.game.paused = False
        self.game.start()

    def restart(self):
        self.new_game()
        Audio.play('start')
        Audio.play_music('game')
        self.game.start()

    def to_menu(self):
        self.hide_overlay()
        self.game.stop()
        self.game.paused = False
        Audio.duck(False)
        App.get_running_app().sm.current = 'menu'


# ----------------------------------------------------------------------------
#  Приложение
# ----------------------------------------------------------------------------
class CatGameApp(App):
    title = "Кошка vs Круглики"

    def build(self):
        load_settings(self.user_data_dir)
        Audio.init(self.user_data_dir)
        Assets.load()
        Window.clearcolor = C_BG
        self.sm = ScreenManager(transition=FadeTransition(duration=0.15))
        self.menu = MenuScreen(name='menu')
        self.settings_screen = SettingsScreen(name='settings')
        self.shop_screen = ShopScreen(name='shop')
        self.game_screen = GameScreen(name='game')
        for s in (self.menu, self.shop_screen, self.settings_screen, self.game_screen):
            self.sm.add_widget(s)
        self.sm.current = 'menu'
        Window.bind(on_keyboard=self.on_keyboard)
        return self.sm

    def on_start(self):
        """Принудительно горизонтальная ориентация на Android."""
        if platform == 'android':
            try:
                from jnius import autoclass
                activity = autoclass('org.kivy.android.PythonActivity').mActivity
                info = autoclass('android.content.pm.ActivityInfo')
                activity.setRequestedOrientation(info.SCREEN_ORIENTATION_SENSOR_LANDSCAPE)
            except Exception:
                pass

    def start_game(self):
        seed_text = str(self.menu.seed_input.text or '').strip()
        SETTINGS['map_seed'] = seed_text
        self.game_screen.game.requested_seed = seed_text
        save_settings()
        Audio.play('start')
        self.game_screen.new_game()
        self.sm.current = 'game'

    def open_settings(self, came_from):
        self.settings_screen.return_to = came_from
        self.sm.current = 'settings'

    def close_settings(self):
        self.sm.current = self.settings_screen.return_to

    def on_keyboard(self, window, key, *args):
        """Кнопка «Назад» на Android (и Esc на ПК)."""
        if key == 27:
            cur = self.sm.current
            if cur == 'game':
                gs = self.game_screen
                if gs.game.paused:
                    gs.resume()
                else:
                    gs.pause_game()
            elif cur == 'settings':
                self.close_settings()
            return True
        return False

    def on_pause(self):
        if self.sm.current == 'game':
            self.game_screen.pause_game()
        Audio.suspend()
        return True

    def on_resume(self):
        Audio.resume()

    def on_stop(self):
        try:
            if hasattr(self, 'game_screen'):
                self.game_screen.game.stop()
            Audio.stop_music()
        except Exception:
            pass


if __name__ == '__main__':
    CatGameApp().run()
