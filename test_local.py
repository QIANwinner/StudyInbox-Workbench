"""No network, no real Codex call, no actual Anki access. Exercises real PDF rendering and queue behavior."""
import tempfile, shutil, json, base64, subprocess
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import study as m
with tempfile.TemporaryDirectory() as tmp:
    w=Path(tmp)
    m.DB=w/"queue";m.CONFIG=w/"settings.json"
    c=dict(root=tmp,model="Basic",fields=["Front","Back"],profile="demo",cloud=True,daily=1)
    m.put(m.CONFIG,c)
    src=w/"课堂样例_测验.pdf"
    with m.pdf.open() as doc:
        for i in range(1,11):
            pg=doc.new_page()
            pg.insert_text((40,50),f"Lesson {i}. All source pages use the following equation: voltage equals current times resistance.\nThis is an automatically created test page.")
        doc.save(src)
    k=m.digest(src)
    calls=[]; written={};active=[False];sync=[];media=[]
    def anki(action,**p):
        if not active[0]:raise OSError("Anki offline")
        if action=="getActiveProfile":return "demo"
        if action=="modelFieldNames":return c["fields"]
        if action=="createDeck":return 1
        if action=="findNotes":return [1] if p['query'][4:] in written else []
        if action=="storeMediaFile":
            assert base64.b64decode(p['data']).startswith(b'\x89PNG')
            media.append(1);return p['filename']
        if action=="addNote":
            note=p["note"];id=note["tags"][1];assert id not in written
            assert r'\(V=IR\)' in note["fields"]["Back"]
            written[id]=note
            if len(written)==1:raise TimeoutError("test interrupted after accepted note")
            return len(written)
        if action=="sync":sync.append(1);return
        raise ValueError(action)
    def reply(args,**kwargs):
        if "usage" in args:return subprocess.CompletedProcess(args,0,b"Gemini Models\tWeekly Limit Remaining\t99%\n",b"")
        d=kwargs["cwd"];img=sorted(list(d.glob("p*.jpg"))+list(d.glob("p*.png")));assert img
        assert (d/"prompt.txt").is_file() and (d/"format.json").is_file()
        n=1 if ((d/"p1.jpg").exists() or (d/"p1.png").exists()) else 9
        calls.append(n)
        card=dict(question=f"Exam {n}?",answer="$V=IR$",reason="电压",evidence="voltage equals current",page=n,diagram=True)
        data=dict(title="电路",lesson="本页要点",unclear=[n+1],cards=[card,card,dict(card,page=n+1,question="unknown"),dict(card,question="oops",evidence="extraneous")])
        out=json.dumps({"status":"SUCCESS","structured_output":data},ensure_ascii=False).encode("utf-8")
        return subprocess.CompletedProcess(args,0,out,b"")
    with patch.object(m,"api",anki),patch.object(m,"agy",lambda:"agy"),patch.object(m.subprocess,"run",reply):
        try:m.process(c,src,k)
        except m.Pause:pass
        else:raise AssertionError("budget not applied")
        assert calls==[1]
        c['daily']=12;m.put(m.CONFIG,c)
        m.process(c,src,k)
        assert calls==[1,1,9,9] and not written
        assert len(list(w.rglob("*.md")))==4 and any(p.name=="00_课程总览.md" for p in w.rglob("*.md"))
        assert m.get(m.DB/k/"000001.json")["held"]==[1,2]
        active[0]=True
        assert not m.pending(c) and len(written)==1
        assert m.pending(c) and len(written)==2 and len(sync)==len(media)==2
        m.dashboard(c)
        assert "2 / 2" in (w/"AI学习笔记"/"进度（程序生成）.md").read_text(encoding="utf-8")
        m.process(c,src,k)
        duplicate=w/"newname.pdf";shutil.copyfile(src,duplicate)
        m.process(c,duplicate,m.digest(duplicate))
        assert len(written)==2 and len(calls)==4 and m.digest(src)==k
        try:m.check(dict(c,profile="different"))
        except RuntimeError:pass
        else:raise AssertionError("wrong profile")
        try:m.clean(dict(title="a",lesson="b",unclear=[],cards=[dict(page=11,question="why")]),{1:"a"})
        except ValueError:pass
        else:raise AssertionError("out of range")
        for ext in ('png','webp','jpg'):
            image=w/("sample."+ext);Image.new("RGB",(300,400),"white").save(image)
            with m.document(image,w) as doc:assert len(doc)==1
        print("PASS: PDF + images, checkpoint, daily limit, tag dedup, offline queue, profile, page checks, note and media output")
