"""Synthetic course, simulated remote services, actual media files. No credentials, no network."""
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import time,tempfile,subprocess,base64,json
import study as m, courses as v, drills, enrich
with tempfile.TemporaryDirectory() as td:
    w=Path(td)
    m.DB=w/"local-state";m.DB.mkdir()
    m.CONFIG=w/"settings.json"
    c=dict(root=td,profile="demo",model="Basic",fields=["Front","Back"],cloud=True,
           daily=12,speech=True,practice=True,video=True)
    m.put(m.CONFIG,c)
    yt="https://www.youtube.com/watch?v=abc1234defg"
    bili="https://www.bilibili.com/video/BV1xx411c7mD/?p=3"
    f=w/"课堂.txt"
    f.write_text("链接 https://youtu.be/abc1234defg?t=190\n"+yt+"&list=XXX\n"+bili+"&ref=abc",encoding="utf-8")
    assert v.urls(f)==[yt,bili] and not v.canonical("https://notyoutube.com/watch?v=abc1234defg")
    assert not v.canonical("https://www.youtube.com@localhost/watch?v=abc1234defg")
    assert not v.canonical("https://127.0.0.1/abc")
    urlfile=w/"url.url"
    urlfile.write_text("[InternetShortcut]\nURL="+bili,encoding="utf-16")
    assert v.urls(urlfile)==[bili]
    srt=w/"课堂.srt";mp4=srt.with_suffix(".mp4")
    srt.write_text("1\n00:00:00,000 --> 00:00:01,200\nVoltage equals current times resistance.\n\n2\n00:00:01,300 --> 00:00:02,900\n电压等于电流乘以电阻。\n",encoding="utf-8")
    args=[enrich.ffmpeg(),"-nostdin","-v","error"]
    subprocess.run(args+["-f","lavfi","-i","color=c=blue:s=320x200:r=5","-f","lavfi","-i","sine=440","-t","3","-c:v","mpeg4","-c:a","aac",str(mp4)],check=True)
    assert v.frame(mp4,1).startswith(b"\xff\xd8")
    assert len(v.cues(srt))==2
    vtt=w/"a.vtt";vtt.write_text("WEBVTT\n\n00:02:10.500 --> 00:02:15.000\n<c.green>Angular frequency</c> is measured in radians per second.\n\n00:02:15.000 --> 00:02:17.000\nAngular frequency is measured in radians per second.\n",encoding="utf-8")
    assert len(v.cues(vtt))==1
    site=w/"remote";site.mkdir()
    def sub_mock(cmd,**kw):
        assert "--no-playlist" in cmd and cmd[-1] in (yt,bili)
        (kw["cwd"]/"media.en.vtt").write_bytes(vtt.read_bytes())
        return SimpleNamespace(returncode=0)
    with patch.object(v.subprocess,"run",sub_mock):
        remote=v.Course(None,site,m.put,m.get,m.say,yt)
        assert remote.link(1)==yt+"&t=130"
        assert remote.label(1)=="00:02:10–00:02:15"
        site2=w/"bili";site2.mkdir()
        assert v.Course(None,site2,m.put,m.get,m.say,bili).link(1)==bili+"&t=130"
    fake=SimpleNamespace(transcribe=lambda *args,**kwargs:([SimpleNamespace(start=.1,end=1.7,text="Test.")],None))
    with patch.object(v,"whisper",lambda:fake):
        assert v.transcribe(mp4,site,m.put,m.get,m.say)[0][2]=="Test."
    assert v.transcribe(mp4,site,m.put,m.get,m.say)[0][2]=="Test."
    cards=[];media={};requests=[];syncs=[]
    now=int(time.time()*1000)
    def api(action,**params):
        if action=="getActiveProfile":return "demo"
        if action=="modelFieldNames":return c["fields"]
        if action=="createDeck":return 5
        if action=="findNotes":return []
        if action=="storeMediaFile":
            name=params["filename"];media[name]=base64.b64decode(params["data"])
            return name
        if action=="addNote":
            note=params["note"]
            assert all("[sound:" in note['fields'][name] for name in c["fields"])
            cards.append(note)
            return len(cards)
        if action=="sync":syncs.append(True);return
        if action=="findCards":
            assert "rated:7:1" in params["query"] and "-tag:SI_Drill" in params["query"]
            return [110,111,112,113]
        if action=="cardsToNotes":return [1,2,3,4]
        if action=="notesInfo":
            return [dict(tags=cards[0]["tags"],cards=[110]),dict(tags=["other"],cards=[111]),
                    dict(tags=["studyinbox_"+"a"*28],cards=[112]),dict(tags=cards[0]["tags"]+["SI_Drill"],cards=[113])]
        if action=="getReviewsOfCards":return {"110":[{"id":now,"ease":1}],"111":[{"id":now,"ease":1}],"112":[{"id":now,"ease":2}],"113":[{"id":now,"ease":1}]}
        raise AssertionError(action)
    def ask(work,imgs,text,schema=None):
        questions=dict(question="What is Ohm's law?",answer="$V=IR$",reason="导体条件不变。",spoken_question="What is Ohm's law?",spoken_answer="Voltage equals current times resistance.")
        requests.append(text)
        if schema:
            assert not imgs and "Ohm" in text
            new=dict(question="What is the voltage across two ohms carrying three amperes?",answer="Six volts.",reason="代入欧姆定律。",spoken_question="What is the voltage across two ohms carrying three amperes?",spoken_answer="Six volts.")
            return dict(exercises=[questions,new])
        assert imgs[0].exists() and "字幕" in text
        return dict(title="欧姆定律",lesson="本节重点",unclear=[],branches=[dict(label="公式",points=["电压等于电流乘以电阻","V = IR"]),dict(label="条件",points=["温度不变"])],
                    cards=[dict(questions,page=1,evidence="Voltage equals current",diagram=True)])
    with patch.object(m,"api",api),patch.object(m,"account",lambda:None),patch.object(m,"ask",ask):
        m.process(c,mp4,m.digest(mp4))
        assert len(cards)==1 and "00:00:00" in cards[0]["fields"]["Back"]
        canvas=next(w.rglob("*.canvas"));data=m.get(canvas)
        assert len(data["nodes"])==6 and len(data["edges"])==5
        ids={n["id"] for n in data["nodes"]}
        assert len(ids)==6 and all(edge["fromNode"] in ids and edge["toNode"] in ids for edge in data["edges"])
        assert canvas.with_suffix(".md").read_text(encoding="utf-8").count(".canvas")==1
        assert len(drills.events(m))==1
        drills.refresh(m,c);drills.refresh(m,c)
        assert len(cards)==2 and len(requests)==4 and len(syncs)==2
        assert "SI_Drill" in cards[-1]["tags"] and "AI错题强化" in cards[-1]["deckName"]
        assert len(list((w/"AI学习笔记"/"错题强化").glob("*.md")))==1
        assert sum(n.endswith(".mp3") for n in media)==4 and sum(n.endswith(".png") for n in media)==1
        for name,b in media.items():
            if name.endswith(".mp3"):
                r=subprocess.run(args+["-i","-","-f","s16le","-"],input=b,capture_output=True,check=True)
                assert len(r.stdout)>9600 and len(set(r.stdout))>12
    print("PASS: real video, subtitles, sampled frame, Canvas topology, 4 playable MP3 files, drill filters and dedup, simulated URL sources, ASR and AI/Anki responses.")
