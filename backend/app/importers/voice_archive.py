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

Lingua Libre speakers (single words and short phrases read by one speaker, whose profile says
where they learned the language) give a clip of several of their recordings joined together:
such an entry lists `files` (and the joined clip's `seconds`) instead of one file's `start` and
`end`, and its source is the speaker's Commons category.

Loading is re-runnable: a clip's recording is matched by its audio path (or, for a renamed clip,
by its former name in `was`), and archive recordings whose clip left the file are deleted (with
their marks and discussion). Clip names must not give the place away: the player hears the clip
from its URL before answering, so names are the language and a neutral tag.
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
from app.models import LINGUA_LIBRE, VOICE_LANGUAGES, Region, Settlement, VoiceRecording

DATA = Path(__file__).parent / "data"
LIST = DATA / "voice_archive.json"
CLIPS = DATA / "voice_archive"
DOWNLOADS = RAW_DIR / "wikitongues"
LINGUA_LIBRE_DOWNLOADS = RAW_DIR / "lingualibre"
MEDIA_PREFIX = "voice/archive-"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Dialectio/1.0 (https://dialectio.org)"
LICENSES = ("CC0", "CC BY 3.0", "CC BY 4.0", "CC BY-SA 3.0", "CC BY-SA 4.0")
MAX_SECONDS = 90
# Lingua Libre recordings in a clip are joined with a short pause
GAP_SECONDS = 0.45


def entries() -> list[dict]:
    items = json.loads(LIST.read_text(encoding="utf-8"))
    clips = set()
    for item in items:
        assert item["language"] in VOICE_LANGUAGES, item
        assert item["license"] in LICENSES, item
        assert ("file" in item) != ("files" in item), item
        assert 5 <= seconds(item) <= MAX_SECONDS, item
        assert ("geonames" in item) != ("region" in item), item
        assert item["clip"] not in clips, item
        clips.add(item["clip"])
    return items


def seconds(item: dict) -> float:
    return item["seconds"] if "files" in item else item["end"] - item["start"]


def page_url(file: str) -> str:
    return "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(file.replace(" ", "_"))


def source_of(item: dict) -> tuple[str, str]:
    """The source's name and page: the Commons file, or a Lingua Libre speaker's category."""
    if "files" in item:
        category = f"Category:Lingua Libre pronunciation by {item['credit']}"
        url = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(category.replace(" ", "_"))
        # Recordings someone else uploaded have no category of the speaker: the first file's page
        if item.get("no_category"):
            url = page_url(item["files"][0])
        return f"{LINGUA_LIBRE}: {item['credit']}", url
    return f"Wikimedia Commons: {item['file']}", page_url(item["file"])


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


def download_file(file: str) -> Path:
    """A small file (a Lingua Libre recording) as it is."""
    digest = hashlib.sha1(file.encode()).hexdigest()[:8]
    target = LINGUA_LIBRE_DOWNLOADS / f"{digest}{Path(file).suffix}"
    if not target.exists():
        LINGUA_LIBRE_DOWNLOADS.mkdir(parents=True, exist_ok=True)
        url = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(file)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        target.write_bytes(urllib.request.urlopen(request, timeout=120).read())
        time.sleep(0.2)
    return target


def trimmed(ffmpeg: str, file: str, target: Path) -> float:
    """A recording without its silence at the start and end, as WAV; its length in seconds."""
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
    subprocess.run(
        [
            ffmpeg, "-y", "-loglevel", "error", "-i", str(download_file(file)),
            "-ac", "1", "-ar", "44100",
            "-af", f"{trim},areverse,{trim},areverse", str(target),
        ],
        check=True,
    )
    # 16-bit mono WAV: 88 200 bytes a second after the 44-byte header
    return (target.stat().st_size - 44) / 88200


def join(ffmpeg: str, files: list[str], target: Path) -> float:
    """Joins a speaker's recordings with short pauses; the clip's length in seconds."""
    work = LINGUA_LIBRE_DOWNLOADS / "work"
    work.mkdir(parents=True, exist_ok=True)
    gap = work / "gap.wav"
    subprocess.run(
        [
            ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-t", str(GAP_SECONDS),
            "-i", "anullsrc=r=44100:cl=mono", str(gap),
        ],
        check=True,
    )
    parts, length = [], 0.0
    for i, file in enumerate(files):
        part = work / f"{i}.wav"
        length += trimmed(ffmpeg, file, part) + (GAP_SECONDS if parts else 0)
        parts += [gap, part] if parts else [part]
    listing = work / "list.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    subprocess.run(
        [
            ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
            "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "64k",
            "-movflags", "+faststart", str(target),
        ],
        check=True,
    )
    return length


def cut(only: set[str]) -> None:
    import imageio_ffmpeg  # the import group

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    CLIPS.mkdir(parents=True, exist_ok=True)
    for item in entries():
        if only and item["clip"] not in only:
            continue
        if "files" in item:
            length = join(ffmpeg, item["files"], CLIPS / f"{item['clip']}.m4a")
            print(f"{item['clip']}: {length:.0f} s from {len(item['files'])} recordings")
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
            name, url = source_of(item)
            source = upsert_source(session, name, url, item["license"])
            settlement, region, lng, lat = place_of(session, item)
            recording = session.scalar(select(VoiceRecording).where(VoiceRecording.audio == audio))
            if recording is None and "was" in item:
                # A renamed clip keeps its recording (marks, discussion); its old file goes
                old = f"{MEDIA_PREFIX}{item['was']}.m4a"
                recording = session.scalar(
                    select(VoiceRecording).where(VoiceRecording.audio == old)
                )
                if recording is not None:
                    (MEDIA_DIR / old).unlink(missing_ok=True)
                    recording.audio = audio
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
            recording.duration_s = round(seconds(item))
        session.flush()  # the last renamed clip too, before looking for clips that left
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
