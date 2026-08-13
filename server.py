import os
import json
import shutil
import subprocess
import uuid
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI


BASE = Path(__file__).resolve().parent
OUT = BASE / "renders"
OUT.mkdir(exist_ok=True)

app = FastAPI()

app.mount("/renders", StaticFiles(directory=str(OUT)), name="renders")


@app.get("/")
def home():
    return FileResponse(str(BASE / "index.html"))


def ai():
    key = os.getenv("OPENAI_API_KEY")

    if not key:
        raise RuntimeError("OPENAI_API_KEY is not configured")

    return OpenAI(api_key=key)


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)):
    temp = BASE / f"_{uuid.uuid4().hex}_{file.filename or 'audio'}"

    try:
        temp.write_bytes(await file.read())

        with open(temp, "rb") as audio_file:
            result = ai().audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                response_format="verbose_json",
                timestamp_granularities=["word", "segment"]
            )

        data = result.model_dump() if hasattr(result, "model_dump") else dict(result)

        return {
            "text": data.get("text", ""),
            "words": data.get("words", []),
            "segments": data.get("segments", [])
        }

    finally:
        temp.unlink(missing_ok=True)


@app.post("/api/plan")
async def plan(script: str = Form(...)):
    instructions = """
You are a professional TikTok/YouTube Shorts kinetic-typography editor.

Create a detailed video editing plan from the supplied transcript.

Return ONLY valid JSON.

The JSON must contain:
{
  "scenes": [
    {
      "start": 0,
      "end": 3,
      "text": "scene text",
      "position": "center",
      "style": "impact",
      "color": "#FFFFFF"
    }
  ]
}

Rules:
- Keep the original spoken text.
- Split the transcript into short visual scenes.
- Use strong hooks.
- Use readable kinetic typography.
- Use positions: center, top, bottom.
- Use colors in HEX format.
- Do not write markdown.
"""

    response = ai().responses.create(
        model=os.getenv("OPENAI_EDITOR_MODEL", "gpt-5.6"),
        instructions=instructions,
        input=script
    )

    text = response.output_text.strip()

    if text.startswith("```"):
        text = text.replace("```json", "").replace("```", "").strip()

    return json.loads(text)


def format_time(seconds):
    seconds = float(seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60

    return f"{hours:02d}:{minutes:02d}:{secs:05.2f}"


def ass_color(hex_color):
    color = hex_color.strip("#")

    if len(color) != 6:
        color = "FFFFFF"

    return "&H00" + color[4:6] + color[2:4] + color[0:2]


def create_ass(plan, path):
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Default,Arial,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,4,2,5,40,40,80,1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"
    ]

    for scene in plan.get("scenes", []):
        start = format_time(scene.get("start", 0))
        end = format_time(scene.get("end", 3))
        text = str(scene.get("text", "")).replace("\n", "\\N")

        lines.append(
            f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}"
        )

    path.write_text("\n".join(lines), encoding="utf-8")


@app.post("/api/render")
async def render(
    file: UploadFile = File(...),
    plan: str = Form(...)
):
    ffmpeg = shutil.which("ffmpeg")

    if not ffmpeg:
        raise RuntimeError("FFmpeg is unavailable on this server")

    uid = uuid.uuid4().hex

    source = BASE / f"_{uid}{Path(file.filename or 'input.mp4').suffix}"
    subtitle = BASE / f"_{uid}.ass"
    output = OUT / f"{uid}.mp4"

    try:
        source.write_bytes(await file.read())

        data = json.loads(plan)

        create_ass(data, subtitle)

        command = [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-vf",
            f"ass={subtitle}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise RuntimeError(result.stderr[-3000:])

        return {
            "url": f"/renders/{output.name}"
        }

    finally:
        source.unlink(missing_ok=True)
        subtitle.unlink(missing_ok=True)
