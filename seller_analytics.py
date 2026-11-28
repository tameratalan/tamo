"""Offline seller report dashboard. No network requests or credentials."""
import csv
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from decimal import Decimal, InvalidOperation

def load_report(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"product_id", "views", "orders"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Gerekli sütunlar: product_id, views, orders")
        totals = {}
        for i, row in enumerate(reader, 2):
            product = (row["product_id"] or "").strip()
            try:
                views, orders = int(row["views"]), int(row["orders"])
                if not product or min(views, orders) < 0:
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValueError(f"Geçersiz veri: satır {i}") from None
            a, b = totals.get(product, (0, 0))
            totals[product] = (a + views, b + orders)
        return totals

def main():
    root = tk.Tk()
    root.title("TAMO | Satıcı Analitiği")
    root.geometry("920x580")
    root.configure(bg="#111827")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Treeview", rowheight=32, font=("Arial", 11))
    style.configure("Treeview.Heading", font=("Arial", 11, "bold"))
    tk.Label(root, text="Satıcı Analitiği", bg="#111827", fg="white", font=("Arial", 24, "bold")).pack(anchor="w", padx=24, pady=20)
    summary = tk.StringVar(value="CSV raporu yükleyin")
    tk.Label(root, textvariable=summary, bg="#111827", fg="#a5f3fc", font=("Arial", 14)).pack(anchor="w", padx=24)
    frame = ttk.Frame(root)
    frame.pack(fill="both", expand=True, padx=24, pady=20)
    cols = ("product", "views", "orders", "rate")
    table = ttk.Treeview(frame, columns=cols, show="headings")
    for col, label in zip(cols, ("Ürün ID", "Görüntülenme", "Sipariş", "Dönüşüm")):
        table.heading(col, text=label)
        table.column(col, width=150)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    def choose():
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            data = load_report(path)
        except (OSError, UnicodeError, ValueError, csv.Error) as exc:
            messagebox.showerror("Rapor hatası", str(exc))
            return
        table.delete(*table.get_children())
        for product, (views, orders) in sorted(data.items(), key=lambda x: -x[1][0]):
            rate = f"{orders / views:.2%}" if views else "—"
            table.insert("", "end", values=(product, views, orders, rate))
        summary.set(f"{len(data)} ürün  |  {sum(v for v,o in data.values()):,} görüntülenme  |  {sum(o for v,o in data.values()):,} sipariş")
    ttk.Button(root, text="CSV raporu yükle", command=choose).pack(anchor="w", padx=24, pady=(0,20))
    root.mainloop()

if __name__ == "__main__":
    main()
