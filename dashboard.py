import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from seller_analytics import load_report

def main():
    root=tk.Tk()
    root.title("TAMO — Seller Studio")
    root.geometry("1180x760")
    root.minsize(850,550)
    root.configure(bg="#0b1220")
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure("Treeview",background="#162235",fieldbackground="#162235",foreground="#e2e8f0",rowheight=36,borderwidth=0)
    style.configure("Treeview.Heading",background="#223149",foreground="#ffffff",padding=10)
    style.map("Treeview",background=[("selected","#2563eb")])
    sidebar=tk.Frame(root,bg="#111b2d",width=210)
    sidebar.pack(side="left",fill="y")
    sidebar.pack_propagate(False)
    def label(parent,text,size=12,color="#e2e8f0",bg="#111b2d"):
        return tk.Label(parent,text=text,font=("Arial",size),fg=color,bg=bg,anchor="w")
    label(sidebar,"TAMO",26,"#60a5fa").pack(fill="x",padx=24,pady=(30,4))
    label(sidebar,"SELLER STUDIO",10,"#94a3b8").pack(fill="x",padx=24)
    label(sidebar,"  Genel bakış",14).pack(fill="x",padx=20,pady=(50,12))
    label(sidebar,"Yerel CSV analitiği",11,"#94a3b8").pack(side="bottom",pady=24)
    body=tk.Frame(root,bg="#0b1220")
    body.pack(side="left",fill="both",expand=True,padx=28,pady=24)
    label(body,"Performans paneli",24,bg="#0b1220").pack(fill="x")
    label(body,"Ürün raporları ve dönüşüm analizi",12,"#94a3b8","#0b1220").pack(fill="x",pady=(4,24))
    cards=tk.Frame(body,bg="#0b1220")
    cards.pack(fill="x")
    values=[]
    for i,title in enumerate(("Ürünler","Görüntülenme","Sipariş","Dönüşüm")):
        cards.columnconfigure(i,weight=1)
        c=tk.Frame(cards,bg="#162235",padx=16,pady=18)
        c.grid(row=0,column=i,sticky="nsew",padx=(0,8))
        label(c,title,11,"#94a3b8","#162235").pack(fill="x")
        v=tk.StringVar(value="—")
        values.append(v)
        tk.Label(c,textvariable=v,font=("Arial",23,"bold"),fg="white",bg="#162235").pack(anchor="w",pady=(8,0))
    toolbar=tk.Frame(body,bg="#0b1220")
    toolbar.pack(fill="x",pady=24)
    query=tk.StringVar()
    ttk.Entry(toolbar,textvariable=query,width=30).pack(side="left")
    data={}
    columns=("id","views","orders","rate")
    table=ttk.Treeview(body,columns=columns,show="headings")
    for col,title in zip(columns,("Ürün ID","Görüntülenme","Sipariş","Dönüşüm")):
        table.heading(col,text=title)
        table.column(col,width=130)
    def refresh(*args):
        table.delete(*table.get_children())
        for p,(v,o) in sorted(data.items(),key=lambda item:-item[1][0]):
            if query.get().casefold() in p.casefold():
                table.insert("","end",values=(p,v,o,f"{o/v:.2%}" if v else "—"))
    def choose():
        path=filedialog.askopenfilename(filetypes=[("CSV","*.csv")])
        if not path:return
        try: report=load_report(path)
        except (OSError,ValueError) as exc:
            messagebox.showerror("Rapor hatası",str(exc));return
        data.clear();data.update(report)
        v=sum(x[0] for x in data.values());o=sum(x[1] for x in data.values())
        for var,val in zip(values,(len(data),v,o,f"{o/v:.2%}" if v else "—")):var.set(str(val))
        refresh()
    ttk.Button(toolbar,text="CSV raporu yükle",command=choose).pack(side="right")
    query.trace_add("write",refresh)
    table.pack(fill="both",expand=True)
    root.mainloop()

if __name__=="__main__":
    main()
