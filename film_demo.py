"""Film demo: real HTTP requests confined to a private loopback server."""
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import Request, urlopen
import tkinter as tk
from tkinter import ttk

def main():
    tokens = [secrets.token_urlsafe(24) for _ in range(3)]
    unused = set(tokens)
    records = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if self.path != "/demo":
                code = 404
            elif token not in unused:
                code = 403
            else:
                unused.remove(token)
                records.append(time.time())
                code = 200
            body = json.dumps({"accepted":len(records),"limit":3}).encode()
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*args):
            pass
    server = HTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    root=tk.Tk()
    root.title("TAMO | Film HTTP Demo")
    root.geometry("850x520")
    root.configure(bg="#101827")
    tk.Label(root,text="HTTP VERIFICATION STUDIO",font=("Arial",23,"bold"),bg="#101827",fg="#60a5fa").pack(pady=24)
    tk.Label(root,text="LOCAL DEMO • 3 single-use test tokens",bg="#101827",fg="white").pack()
    status=tk.StringVar(value="0 / 3")
    tk.Label(root,textvariable=status,font=("Arial",30,"bold"),bg="#101827",fg="white").pack(pady=12)
    bar=ttk.Progressbar(root,maximum=3,length=650)
    bar.pack(pady=8)
    log=tk.Listbox(root,bg="#182538",fg="#e2e8f0",font=("Courier",12),height=8)
    log.pack(fill="both",expand=True,padx=24,pady=12)
    def run():
        button.configure(state="disabled")
        def worker():
            for i,token in enumerate(tokens,1):
                start=time.perf_counter()
                try:
                    req=Request(f"http://127.0.0.1:{server.server_port}/demo",data=b"",headers={"Authorization":"Bearer "+token},method="POST")
                    with urlopen(req,timeout=3) as response:
                        code=response.status
                        accepted=json.load(response)["accepted"]
                    line=f"Token {i:02d} | HTTP {code} | {(time.perf_counter()-start)*1000:.1f} ms | consumed"
                except Exception as exc:
                    accepted=len(records)
                    line=f"Token {i:02d} | ERROR: {type(exc).__name__}"
                def update(line=line,accepted=accepted):
                    log.insert("end",line)
                    bar.configure(value=accepted)
                    status.set(f"{accepted} / 3 verified by local server")
                root.after(0,update)
                time.sleep(0.65)
        threading.Thread(target=worker,daemon=True).start()
    button=ttk.Button(root,text="Start three-request demo",command=run)
    button.pack(pady=12)
    def close():
        server.shutdown()
        server.server_close()
        root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    root.mainloop()

if __name__=="__main__":
    main()
