#!/usr/bin/env python3
"""Draw a 960x672 black/white/red badge from Home Assistant states."""

import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 672
BLACK, WHITE, RED = (0, 0, 0), (255, 255, 255), (255, 0, 0)

HA_URL = "http://127.0.0.1:8123"
TOKEN_PATH = Path("/config/scripts/ben-badge-automation.token")
FONT_DIR = Path("/config/scripts/fonts")
OUT = Path("/config/www/badge.png")
CONDITIONS = {
    "clear-night": "Clear night",
    "cloudy": "Cloudy",
    "exceptional": "Exceptional",
    "fog": "Fog",
    "hail": "Hail",
    "lightning": "Lightning",
    "lightning-rainy": "Thunderstorm",
    "partlycloudy": "Partly cloudy",
    "pouring": "Pouring",
    "rainy": "Rain",
    "snowy": "Snow",
    "snowy-rainy": "Snow and rain",
    "sunny": "Sunny",
    "windy": "Windy",
    "windy-variant": "Windy",
}
LED_PATH = Path("/config/www/badge-leds.json")
LED_COUNT = 8
HISTORY_HOURS = 24
SPEED_SENSORS = (
    ("DOWN", "sensor.speedtest_download"),
    ("UP", "sensor.speedtest_upload"),
    ("PING", "sensor.speedtest_ping"),
)
WEATHER_HISTORY = (
    ("temperature", "weather.temperature"),
    ("humidity", "weather.humidity"),
    ("cloud_coverage", "weather.cloud_coverage"),
)
BLANK = {"", "unknown", "unavailable", "none"}


def font(name, size):
    return ImageFont.truetype(str(FONT_DIR / name), size)


def text(img, xy, s, fnt, fill):
    bbox = fnt.getbbox(s)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if tw <= 0 or th <= 0:
        return
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).text((-bbox[0], -bbox[1]), s, font=fnt, fill=255)
    mask = mask.point(lambda p: 255 if p >= 160 else 0)
    img.paste(Image.new("RGB", (tw, th), fill), (int(xy[0]), int(xy[1])), mask)


def text_width(s, fnt):
    box = fnt.getbbox(s)
    return box[2] - box[0]


def text_mid(img, cx, top, s, fnt, fill):
    text(img, (cx - text_width(s, fnt) / 2, top), s, fnt, fill)


def whole(value):
    if value is None:
        return None
    return str(int(round(float(value))))


def condition_name(code):
    key = (code or "").lower()
    if key in CONDITIONS:
        return CONDITIONS[key]
    return (code or "Unknown").replace("-", " ").title()


def local_dt(iso):
    return datetime.fromisoformat(iso).astimezone()


def day_name(iso, today):
    day = local_dt(iso).date()
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    return local_dt(iso).strftime("%a")


def clock_hm(iso):
    return local_dt(iso).strftime("%H:%M")


def draw_weather_icon(img, x, y, size, condition):
    d = ImageDraw.Draw(img)
    c = (condition or "unknown").lower()
    s = float(size)
    stroke = max(2, int(round(s / 28)))
    cx, cy = x + s / 2, y + s / 2

    def ell(box, **kwargs):
        d.ellipse(tuple(int(round(v)) for v in box), **kwargs)

    def line(a, b, fill, width):
        d.line(
            (int(round(a[0])), int(round(a[1])), int(round(b[0])), int(round(b[1]))),
            fill=fill,
            width=width,
        )

    def sun(scx, scy, r):
        ell((scx - r, scy - r, scx + r, scy + r), outline=BLACK, width=stroke)
        inner = r * 0.45
        ell((scx - inner, scy - inner, scx + inner, scy + inner), fill=RED)
        for i in range(8):
            angle = i * math.pi / 4
            line(
                (scx + (r + s * 0.04) * math.cos(angle), scy + (r + s * 0.04) * math.sin(angle)),
                (scx + (r + s * 0.14) * math.cos(angle), scy + (r + s * 0.14) * math.sin(angle)),
                RED,
                stroke,
            )

    def cloud(scale, shift_x=0, shift_y=0):
        ox, oy = cx + shift_x, cy + shift_y
        blobs = ((-0.26, 0.08, 0.22), (0.0, -0.10, 0.30), (0.26, 0.07, 0.20))
        for dx, dy, radius in blobs:
            rr = radius * scale
            ell((ox + dx * scale - rr, oy + dy * scale - rr, ox + dx * scale + rr, oy + dy * scale + rr), fill=BLACK)
        d.rectangle(
            (int(ox - 0.40 * scale), int(oy + 0.02 * scale), int(ox + 0.40 * scale), int(oy + 0.20 * scale)),
            fill=BLACK,
        )
        for dx, dy, radius in blobs:
            rr = radius * scale * 0.62
            ell((ox + dx * scale - rr, oy + dy * scale - rr, ox + dx * scale + rr, oy + dy * scale + rr), fill=WHITE)
        d.rectangle(
            (int(ox - 0.32 * scale), int(oy + 0.06 * scale), int(ox + 0.32 * scale), int(oy + 0.16 * scale)),
            fill=WHITE,
        )

    if c == "sunny":
        sun(cx, cy, s * 0.20)
    elif c == "clear-night":
        r = s * 0.22
        ell((cx - r, cy - r, cx + r, cy + r), fill=BLACK)
        ell((cx - r * 0.15, cy - r * 1.15, cx + r * 1.35, cy + r * 0.45), fill=WHITE)
    elif c in ("cloudy", "partlycloudy"):
        if c == "partlycloudy":
            sun(x + s * 0.70, y + s * 0.28, s * 0.11)
        cloud(s * 0.72, shift_x=-s * 0.08, shift_y=s * 0.12)
    elif c in ("rainy", "pouring", "snowy", "snowy-rainy", "hail", "lightning", "lightning-rainy"):
        cloud(s * 0.70, shift_y=-s * 0.10)
        if "lightning" in c:
            top = cy + s * 0.04
            d.polygon(
                [
                    (int(cx - s * 0.02), int(top)),
                    (int(cx + s * 0.10), int(top)),
                    (int(cx - s * 0.01), int(top + s * 0.14)),
                    (int(cx + s * 0.12), int(top + s * 0.14)),
                    (int(cx - s * 0.10), int(top + s * 0.36)),
                    (int(cx - s * 0.01), int(top + s * 0.18)),
                    (int(cx - s * 0.14), int(top + s * 0.18)),
                ],
                fill=RED,
            )
        elif "snowy" in c:
            for dx in (-0.22, 0.0, 0.22):
                radius = max(2, int(s * 0.035))
                d.regular_polygon((int(cx + dx * s), int(cy + s * 0.28), radius), 4, rotation=0, outline=BLACK, width=stroke)
        elif c == "hail":
            for dx in (-0.20, 0.0, 0.20):
                radius = max(2, int(s * 0.04))
                sx, sy = cx + dx * s, cy + s * 0.28
                ell((sx - radius, sy - radius, sx + radius, sy + radius), outline=BLACK, width=stroke)
        else:
            count = 6 if c == "pouring" else 4
            for i in range(count):
                rx = cx - s * 0.24 + i * (s * 0.48 / (count - 1))
                line((rx, cy + s * 0.18), (rx - s * 0.05, cy + s * 0.38), BLACK, stroke)
    elif c == "fog":
        for i in range(4):
            yy = cy - s * 0.18 + i * s * 0.12
            inset = s * 0.08 if i % 2 else 0
            line((x + s * 0.12 + inset, yy), (x + s * 0.88 - inset, yy), BLACK, stroke + 1)
    elif c in ("windy", "windy-variant"):
        for i, frac in enumerate((-0.16, 0.0, 0.16)):
            yy = cy + frac * s
            d.arc(
                (int(x + s * 0.12), int(yy - s * 0.08), int(x + s * 0.88), int(yy + s * 0.16)),
                200,
                340,
                fill=RED if i == 1 else BLACK,
                width=stroke,
            )
    else:
        ell((x + s * 0.16, y + s * 0.16, x + s * 0.84, y + s * 0.84), outline=RED, width=stroke)
        line((cx, y + s * 0.30), (cx, cy + s * 0.04), RED, stroke)
        radius = max(2, int(s * 0.045))
        ell((cx - radius, cy + s * 0.16, cx + radius, cy + s * 0.16 + 2 * radius), fill=RED)


def draw_moon(img, x, y, size, phase):
    """Moon phase for sensor.space_moon_phase. Waxing phases are lit on the right."""
    s = int(round(size))
    if s < 12:
        return
    key = (phase or "").strip().lower().replace("-", "_").replace(" ", "_")
    ox, oy = int(round(x)), int(round(y))
    stroke = max(2, int(round(s / 28)))
    face = Image.new("RGB", (s, s), WHITE)
    mask = Image.new("L", (s, s), 0)
    fd = ImageDraw.Draw(face)
    pad = stroke / 2
    box = (pad, pad, s - 1 - pad, s - 1 - pad)
    ibox = tuple(int(round(v)) for v in box)
    ImageDraw.Draw(mask).ellipse(ibox, fill=255)
    left, top, right, bottom = ibox
    cx = (left + right) / 2
    cy = (top + bottom) / 2
    r = (right - left) / 2
    steps = 96

    def limb(side):
        pts = []
        for i in range(steps + 1):
            t = i / steps
            ang = (-math.pi / 2 + math.pi * t) if side == "right" else (-math.pi / 2 - math.pi * t)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        return pts

    def terminator(bulge, rx):
        # Bottom to top. bulge "right" puts the curve on the right of center.
        pts = []
        sign = 1.0 if bulge == "right" else -1.0
        for i in range(steps, -1, -1):
            ang = -math.pi / 2 + math.pi * (i / steps)
            pts.append((cx + sign * rx * math.cos(ang), cy + r * math.sin(ang)))
        return pts

    def poly(points, fill):
        fd.polygon([(int(round(px)), int(round(py))) for px, py in points], fill=fill)

    def edge(points):
        fd.line([(int(round(px)), int(round(py))) for px, py in points], fill=BLACK, width=stroke)

    crescent_rx = r * 0.60
    if key == "new_moon":
        fd.ellipse(ibox, fill=BLACK)
    elif key == "full_moon":
        fd.ellipse(ibox, fill=WHITE)
    elif key in ("waxing_crescent", "waning_crescent"):
        side = "right" if key == "waxing_crescent" else "left"
        fd.ellipse(ibox, fill=BLACK)
        poly(limb(side) + terminator(side, crescent_rx), WHITE)
        edge(terminator(side, crescent_rx))
    elif key in ("first_quarter", "last_quarter"):
        side = "right" if key == "first_quarter" else "left"
        fd.ellipse(ibox, fill=BLACK)
        poly(limb(side), WHITE)
        edge([(cx, cy - r), (cx, cy + r)])
    elif key in ("waxing_gibbous", "waning_gibbous"):
        side = "left" if key == "waxing_gibbous" else "right"
        fd.ellipse(ibox, fill=WHITE)
        poly(limb(side) + terminator(side, crescent_rx), BLACK)
        edge(terminator(side, crescent_rx))
    else:
        dot = max(3, int(round(r * 0.16)))
        fd.ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=RED)

    img.paste(face, (ox, oy), mask)
    ImageDraw.Draw(img).ellipse(
        (ox + ibox[0], oy + ibox[1], ox + ibox[2], oy + ibox[3]),
        outline=BLACK,
        width=stroke,
    )


def draw_horizon_sun(img, x, y, size):
    d = ImageDraw.Draw(img)
    s = float(size)
    cx = x + s / 2
    horizon = y + s * 0.70
    r = s * 0.22
    cy = horizon - r * 0.15
    stroke = max(2, int(round(s / 16)))
    for angle in (-math.pi / 2 - 0.55, -math.pi / 2, -math.pi / 2 + 0.55):
        d.line(
            (
                int(cx + (r + s * 0.06) * math.cos(angle)),
                int(cy + (r + s * 0.06) * math.sin(angle)),
                int(cx + (r + s * 0.20) * math.cos(angle)),
                int(cy + (r + s * 0.20) * math.sin(angle)),
            ),
            fill=RED,
            width=stroke,
        )
    d.ellipse((int(cx - r), int(cy - r), int(cx + r), int(cy + r)), fill=RED)
    d.rectangle((int(x), int(horizon) + 1, int(x + s), int(y + s)), fill=WHITE)
    d.line((int(x), int(horizon), int(x + s), int(horizon)), fill=BLACK, width=stroke)


def load_states(token):
    req = urllib.request.Request(
        f"{HA_URL}/api/states",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.load(resp)
    return {item["entity_id"]: item for item in data}


def load_forecast(token):
    body = json.dumps({"entity_id": "weather.home", "type": "daily"}).encode()
    req = urllib.request.Request(
        f"{HA_URL}/api/services/weather/get_forecasts?return_response",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.load(resp)
    block = (payload.get("service_response") or {}).get("weather.home") or {}
    return list(block.get("forecast") or [])


def fit_text(s, fnt, max_w):
    s = "" if s is None else str(s)
    if text_width(s, fnt) <= max_w:
        return s
    ell = "…"
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if text_width(s[:mid].rstrip() + ell, fnt) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return (s[:lo].rstrip() + ell) if lo else ell


def countdown(target, now):
    seconds = int((target - now).total_seconds())
    if seconds < 0:
        return "launched"
    minutes = seconds // 60
    hours = seconds // 3600
    days = hours // 24
    if days >= 2:
        return f"in {days}d {hours % 24}h"
    if hours >= 1:
        return f"in {hours}h {minutes % 60}m"
    if minutes >= 1:
        return f"in {minutes}m"
    return "now"


def load_speed_history(token, hours=HISTORY_HOURS):
    start = datetime.now().astimezone() - timedelta(hours=hours)
    stamp = urllib.parse.quote(start.isoformat(), safe="")
    ids = urllib.parse.quote(",".join(eid for _, eid in SPEED_SENSORS), safe="")
    req = urllib.request.Request(
        f"{HA_URL}/api/history/period/{stamp}?filter_entity_id={ids}&no_attributes",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.load(resp)
    out = {eid: [] for _, eid in SPEED_SENSORS}
    for series in payload or []:
        if not series:
            continue
        eid = series[0].get("entity_id")
        if eid not in out:
            continue
        points = []
        for item in series:
            raw = item.get("state")
            when = item.get("last_changed") or item.get("last_updated")
            if raw is None or str(raw).lower() in BLANK:
                continue
            try:
                points.append((local_dt(when), float(raw)))
            except (TypeError, ValueError):
                continue
        points.sort(key=lambda point: point[0])
        out[eid] = points
    return out


def load_weather_history(token, hours=HISTORY_HOURS):
    """Temperature, humidity, and cloud cover are attributes of weather.home."""
    start = datetime.now().astimezone() - timedelta(hours=hours)
    stamp = urllib.parse.quote(start.isoformat(), safe="")
    eid = urllib.parse.quote("weather.home", safe="")
    req = urllib.request.Request(
        f"{HA_URL}/api/history/period/{stamp}?filter_entity_id={eid}&significant_changes_only=0",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.load(resp)
    out = {key: [] for _, key in WEATHER_HISTORY}
    for series in payload or []:
        for item in series or []:
            if item.get("entity_id") not in (None, "weather.home"):
                continue
            attrs = item.get("attributes") or {}
            when = item.get("last_changed") or item.get("last_updated")
            try:
                dt = local_dt(when)
            except (TypeError, ValueError):
                continue
            for attr, key in WEATHER_HISTORY:
                raw = attrs.get(attr)
                if raw is None or str(raw).lower() in BLANK:
                    continue
                try:
                    out[key].append((dt, float(raw)))
                except (TypeError, ValueError):
                    continue
    for points in out.values():
        points.sort(key=lambda point: point[0])
    return out


def draw_sparkline(img, x, y, w, h, points, now, hours):
    if w < 12 or h < 12 or len(points) < 2:
        return False
    t1 = now
    t0 = now - timedelta(hours=hours)
    span = (t1 - t0).total_seconds()
    if span <= 0:
        return False
    clipped = []
    prior = None
    for dt, value in points:
        if dt < t0:
            prior = (t0, value)
            continue
        if dt > t1:
            continue
        if prior is not None:
            clipped.append(prior)
            prior = None
        clipped.append((dt, value))
    if len(clipped) < 2:
        return False
    lo = min(value for _, value in clipped)
    hi = max(value for _, value in clipped)
    if hi == lo:
        lo -= 1
        hi += 1
    radius = 3
    d = ImageDraw.Draw(img)
    coords = []
    for dt, value in clipped:
        px = x + radius + (dt - t0).total_seconds() / span * (w - 1 - 2 * radius)
        py = y + radius + (h - 1 - 2 * radius) * (1 - (value - lo) / (hi - lo))
        coords.append((int(round(px)), int(round(py))))
    d.line(coords, fill=BLACK, width=2)
    lx, ly = coords[-1]
    d.ellipse((lx - radius, ly - radius, lx + radius, ly + radius), fill=RED)
    return True


def draw_speedtest(img, x, y, width, states, history, now):
    f_kicker = font("DejaVuSans-Bold.ttf", 18)
    f_server = font("DejaVuSans.ttf", 18)
    f_value = font("DejaVuSans-Bold.ttf", 32)
    f_unit = font("DejaVuSans.ttf", 16)
    history = history or {}

    text(img, (x, y), "SPEEDTEST", f_kicker, RED)
    server = ""
    for _, eid in SPEED_SENSORS:
        name = ((states.get(eid) or {}).get("attributes") or {}).get("server_name")
        if name:
            server = str(name)
            break
    label_w = text_width("SPEEDTEST", f_kicker)
    if server:
        text(
            img,
            (x + label_w + 12, y),
            fit_text(server, f_server, max(20, width - label_w - 12)),
            f_server,
            BLACK,
        )

    col_w = width / 3
    label_y = y + 22
    value_y = y + 40
    unit_y = y + 70
    spark_y = y + 88
    spark_h = 20
    drew_spark = False
    for i, (label, eid) in enumerate(SPEED_SENSORS):
        cx = x + col_w * i + col_w / 2
        text_mid(img, cx, label_y, label, f_kicker, RED)
        item = states.get(eid) or {}
        raw = str(item.get("state") or "")
        unit = str((item.get("attributes") or {}).get("unit_of_measurement") or "")
        shown = "—"
        if raw.lower() not in BLANK:
            try:
                shown = whole(raw) or "—"
            except (TypeError, ValueError):
                shown = "—"
        text_mid(img, cx, value_y, shown, f_value, BLACK)
        if unit and shown != "—":
            text_mid(img, cx, unit_y, unit, f_unit, BLACK)
        if draw_sparkline(
            img,
            x + col_w * i + 4,
            spark_y,
            col_w - 8,
            spark_h,
            history.get(eid) or [],
            now,
            HISTORY_HOURS,
        ):
            drew_spark = True
    return spark_y + spark_h if drew_spark else unit_y + 16


def launch_clock(iso, today):
    dt = local_dt(iso)
    hm = dt.strftime("%H:%M")
    if dt.date() == today:
        return f"Today {hm}", dt
    if dt.date() == today + timedelta(days=1):
        return f"Tomorrow {hm}", dt
    return dt.strftime("%a %-d %H:%M"), dt


def draw(states, forecast, error=None, forecast_error=None, history=None):
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    f_weekday = font("DejaVuSans-Bold.ttf", 76)
    f_month = font("DejaVuSans.ttf", 36)
    f_date = font("DejaVuSans.ttf", 28)
    f_cond = font("DejaVuSans-Bold.ttf", 32)
    f_kicker = font("DejaVuSans-Bold.ttf", 18)
    f_stat = font("DejaVuSans-Bold.ttf", 48)
    f_sun = font("DejaVuSans.ttf", 28)
    f_day = font("DejaVuSans-Bold.ttf", 26)
    f_high = font("DejaVuSans-Bold.ttf", 36)
    f_low = font("DejaVuSans.ttf", 24)
    f_note = font("DejaVuSans.ttf", 18)
    f_updated = font("DejaVuSans.ttf", 16)
    f_pad = font("DejaVuSans.ttf", 22)
    f_count = font("DejaVuSans-Bold.ttf", 22)

    d.rectangle((0, 0, W, 10), fill=RED)

    now = datetime.now().astimezone()
    text(img, (40, 22), now.strftime("%A"), f_weekday, BLACK)
    text(img, (40, 104), now.strftime("%B %-d"), f_month, BLACK)
    updated = now.strftime("Updated %H:%M")
    text(img, (W - 36 - text_width(updated, f_updated), 14), updated, f_updated, BLACK)

    weather = states.get("weather.home") or {}
    attrs = weather.get("attributes") or {}
    condition = weather.get("state", "unknown")
    if not error:
        text(img, (40, 148), condition_name(condition), f_cond, RED)
        icon = 150
        icon_x = W - 36 - icon
        icon_y = 32
        draw_weather_icon(img, icon_x, icon_y, icon, condition)
        moon = 118
        draw_moon(
            img,
            icon_x - 16 - moon,
            icon_y + (icon - moon) / 2,
            moon,
            (states.get("sensor.space_moon_phase") or {}).get("state"),
        )

    d.rectangle((40, 190, W - 40, 194), fill=RED)

    if error:
        text(img, (40, 210), error, f_date, RED)
        return img

    uv = attrs.get("uv_index")
    history = history or {}
    stats = [
        ("OUTSIDE", f"{whole(attrs.get('temperature')) or '—'}°F", True, "weather.temperature"),
        ("HUMIDITY", f"{whole(attrs.get('humidity')) or '—'}%", False, "weather.humidity"),
        ("CLOUDS", f"{whole(attrs.get('cloud_coverage')) or '—'}%", False, "weather.cloud_coverage"),
        ("UV", whole(uv) or "—", uv is not None and float(uv) >= 6, None),
    ]
    show_weather_sparks = any(len(history.get(key) or []) >= 2 for _, _, _, key in stats if key)
    if show_weather_sparks:
        label_y, value_y, spark_y, spark_h, sun_y = 206, 228, 272, 20, 300
    else:
        label_y, value_y, spark_y, spark_h, sun_y = 212, 238, 0, 0, 289
    col_w = (W - 80) / 4
    for i, (label, value, accent, key) in enumerate(stats):
        cx = 40 + col_w * i + col_w / 2
        text_mid(img, cx, label_y, label, f_kicker, RED)
        text_mid(img, cx, value_y, value, f_stat, RED if accent else BLACK)
        if show_weather_sparks and key:
            draw_sparkline(
                img,
                40 + col_w * i + 8,
                spark_y,
                col_w - 16,
                spark_h,
                history.get(key) or [],
                now,
                HISTORY_HOURS,
            )

    sun = (states.get("sun.sun") or {}).get("attributes") or {}
    rise, sets = sun.get("next_rising"), sun.get("next_setting")
    if rise or sets:
        if rise:
            draw_horizon_sun(img, 40, sun_y, 42)
            text(img, (94, sun_y + 6), f"Sunrise  {clock_hm(rise)}", f_sun, BLACK)
        if sets:
            draw_horizon_sun(img, 520, sun_y, 42)
            text(img, (574, sun_y + 6), f"Sunset  {clock_hm(sets)}", f_sun, BLACK)
    
    row_y = sun_y + 54
    launch_x = 40
    launch_w = 460
    text(img, (launch_x, row_y), "NEXT LAUNCH", f_kicker, RED)
    launch = states.get("sensor.next_launch_next_launch") or {}
    launch_at = states.get("sensor.next_launch_launch_time") or {}
    name = str(launch.get("state") or "")
    pad = str((launch.get("attributes") or {}).get("pad") or "")
    when_raw = str(launch_at.get("state") or "")
    f_launch = font("DejaVuSansCondensed-Bold.ttf", 26)
    f_meta = font("DejaVuSansCondensed.ttf", 20)
    name_y = row_y + 20

    if name.lower() in BLANK:
        text(img, (launch_x, name_y), "No launch scheduled", f_pad, BLACK)
        launch_bottom = name_y + 24
    else:
        text(img, (launch_x, name_y), fit_text(name, f_launch, launch_w), f_launch, BLACK)
        launch_bottom = name_y + 30
        meta_y = name_y + 32
        if pad:
            text(img, (launch_x, meta_y), fit_text(pad, f_meta, launch_w), f_meta, BLACK)
            launch_bottom = meta_y + 22
            when_y = meta_y + 28
        else:
            when_y = meta_y
        when_label, count = "", ""
        if when_raw.lower() not in BLANK:
            try:
                when_label, when_dt = launch_clock(when_raw, now.date())
                count = countdown(when_dt, now)
            except ValueError:
                when_label = ""
        count_w = text_width(count, f_count) + 14 if count else 0
        cursor = launch_x
        if when_label:
            when_shown = fit_text(when_label, f_meta, max(20, launch_w - count_w))
            text(img, (cursor, when_y), when_shown, f_meta, BLACK)
            cursor += text_width(when_shown, f_meta) + 14
        if count and cursor < launch_x + launch_w - 20:
            text(img, (cursor, when_y), fit_text(count, f_count, launch_x + launch_w - cursor), f_count, RED)
        if when_label or count:
            launch_bottom = max(launch_bottom, when_y + 20)

    speed_x = 520
    speed_bottom = draw_speedtest(
        img, speed_x, row_y, W - 40 - speed_x, states, history, now
    )
    row_bottom = max(launch_bottom, speed_bottom)
    forecast_y = row_bottom + (8 if show_weather_sparks else 12)
    text(img, (40, forecast_y), "FORECAST", f_kicker, RED)

    days = list(forecast)[:4]
    card_y = forecast_y + (20 if show_weather_sparks else 24)
    if forecast_error:
        text(img, (40, card_y), f"Forecast unavailable: {forecast_error}", f_note, BLACK)
        return img
    if not days:
        text(img, (40, card_y), "No daily forecast", f_note, BLACK)
        return img

    gap = 18
    margin = 40
    card_w = (W - margin * 2 - gap * (len(days) - 1)) / len(days)
    card_h = min(192, H - (12 if show_weather_sparks else 16) - card_y)
    if card_h >= 190:
        icon, icon_off, label_off, high_off, low_off, rain_off = 52, 16, 74, 106, 142, 168
    else:
        icon, icon_off, label_off, high_off, low_off, rain_off = 46, 12, 64, 92, 124, 148
    today = now.date()
    for i, day in enumerate(days):
        x = margin + i * (card_w + gap)
        d.rectangle((int(x), card_y, int(x + card_w) - 1, card_y + card_h), outline=BLACK, width=2)
        d.rectangle((int(x) + 2, card_y + 2, int(x + card_w) - 3, card_y + 8), fill=RED)
        draw_weather_icon(img, int(x + (card_w - icon) / 2), card_y + icon_off, icon, day.get("condition"))
        cx = x + card_w / 2
        label = day_name(day["datetime"], today) if day.get("datetime") else "—"
        text_mid(img, cx, card_y + label_off, label, f_day, BLACK)
        text_mid(img, cx, card_y + high_off, f"{whole(day.get('temperature')) or '—'}°", f_high, RED)
        text_mid(img, cx, card_y + low_off, f"{whole(day.get('templow')) or '—'}°", f_low, BLACK)
        prob = day.get("precipitation_probability")
        if prob is not None and float(prob) >= 30 and rain_off + 16 <= card_h - 4:
            text_mid(img, cx, card_y + rain_off, f"{whole(prob)}% rain", f_note, RED)
    
    return img

def save(img):
    pal = Image.new("P", (1, 1))
    pal.putpalette([*BLACK, *WHITE, *RED] + [0, 0, 0] * 253)
    out = img.quantize(palette=pal, dither=Image.Dither.NONE)
    tmp = OUT.with_suffix(".tmp.png")
    out.save(tmp, optimize=True)
    os.replace(tmp, OUT)

def clamp_led(rgb):
    return [max(0, min(8, int(v))) for v in rgb]


def build_leds(states):
    off = [0, 0, 0]
    leds = [off[:] for _ in range(LED_COUNT)]

    sun = states.get("sun.sun") or {}
    if sun.get("state") != "above_horizon":
        return leds

    attrs = sun.get("attributes") or {}
    rise, sets = attrs.get("next_rising"), attrs.get("next_setting")
    if not rise or not sets:
        return leds

    # While the sun is up, next_setting is today and next_rising is tomorrow.
    sunrise = local_dt(rise) - timedelta(days=1)
    sunset = local_dt(sets)
    span = (sunset - sunrise).total_seconds()
    if span <= 0:
        return leds

    pos = (datetime.now().astimezone() - sunrise).total_seconds() / span
    index = min(LED_COUNT - 1, max(0, int(pos * LED_COUNT)))

    uv = (states.get("weather.home") or {}).get("attributes", {}).get("uv_index")
    if uv is not None and float(uv) >= 6:
        leds[index] = clamp_led((8, 0, 0))
    else:
        leds[index] = clamp_led((4, 2, 0))
    return leds


def save_leds(rows):
    tmp = LED_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows))
    os.replace(tmp, LED_PATH)

def main():
    token = TOKEN_PATH.read_text().strip()
    try:
        states = load_states(token)
    except Exception as exc:
        save_leds([[1, 0, 0]] * LED_COUNT)
        save(draw({}, [], error=f"badge render failed: {exc}"))
        raise
    save_leds(build_leds(states))
    forecast_error = None
    try:
        forecast = load_forecast(token)
    except Exception as exc:
        forecast = []
        forecast_error = str(exc)
    history = {}
    try:
        history = load_speed_history(token)
    except Exception:
        history = {}
    try:
        history.update(load_weather_history(token))
    except Exception:
        pass
    save(draw(states, forecast, forecast_error=forecast_error, history=history))

if __name__ == "__main__":
    main()