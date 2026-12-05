"""Archive recordings for "Where is this voice from?": passages of openly licensed videos on
Wikimedia Commons (Wikitongues, wiki expeditions, regional TV, dialect recordings;
docs/voice-game.md, "Записи з архіву").

`data/voice_archive.json` lists the passages: the Commons file, the language, where the speaker
is from (a GeoNames settlement id, else a region code), the credit and license, and the start and
end of a passage without the speaker's name or home town. The cut clips are kept in git
(`data/voice_archive/<clip>.m4a`, a few hundred kB each), so loading needs no ffmpeg:

    uv run python -m app.importers.voice_archive          # load the clips into the game
    uv run --group import python -m app.importers.voice_archive cut [clip ...]
                                                          # download the videos, cut the clips

Loading is re-runnable: a clip's recording is matched by its audio path, and archive recordings
whose clip left the file are deleted (with their marks and discussion).
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.points import region_centers
from app.config import MEDIA_DIR
from app.db.session import SessionLocal
from app.importers.common import RAW_DIR, upsert_source
from app.models import VOICE_LANGUAGES, Region, Settlement, VoiceRecording

DATA = Path(__file__).parent / "data"
LIST = DATA / "voice_archive.json"
CLIPS = DATA / "voice_archive"
DOWNLOADS = RAW_DIR / "wikitongues"
MEDIA_PREFIX = "voice/archive-"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Dialectio/1.0 (https://dialectio.org)"
LICENSES = ("CC0", "CC BY 3.0", "CC BY 4.0", "CC BY-SA 3.0", "CC BY-SA 4.0")
MAX_SECONDS = 90


def entries() -> list[dict]:
    items = json.loads(LIST.read_text(encoding="utf-8"))
    clips = set()
    for item in items:
        assert item["language"] in VOICE_LANGUAGES, item
        assert item["license"] in LICENSES, item
        assert 5 <= item["end"] - item["start"] <= MAX_SECONDS, item
        assert ("geonames" in item) != ("region" in item), item
        assert item["clip"] not in clips, item
        clips.add(item["clip"])
    return items


def page_url(file: str) -> str:
    return "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(file.replace(" ", "_"))


# --- cutting (local, needs ffmpeg from the import group) ---


def video_url(file: str) -> str:
    """The smallest transcode of the file (the audio is the same), else the file itself."""
    query = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "videoinfo",
            "viprop": "derivatives|url",
            "titles": f"File:{file}",
            "format": "json",
        }
    )
    request = urllib.request.Request(f"{COMMONS_API}?{query}", headers={"User-Agent": USER_AGENT})
    pages = json.load(urllib.request.urlopen(request, timeout=60))["query"]["pages"]
    page = next(iter(pages.values()))
    info = page["videoinfo"][0]
    small = [d for d in info.get("derivatives", []) if d.get("transcodekey", "").startswith("240p")]
    return small[0]["src"] if small else info["url"]


def download(file: str) -> Path:
    # Titles may differ only in case (two uploads of one video): a hash keeps them apart on
    # case-insensitive file systems
    digest = hashlib.sha1(file.encode()).hexdigest()[:8]
    safe = re.sub(r"[^\w.-]+", "_", file)
    target = DOWNLOADS / f"{digest}-{safe}"
    if not target.exists():
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(video_url(file), headers={"User-Agent": USER_AGENT})
        target.write_bytes(urllib.request.urlopen(request, timeout=600).read())
        time.sleep(1)
    return target


def cut(only: set[str]) -> None:
    import imageio_ffmpeg  # the import group

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    CLIPS.mkdir(parents=True, exist_ok=True)
    for item in entries():
        if only and item["clip"] not in only:
            continue
        video = download(item["file"])
        target = CLIPS / f"{item['clip']}.m4a"
        # Mono AAC plays in every browser; a short fade so the passage doesn't start mid-sound
        length = item["end"] - item["start"]
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-ss", str(item["start"]), "-t", str(length), "-i", str(video),
                "-vn", "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "64k",
                "-af", f"afade=t=in:d=0.3,afade=t=out:st={length - 0.5}:d=0.5",
                "-movflags", "+faststart", str(target),
            ],
            check=True,
        )
        print(f"{item['clip']}: {length:.0f} s")


# --- loading ---


def place_of(session: Session, item: dict) -> tuple[Settlement | None, Region, float, float]:
    if "geonames" in item:
        settlement = session.get(Settlement, item["geonames"])
        if settlement is None or settlement.region is None:
            raise SystemExit(f"{item['clip']}: settlement {item['geonames']} is not imported")
        lng, lat = session.execute(
            select(func.ST_X(settlement.geom), func.ST_Y(settlement.geom))
        ).one()
        return settlement, settlement.region, lng, lat
    region = session.scalars(
        select(Region).where(Region.code == item["region"]).order_by(Region.level != "adm1")
    ).first()
    if region is None:
        raise SystemExit(f"{item['clip']}: unknown region {item['region']}")
    _, _, _, lng, lat, _ = region_centers(session, {region.id})[region.id]
    return None, region, lng, lat


def load() -> None:
    items = entries()
    with SessionLocal() as session:
        keep = set()
        for item in items:
            clip = CLIPS / f"{item['clip']}.m4a"
            if not clip.exists():
                raise SystemExit(f"{clip.name} is missing: run `cut {item['clip']}` first")
            audio = f"{MEDIA_PREFIX}{item['clip']}.m4a"
            keep.add(audio)
            (MEDIA_DIR / "voice").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(clip, MEDIA_DIR / audio)
            name = f"Wikimedia Commons: {item['file']}"
            source = upsert_source(session, name, page_url(item["file"]), item["license"])
            settlement, region, lng, lat = place_of(session, item)
            recording = session.scalar(select(VoiceRecording).where(VoiceRecording.audio == audio))
            if recording is None:
                recording = VoiceRecording(audio=audio)
                session.add(recording)
            recording.source_id = source.id
            recording.credit = item["credit"]
            recording.language = item["language"]
            recording.scene = None
            recording.settlement = settlement
            recording.region = region
            recording.lng, recording.lat = lng, lat
            recording.duration_s = round(item["end"] - item["start"])
        gone = session.scalars(
            select(VoiceRecording).where(
                VoiceRecording.source_id.is_not(None), VoiceRecording.audio.not_in(keep)
            )
        ).all()
        for recording in gone:
            (MEDIA_DIR / recording.audio).unlink(missing_ok=True)
            session.delete(recording)
        session.commit()
        print(f"{len(items)} archive recordings, {len(gone)} removed")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["cut"]:
        cut(set(args[1:]))
    else:
        load()
