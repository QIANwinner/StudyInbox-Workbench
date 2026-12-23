from pathlib import Path
import json,tkinter as tk, hashlib
from tkinter import messagebox
from courses import links_in
def main():
    config=json.loads(Path(__file__).with_name("settings.json").read_text(encoding="utf-8-sig"))
    parent=Path(config["root"])/"AI收件夹"
    window=tk.Tk()
    window.title("StudyInbox  ·  视频课程")
    window.geometry("640x360")
    window.configure(bg="#f1f6f7")
    def queue():
        urls=links_in(box.get("1.0","end"))
        if not urls:
            messagebox.showerror("未识别课程","请粘贴 B站单集或 YouTube 单条视频链接。");return
        if not parent.is_dir() or not config.get("video"):
            messagebox.showerror("未找到收件夹","请先运行 Setup.cmd 完成新版配置。");return
        body="\n".join(urls)+"\n"
        filename=parent/("课程-"+hashlib.sha256(body.encode()).hexdigest()[:16]+".links")
        if not filename.exists():
            with filename.open("x",encoding="utf-8") as f:f.write(body)
        messagebox.showinfo("已投放",f"{len(urls)} 条链接已放入收件夹。请保持 Start.cmd 运行，重复链接会跳过。")
        window.destroy()
    tk.Label(window,text="添加课程链接",font=("Microsoft YaHei UI",16,"bold"),fg="#16334a",bg="#f1f6f7").pack(anchor="w",padx=24,pady=(18,4))
    tk.Label(window,text="B 站或 YouTube，每行一条。仅提交有权处理和上传的内容。",bg="#f1f6f7",fg="#284654").pack(anchor="w",padx=24,pady=4)
    box=tk.Text(window,wrap="word",font=("Consolas",11),padx=12,pady=12,relief="flat",height=7)
    box.pack(fill="both",expand=True,padx=24,pady=10);box.focus_set()
    tk.Button(window,text="加入收件夹",command=queue,bg="#09665e",fg="white",font=("Microsoft YaHei UI",11,"bold"),padx=22,pady=6,relief="flat").pack(anchor="e",padx=24,pady=(2,18))
    window.mainloop()
if __name__=="__main__":main()
