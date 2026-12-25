"""Turn public course links, audio, video and subtitle files into dated course segments."""
import gc, re, json, subprocess, sys, tempfile, html, textwrap, wave
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
from enrich import ffmpeg
import notify

def _pdf():
    import pymupdf
    return pymupdf

def __getattr__(name):
    if name=="pdf":
        m=_pdf()
        globals()["pdf"]=m
        return m
    raise AttributeError(name)

LINKS={".url",".txt",".links"}
SUBS={".vtt",".srt",".json3"}
MEDIA={".mp4",".mkv",".webm",".mov",".m4v",".flv",".aac",".m4a",".wav",".mp3",".ogg",".opus",".flac"}
def canonical(raw):
    u=urlsplit(raw);host=(u.hostname or "").lower()
    if u.scheme not in ("http","https") or u.username or u.password or u.port:return ""
    pieces=[p for p in u.path.split("/") if p];query=parse_qs(u.query)
    if host in ("www.youtube.com","m.youtube.com","youtube.com","youtu.be","music.youtube.com"):
        vid=""
        if host=="youtu.be" and pieces:vid=pieces[0]
        elif pieces==["watch"]:vid=query.get("v",[""])[0]
        elif len(pieces)>1 and pieces[0] in ("embed","shorts","live"):vid=pieces[1]
        if re.fullmatch(r"[a-zA-Z0-9_-]{11}",vid):return "https://www.youtube.com/watch?v="+vid
    if host in ("bilibili.com","www.bilibili.com","m.bilibili.com") and len(pieces)>=2 and pieces[0]=="video":
        num=query.get("p",["1"])[0]
        if re.fullmatch(r"BV[A-Za-z0-9]{10}|av[0-9]+",pieces[1]) and re.fullmatch(r"[1-9]\d{0,4}",num):
            return "https://www.bilibili.com/video/"+pieces[1]+"/?p="+num
    if host=="b23.tv" and pieces and re.fullmatch("[a-zA-Z0-9_-]+",pieces[0]):return "https://b23.tv/"+pieces[0]
    return ""
def urls(path):
    raw=path.read_bytes()
    text=raw.decode("utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig",errors="replace")
    return links_in(text)
def links_in(text):
    return list(dict.fromkeys(url for r in re.findall(r'https?://[^\s<>"，。；【】）]+',text) if (url:=canonical(r.rstrip(").,;")))))
def bilibili_base(text):
    for url in links_in(text or ""):
        m=re.match(r"^(https://www\.bilibili\.com/video/(?:BV[A-Za-z0-9]{10}|av[0-9]+))",url)
        if m:return m.group(1)
    m=re.search(r"\b(BV[A-Za-z0-9]{10})\b",text or "")
    if m:return "https://www.bilibili.com/video/"+m.group(1)
    return ""
def expand_bilibili_parts(text,start_p,end_p,max_parts=30):
    base=bilibili_base(text)
    if not base:raise ValueError("未在输入中找到有效的 B站 BV / av 视频链接。")
    start_p=int(start_p);end_p=int(end_p)
    if start_p<1 or end_p<start_p:raise ValueError("分 P 范围无效，请确保 1 ≤ 起始 P ≤ 结束 P。")
    if end_p-start_p+1>max_parts:raise ValueError(f"单次最多展开 {max_parts} 集分 P，请分批投放以防误占额度。")
    return [f"{base}/?p={p}" for p in range(start_p,end_p+1)]
def bilibili_part_count(text):
    base=bilibili_base(text)
    if not base:raise ValueError("未识别到 B站 BV / av 链接。")
    vid=base.rsplit("/",1)[-1]
    query=("bvid="+vid) if vid.startswith("BV") else ("aid="+vid[2:])
    from urllib.request import Request,urlopen
    req=Request("https://api.bilibili.com/x/player/pagelist?"+query,headers={"User-Agent":"Mozilla/5.0"})
    with urlopen(req,timeout=8) as resp:
        data=json.loads(resp.read().decode("utf-8","replace"))
    if data.get("code")!=0 or not isinstance(data.get("data"),list):
        raise RuntimeError(data.get("message") or "无法获取 B站分 P 列表")
    parts=[{"page":int(x.get("page",i+1)),"title":str(x.get("part","")).strip()} for i,x in enumerate(data["data"])]
    return {"base":base,"vid":vid,"count":len(parts),"parts":parts[:50]}
def fetch_title(url):
    if not url:return ""
    try:
        args=[sys.executable,"-m","yt_dlp","--ignore-config","--no-playlist","--no-warnings",
              "--skip-download","--socket-timeout","15","--print","%(title)s","--",url]
        r=subprocess.run(args,capture_output=True,timeout=25,stdin=subprocess.DEVNULL)
        out=(getattr(r,"stdout",b"") or b"").decode("utf-8","replace").strip()
        if getattr(r,"returncode",1)==0 and out:
            first=out.splitlines()[0].strip()
            if first and first.upper()!="NA":return first[:120]
    except Exception:pass
    return ""
def ts(t):
    h,r=divmod(max(0,int(t)),3600);m,s=divmod(r,60)
    return f"{h:02d}:{m:02d}:{s:02d}"
def seconds(x):
    n=0.
    for el in x.replace(",",".").split(":"): n=n*60+float(el)
    return n
def cues(path):
    txt=path.read_text(encoding="utf-8-sig",errors="replace").replace("\r","")
    if txt.lstrip().startswith("{"):
        data=json.loads(txt)
        if "body" in data:
            items=[(e["from"],e["to"],e["content"]) for e in data["body"]]
        else:
            items=[(e["tStartMs"]/1000,(e["tStartMs"]+e.get("dDurationMs",2000))/1000,
                    "".join(seg.get("utf8","") for seg in e.get("segs",[]))) for e in data.get("events",[]) if "tStartMs" in e]
    else:
        items=[]
        for block in re.split(r"\n[ \t]*\n",txt.strip()):
            match=re.search(r"(?m)^ *([\d:.,]+)\s*-->\s*([\d:.,]+)[^\n]*\n([\s\S]+)",block)
            if match:items.append((seconds(match[1]),seconds(match[2]),match[3]))
    clean=[];prev=""
    for a,b,body in items:
        t=" ".join(html.unescape(re.sub(r"<[^>]*>","",body)).split())
        if not t or t==prev or b<a or a<0:continue
        orig=t
        for i in range(min(len(prev),len(t)),3,-1):
            if prev.endswith(t[:i]):t=t[i:].strip();break
        prev=orig
        if t:clean.append((float(a),float(b),t))
    return clean

def pull(state,url):
    def call(opts):
        args=[sys.executable,"-m","yt_dlp","--ignore-config","--no-playlist","--no-progress","--no-warnings",
               "--write-info-json","--retries","2","--socket-timeout","25","--max-filesize","1500M","-o","media.%(ext)s",*opts,"--",url]
        return subprocess.run(args,cwd=state,capture_output=True,timeout=2700,stdin=subprocess.DEVNULL)
    def cached():
        for p in sorted(state.glob("media.*")):
            if p.suffix in SUBS:
                try:
                    rows=cues(p)
                    if rows:return rows,None
                except (ValueError,KeyError,TypeError):pass
        for p in sorted(state.glob("media.*")):
            if p.suffix.lower() in MEDIA and p.stat().st_size>100:return [],p
    have=cached()
    if have:return have
    for group in ("zh-Hans,zh-CN,zh,ai-zh,zh-Hant,en-orig,en","orig,ai-en,zh-TW"):
        call(["--skip-download","--write-subs","--write-auto-subs","--sub-langs",group,"--sub-format","vtt/srt/json3/best"])
        have=cached()
        if have:return have
    call(["-f","bestaudio[ext=m4a]/bestaudio/best[height<=480]/worst"])
    have=cached()
    if have:return have
    raise RuntimeError("无法获取可用字幕或音频。检查公开链接、网络、yt-dlp 与 Deno，或投放已获授权的本地媒体或字幕。")

def _read_info_title(state):
    for p in sorted(Path(state).glob("*.info.json")):
        try:
            data=json.loads(p.read_text(encoding="utf-8",errors="replace"))
            t=str(data.get("title") or "").strip()
            p.unlink(missing_ok=True)
            if t and t.upper()!="NA":return t[:120]
        except Exception:
            p.unlink(missing_ok=True)
    return ""

_WHISPER_MODEL=None

def whisper():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError(
                "当前为轻量核心安装，未安装本地无字幕语音转写模块（faster-whisper）。"
                "如需转写无字幕视频，请在项目目录执行：.venv\\Scripts\\pip install -r requirements-asr.txt"
            ) from e
        _WHISPER_MODEL=WhisperModel("base",device="cpu",compute_type="int8")
    return _WHISPER_MODEL

def unload_whisper():
    """Release the loaded Whisper model & CTranslate2 buffers back to the OS immediately."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        _WHISPER_MODEL=None
        gc.collect()
        notify.trim_process_memory()

def transcribe(path,state,put,get,say,on_progress=None):
    rows=[];index=0;used_model=False
    try:
        while True:
            offset=index*600
            save=state/f"speech{index:05}.chunk"
            if not save.exists():
                say(f"本机转写 {ts(offset)} 起的音频，首用需下载多语言模型。")
                if on_progress:on_progress("transcribe",f"本机 Whisper 音频转写（{ts(offset)} 起）…",12,28,28,95)
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
                    out=Path(td)/"part.wav"
                    subprocess.run([ffmpeg(),"-nostdin","-loglevel","error","-ss",str(offset),"-i",str(path),
                                    "-t","600","-vn","-ar","16000","-ac","1","-c:a","pcm_s16le",str(out)],
                                   check=True,capture_output=True,timeout=900)
                    with wave.open(str(out)) as audio:
                        frames=audio.getnframes()
                        length=frames/audio.getframerate()
                        pcm=audio.readframes(frames)
                    batch=[]
                    if length>.1:
                        import numpy as np
                        samples=np.frombuffer(pcm,dtype=np.int16).astype(np.float32)/32768.0
                        used_model=True
                        segments,_=whisper().transcribe(samples,beam_size=3,vad_filter=True,condition_on_previous_text=False)
                        batch=[(round(s.start+offset,2),round(min(length,s.end)+offset,2),s.text.strip()) for s in segments if s.text.strip()]
                    put(save,dict(rows=batch,last=length<599.99))
            info=get(save);rows+=info["rows"];index+=1
            if info["last"]:break
    finally:
        if used_model:
            unload_whisper()
    if not rows:raise RuntimeError("未识别出人声，请提供同名 .srt 或 .vtt 字幕。")
    return rows

def split(rows):
    blocks=[];current=None
    for a,b,t in rows:
        for part in textwrap.wrap(t,960,break_on_hyphens=False):
            if not current or a-current["a"]>=100 or len(current["text"])+len(part)>1050:
                current={"a":a,"b":b,"text":part};blocks.append(current)
            else:
                current["text"]+=" "+part;current["b"]=max(current["b"],b)
    if not blocks:raise ValueError("没有有效的字幕或转写内容。")
    return blocks
def frame(media,t):
    if not media or media.suffix.lower() not in {".mp4",".mov",".m4v",".mkv",".webm",".flv"}:return None
    try:
        r=subprocess.run([ffmpeg(),"-nostdin","-v","error","-ss",str(t),"-i",str(media),"-frames:v","1","-vf","scale=960:-2","-f","image2pipe","-vcodec","mjpeg","-"],capture_output=True,timeout=45)
        if r.returncode==0 and r.stdout:return r.stdout
    except (OSError,subprocess.TimeoutExpired):pass
    return None

class Page:
    def __init__(self,d,index):
        self.block=d.blocks[index];self.idx=index;self.media=d.media;self._course=d
        self.rect=_pdf().Rect(0,0,940,1160)
    def get_text(self):
        return self.block["text"]
    def get_pixmap(self,**opts):
        b=self.block
        m_pdf=_pdf()
        with m_pdf.open() as tmp:
            p=tmp.new_page(width=940,height=1160)
            p.insert_text((30,42),f"Segment {self.idx+1}   |   {ts(b['a'])} - {ts(b['b'])}",fontname="hebo",fontsize=22)
            cache=getattr(self._course,"_frame_cache",None)
            if cache is not None and self.idx in cache:
                image=cache.pop(self.idx)
            else:
                image=frame(self.media,(b["a"]+b["b"])/2)
            if image:p.insert_image(m_pdf.Rect(30,64,910,538),stream=image)
            lines="\n".join(textwrap.wrap(b["text"],width=53))
            p.insert_textbox(m_pdf.Rect(30,555 if image else 90,910,1150),lines,fontname="china-s",fontsize=16,lineheight=1.38)
            return p.get_pixmap(**opts)
class Course:
    needs_pass=False
    def __init__(self,src,state,put,get,say,url="",on_progress=None):
        self.url=url;self.media=None;self.title="";self._frame_cache={}
        index=state/"segments.data"
        if src and src.suffix.lower() in MEDIA:self.media=src
        if index.exists():
            info=get(index);self.blocks=info["blocks"];self.mode=info["mode"];self.title=info.get("title","")
        else:
            if url:
                say("正在获取公开课程的字幕或音频…")
                if on_progress:on_progress("fetch","正在获取课程字幕或音频…",2,12,10,105)
                rows,audio=pull(state,url)
                self.title=_read_info_title(state) or fetch_title(url)
            elif src.suffix.lower() in SUBS:
                rows=cues(src);audio=None
            else:
                rows=[];audio=src
                for suffix in [".srt",".vtt",".json3"]:
                    side=src.with_suffix(suffix)
                    if side.is_file() and not side.is_symlink():
                        rows=cues(side)
                        if rows:break
            self.mode="字幕" if rows else "自动转写"
            if not rows and audio:rows=transcribe(audio,state,put,get,say,on_progress=on_progress)
            self.blocks=split(rows)
            put(index,dict(blocks=self.blocks,mode=self.mode,title=self.title))
            if url and audio and audio.parent==state:audio.unlink(missing_ok=True)
    def preload_frames(self,indices):
        if not self.media or len(indices)<=1:return
        def _grab(i):
            b=self.blocks[i]
            return i,frame(self.media,(b["a"]+b["b"])/2)
        with ThreadPoolExecutor(max_workers=min(4,len(indices))) as ex:
            for i,img in ex.map(_grab,indices):
                self._frame_cache[i]=img
    def label(self,i,j=None):
        return ts(self.blocks[i-1]['a'])+"–"+ts(self.blocks[(j or i)-1]['b'])
    def link(self,i):
        if not self.url:return ""
        return self.url+("&" if "?" in self.url else "?")+"t="+str(int(self.blocks[i-1]["a"]))
    def __enter__(self):return self
    def __exit__(self,*args):self._frame_cache.clear()
    def __len__(self):return len(self.blocks)
    def __getitem__(self,i):return Page(self,i)
