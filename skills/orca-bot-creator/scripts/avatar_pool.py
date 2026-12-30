#!/usr/bin/env python3
"""
Orca Bot Pixel Avatar Pool & Verification Tool (Pure Python Standard Library)

Features:
  - Indexes Dot v1 unpacked avatars and v4 ZIP avatars without requiring manual unzip
  - Scans ~/.orca/bots/*/bot.json + avatar.png and ai-workspace/system/agents/ to
    detect occupied bot names and visually match active bot avatars (pure-stdlib PNG)
  - Lists inventory as Markdown table or JSON (--list [--json])
  - Checks candidate bot names for conflicts (--check-name <name>)
  - Extracts unassigned PNGs on demand (--extract-unassigned <dir>)
  - Generates a self-contained <400KB light/dark HTML picker with 128px/48px/32px
    pixelated previews (--preview-html <out.html>)
  - Validates newly generated avatar PNGs (--check-image <png>) with optional
    centered square hard-edge crop (--crop-square <out.png>) and verification card
"""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import html
import io
import json
import os
import re
import struct
import sys
import zipfile
import zlib
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


DEFAULT_AI_WORKSPACE_DIR = Path(
    os.environ.get(
        "AI_WORKSPACE_DIR",
        str(Path.home() / "workspace" / "ai" / "ai-workspace"),
    )
).expanduser()
DEFAULT_ARTIFACT_ROOT = Path(
    os.environ.get(
        "ORCA_BOT_AVATAR_ASSETS_DIR",
        os.environ.get(
            "ORCA_AVATAR_ARTIFACT_ROOT",
            str(DEFAULT_AI_WORKSPACE_DIR / ".local" / "artifacts" / "orca-bot-identity"),
        ),
    )
).expanduser()
DEFAULT_ORCA_BOTS_DIR = Path(
    os.environ.get("ORCA_BOTS_DIR", str(Path.home() / ".orca" / "bots"))
).expanduser()
DEFAULT_AGENTS_DIR = Path(
    os.environ.get(
        "AI_WORKSPACE_AGENTS_DIR",
        str(DEFAULT_AI_WORKSPACE_DIR / "system" / "agents"),
    )
).expanduser()

# Static metadata for Dot v1 (14) + v4 (16) curated pixel avatars
V1_META: Dict[str, Dict[str, object]] = {
    "01-personal/01-christina.png": {
        "id": "v1-01",
        "suggested_name": "Christina",
        "category": "personal",
        "gender": "女",
        "has_badge": False,
        "badge": "无",
        "vibe": "活泼灵动·个人主助理",
        "palette": "深靛发+青色挑染 / 珊瑚红底",
        "pose": "右手托腮、正面微笑",
        "features": "星形发夹、银耳环、黑橙连帽衫",
        "tags": ["female", "assistant", "coral", "warm", "no-badge", "v1"],
        "note": "Dot 原始 Christina 形象；实况已被本机 Nagi 选用",
    },
    "02-log-project/01-decision.png": {
        "id": "v1-02",
        "suggested_name": "Log-Decision",
        "category": "log-project",
        "gender": "女",
        "has_badge": True,
        "badge": "青色菱形",
        "vibe": "果断犀利·鬼马自信",
        "palette": "亮蓝短发+紫眼 / 深青底",
        "pose": "正面微倾、露小虎牙开朗笑",
        "features": "浅蓝发夹、深色街头外套、颈环",
        "tags": ["female", "blue", "cool", "badge", "v1"],
        "note": "含日志项目青色菱形角标",
    },
    "02-log-project/02-delivery.png": {
        "id": "v1-03",
        "suggested_name": "Log-Delivery",
        "category": "log-project",
        "gender": "男",
        "has_badge": True,
        "badge": "青色菱形",
        "vibe": "沉稳靠谱·技术统筹",
        "palette": "深灰黑短发+蓝眼 / 深青底",
        "pose": "轻推圆框眼镜、淡定微笑",
        "features": "圆框眼镜、单边耳环、高领毛衣+浅色外套",
        "tags": ["male", "glasses", "calm", "blue", "badge", "v1"],
        "note": "含日志项目青色菱形角标",
    },
    "02-log-project/03-design.png": {
        "id": "v1-04",
        "suggested_name": "Log-Design",
        "category": "log-project",
        "gender": "女",
        "has_badge": True,
        "badge": "青色菱形",
        "vibe": "明快亲和·创意设计",
        "palette": "青绿高马尾 / 深青底",
        "pose": "闭眼灿烂大笑、微侧头",
        "features": "波浪发圈、白绿运动卫衣、环状耳饰",
        "tags": ["female", "teal", "cheerful", "badge", "v1"],
        "note": "含日志项目青色菱形角标",
    },
    "02-log-project/04-engineering.png": {
        "id": "v1-05",
        "suggested_name": "Log-Engineering",
        "category": "log-project",
        "gender": "中性/女",
        "has_badge": True,
        "badge": "青色菱形",
        "vibe": "冷静极客·工程研发",
        "palette": "银白短发 / 深青底",
        "pose": "偏头浅笑、轻托下巴",
        "features": "大型头戴式耳机、浅蓝紫连帽衫",
        "tags": ["female", "silver", "tech", "headphones", "badge", "v1"],
        "note": "含日志项目青色菱形角标",
    },
    "03-other-projects/01-lilac.png": {
        "id": "v1-06",
        "suggested_name": "Lilac",
        "category": "other-projects",
        "gender": "女",
        "has_badge": True,
        "badge": "淡紫四角星",
        "vibe": "温柔精致·审美把控",
        "palette": "丁香紫发+紫眼 / 紫色底",
        "pose": "手托腮、温柔浅笑",
        "features": "黑色大蝴蝶结、紫色针织开衫、颈环",
        "tags": ["female", "purple", "gentle", "badge", "v1"],
        "note": "含淡紫四角星角标",
    },
    "03-other-projects/02-amber.png": {
        "id": "v1-07",
        "suggested_name": "Amber",
        "category": "other-projects",
        "gender": "女/中性",
        "has_badge": True,
        "badge": "金色闪电",
        "vibe": "元气机敏·快节奏推进",
        "palette": "亮金黄短发 / 暖棕暗底",
        "pose": "单眼眨眼、露齿得意笑",
        "features": "头顶墨镜、黑黄撞色卫衣",
        "tags": ["female", "yellow", "energetic", "badge", "v1"],
        "note": "含金色闪电角标",
    },
    "03-other-projects/03-flame.png": {
        "id": "v1-08",
        "suggested_name": "Flame",
        "category": "other-projects",
        "gender": "女/中性",
        "has_badge": True,
        "badge": "橘红火焰",
        "vibe": "热血直率·攻坚先锋",
        "palette": "橘红蓬松短发 / 暖棕红底",
        "pose": "张嘴开朗大笑、微仰头",
        "features": "脸颊创可贴、红黑拉链夹克",
        "tags": ["female", "red", "orange", "energetic", "badge", "v1"],
        "note": "含火焰角标",
    },
    "03-other-projects/04-forest.png": {
        "id": "v1-09",
        "suggested_name": "Forest",
        "category": "other-projects",
        "gender": "女",
        "has_badge": True,
        "badge": "嫩绿幼芽",
        "vibe": "安静知性·图书管理",
        "palette": "墨绿短发+绿眼 / 森林绿底",
        "pose": "四分之三侧面、平静淡定",
        "features": "圆框眼镜、墨绿外套、浅色条纹高领",
        "tags": ["female", "green", "glasses", "calm", "knowledge", "badge", "v1"],
        "note": "含嫩芽角标",
    },
    "04-workers/01-cat.png": {
        "id": "v1-10",
        "suggested_name": "Cat",
        "category": "workers",
        "gender": "像素生物",
        "has_badge": False,
        "badge": "无",
        "vibe": "软萌轻量·像素小猫",
        "palette": "奶油白+淡粉蓝 / 深炭黑底",
        "pose": "正面呆萌表情",
        "features": "极简像素猫咪（可作可爱型独立 Bot 候选）",
        "tags": ["creature", "cute", "minimal", "no-badge", "v1"],
        "note": "v4 约定不给临时 Worker 配头像，可保留作独立可爱型 Bot 候选",
    },
    "04-workers/02-slime.png": {
        "id": "v1-11",
        "suggested_name": "Slime",
        "category": "workers",
        "gender": "像素生物",
        "has_badge": False,
        "badge": "无",
        "vibe": "轻松奇趣·水蓝史莱姆",
        "palette": "天蓝+高光气泡 / 深炭黑底",
        "pose": "正面圆润表情",
        "features": "JRPG 经典史莱姆造型",
        "tags": ["creature", "blue", "cute", "minimal", "no-badge", "v1"],
        "note": "v4 约定不给临时 Worker 配头像，可保留作独立可爱型 Bot 候选",
    },
    "04-workers/03-robot.png": {
        "id": "v1-12",
        "suggested_name": "Robot",
        "category": "workers",
        "gender": "像素生物",
        "has_badge": False,
        "badge": "无",
        "vibe": "简洁工具·复古小机器人",
        "palette": "白壳+青色屏幕眼 / 深炭黑底",
        "pose": "正面端正",
        "features": "单天线复古像素小电视机器人",
        "tags": ["creature", "tech", "minimal", "no-badge", "v1"],
        "note": "v4 约定不给临时 Worker 配头像，可保留作独立工具型 Bot 候选",
    },
    "04-workers/04-cloud.png": {
        "id": "v1-13",
        "suggested_name": "Cloud",
        "category": "workers",
        "gender": "像素生物",
        "has_badge": False,
        "badge": "无",
        "vibe": "佛系轻盈·淡紫云朵",
        "palette": "淡紫白云 / 深炭黑底",
        "pose": "正面一字眼冷静表情",
        "features": "漂浮像素小云朵",
        "tags": ["creature", "purple", "calm", "minimal", "no-badge", "v1"],
        "note": "v4 约定不给临时 Worker 配头像，可保留作独立 Bot 候选",
    },
    "04-workers/05-star.png": {
        "id": "v1-14",
        "suggested_name": "Star",
        "category": "workers",
        "gender": "像素生物",
        "has_badge": False,
        "badge": "无",
        "vibe": "闪亮元气·金黄星星",
        "palette": "暖黄闪烁 / 深炭黑底",
        "pose": "正面闪光表情",
        "features": "发光像素小星星",
        "tags": ["creature", "yellow", "energetic", "minimal", "no-badge", "v1"],
        "note": "v4 约定不给临时 Worker 配头像，可保留作独立 Bot 候选",
    },
}

V4_META: Dict[str, Dict[str, object]] = {
    "01-Ranka.png": {
        "id": "v4-01",
        "suggested_name": "Ranka",
        "gender": "女",
        "vibe": "开朗靠谱·行动派",
        "palette": "深绿蓬松发 / 暖黄底",
        "pose": "正面直视、竖大拇指露齿笑",
        "features": "复古护目镜、毛领夹克",
        "tags": ["female", "green", "yellow", "cheerful", "no-badge", "v4"],
    },
    "02-Reika.png": {
        "id": "v4-02",
        "suggested_name": "Reika",
        "gender": "女",
        "vibe": "冷静威严·决策统筹",
        "palette": "银白大背头 / 酒红底",
        "pose": "正面微仰、高冷直视",
        "features": "红宝石领饰、金耳坠、宫廷暗纹立领",
        "tags": ["female", "silver", "red", "calm", "authoritative", "no-badge", "v4"],
    },
    "03-Asahi.png": {
        "id": "v4-03",
        "suggested_name": "Asahi",
        "gender": "女",
        "vibe": "阳光爽朗·运动活力",
        "palette": "金色粗麻花辫 / 孔雀青底",
        "pose": "严格左侧面、闭眼开怀大笑",
        "features": "大号金圈耳环、小麦肤色、运动背心",
        "tags": ["female", "blonde", "teal", "energetic", "profile", "no-badge", "v4"],
    },
    "04-Chiyo.png": {
        "id": "v4-04",
        "suggested_name": "Chiyo",
        "gender": "女",
        "vibe": "治愈柔和·日常陪伴",
        "palette": "黑长发+米白兔耳帽 / 暖橙红底",
        "pose": "正面略低头、双手捧兔杯微笑",
        "features": "毛绒兔耳帽、毛球围巾、热饮马克杯",
        "tags": ["female", "cozy", "warm", "cute", "no-badge", "v4"],
    },
    "05-Ruka.png": {
        "id": "v4-05",
        "suggested_name": "Ruka",
        "gender": "女",
        "vibe": "锐利飒爽·风控审查",
        "palette": "浅粉短发 / 珊瑚粉底",
        "pose": "正面端正、眼神犀利",
        "features": "眼部细疤痕、暗黑机能颈带、金条耳坠",
        "tags": ["female", "pink", "sharp", "cool", "no-badge", "v4"],
    },
    "06-Kanna.png": {
        "id": "v4-06",
        "suggested_name": "Kanna",
        "gender": "女",
        "vibe": "洒脱灵动·探索先锋",
        "palette": "黑发高马尾+橙围巾 / 暗靛蓝底",
        "pose": "侧身回眸、得意开朗笑",
        "features": "飞扬橙色围巾、琥珀眼、轻便短装",
        "tags": ["female", "orange", "adventure", "energetic", "no-badge", "v4"],
    },
    "07-Fumiya.png": {
        "id": "v4-07",
        "suggested_name": "Fumiya",
        "gender": "男",
        "vibe": "严谨学者·深度研读",
        "palette": "银白微卷短发 / 灰绿青底",
        "pose": "正面低头专注阅读大部头",
        "features": "黑框眼镜、星盘纹典籍、浅灰立领外套",
        "tags": ["male", "glasses", "knowledge", "calm", "no-badge", "v4"],
    },
    "08-Noa.png": {
        "id": "v4-08",
        "suggested_name": "Noa",
        "gender": "女",
        "vibe": "奇思妙想·创意灵感",
        "palette": "薰衣草紫卷发+魔女帽 / 墨蓝底",
        "pose": "正面微仰、张嘴惊讶好奇",
        "features": "宽檐星饰魔女帽、星星耳坠",
        "tags": ["female", "purple", "fantasy", "cute", "no-badge", "v4"],
    },
    "09-Nene.png": {
        "id": "v4-09",
        "suggested_name": "Nene",
        "gender": "女",
        "vibe": "元气欢脱·氛围担当",
        "palette": "蓝绿双髻短发 / 淡藕紫底",
        "pose": "正面双手张开、闭眼大笑",
        "features": "星星发饰、心形项圈、毛绒领口",
        "tags": ["female", "teal", "cheerful", "cute", "no-badge", "v4"],
    },
    "10-Asha.png": {
        "id": "v4-10",
        "suggested_name": "Asha",
        "gender": "女",
        "vibe": "从容大气·战略顾问",
        "palette": "金饰脏辫 / 暖明黄底",
        "pose": "微侧身直视、从容自信",
        "features": "金色宽颈饰、白金披肩、臂纹",
        "tags": ["female", "gold", "yellow", "calm", "confident", "no-badge", "v4"],
    },
    "11-Satsuki.png": {
        "id": "v4-11",
        "suggested_name": "Satsuki",
        "gender": "女",
        "vibe": "轻盈浪漫·信息传递",
        "palette": "赤铜卷发+棕皮飞行帽 / 晴空蓝底",
        "pose": "右侧面微仰、手捏纸飞机微笑",
        "features": "复古飞行员帽、红围巾、纸飞机",
        "tags": ["female", "red", "blue", "profile", "adventure", "no-badge", "v4"],
    },
    "12-Kiri.png": {
        "id": "v4-12",
        "suggested_name": "Kiri",
        "gender": "女",
        "vibe": "冷峻赛博·监控诊断",
        "palette": "银白齐肩直发+洋红义眼 / 暗紫灰底",
        "pose": "正面端坐、绝对冷静直视",
        "features": "赛博机械义眼与面纹、黑粉荧光机能领",
        "tags": ["female", "cyber", "tech", "silver", "calm", "no-badge", "v4"],
    },
    "13-Nemuri.png": {
        "id": "v4-13",
        "suggested_name": "Nemuri",
        "gender": "女",
        "vibe": "松弛随性·夜间值守",
        "palette": "浅金侧编发 / 森林深绿底",
        "pose": "仰头掩口打哈欠、慵懒可爱",
        "features": "墨绿高领针织毛衣、弯月装饰、困倦气泡",
        "tags": ["female", "blonde", "green", "cozy", "relaxed", "no-badge", "v4"],
    },
    "14-Taiga.png": {
        "id": "v4-14",
        "suggested_name": "Taiga",
        "gender": "男",
        "vibe": "豪爽热忱·强力执行",
        "palette": "暗红蓬松短发 / 暖橘红底",
        "pose": "正面仰头闭眼畅快大笑",
        "features": "金圈耳环、深紫运动卫衣",
        "tags": ["male", "red", "orange", "energetic", "cheerful", "no-badge", "v4"],
    },
    "15-Hana.png": {
        "id": "v4-15",
        "suggested_name": "Hana",
        "gender": "女",
        "vibe": "优雅机敏·隐秘洞察",
        "palette": "黑紫盘发+紫藤花簪 / 柔和桃粉底",
        "pose": "微侧身回眸、食指抵唇噤声笑",
        "features": "和风紫藤发簪、紫色花纹和服",
        "tags": ["female", "japanese", "purple", "elegant", "no-badge", "v4"],
    },
    "16-Towa.png": {
        "id": "v4-16",
        "suggested_name": "Towa",
        "gender": "女/中性",
        "vibe": "坚定利落·工程协作",
        "palette": "银蓝短发+蓝眼 / 钴蓝底",
        "pose": "正面直视、眼神专注坚定",
        "features": "挂颈红色大耳机、面颊蓝色条纹、黑黄街头外套",
        "tags": ["female", "blue", "silver", "tech", "headphones", "no-badge", "v4"],
    },
}

# Candidate name matrix from Dot v1 ADR + v4 naming index
RESERVED_EXTERNAL_NAMES = {
    "christina": "Dot 云端个人助理（ai-workspace/system/agents/个人助理/README.md 登记）",
}

NAME_SUGGESTIONS: Dict[str, List[Tuple[str, str]]] = {
    "日常助理/通用常驻": [
        ("Akari", "灯里，温暖清晰"),
        ("Aoi", "葵/青，清爽利落"),
        ("Chiyo", "千代，柔和稳定（v4-04）"),
        ("Nemuri", "眠，松弛随性（v4-13）"),
        ("Hana", "花，优雅机敏（v4-15）"),
    ],
    "知识管理/研究整理": [
        ("Tsumugi", "紬，编织脉络"),
        ("Fumiya", "文也，学者研读（v4-07）"),
        ("Asha", "从容顾问（v4-10）"),
    ],
    "团队协作/沟通协调": [
        ("Ritsu", "律，节律与秩序"),
        ("Haruka", "遥，视野开阔"),
        ("Satsuki", "皋月，轻盈传递（v4-11）"),
        ("Nene", "宁宁，元气亲和（v4-09）"),
    ],
    "项目决策/风控审查": [
        ("Saku", "朔，开端与定调"),
        ("Rin", "凛，冷静克制"),
        ("Reika", "丽华，冷静威严（v4-02）"),
        ("Ruka", "流花，锐利审查（v4-05）"),
    ],
    "工程交付/技术专项": [
        ("Kanade", "奏，多线协同"),
        ("Tsukasa", "司，统筹掌管"),
        ("Mio", "澪，航路推进"),
        ("Towa", "永远，坚定工程（v4-16）"),
        ("Kiri", "雾，监控诊断（v4-12）"),
        ("Taiga", "大河，强力执行（v4-14）"),
    ],
    "产品设计/创意探索": [
        ("Nami", "波，灵动流畅"),
        ("Noa", "诺亚，奇思灵感（v4-08）"),
        ("Kanna", "环奈，洒脱探索（v4-06）"),
        ("Ranka", "兰花，开朗行动（v4-01）"),
        ("Asahi", "朝日，明快活力（v4-03）"),
    ],
}


# ---------------------------------------------------------------------------
# Pure Python Standard Library PNG Decoder / Resizer / Encoder
# ---------------------------------------------------------------------------

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_rgb(data: bytes) -> Tuple[int, int, bytearray]:
    """Decode an 8-bit non-interlaced PNG into (width, height, rgb_bytes)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a valid PNG signature")
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    palette: Optional[bytes] = None
    idat_chunks: List[bytes] = []
    ended = False
    while pos + 12 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        if pos + 12 + length > len(data):
            raise ValueError("Truncated PNG chunk")
        if (pos == 8) != (ctype == b"IHDR"):
            raise ValueError("Missing or repeated IHDR")
        chunk = data[pos + 8 : pos + 8 + length]
        crc = struct.unpack_from(">I", data, pos + 8 + length)[0]
        if zlib.crc32(chunk, zlib.crc32(ctype)) != crc:
            raise ValueError("PNG CRC mismatch")
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16777216):
                raise ValueError("Invalid dimensions or image beyond avatar budget")
            if _comp or _filt:
                raise ValueError("Unsupported PNG compression/filter")
        elif ctype == b"tRNS":
            raise ValueError("Convert PNG with tRNS to 8-bit RGBA first")
        elif ctype == b"PLTE":
            if not 0 < length <= 768 or length % 3 or idat_chunks or palette is not None:
                raise ValueError("Invalid PLTE")
            palette = chunk
        elif ctype == b"IDAT":
            idat_chunks.append(chunk)
        elif ctype == b"IEND":
            ended = length == 0 and pos == len(data)
            break
        elif not ctype[0] & 32:
            raise ValueError("Unknown critical PNG chunk")
    if not ended or not idat_chunks:
        raise ValueError("Incomplete PNG")

    if bit_depth != 8 or interlace != 0:
        raise ValueError(
            f"Unsupported PNG format (bit_depth={bit_depth}, interlace={interlace})"
        )

    bpp_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in bpp_map:
        raise ValueError(f"Unsupported PNG color_type={color_type}")
    bpp = bpp_map[color_type]
    stride = width * bpp
    expected = height * (stride + 1)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(b"".join(idat_chunks), expected + 1)
    if len(raw) != expected or not decoder.eof or decoder.unused_data:
        raise ValueError("Invalid PNG stream or scanline size")

    recon = bytearray(height * stride)
    in_pos = 0
    for y in range(height):
        ftype = raw[in_pos]
        in_pos += 1
        row_start = y * stride
        prev_start = (y - 1) * stride
        if ftype == 0:
            recon[row_start : row_start + stride] = raw[in_pos : in_pos + stride]
        elif ftype == 1:
            for i in range(stride):
                a = recon[row_start + i - bpp] if i >= bpp else 0
                recon[row_start + i] = (raw[in_pos + i] + a) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                b = recon[prev_start + i] if y > 0 else 0
                recon[row_start + i] = (raw[in_pos + i] + b) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = recon[row_start + i - bpp] if i >= bpp else 0
                b = recon[prev_start + i] if y > 0 else 0
                recon[row_start + i] = (raw[in_pos + i] + ((a + b) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = recon[row_start + i - bpp] if i >= bpp else 0
                b = recon[prev_start + i] if y > 0 else 0
                c = recon[prev_start + i - bpp] if (y > 0 and i >= bpp) else 0
                recon[row_start + i] = (raw[in_pos + i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"Unknown PNG filter type {ftype}")
        in_pos += stride

    if color_type == 2:
        return width, height, recon

    rgb = bytearray(width * height * 3)
    if color_type == 6:
        # RGBA over dark charcoal (#11141d) if transparent
        for idx in range(width * height):
            r, g, b, a = recon[idx * 4 : idx * 4 + 4]
            if a == 255:
                rgb[idx * 3 : idx * 3 + 3] = bytes((r, g, b))
            else:
                inv = 255 - a
                rgb[idx * 3] = (r * a + 17 * inv) // 255
                rgb[idx * 3 + 1] = (g * a + 20 * inv) // 255
                rgb[idx * 3 + 2] = (b * a + 29 * inv) // 255
    elif color_type == 3:
        if palette is None:
            raise ValueError("Indexed PNG missing PLTE chunk")
        if max(recon) >= len(palette) // 3:
            raise ValueError("Invalid palette index")
        for idx, pval in enumerate(recon):
            rgb[idx * 3 : idx * 3 + 3] = palette[pval * 3 : pval * 3 + 3]
    elif color_type == 0:
        for idx, v in enumerate(recon):
            rgb[idx * 3 : idx * 3 + 3] = bytes((v, v, v))
    elif color_type == 4:
        for idx in range(width * height):
            v, a = recon[idx * 2 : idx * 2 + 2]
            inv = 255 - a
            rgb[idx * 3] = (v * a + 17 * inv) // 255
            rgb[idx * 3 + 1] = (v * a + 20 * inv) // 255
            rgb[idx * 3 + 2] = (v * a + 29 * inv) // 255
    return width, height, rgb


def encode_png_rgb(width: int, height: int, rgb: bytes) -> bytes:
    """Encode raw RGB bytes into a valid compressed PNG."""
    def chunk(ctype: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)

    if width <= 0 or height <= 0 or len(rgb) != width * height * 3:
        raise ValueError("Invalid RGB buffer")
    raw_rows = bytearray()
    row_bytes = width * 3
    for y in range(height):
        raw_rows.append(0)  # Filter type None
        start = y * row_bytes
        raw_rows.extend(rgb[start : start + row_bytes])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    compressed = zlib.compress(bytes(raw_rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )


def png_dimensions(data: bytes) -> Tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("Not a valid PNG")
    return struct.unpack(">II", data[16:24])


def resize_nearest_rgb(
    width: int, height: int, rgb: bytearray, target_w: int, target_h: int
) -> bytearray:
    """Nearest-neighbor resize preserving hard pixel-art edges."""
    out = bytearray(target_w * target_h * 3)
    for ty in range(target_h):
        sy = int((ty + 0.5) * height / target_h)
        if sy >= height:
            sy = height - 1
        src_row = sy * width * 3
        dst_row = ty * target_w * 3
        for tx in range(target_w):
            sx = int((tx + 0.5) * width / target_w)
            if sx >= width:
                sx = width - 1
            s_idx = src_row + sx * 3
            d_idx = dst_row + tx * 3
            out[d_idx : d_idx + 3] = rgb[s_idx : s_idx + 3]
    return out


def crop_center_square_rgb(
    width: int, height: int, rgb: bytearray
) -> Tuple[int, int, bytearray]:
    """Centered non-distorting square crop."""
    side = min(width, height)
    x0 = (width - side) // 2
    y0 = (height - side) // 2
    out = bytearray(side * side * 3)
    for y in range(side):
        src_start = ((y0 + y) * width + x0) * 3
        dst_start = y * side * 3
        out[dst_start : dst_start + side * 3] = rgb[src_start : src_start + side * 3]
    return side, side, out


def fingerprint_16x16(width: int, height: int, rgb: bytearray) -> List[Tuple[int, int, int]]:
    """Compute a 16x16 box-averaged RGB fingerprint for cross-resolution matching."""
    grid = 16
    fp: List[Tuple[int, int, int]] = []
    for gy in range(grid):
        y0 = (gy * height) // grid
        y1 = max(y0 + 1, ((gy + 1) * height) // grid)
        for gx in range(grid):
            x0 = (gx * width) // grid
            x1 = max(x0 + 1, ((gx + 1) * width) // grid)
            rs = gs = bs = cnt = 0
            for y in range(y0, y1):
                row_off = y * width * 3
                for x in range(x0, x1):
                    idx = row_off + x * 3
                    rs += rgb[idx]
                    gs += rgb[idx + 1]
                    bs += rgb[idx + 2]
                    cnt += 1
            fp.append((rs // cnt, gs // cnt, bs // cnt))
    return fp


def fingerprint_mae(
    a: List[Tuple[int, int, int]], b: List[Tuple[int, int, int]]
) -> float:
    total = 0
    for (r1, g1, b1), (r2, g2, b2) in zip(a, b):
        total += abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)
    return total / (len(a) * 3.0)


def make_thumbnail_data_uri(data: bytes, size: int = 64) -> str:
    """Convert raw PNG bytes into a compact 64x64 pixelated PNG data URI."""
    w, h, rgb = decode_png_rgb(data)
    if w != h:
        w, h, rgb = crop_center_square_rgb(w, h, rgb)
    small = resize_nearest_rgb(w, h, rgb, size, size)
    png_bytes = encode_png_rgb(size, size, bytes(small))
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


# ---------------------------------------------------------------------------
# Pool Indexing & Active Bot Inspection
# ---------------------------------------------------------------------------

@dataclass
class AvatarItem:
    id: str
    pack: str
    rel_path: str
    source_type: str  # "file" or "zip"
    source_container: str
    suggested_name: str
    category: str
    gender: str
    has_badge: bool
    badge: str
    vibe: str
    palette: str
    pose: str
    features: str
    tags: List[str]
    width: int
    height: int
    file_bytes: int
    sha16: str
    assigned_bot: Optional[str] = None
    assigned_bot_dir: Optional[str] = None
    match_mae: Optional[float] = None
    note: str = ""


@dataclass
class ActiveBotInfo:
    slug: str
    name: str
    agent: str
    avatar_ref: str
    avatar_revision: int
    avatar_path: Optional[str]
    avatar_sha16: Optional[str]
    matched_avatar_id: Optional[str] = None
    matched_rel_path: Optional[str] = None
    match_mae: Optional[float] = None


def read_avatar_bytes(item: AvatarItem) -> bytes:
    if item.source_type == "file":
        return Path(item.source_container, item.rel_path).read_bytes()
    with zipfile.ZipFile(item.source_container, "r") as zf:
        return zf.read(item.rel_path)


def discover_pool(artifact_root: Path) -> Tuple[List[AvatarItem], Dict[str, str]]:
    items: List[AvatarItem] = []
    refs: Dict[str, str] = {}

    # 1. Discover v1 unpacked pack
    v1_pack = artifact_root / "2026-12-27-v1" / "orca-avatar-pack"
    if v1_pack.is_dir():
        for ref_name in ("00-style-reference.png", "00-avatar-index.png"):
            rp = v1_pack / ref_name
            if rp.is_file():
                refs[f"v1/{ref_name}"] = str(rp)
        for sub in ("01-personal", "02-log-project", "03-other-projects", "04-workers"):
            subdir = v1_pack / sub
            if not subdir.is_dir():
                continue
            for png in sorted(subdir.glob("*.png")):
                rel = f"{sub}/{png.name}"
                raw = png.read_bytes()
                w, h = png_dimensions(raw)
                sha16 = hashlib.sha256(raw).hexdigest()[:16]
                meta = V1_META.get(rel, {})
                items.append(
                    AvatarItem(
                        id=str(meta.get("id", f"v1-{png.stem}")),
                        pack="v1",
                        rel_path=rel,
                        source_type="file",
                        source_container=str(v1_pack),
                        suggested_name=str(meta.get("suggested_name", png.stem)),
                        category=str(meta.get("category", sub)),
                        gender=str(meta.get("gender", "未知")),
                        has_badge=bool(meta.get("has_badge", False)),
                        badge=str(meta.get("badge", "未知")),
                        vibe=str(meta.get("vibe", "")),
                        palette=str(meta.get("palette", "")),
                        pose=str(meta.get("pose", "")),
                        features=str(meta.get("features", "")),
                        tags=list(meta.get("tags", ["v1"])),
                        width=w,
                        height=h,
                        file_bytes=len(raw),
                        sha16=sha16,
                        note=str(meta.get("note", "")),
                    )
                )

    # 2. Discover v4 ZIP directly (zero manual unzip required)
    v4_zip = artifact_root / "2026-12-27-v4" / "ORCA-Bot-头像与命名-v4.zip"
    if v4_zip.is_file():
        with zipfile.ZipFile(v4_zip, "r") as zf:
            for member in sorted(zf.namelist()):
                if "__MACOSX" in member or member.endswith("/"):
                    continue
                base = os.path.basename(member)
                if base in ("01-已认可风格参考-v3.png", "00-头像索引.png", "00-生成原图.png"):
                    refs[f"v4/{base}"] = f"{v4_zip}!{member}"
                if "/avatars/" in member and member.endswith(".png"):
                    raw = zf.read(member)
                    w, h = png_dimensions(raw)
                    sha16 = hashlib.sha256(raw).hexdigest()[:16]
                    meta = V4_META.get(base, {})
                    stem_name = re.sub(r"^\d+-", "", Path(base).stem)
                    items.append(
                        AvatarItem(
                            id=str(meta.get("id", f"v4-{Path(base).stem}")),
                            pack="v4",
                            rel_path=member,
                            source_type="zip",
                            source_container=str(v4_zip),
                            suggested_name=str(meta.get("suggested_name", stem_name)),
                            category="v4-portrait",
                            gender=str(meta.get("gender", "女")),
                            has_badge=False,
                            badge="无",
                            vibe=str(meta.get("vibe", "")),
                            palette=str(meta.get("palette", "")),
                            pose=str(meta.get("pose", "")),
                            features=str(meta.get("features", "")),
                            tags=list(meta.get("tags", ["v4", "no-badge"])),
                            width=w,
                            height=h,
                            file_bytes=len(raw),
                            sha16=sha16,
                            note="v4 推荐无角标 309×309 像素立绘",
                        )
                    )

    return items, refs


def scan_active_bots(bots_dir: Path) -> List[ActiveBotInfo]:
    bots: List[ActiveBotInfo] = []
    if not bots_dir.is_dir():
        return bots
    for bj in sorted(bots_dir.glob("*/bot.json")):
        try:
            data = json.loads(bj.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot verify bot metadata: {bj}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"Invalid bot metadata: {bj}")
        bdir = bj.parent
        av_path = bdir / "avatar.png"
        av_sha16 = None
        if av_path.is_file():
            av_sha16 = hashlib.sha256(av_path.read_bytes()).hexdigest()[:16]
        bots.append(
            ActiveBotInfo(
                slug=bdir.name,
                name=str(data.get("name", bdir.name)),
                agent=str(data.get("agent", "")),
                avatar_ref=str(data.get("avatar", "")),
                avatar_revision=int(data.get("avatarRevision", 0) or 0),
                avatar_path=str(av_path) if av_path.is_file() else None,
                avatar_sha16=av_sha16,
            )
        )
    return bots


def scan_registered_agent_names(agents_dir: Path) -> Dict[str, str]:
    names: Dict[str, str] = dict(RESERVED_EXTERNAL_NAMES)
    if not agents_dir.is_dir():
        return names
    # Check orca-bots snapshots
    ob_dir = agents_dir / "orca-bots"
    if ob_dir.is_dir():
        for d in sorted(ob_dir.iterdir()):
            if d.is_dir() and (d / "SOUL.md").is_file():
                names[d.name.lower()] = f"ai-workspace/system/agents/orca-bots/{d.name}/SOUL.md"
    # Check 个人助理
    pa_dir = agents_dir / "个人助理"
    if pa_dir.is_dir():
        for md in sorted(pa_dir.glob("*.md")):
            if md.stem.upper() != "README":
                names[md.stem.lower()] = f"ai-workspace/system/agents/个人助理/{md.name}"
    return names


def match_active_avatars(
    items: List[AvatarItem], bots: List[ActiveBotInfo], mae_threshold: float = 10.0
) -> None:
    """Visually match ~/.orca/bots/*/avatar.png (512x512) back to source pool PNGs."""
    pool_fps: List[Tuple[AvatarItem, List[Tuple[int, int, int]]]] = []
    for item in items:
        raw = read_avatar_bytes(item)
        w, h, rgb = decode_png_rgb(raw)
        pool_fps.append((item, fingerprint_16x16(w, h, rgb)))

    for bot in bots:
        if not bot.avatar_path:
            if bot.avatar_ref.startswith("upload:"):
                raise ValueError(f"Missing active avatar: {bot.slug}")
            continue
        try:
            raw = Path(bot.avatar_path).read_bytes()
            w, h, rgb = decode_png_rgb(raw)
            bfp = fingerprint_16x16(w, h, rgb)
        except (OSError, ValueError, zlib.error, struct.error) as exc:
            raise ValueError(f"Cannot verify active avatar: {bot.avatar_path}") from exc
        best_item: Optional[AvatarItem] = None
        best_mae = 999.0
        for item, pfp in pool_fps:
            m = fingerprint_mae(bfp, pfp)
            if m < best_mae:
                best_mae = m
                best_item = item
        if best_item is not None and best_mae <= mae_threshold:
            best_item.assigned_bot = bot.name
            best_item.assigned_bot_dir = bot.slug
            best_item.match_mae = round(best_mae, 2)
            bot.matched_avatar_id = best_item.id
            bot.matched_rel_path = f"{best_item.pack}/{best_item.rel_path}"
            bot.match_mae = round(best_mae, 2)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def filter_items(
    items: List[AvatarItem],
    only_unassigned: bool = False,
    pack: Optional[str] = None,
    no_badge: bool = False,
    tag: Optional[str] = None,
    query: Optional[str] = None,
) -> List[AvatarItem]:
    out = []
    for it in items:
        if only_unassigned and it.assigned_bot is not None:
            continue
        if pack and it.pack != pack:
            continue
        if no_badge and it.has_badge:
            continue
        if tag and tag.lower() not in [t.lower() for t in it.tags]:
            continue
        if query:
            hay = " ".join(
                [it.id, it.suggested_name, it.vibe, it.palette, it.pose, it.features, " ".join(it.tags)]
            ).lower()
            if query.lower() not in hay:
                continue
        out.append(it)
    return out


def cmd_list(
    items: List[AvatarItem],
    bots: List[ActiveBotInfo],
    reg_names: Dict[str, str],
    refs: Dict[str, str],
    as_json: bool,
) -> int:
    occupied_names = sorted(
        {b.name for b in bots} | {k.capitalize() if k.isascii() else k for k in reg_names.keys()}
    )
    if as_json:
        payload = {
            "summary": {
                "total_pool": len(items),
                "assigned_count": sum(1 for i in items if i.assigned_bot),
                "unassigned_count": sum(1 for i in items if not i.assigned_bot),
                "v4_total": sum(1 for i in items if i.pack == "v4"),
                "v1_total": sum(1 for i in items if i.pack == "v1"),
                "occupied_names": occupied_names,
            },
            "references": refs,
            "active_bots": [asdict(b) for b in bots],
            "registered_external_or_docs": reg_names,
            "avatars": [asdict(i) for i in items],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    assigned = [i for i in items if i.assigned_bot]
    unassigned = [i for i in items if not i.assigned_bot]
    print(
        f"# Orca 像素头像池清册（共 {len(items)} 张：已占用 {len(assigned)}，未占用 {len(unassigned)}）\n"
    )
    print(f"- **已占用角色名**：{', '.join(occupied_names)}")
    print("- **现役 Orca Bot 头像映射**：")
    for b in bots:
        m = f"{b.matched_avatar_id} ({b.matched_rel_path}, MAE={b.match_mae})" if b.matched_avatar_id else "未在 v1/v4 池中匹配（可能为独立生成）"
        print(f"  - `{b.name}` (`~/.orca/bots/{b.slug}`, {b.agent}) → {m}")
    print("\n| ID | 来源 | 候选名 | 尺寸 | 角标 | 状态 | 气质与特征 | 配色与姿态 |")
    print("|---|---|---|---|---|---|---|---|")
    for i in items:
        status = f"已占用: {i.assigned_bot}" if i.assigned_bot else "可用"
        print(
            f"| `{i.id}` | {i.pack} | {i.suggested_name} | {i.width}×{i.height} | {i.badge} | {status} | {i.vibe}（{i.features}） | {i.palette}；{i.pose} |"
        )
    return 0


def cmd_suggest_names(
    bots: List[ActiveBotInfo],
    reg_names: Dict[str, str],
    category_query: Optional[str] = None,
) -> int:
    occupied = {b.name.strip().lower() for b in bots} | {b.slug.strip().lower() for b in bots} | set(reg_names.keys())
    print("# 未占用罗马音候选名（已自动排除现役 Bot 与已登记角色）\n")
    print(f"- 已排除：{', '.join(sorted({b.name for b in bots} | {k.capitalize() if k.isascii() else k for k in reg_names.keys()}))}\n")
    for cat, entries in NAME_SUGGESTIONS.items():
        if category_query and category_query.lower() not in cat.lower():
            continue
        avail = [(nm, desc) for nm, desc in entries if nm.lower() not in occupied]
        if not avail:
            continue
        print(f"## {cat}")
        for nm, desc in avail:
            print(f"- **{nm}**：{desc}")
        print()
    return 0


def cmd_check_name(
    candidate: str,
    bots: List[ActiveBotInfo],
    reg_names: Dict[str, str],
) -> int:
    cand_norm = candidate.strip().lower()
    conflicts = []
    for b in bots:
        if b.name.strip().lower() == cand_norm or b.slug.strip().lower() == cand_norm:
            conflicts.append(f"现役 Orca Bot: {b.name} (~/.orca/bots/{b.slug})")
    if cand_norm in reg_names:
        conflicts.append(f"知识库登记角色: {reg_names[cand_norm]}")

    if conflicts:
        print(f"CONFLICT: '{candidate}' 已被占用：")
        for c in conflicts:
            print(f"  - {c}")
        return 2

    found_cat = None
    found_desc = None
    for cat, entries in NAME_SUGGESTIONS.items():
        for nm, desc in entries:
            if nm.lower() == cand_norm:
                found_cat = cat
                found_desc = desc
                break

    print(f"AVAILABLE: '{candidate}' 未与现役 Bot 或已登记角色冲突。")
    if found_cat:
        print(f"  - 收录于 Dot 候选库【{found_cat}】：{found_desc}")
    else:
        print("  - 属于自定义新名（建议确认好读、好输入且与现有罗马音名辨识度足够高）。")
    return 0


def write_new(path: Path, data: bytes) -> None:
    with path.open("xb") as f:
        f.write(data)


def cmd_extract(
    items: List[AvatarItem],
    out_dir: Path,
    only_ids: Optional[List[str]],
    include_refs: bool,
    refs: Dict[str, str],
) -> int:
    selected = items
    if only_ids:
        want = {x.strip().lower() for x in only_ids}
        selected = []
        for key in sorted(want):
            matches = [i for i in items if key in (i.id.lower(), i.suggested_name.lower())]
            if not key or len(matches) != 1 or matches[0].assigned_bot is not None:
                raise ValueError(f"Unknown, ambiguous or assigned avatar: {key}")
            if matches[0] not in selected:
                selected.append(matches[0])
    else:
        selected = [i for i in items if i.assigned_bot is None]

    if not selected or (include_refs and "v4/01-已认可风格参考-v3.png" not in refs):
        raise ValueError("No matching avatar or requested style reference")
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for it in selected:
        raw = read_avatar_bytes(it)
        safe_name = f"{it.id}-{it.suggested_name}.png"
        dest = out_dir / safe_name
        write_new(dest, raw)
        written.append(str(dest))

    if include_refs:
        ref_dir = out_dir / "_references"
        ref_dir.mkdir(parents=True, exist_ok=True)
        for key, loc in refs.items():
            base = os.path.basename(key)
            if "!" in loc:
                zpath, member = loc.split("!", 1)
                with zipfile.ZipFile(zpath, "r") as zf:
                    write_new(ref_dir / base, zf.read(member))
            else:
                write_new(ref_dir / base, Path(loc).read_bytes())

    print(f"Exported {len(written)} PNG(s) to {out_dir}")
    for w in written:
        print(f"  - {w}")
    return 0


def cmd_preview_html(
    items: List[AvatarItem],
    bots: List[ActiveBotInfo],
    out_path: Path,
    thumb_px: int = 64,
) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Encode compact pixelated thumbnails; if estimated size > 360KB, step down to 56px or 48px
    def build_cards(px: int) -> List[Dict[str, object]]:
        cards = []
        for it in items:
            raw = read_avatar_bytes(it)
            uri = make_thumbnail_data_uri(raw, size=px)
            cards.append(
                {
                    "id": it.id,
                    "pack": it.pack,
                    "name": it.suggested_name,
                    "category": it.category,
                    "gender": it.gender,
                    "has_badge": it.has_badge,
                    "badge": it.badge,
                    "vibe": it.vibe,
                    "palette": it.palette,
                    "pose": it.pose,
                    "features": it.features,
                    "tags": it.tags,
                    "size": f"{it.width}×{it.height}",
                    "assigned": it.assigned_bot or "",
                    "rel_path": it.rel_path,
                    "note": it.note,
                    "thumb": uri,
                }
            )
        return cards

    cards = build_cards(thumb_px)
    est_len = sum(len(str(c["thumb"])) for c in cards)
    if est_len > 340_000:
        cards = build_cards(56)
        est_len = sum(len(str(c["thumb"])) for c in cards)
    if est_len > 340_000:
        cards = build_cards(48)

    assigned_cnt = sum(1 for c in cards if c["assigned"])
    unassigned_cnt = len(cards) - assigned_cnt
    v4_unassigned = sum(1 for c in cards if c["pack"] == "v4" and not c["assigned"])

    bots_summary = [
        {
            "name": b.name,
            "agent": b.agent,
            "slug": b.slug,
            "matched": b.matched_avatar_id or "独立头像",
        }
        for b in bots
    ]

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orca Bot 像素头像池选图面板（v1 + v4）</title>
<style>
:root[data-theme="dark"] {{
  --bg: #0f1219; --surface: #171c28; --surface2: #1f2636;
  --border: #2c354b; --text: #edf2ff; --muted: #98a6c4;
  --accent: #6ee7b7; --warn: #fbbf24; --used: #f87171;
  --chip: #252f44; --shadow: rgba(0,0,0,.35);
}}
:root[data-theme="light"] {{
  --bg: #f4f6fb; --surface: #ffffff; --surface2: #eef2f9;
  --border: #d7dfee; --text: #161d2b; --muted: #5a6782;
  --accent: #059669; --warn: #d97706; --used: #dc2626;
  --chip: #e6ecf7; --shadow: rgba(15,23,42,.08);
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif;
  background: var(--bg); color: var(--text); line-height: 1.45;
}}
header {{
  position: sticky; top: 0; z-index: 10; backdrop-filter: blur(10px);
  background: color-mix(in srgb, var(--bg) 88%, transparent);
  border-bottom: 1px solid var(--border); padding: 14px 20px;
}}
.head-top {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
h1 {{ margin: 0; font-size: 18px; letter-spacing: .2px; }}
.stats {{ font-size: 13px; color: var(--muted); display: flex; gap: 14px; flex-wrap: wrap; }}
.stats b {{ color: var(--text); }}
.controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; align-items: center; }}
button, input {{
  font: inherit; border-radius: 8px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); padding: 6px 11px; font-size: 13px;
}}
button {{ cursor: pointer; }}
button.active {{ border-color: var(--accent); color: var(--accent); background: var(--surface2); font-weight: 600; }}
input {{ min-width: 210px; }}
.active-bar {{
  max-width: 1380px; margin: 14px auto 0; padding: 0 20px;
  display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; color: var(--muted);
}}
.bot-pill {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 999px;
  padding: 4px 10px; color: var(--text);
}}
.bot-pill span {{ color: var(--muted); margin-left: 4px; }}
main {{
  max-width: 1380px; margin: 16px auto 40px; padding: 0 20px;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px;
}}
.card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  padding: 14px; box-shadow: 0 4px 14px var(--shadow); display: flex; flex-direction: column; gap: 10px;
}}
.card.used {{ opacity: .68; border-style: dashed; }}
.card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
.title {{ font-weight: 700; font-size: 15px; }}
.id-tag {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 11px; color: var(--muted); }}
.badge-pill {{
  font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 600;
  background: var(--chip); color: var(--accent);
}}
.badge-pill.used {{ color: var(--used); }}
.badge-pill.warn {{ color: var(--warn); }}
.previews {{
  display: flex; align-items: flex-end; gap: 14px; background: var(--surface2);
  padding: 12px; border-radius: 10px; justify-content: center;
}}
.prev-col {{ display: flex; flex-direction: column; align-items: center; gap: 4px; }}
.prev-col span {{ font-size: 10px; color: var(--muted); font-family: ui-monospace, monospace; }}
img.px {{
  image-rendering: pixelated; image-rendering: crisp-edges;
  border-radius: 10px; border: 1px solid var(--border); display: block;
}}
img.px.s128 {{ width: 128px; height: 128px; }}
img.px.s48 {{ width: 48px; height: 48px; border-radius: 8px; }}
img.px.s32 {{ width: 32px; height: 32px; border-radius: 6px; }}
.meta {{ font-size: 12.5px; color: var(--muted); display: flex; flex-direction: column; gap: 3px; }}
.meta b {{ color: var(--text); font-weight: 600; }}
.actions {{ display: flex; gap: 8px; margin-top: auto; }}
.actions button {{ flex: 1; font-size: 12px; padding: 6px 8px; }}
.toast {{
  position: fixed; bottom: 20px; right: 20px; background: var(--text); color: var(--bg);
  padding: 9px 14px; border-radius: 8px; font-size: 13px; opacity: 0; pointer-events: none;
  transition: opacity .2s;
}}
.toast.show {{ opacity: 1; }}
</style>
</head>
<body>
<header>
  <div class="head-top">
    <h1>Orca Bot 像素头像池选图面板（128px / 48px / 32px 同屏辨识度对比）</h1>
    <div class="stats">
      <span>总计 <b>{len(cards)}</b></span>
      <span>未占用 <b>{unassigned_cnt}</b>（v4 无角标 <b>{v4_unassigned}</b>）</span>
      <span>已占用 <b>{assigned_cnt}</b></span>
    </div>
  </div>
  <div class="controls">
    <button data-filter="unassigned" class="active">仅未占用 ({unassigned_cnt})</button>
    <button data-filter="v4">v4 推荐无角标 ({v4_unassigned})</button>
    <button data-filter="v1-human">v1 未占用立绘</button>
    <button data-filter="creature">像素生物图标</button>
    <button data-filter="all">全部 ({len(cards)})</button>
    <input id="q" type="search" placeholder="按名字 / 气质 / 配色 / 姿态筛选…">
    <button id="themeBtn">切换亮色/暗色</button>
  </div>
</header>
<div class="active-bar" id="activeBar"></div>
<main id="grid"></main>
<div class="toast" id="toast">已复制</div>
<script>
const CARDS = {json.dumps(cards, ensure_ascii=False)};
const BOTS = {json.dumps(bots_summary, ensure_ascii=False)};
let filter = "unassigned";
let query = "";

function toast(msg) {{
  const el = document.getElementById("toast");
  el.textContent = msg; el.classList.add("show");
  clearTimeout(window.__t); window.__t = setTimeout(() => el.classList.remove("show"), 1800);
}}

function copyText(txt, label) {{
  navigator.clipboard?.writeText(txt).then(() => toast("已复制 " + label)).catch(() => toast(txt));
}}

function renderBots() {{
  const bar = document.getElementById("activeBar");
  bar.innerHTML = '<span>现役 Bot 实况：</span>' + BOTS.map(b =>
    `<span class="bot-pill">${{b.name}}<span>${{b.agent}} · ${{b.matched}}</span></span>`
  ).join("") + '<span class="bot-pill">Christina<span>Dot 云端 · 保留名</span></span>';
}}

function render() {{
  const grid = document.getElementById("grid");
  const q = query.trim().toLowerCase();
  const list = CARDS.filter(c => {{
    if (filter === "unassigned" && c.assigned) return false;
    if (filter === "v4" && (c.pack !== "v4" || c.assigned)) return false;
    if (filter === "v1-human" && (c.pack !== "v1" || c.category === "workers" || c.assigned)) return false;
    if (filter === "creature" && c.category !== "workers") return false;
    if (q) {{
      const hay = [c.id, c.name, c.vibe, c.palette, c.pose, c.features, c.badge, c.assigned, ...c.tags].join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});

  grid.innerHTML = list.map(c => {{
    const statusPill = c.assigned
      ? `<span class="badge-pill used">已占用 · ${{c.assigned}}</span>`
      : (c.has_badge ? `<span class="badge-pill warn">可用 · 含${{c.badge}}</span>` : `<span class="badge-pill">推荐可用 · 无角标</span>`);
    const cmd = `python3 scripts/avatar_pool.py --extract-unassigned /tmp/orca-avatar-pick --only ${{c.id}}`;
    return `<article class="card ${{c.assigned ? 'used' : ''}}">
      <div class="card-head">
        <div><span class="title">${{c.name}}</span> <span class="id-tag">${{c.id}} · ${{c.size}}</span></div>
        ${{statusPill}}
      </div>
      <div class="previews">
        <div class="prev-col"><img class="px s128" src="${{c.thumb}}" alt="${{c.name}}"><span>128px</span></div>
        <div class="prev-col"><img class="px s48" src="${{c.thumb}}" alt="${{c.name}}"><span>48px</span></div>
        <div class="prev-col"><img class="px s32" src="${{c.thumb}}" alt="${{c.name}}"><span>32px</span></div>
      </div>
      <div class="meta">
        <div><b>气质：</b>${{c.vibe}}（${{c.gender}}）</div>
        <div><b>配色：</b>${{c.palette}}</div>
        <div><b>姿态：</b>${{c.pose}}</div>
        <div><b>特征：</b>${{c.features}}</div>
      </div>
      <div class="actions">
        <button onclick='copyText(${{JSON.stringify(c.id + " (" + c.name + ")")}}, "编号")'>复制编号</button>
        <button onclick='copyText(${{JSON.stringify(cmd)}}, "导出命令")'>复制导出命令</button>
      </div>
    </article>`;
  }}).join("") || '<p style="color:var(--muted)">当前筛选条件下无匹配头像。</p>';
}}

document.querySelectorAll(".controls button[data-filter]").forEach(btn => {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll(".controls button[data-filter]").forEach(b => b.classList.remove("active"));
    btn.classList.add("active"); filter = btn.dataset.filter; render();
  }});
}});
document.getElementById("q").addEventListener("input", e => {{ query = e.target.value; render(); }});
document.getElementById("themeBtn").addEventListener("click", () => {{
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
}});
renderBots();
render();
</script>
</body>
</html>
"""
    write_new(out_path, html_doc.encode("utf-8"))
    kb = out_path.stat().st_size / 1024.0
    print(f"Wrote preview HTML: {out_path} ({kb:.1f} KB, {len(cards)} avatars)")
    return 0


def cmd_check_image(
    img_path: Path,
    items: List[AvatarItem],
    bots: List[ActiveBotInfo],
    crop_out: Optional[Path],
    verify_html: Optional[Path],
) -> int:
    if not img_path.is_file():
        print(f"ERROR: file not found: {img_path}", file=sys.stderr)
        return 1
    raw = img_path.read_bytes()
    w, h, rgb = decode_png_rgb(raw)
    ratio = w / h if h else 0.0
    is_square = w == h
    min_dim = min(w, h)

    # Check visual contrast & similarity against existing pool/bots
    cw, ch, crgb = (w, h, rgb) if is_square else crop_center_square_rgb(w, h, rgb)
    fp = fingerprint_16x16(cw, ch, crgb)
    # Border vs center color separation heuristic (background contrast at thumbnail size)
    border_colors = [fp[i] for i in range(16)] + [fp[15 * 16 + i] for i in range(16)]
    center_colors = [fp[r * 16 + c] for r in range(5, 11) for c in range(5, 11)]
    b_avg = tuple(sum(x[k] for x in border_colors) // len(border_colors) for k in range(3))
    c_avg = tuple(sum(x[k] for x in center_colors) // len(center_colors) for k in range(3))
    contrast = sum(abs(b_avg[k] - c_avg[k]) for k in range(3)) / 3.0

    nearest_pool = None
    nearest_mae = 999.0
    for it in items:
        iraw = read_avatar_bytes(it)
        iw, ih, irgb = decode_png_rgb(iraw)
        m = fingerprint_mae(fp, fingerprint_16x16(iw, ih, irgb))
        if m < nearest_mae:
            nearest_mae = m
            nearest_pool = f"{it.id} ({it.suggested_name})"

    nearest_active = None
    active_mae = float("inf")
    for bot in bots:
        if not bot.avatar_path:
            continue
        bw, bh, pixels = decode_png_rgb(Path(bot.avatar_path).read_bytes())
        score = fingerprint_mae(fp, fingerprint_16x16(bw, bh, pixels))
        if score < active_mae:
            nearest_active, active_mae = bot.name, score
    issues = []
    if active_mae < 12.0:
        issues.append(f"与现役头像 {nearest_active} 相似 (MAE={active_mae:.2f})")
    if not is_square:
        issues.append(f"非 1:1 正方形 ({w}×{h}, ratio={ratio:.3f})，建议用 --crop-square 做居中无拉伸裁切")
    if not items:
        issues.append("头像池为空，无法判定相似度")
    if min_dim < 256:
        issues.append(f"分辨率偏低 ({w}×{h})，建议至少 256×256（参考标准 v4 为 309×309，Orca 上传存储 512×512）")
    if contrast < 18.0:
        issues.append(f"主体与背景平均色差偏低 ({contrast:.1f})，32px 缩略时轮廓可能不够跳出")
    if nearest_mae < 12.0:
        issues.append(f"与既有池中头像 {nearest_pool} 高度相似 (MAE={nearest_mae:.2f})，注意避免复用同一张脸")

    report = {
        "file": str(img_path),
        "width": w,
        "height": h,
        "is_square": is_square,
        "file_bytes": len(raw),
        "center_border_contrast": round(contrast, 1),
        "nearest_active_bot": nearest_active,
        "nearest_active_mae": round(active_mae, 2) if nearest_active else None,
        "nearest_pool_avatar": nearest_pool,
        "nearest_pool_mae": round(nearest_mae, 2) if items else None,
        "status": "PASS" if not issues else "WARN",
        "issues": issues,
    }
    report["crop_size"] = [cw, ch] if crop_out else None

    if crop_out is not None:
        crop_out.parent.mkdir(parents=True, exist_ok=True)
        out_png = encode_png_rgb(cw, ch, bytes(crgb))
        write_new(crop_out, out_png)

    if verify_html is not None:
        verify_html.parent.mkdir(parents=True, exist_ok=True)
        thumb_src = make_thumbnail_data_uri(encode_png_rgb(cw, ch, bytes(crgb)), size=128)
        card = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>像素头像三尺寸验收卡</title>
<style>
body{{font-family:-apple-system,sans-serif;margin:0;padding:24px;background:#11151f;color:#eef2ff}}
.row{{display:flex;gap:24px;flex-wrap:wrap;margin-top:16px}}
.box{{padding:18px;border-radius:12px;border:1px solid #2b344b;display:flex;align-items:flex-end;gap:16px}}
.box.dark{{background:#171c28;color:#eef2ff}}
.box.light{{background:#ffffff;color:#151c2c;border-color:#d4dce8}}
.c{{display:flex;flex-direction:column;align-items:center;gap:6px;font-size:12px}}
img{{image-rendering:pixelated;border-radius:10px}}
</style></head><body>
<h2>像素头像验收卡 · {html.escape(img_path.name)} ({w}×{h} · {report['status']})</h2>
<p>主体/背景对比度：{contrast:.1f} ｜ 最近既有头像：{html.escape(str(nearest_pool))} (MAE={report['nearest_pool_mae']})</p>
<div class="row">
  <div class="box dark">
    <div class="c"><img src="{thumb_src}" width="160" height="160"><span>160px (暗底)</span></div>
    <div class="c"><img src="{thumb_src}" width="48" height="48" style="border-radius:8px"><span>48px</span></div>
    <div class="c"><img src="{thumb_src}" width="32" height="32" style="border-radius:6px"><span>32px</span></div>
  </div>
  <div class="box light">
    <div class="c"><img src="{thumb_src}" width="160" height="160"><span>160px (亮底)</span></div>
    <div class="c"><img src="{thumb_src}" width="48" height="48" style="border-radius:8px"><span>48px</span></div>
    <div class="c"><img src="{thumb_src}" width="32" height="32" style="border-radius:6px"><span>32px</span></div>
  </div>
</div></body></html>"""
        write_new(verify_html, card.encode("utf-8"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 3 if issues else 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Orca Bot pixel avatar pool indexer, previewer & validator (stdlib-only)."
    )
    ap.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    ap.add_argument("--bots-dir", type=Path, default=DEFAULT_ORCA_BOTS_DIR)
    ap.add_argument("--agents-dir", type=Path, default=DEFAULT_AGENTS_DIR)

    # Actions
    ap.add_argument("--list", action="store_true", help="List avatar pool & active bot assignments")
    ap.add_argument("--json", action="store_true", help="Emit JSON for --list")
    ap.add_argument("--check-name", type=str, help="Check if a candidate bot name is available")
    ap.add_argument("--suggest-names", nargs="?", const="", default=None, help="List unassigned romanized name candidates (optional category keyword)")
    ap.add_argument("--extract-unassigned", type=Path, help="Extract unassigned PNGs to target dir")
    ap.add_argument("--only", type=str, help="Comma-separated avatar IDs or names for extraction")
    ap.add_argument("--include-refs", action="store_true", help="Also copy style reference PNGs when extracting")
    ap.add_argument("--preview-html", type=Path, help="Generate self-contained <400KB HTML picker")
    ap.add_argument("--check-image", type=Path, help="Validate a newly generated avatar PNG")
    ap.add_argument("--crop-square", type=Path, help="With --check-image, save centered square PNG")

    # Filters (apply to --list and --preview-html)
    ap.add_argument("--only-unassigned", action="store_true")
    ap.add_argument("--pack", choices=["v1", "v4"])
    ap.add_argument("--no-badge", action="store_true")
    ap.add_argument("--tag", type=str)
    ap.add_argument("--query", type=str)

    args = ap.parse_args()
    if args.crop_square and not args.check_image:
        ap.error("--crop-square requires --check-image")
    if (args.only is not None or args.include_refs) and not args.extract_unassigned:
        ap.error("--only/--include-refs require --extract-unassigned")
    if args.only is not None and not args.only.strip():
        ap.error("--only cannot be blank")
    if args.check_name is not None and not args.check_name.strip():
        ap.error("--check-name cannot be blank")
    if sum([args.list, args.check_name is not None, args.suggest_names is not None,
            bool(args.extract_unassigned), bool(args.check_image),
            bool(args.preview_html and not args.check_image)]) > 1:
        ap.error("Conflicting actions")
    if args.check_image and args.preview_html and args.crop_square and (
        args.preview_html.resolve() == args.crop_square.resolve()
    ):
        ap.error("Preview and crop need separate paths")
    if args.extract_unassigned and any([args.only_unassigned, args.pack, args.no_badge, args.tag, args.query]):
        ap.error("Use --only for extraction")

    if not args.bots_dir.expanduser().is_dir():
        raise ValueError("Active bot directory unavailable")
    bots = scan_active_bots(args.bots_dir.expanduser())
    reg_names = scan_registered_agent_names(args.agents_dir.expanduser())

    if args.check_name:
        return cmd_check_name(args.check_name, bots, reg_names)

    if args.suggest_names is not None:
        return cmd_suggest_names(bots, reg_names, args.suggest_names or None)

    items, refs = discover_pool(args.artifact_root.expanduser())
    if not items and not args.check_image:
        raise ValueError("No avatars found. Check --artifact-root")
    match_active_avatars(items, bots)

    if args.check_image:
        return cmd_check_image(
            args.check_image, items, bots, args.crop_square, args.preview_html
        )

    filtered = filter_items(
        items,
        only_unassigned=args.only_unassigned,
        pack=args.pack,
        no_badge=args.no_badge,
        tag=args.tag,
        query=args.query,
    )

    if args.extract_unassigned:
        only_ids = [x for x in args.only.split(",")] if args.only else None
        return cmd_extract(items, args.extract_unassigned, only_ids, args.include_refs, refs)

    if args.preview_html:
        return cmd_preview_html(filtered, bots, args.preview_html)

    # Default action: --list
    return cmd_list(filtered, bots, reg_names, refs, args.json)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, struct.error, zlib.error,
            zipfile.BadZipFile, RuntimeError, EOFError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
