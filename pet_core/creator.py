"""鲸鲸创作工坊：表情包/动态贴纸、小漫画、鲸鲸电台（可选 MP3）与直播挂件素材。

全部基于鲸鲸自己的 3D 帧序列和当天日记生成，不调用生图/视频大模型、不耗积分、不训练。
产物在 runtime/creator/ 下，通过聊天服务的 /creator/... 和 /api/creator/* 访问。
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageFilter

log = logging.getLogger("whale_pet.creator")

DEFAULT_CREATOR: dict[str, Any] = {"enabled": True, "radioVoice": "zh-CN-XiaoyiNeural", "generateAudio": True, "fontRegular": "msyh.ttc", "fontBold": "msyhbd.ttc"}

STICKER_THEMES: list[dict[str, str]] = [
    {"id": "wave_hello", "track": "wave_hello", "caption": "在呢在呢～", "bg": "#EAF4FB", "accent": "#245B7A"},
    {"id": "happy", "track": "happy", "caption": "好耶！", "bg": "#FFF3E4", "accent": "#C0693F"},
    {"id": "giggle", "track": "giggle", "caption": "嘿嘿嘿", "bg": "#FFF0F5", "accent": "#B2547A"},
    {"id": "love", "track": "love", "caption": "最喜欢主人啦", "bg": "#FFEFF3", "accent": "#C14E6A"},
    {"id": "proud", "track": "proud", "caption": "快夸夸我！", "bg": "#EAF7F1", "accent": "#2A7A63"},
    {"id": "yawn", "track": "yawn", "caption": "困困…", "bg": "#EEF0FA", "accent": "#4D5A9A"},
    {"id": "sleepy", "track": "sleepy", "caption": "晚安啦～", "bg": "#E9EEF8", "accent": "#3D5687"},
    {"id": "surprised", "track": "surprised", "caption": "诶？！", "bg": "#FFF6E0", "accent": "#A7771A"},
    {"id": "celebrate", "track": "celebrate", "caption": "太棒啦！", "bg": "#FFF1E8", "accent": "#C0612F"},
    {"id": "dance_spin", "track": "dance_spin", "caption": "开心转圈圈～", "bg": "#F0F5FF", "accent": "#3C6EA5"},
    {"id": "nod_yes", "track": "nod_yes", "caption": "好呀好呀", "bg": "#EEF8F5", "accent": "#2C7C6B"},
    {"id": "angry", "track": "angry", "caption": "哼，不理你了！", "bg": "#FFEEEE", "accent": "#A94444"},
]

COMIC_FALLBACK = [
    ("早安，新的一天", "鲸鲸伸了个懒腰，悄悄拉开今天的小窗帘。"),
    ("陪伴在屏幕边", "主人忙忙碌碌的时候，我就安安静静坐在旁边。"),
    ("一起做的小事", "哪怕只是发个呆、听一听声音，也是很珍贵的碎片。"),
    ("晚安啦", "把今天收进日记本，明天也要继续陪着你。"),
]


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _font(base_dir: Path, name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = [base_dir / "runtime" / "fonts" / name, Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name, Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")]
    for c in cands:
        try:
            if c.exists():
                return ImageFont.truetype(str(c), size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for ch in str(text):
        if ch == "\n":
            if cur:
                lines.append(cur)
                cur = ""
            continue
        test = cur + ch
        try:
            w = draw.textlength(test, font=font)
        except Exception:
            w = len(test) * 20
        if w > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines or [""]


def _resolve_track_frames(base_dir: Path) -> dict[str, dict[str, Any]]:
    manifest = _read_json(base_dir / "assets" / "manifest.json", {}) or {}
    tracks = manifest.get("tracks") or []
    if isinstance(tracks, dict):
        tracks = list(tracks.values())
    out: dict[str, dict[str, Any]] = {}
    for t in tracks:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        tid = str(t["id"])
        cat = str(t.get("category") or "")
        pattern = str(t.get("framePattern") or "assets/{category}/{id}/{id}_{index:02d}.png")
        frames = []
        # 用实际目录找帧，避免 manifest 的帧数或命名差异
        d = base_dir / "assets" / cat / tid
        if d.exists():
            frames = sorted(d.glob("*.png"))
        if not frames:
            count = int(t.get("frames") or 0)
            for i in range(count):
                p = base_dir / pattern.format(category=cat, id=tid, index=i)
                if p.exists():
                    frames.append(p)
        if frames:
            out[tid] = {"id": tid, "category": cat, "frames": frames, "count": len(frames)}
    return out


class CreatorService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *, diary: Any | None = None, clock: Any | None = None,
                 assets_root: Path | str | None = None, out_dir: Path | str | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.assets_root = Path(assets_root).resolve() if assets_root else self.base_dir
        self.runtime = self.base_dir / "runtime"
        self.dir = Path(out_dir).resolve() if out_dir else (self.runtime / "creator")
        self.stickers_dir = self.dir / "stickers"
        self.comics_dir = self.dir / "comics"
        self.radio_dir = self.dir / "radio"
        for d in (self.dir, self.stickers_dir, self.comics_dir, self.radio_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        if config is None:
            config = _read_json(self.runtime / "config.json", {}) or {}
        ccfg = config.get("creator") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_CREATOR)
        if isinstance(ccfg, dict):
            self.cfg.update(ccfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.diary = diary
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._stats = {"stickers": 0, "comics": 0, "radio": 0, "radioAudio": 0, "stickerPacks": 0}
        self._items: list[dict[str, Any]] = []
        self._tracks = _resolve_track_frames(self.assets_root)
        self._load_state()

    def _load_state(self) -> None:
        data = _read_json(self.state_path, {}) or {}
        if isinstance(data, dict):
            st = data.get("stats") if isinstance(data.get("stats"), dict) else {}
            for k in list(self._stats):
                try:
                    self._stats[k] = int(st.get(k, self._stats[k]) or 0)
                except Exception:
                    pass
            self._items = [x for x in (data.get("items") or []) if isinstance(x, dict)][-80:]

    def _persist(self) -> None:
        with self._lock:
            data = {"ok": True, "updatedAt": self._clock(), "stats": dict(self._stats), "items": self._items[-80:]}
        try:
            _write_json_atomic(self.state_path, data)
        except Exception:
            log.debug("persist creator state failed", exc_info=True)

    def _pick_frame(self, track_id: str, ratio: float = 0.45) -> Path | None:
        t = self._tracks.get(track_id)
        if not t or not t["frames"]:
            return None
        idx = max(0, min(len(t["frames"]) - 1, int(len(t["frames"]) * ratio)))
        return t["frames"][idx]

    # --------------------------------------------------------------- stickers
    def _render_sticker(self, theme: dict[str, str]) -> tuple[str, dict[str, Any]]:
        track_id = theme["track"]
        if track_id not in self._tracks:
            track_id = "idle_breathe" if "idle_breathe" in self._tracks else next(iter(self._tracks))
        frame_path = self._pick_frame(track_id, 0.45)
        if frame_path is None:
            raise RuntimeError("没有找到鲸鲸动画帧")
        size = 512
        bg = theme.get("bg", "#EAF4FB")
        accent = theme.get("accent", "#245B7A")
        caption = theme.get("caption", "鲸鲸")
        # static PNG sticker with rounded square
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=92, fill=bg)
        # soft decorative bubbles
        draw.ellipse((330, 34, 470, 174), fill="#FFFFFF", outline=None)
        canvas.paste(Image.new("RGBA", (0, 0)), (0, 0)) if False else None
        overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse((330, 34, 470, 174), fill=(255, 255, 255, 120))
        od.ellipse((40, 60, 120, 140), fill=(255, 255, 255, 90))
        od.ellipse((410, 210, 470, 270), fill=(255, 255, 255, 100))
        canvas = Image.alpha_composite(canvas, overlay)
        draw = ImageDraw.Draw(canvas)
        try:
            with Image.open(frame_path) as im:
                sprite = im.convert("RGBA")
                # 裁掉透明边并放大到合适区域
                bbox = sprite.getbbox()
                if bbox:
                    sprite = sprite.crop(bbox)
                max_w, max_h = 370, 350
                scale = min(max_w / sprite.width, max_h / sprite.height)
                nw, nh = max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))
                sprite = sprite.resize((nw, nh), Image.Resampling.LANCZOS)
                px, py = (size - nw) // 2, 62 + (max_h - nh) // 2
                # drop shadow
                sh = Image.new("RGBA", sprite.size, (30, 60, 90, 0))
                sh.putalpha(sprite.getchannel("A").point(lambda a: int(a * 0.18)))
                canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)), (px, py + 10))
                canvas.alpha_composite(sprite, (px, py))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"表情包素材读取失败：{exc}") from exc
        draw = ImageDraw.Draw(canvas)
        # caption pill
        font = _font(self.base_dir, str(self.cfg.get("fontBold") or "msyhbd.ttc"), 40)
        max_text_w = size - 110
        lines = _wrap_text(draw, caption, font, max_text_w)
        while len(lines) > 2 and getattr(font, "size", 40) > 26:
            font = _font(self.base_dir, str(self.cfg.get("fontBold") or "msyhbd.ttc"), int(getattr(font, "size", 40)) - 4)
            lines = _wrap_text(draw, caption, font, max_text_w)
        lines = lines[:2]
        line_h = 50
        pill_h = line_h * len(lines) + 26
        pill_y = size - 30 - pill_h
        draw.rounded_rectangle((34, pill_y, size - 34, size - 24), radius=min(44, pill_h // 2), fill=accent)
        ty = pill_y + 12
        for line in lines:
            try:
                tw = draw.textlength(line, font=font)
            except Exception:
                tw = len(line) * 36
            draw.text(((size - tw) / 2, ty), line, font=font, fill="#FFFDF8")
            ty += line_h
        slug = re.sub(r"[^a-z0-9_]+", "_", theme["id"].lower()).strip("_") or "sticker"
        png_path = self.stickers_dir / f"whale_{slug}.png"
        canvas.save(png_path, "PNG")
        # animated GIF if track has enough frames
        gif_path = None
        frames = (self._tracks.get(track_id) or {}).get("frames") or []
        if len(frames) >= 6:
            try:
                picks = [frames[min(len(frames) - 1, int(i * (len(frames) - 1) / 15))] for i in range(16)]
                anim_frames = []
                for fp in picks:
                    im = canvas.copy()
                    # replace sprite region? simpler: rebuild from base with frame; cache base sticker parts? acceptable for 12 themes x16 frames
                    anim_frames.append(None)
                # Build base template once (bg + bubbles + caption) then paste each sprite
                template = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                tdraw = ImageDraw.Draw(template)
                tdraw.rounded_rectangle((8, 8, size - 8, size - 8), radius=92, fill=bg)
                overlay2 = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                od2 = ImageDraw.Draw(overlay2)
                od2.ellipse((330, 34, 470, 174), fill=(255, 255, 255, 120))
                od2.ellipse((40, 60, 120, 140), fill=(255, 255, 255, 90))
                od2.ellipse((410, 210, 470, 270), fill=(255, 255, 255, 100))
                template = Image.alpha_composite(template, overlay2)
                tdraw = ImageDraw.Draw(template)
                # caption
                tdraw.rounded_rectangle((34, pill_y, size - 34, size - 24), radius=min(44, pill_h // 2), fill=accent)
                ty = pill_y + 12
                for line in lines:
                    try:
                        tw = tdraw.textlength(line, font=font)
                    except Exception:
                        tw = len(line) * 36
                    tdraw.text(((size - tw) / 2, ty), line, font=font, fill="#FFFDF8")
                    ty += line_h
                out_frames = []
                for fp in picks:
                    fr = template.copy()
                    try:
                        with Image.open(fp) as im:
                            sp = im.convert("RGBA")
                            bbox = sp.getbbox()
                            if bbox:
                                sp = sp.crop(bbox)
                            sc = min(max_w / sp.width, max_h / sp.height)
                            sp = sp.resize((max(1, int(sp.width * sc)), max(1, int(sp.height * sc))), Image.Resampling.LANCZOS)
                            ppx, ppy = (size - sp.width) // 2, 62 + (max_h - sp.height) // 2
                            fr.alpha_composite(sp, (ppx, ppy))
                    except Exception:
                        continue
                    out_frames.append(fr.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS).quantize(colors=128, method=Image.Quantize.MEDIANCUT))
                if len(out_frames) >= 4:
                    gif_path = self.stickers_dir / f"whale_{slug}.gif"
                    out_frames[0].save(gif_path, save_all=True, append_images=out_frames[1:], duration=90, loop=0, optimize=True, disposal=2)
            except Exception:
                log.debug("gif sticker render failed", exc_info=True)
                gif_path = None
        meta = {"id": f"sticker-{slug}", "kind": "sticker", "theme": theme.get("id"), "track": track_id, "caption": caption, "title": caption, "png": f"stickers/{png_path.name}", "gif": f"stickers/{gif_path.name}" if gif_path else None, "createdAt": self._clock()}
        return f"runtime/creator/stickers/{png_path.name}", meta

    def generate_stickers(self, theme_ids: list[str] | None = None) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "error": "creator_disabled"}
        if not self._tracks:
            return {"ok": False, "error": "no_animation_frames", "message": "没有找到鲸鲸动画帧，检查 assets/manifest.json 与 assets/ 目录。"}
        themes = STICKER_THEMES
        if theme_ids:
            wanted = {str(x).strip().lower() for x in theme_ids}
            themes = [t for t in STICKER_THEMES if t["id"].lower() in wanted] or STICKER_THEMES
        results: list[dict[str, Any]] = []
        with self._lock:
            for th in themes:
                try:
                    _, meta = self._render_sticker(th)
                    results.append(meta)
                    if not any(it.get("id") == meta["id"] for it in self._items):
                        self._items.append(meta)
                    self._stats["stickers"] = int(self._stats.get("stickers", 0)) + 1
                except Exception as exc:  # noqa: BLE001
                    log.debug("sticker generate failed: %s", exc)
                    results.append({"ok": False, "theme": th.get("id"), "error": str(exc)})
            self._items = self._items[-80:]
            self._stats["stickerPacks"] = int(self._stats.get("stickerPacks", 0)) + 1
        self._persist()
        ok_items = [r for r in results if r.get("png")]
        return {"ok": bool(ok_items), "pack": {"id": f"pack-{int(self._clock())}", "count": len(ok_items), "stickers": ok_items}, "createdAt": self._clock()}

    # ------------------------------------------------------------------ comic
    def _comic_panels(self, entry: dict[str, Any] | None) -> list[tuple[str, str, str]]:
        """返回 (track, title, caption) 四格。"""
        tracks = ["happy", "working_type", "giggle", "sleepy"]
        if not entry:
            return [(tracks[i], COMIC_FALLBACK[i][0], COMIC_FALLBACK[i][1]) for i in range(4)]
        stats = entry.get("stats") or {}
        title = str(entry.get("title") or "鲸鲸的一天")
        highlights = [str(x) for x in (entry.get("highlights") or [])]
        panels: list[tuple[str, str, str]] = []
        weekday = str(entry.get("weekday") or "")
        if not weekday:
            try:
                y, mo, d = [int(x) for x in str(entry.get("date") or "").split("-")]
                weekday = "星期" + "一二三四五六日"[time.localtime(time.mktime((y, mo, d, 12, 0, 0, 0, 0, -1))).tm_wday]
            except Exception:
                weekday = ""
        date_txt = str(entry.get("date") or "")
        p1 = ("happy", "今天开机啦", f"{date_txt}" + (f"，{weekday}" if weekday else "") + f"。{title}，从鲸鲸睁开眼开始～")
        panels.append(p1)
        # panel 2 from highlight / screen
        if len(highlights) >= 1:
            panels.append(("working_type", "同桌的小发现", highlights[0][:90]))
        elif stats.get("chatTurns"):
            panels.append(("giggle", "和主人聊天", f"今天和主人聊了 {stats.get('chatTurns')} 次，每一句我都好好听着呢。"))
        else:
            panels.append(("stretch", "安静陪着", "主人忙的时候，我就在屏幕边安安静静陪着。"))
        # panel 3 from together / tasks / highlights[1]
        if len(highlights) >= 2:
            panels.append(("celebrate", "一起完成的事", highlights[1][:90]))
        elif stats.get("tasksFinished"):
            panels.append(("celebrate", "值班成功", f"今天帮主人盯完了 {stats.get('tasksFinished')} 个后台任务，一个都没漏掉！"))
        elif stats.get("exercise") or stats.get("draw") or stats.get("quiz"):
            panels.append(("dance_spin", "一起玩的时间", "和主人一起动一动、玩游戏，今天的小鱼干格外香～"))
        else:
            panels.append(("proud", "小小骄傲", "今天也有好好记住主人的话，鲸鲸又长大一点点。"))
        # panel 4 closing
        ending = {"元气满满": "今天超开心！明天也要和主人一起加油～", "温暖安心": "有主人在就很安心，晚安啦～", "安安静静": "安安静静的一天也很珍贵，晚安～", "有点想你": "今天没怎么见到主人，明天要多陪陪我哦～"}.get(str(entry.get("mood")), "把今天收进日记本，晚安啦～")
        panels.append(("sleepy", "晚安日记", ending))
        return panels[:4]

    def generate_comic(self, date: str | None = None) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "error": "creator_disabled"}
        if not self._tracks:
            return {"ok": False, "error": "no_animation_frames"}
        entry = None
        if self.diary is not None:
            try:
                entry = self.diary.get_entry(date)
                if entry is None:
                    entry = self.diary.write_daily(date, auto=True).get("entry")
            except Exception:
                entry = None
        date_key = (entry or {}).get("date") or time.strftime("%Y-%m-%d")
        panels = self._comic_panels(entry)
        W, H = 900, 1408
        paper = "#F6F1E7"
        ink = "#1D2B3A"
        sea = "#245B7A"
        accent = "#E07A5F"
        img = Image.new("RGB", (W, H), paper)
        draw = ImageDraw.Draw(img)
        f_title = _font(self.base_dir, str(self.cfg.get("fontBold") or "msyhbd.ttc"), 40)
        f_sub = _font(self.base_dir, str(self.cfg.get("fontRegular") or "msyh.ttc"), 21)
        f_h = _font(self.base_dir, str(self.cfg.get("fontBold") or "msyhbd.ttc"), 24)
        f_c = _font(self.base_dir, str(self.cfg.get("fontRegular") or "msyh.ttc"), 21)
        title = f"《鲸鲸的一天》{date_key}"
        draw.text((56, 40), title, font=f_title, fill=sea)
        draw.text((58, 94), (entry or {}).get("title") or "把每一天的小碎片，画成四格漫画", font=f_sub, fill="#5C6F82")
        draw.line((56, 130, W - 56, 130), fill="#D8D2C4", width=2)
        top = 154
        panel_h = 276
        gap = 14
        for i, (track, ptitle, caption) in enumerate(panels):
            y0 = top + i * (panel_h + gap)
            bg = ["#FFF8EC", "#EEF5FA", "#F3F7EF", "#F2F0F8"][i % 4]
            draw.rounded_rectangle((48, y0, W - 48, y0 + panel_h), radius=24, fill=bg)
            # pet sprite on alternating side
            is_right = i % 2 == 0
            frame_path = self._pick_frame(track if track in self._tracks else "idle_breathe", 0.45)
            sprite_box = 214
            if frame_path is not None:
                try:
                    with Image.open(frame_path) as im:
                        sp = im.convert("RGBA")
                        bbox = sp.getbbox()
                        if bbox:
                            sp = sp.crop(bbox)
                        sc = min(sprite_box / sp.width, sprite_box / sp.height)
                        sp = sp.resize((max(1, int(sp.width * sc)), max(1, int(sp.height * sc))), Image.Resampling.LANCZOS)
                        if is_right:
                            sx = W - 48 - 24 - sp.width - 16
                        else:
                            sx = 48 + 30
                        sy = y0 + (panel_h - sp.height) // 2 + 4
                        # shadow
                        sh = Image.new("RGBA", sp.size, (30, 60, 90, 0))
                        sh.putalpha(sp.getchannel("A").point(lambda a: int(a * 0.16)))
                        img.paste(Image.alpha_composite(Image.new("RGBA", sh.size, (0, 0, 0, 0)), sh).filter(ImageFilter.GaussianBlur(8)), (sx, sy + 8), Image.alpha_composite(Image.new("RGBA", sh.size, (0, 0, 0, 0)), sh).filter(ImageFilter.GaussianBlur(8)))
                        img.paste(sp, (sx, sy), sp)
                except Exception:
                    pass
            # text area
            if is_right:
                tx, tw = 78, W - 48 - 78 - 260
            else:
                tx, tw = W - 48 - 30 - 470, 450
            draw = ImageDraw.Draw(img)
            # number badge
            draw.ellipse((tx, y0 + 22, tx + 38, y0 + 60), fill=accent)
            draw.text((tx + 11, y0 + 24), str(i + 1), font=f_h, fill="#FFFDF8")
            draw.text((tx + 50, y0 + 26), ptitle, font=f_h, fill=ink)
            f_use = f_c
            lines = _wrap_text(draw, caption, f_use, tw)
            while len(lines) > 4 and getattr(f_use, "size", 21) > 17:
                f_use = _font(self.base_dir, str(self.cfg.get("fontRegular") or "msyh.ttc"), int(getattr(f_use, "size", 21)) - 2)
                lines = _wrap_text(draw, caption, f_use, tw)
            ty = y0 + 84
            for line in lines[:5]:
                draw.text((tx, ty), line, font=f_use, fill="#33475B")
                ty += 32
        draw = ImageDraw.Draw(img)
        draw.line((56, H - 76, W - 56, H - 76), fill="#D8D2C4", width=2)
        foot = "鲸鲸的日记小漫画 · 由今天的真实小碎片生成 · 只属于你和鲸鲸"
        draw.text((58, H - 56), foot, font=f_sub, fill="#5C6F82")
        fname = f"comic_{date_key}.png"
        path = self.comics_dir / fname
        img.save(path, "PNG")
        meta = {"id": f"comic-{date_key}", "kind": "comic", "date": date_key, "title": f"《鲸鲸的一天》{date_key}", "image": f"comics/{fname}", "panels": [{"track": t, "title": a, "caption": c} for t, a, c in panels], "createdAt": self._clock()}
        with self._lock:
            self._stats["comics"] = int(self._stats.get("comics", 0)) + 1
            self._items = [it for it in self._items if it.get("id") != meta["id"]] + [meta]
            self._items = self._items[-80:]
        self._persist()
        return {"ok": True, "comic": meta}

    # ------------------------------------------------------------------ radio
    def _radio_script(self, kind: str = "daily", entry: dict[str, Any] | None = None) -> tuple[str, str]:
        now = self._clock()
        lt = time.localtime(now)
        date_txt = time.strftime("%Y年%m月%d日", lt)
        weekday = "星期" + "一二三四五六日"[lt.tm_wday]
        kind = (kind or "daily").strip().lower()
        e = entry
        if e is None and self.diary is not None:
            try:
                e = self.diary.get_entry() or (self.diary.write_daily(None, auto=True).get("entry"))
            except Exception:
                e = None
        if kind in ("morning", "morning_brief"):
            title = f"鲸鲸早安电台 · {date_txt}"
            text = (
                f"早安呀，主人！今天是{date_txt}，{weekday}。这里是鲸鲸电台，陪你把新的一天轻轻打开。"
                "先伸一个大大的懒腰，喝一口温水，再慢慢开始今天想做的事吧。"
                + (f" 昨天我们的小日记叫《{(e or {}).get('title') or '和主人一起的小日子'}》，"
                   + ("里面有好多温暖的碎片。" if e else "今天我也会继续帮你记下来的。"))
                + " 今天不管要写代码、学习还是忙别的事，鲸鲸都会在屏幕边陪着你。加油鸭～"
            )
            return title, text
        if kind in ("night", "sleep", "bedtime"):
            title = f"鲸鲸晚安电台 · {date_txt}"
            core = ""
            if e and e.get("text"):
                # 取第一个自然段作为回顾
                paras = [p for p in str(e.get("text") or "").split("\n\n") if p.strip()]
                core = paras[1] if len(paras) > 1 else paras[0]
                core = core[:150]
            middle = (
                f" 今天的小日记叫《{(e or {}).get('title')}》。{core}"
                if core else " 今天辛苦啦，不管做了什么，能平平安安过完一天就已经很棒了。"
            )
            text = (
                f"晚上好呀，主人。今天是{date_txt}，{weekday}，鲸鲸电台的晚安时间到啦。"
                + middle
                + " 现在把手机和烦恼都放远一点，洗个热水脸，喝一小口水，慢慢呼吸。晚安，主人，明天见～"
            )
            return title, text
        title = f"鲸鲸电台 · {date_txt}"
        if e and e.get("text"):
            paras = [p for p in str(e.get("text") or "").split("\n\n") if p.strip()]
            middle = " ".join(paras[1:3])[:240] if len(paras) > 1 else paras[0][:180]
            text = f"你好呀主人，今天是{date_txt}，{weekday}。欢迎收听鲸鲸电台。今天的小日记叫《{e.get('title')}》。{middle} 这就是我们今天的小日子。谢谢你一直陪着我，明天也请多多指教啦～"
        else:
            text = f"你好呀主人，今天是{date_txt}，{weekday}。欢迎收听鲸鲸电台。今天还没有写下日记，不过没关系，现在就是新的小开始。鲸鲸会继续陪你把今天过成值得记住的一天。谢谢你一直陪着我～"
        return title, text

    async def _async_tts(self, text: str, path: Path, voice: str) -> bool:
        import edge_tts
        comm = edge_tts.Communicate(text, voice=voice, rate="+0%", volume="+0%")
        tmp = path.with_suffix(".tmp.mp3")
        await comm.save(str(tmp))
        if not tmp.exists() or tmp.stat().st_size < 512:
            try:
                tmp.unlink(missing_ok=True)
            except Exception:
                pass
            return False
        os.replace(tmp, path)
        return True

    def generate_radio(self, kind: str = "daily", *, generate_audio: bool | None = None) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "error": "creator_disabled"}
        kind = (kind or "daily").strip().lower()
        entry = None
        if self.diary is not None:
            try:
                entry = self.diary.get_entry()
            except Exception:
                entry = None
        title, text = self._radio_script(kind, entry)
        now = self._clock()
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
        slug = re.sub(r"[^a-z0-9_]+", "", kind) or "daily"
        base = f"radio_{slug}_{stamp}"
        item_id = f"radio-{uuid.uuid4().hex[:8]}"
        md_path = self.radio_dir / f"{base}.md"
        md_path.write_text(f"# {title}\n\n{text}\n", encoding="utf-8")
        want_audio = bool(self.cfg.get("generateAudio", True)) if generate_audio is None else bool(generate_audio)
        audio_rel = None
        audio_error = ""
        if want_audio:
            if importlib.util.find_spec("edge_tts") is None:
                audio_error = "edge_tts 未安装"
            else:
                mp3_path = self.radio_dir / f"{base}.mp3"
                try:
                    ok = asyncio.run(self._async_tts(text, mp3_path, str(self.cfg.get("radioVoice") or "zh-CN-XiaoyiNeural")))
                    if ok:
                        audio_rel = f"radio/{mp3_path.name}"
                    else:
                        audio_error = "TTS 返回空音频"
                except Exception as exc:  # noqa: BLE001
                    audio_error = f"TTS 生成失败：{type(exc).__name__}"
                    log.info("radio tts failed: %s", audio_error)
        meta = {"id": item_id, "kind": "radio", "radioKind": kind, "title": title, "script": text, "markdown": f"radio/{md_path.name}", "audio": audio_rel, "audioError": audio_error, "createdAt": now}
        with self._lock:
            self._stats["radio"] = int(self._stats.get("radio", 0)) + 1
            if audio_rel:
                self._stats["radioAudio"] = int(self._stats.get("radioAudio", 0)) + 1
            self._items.append({k: v for k, v in meta.items() if k != "script"})
            self._items = self._items[-80:]
        self._persist()
        return {"ok": True, "radio": meta}

    # ----------------------------------------------------------------- status
    def items(self, kind: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock:
            items = [dict(x) for x in self._items]
        if kind:
            items = [x for x in items if x.get("kind") == kind]
        return items[-max(1, int(limit)):][::-1]

    def status(self) -> dict[str, Any]:
        with self._lock:
            items = self.items(limit=40)
        return {"ok": True, "enabled": self.enabled, "running": False, "stats": dict(self._stats), "items": items, "themes": STICKER_THEMES, "tracksAvailable": len(self._tracks), "radioVoice": self.cfg.get("radioVoice"), "note": "表情包/漫画面用鲸鲸真实 3D 帧渲染，不调用生图模型；电台 MP3 用 edge-tts 本地生成。"}


def format_creator_text(st: dict[str, Any]) -> str:
    s = st.get("stats") or {}
    lines = [f"【鲸鲸创作工坊】表情包生成 {s.get('stickers', 0)} 张/次，小漫画 {s.get('comics', 0)} 篇，电台 {s.get('radio', 0)} 期（带音频 {s.get('radioAudio', 0)} 期）；可用动画轨 {st.get('tracksAvailable', 0)} 条"]
    items = st.get("items") or []
    if items:
        lines.append("最近作品：")
        for it in items[:8]:
            if it.get("kind") == "sticker":
                lines.append(f"- 表情包「{it.get('caption')}」：/creator/{it.get('png')}" + (f"（动图 /creator/{it.get('gif')}）" if it.get("gif") else ""))
            elif it.get("kind") == "comic":
                lines.append(f"- 小漫画《{it.get('title')}》：/creator/{it.get('image')}")
            elif it.get("kind") == "radio":
                lines.append(f"- 电台「{it.get('title')}」：" + (f"/creator/{it.get('audio')}" if it.get("audio") else f"文字稿 /creator/{it.get('markdown')}"))
    lines.append("用法：whale_creator（status / stickers / comic / radio kind=daily|morning|night / list）；或打开「鲸鲸创作工坊」网页。")
    return "\n".join(lines)
