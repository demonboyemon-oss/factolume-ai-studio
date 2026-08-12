import os,json,shutil,subprocess,uuid
from pathlib import Path
from fastapi import FastAPI,UploadFile,File,Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI

BASE=Path(__file__).resolve().parent; OUT=BASE/"renders"; OUT.mkdir(exist_ok=True)
app=FastAPI(); app.mount("/static",StaticFiles(directory=BASE/"static"),name="static"); app.mount("/renders",StaticFiles(directory=OUT),name="renders")
@app.get("/")
def home(): return FileResponse(BASE/"static/index.html")

def ai():
    k=os.getenv("OPENAI_API_KEY")
    if not k: raise RuntimeError("OPENAI_API_KEY is not configured")
    return OpenAI(api_key=k)

@app.post("/api/transcribe")
async def transcribe(file:UploadFile=File(...)):
    p=BASE/("_"+uuid.uuid4().hex+Path(file.filename or "audio").suffix)
    try:
        p.write_bytes(await file.read())
        with p.open("rb") as f:
            r=ai().audio.transcriptions.create(model="whisper-1",file=f,response_format="verbose_json",timestamp_granularities=["word","segment"])
        d=r.model_dump() if hasattr(r,"model_dump") else dict(r)
        return {"text":d.get("text",""),"words":d.get("words",[]),"segments":d.get("segments",[])}
    finally:p.unlink(missing_ok=True)

SCHEMA={"type":"object","additionalProperties":False,"properties":{"scenes":{"type":"array","items":{"type":"object","additionalProperties":False,"properties":{"start":{"type":"number"},"end":{"type":"number"},"text":{"type":"string"},"emphasis":{"type":"array","items":{"type":"string"}},"animation":{"type":"string"},"size":{"type":"integer"},"position":{"type":"string"},"color":{"type":"string"}},"required":["start","end","text","emphasis","animation","size","position","color"]}},"background":{"type":"string"},"style_notes":{"type":"string"}},"required":["scenes","background","style_notes"]}

@app.post("/api/plan")
async def plan(p:dict):
    ins="""You are a professional TikTok/YouTube Shorts kinetic-typography editor. Use only the supplied transcript and timestamps. Group 1-5 spoken words per scene, keep timings within the supplied audio, emphasize important words, vary pop/zoom/slide/bounce/type, make the first 3 seconds a strong hook, and never invent spoken content. Return only the requested JSON."""
    r=ai().responses.create(model=os.getenv("OPENAI_EDITOR_MODEL","gpt-5.6"),instructions=ins,input=json.dumps(p,ensure_ascii=False),text={"format":{"type":"json_schema","name":"edit_plan","strict":True,"schema":SCHEMA}})
    return json.loads(r.output_text)

def tm(v):
    h=int(v//3600);m=int((v%3600)//60);s=v%60;return f"{h}:{m:02d}:{s:05.2f}"
def col(c):
    c=c.lstrip("#");c=c if len(c)==6 else "FFFFFF";return "&H00"+c[4:]+c[2:4]+c[:2]
def ass(plan,path):
    a=["[Script Info]","ScriptType: v4.00+","PlayResX: 1080","PlayResY: 1920","","[V4+ Styles]","Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding","Style: Fact,Nirmala UI,86,&H00FFFFFF,&H00FFFFFF,&H00101010,&H99000000,1,0,0,0,100,100,0,0,1,8,2,5,50,50,80,1","","[Events]","Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
    for s in plan["scenes"]:
        pos={"center":"\\an5","top":"\\an8","bottom":"\\an2"}.get(s["position"],"\\an5")
        a.append(f"Dialogue: 0,{tm(float(s['start']))},{tm(float(s['end']))},Fact,,0,0,0,,{{{pos}\\fs{max(40,min(120,int(s['size'])))}\\c{col(s['color'])}}}{s['text']}")
    path.write_text("\n".join(a),encoding="utf-8")

@app.post("/api/render")
async def render(file:UploadFile=File(...),plan:str=Form(...)):
    ff=shutil.which("ffmpeg")
    if not ff: raise RuntimeError("FFmpeg is unavailable on this server")
    uid=uuid.uuid4().hex; src=BASE/("_"+uid+Path(file.filename or "in.mp4").suffix); sub=BASE/("_"+uid+".ass"); out=OUT/(uid+".mp4")
    try:
        src.write_bytes(await file.read());ass(json.loads(plan),sub)
        q=subprocess.run([ff,"-y","-i",str(src),"-vf",f"ass={str(sub).replace(':','\\:')}","-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","192k","-movflags","+faststart",str(out)],capture_output=True,text=True)
        if q.returncode: raise RuntimeError(q.stderr[-2500:])
        return {"url":"/renders/"+out.name}
    finally: src.unlink(missing_ok=True);sub.unlink(missing_ok=True)
