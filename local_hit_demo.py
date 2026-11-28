"""Offline simulation only: no HTTP, tokens, or marketplace interactions."""
import tkinter as tk
from tkinter import ttk

def main():
    root = tk.Tk()
    root.title("TAMO | 3 Denemelik Simülasyon")
    root.geometry("560x380")
    root.configure(bg="#111827")
    count = 0
    status = tk.StringVar(value="0 / 3 deneme")
    tk.Label(root, text="Yerel hit simülasyonu", font=("Arial", 20, "bold"), bg="#111827", fg="white").pack(pady=20)
    tk.Label(root, text="Gerçek siteye istek gönderilmez.", bg="#111827", fg="#a5f3fc").pack()
    ttk.Label(root, textvariable=status).pack(pady=12)
    progress = ttk.Progressbar(root, maximum=3, length=400)
    progress.pack(pady=8)
    log = tk.Listbox(root, height=5, width=60)
    log.pack(pady=10)
    def attempt():
        nonlocal count
        if count >= 3:
            return
        count += 1
        progress["value"] = count
        log.insert("end", f"Deneme {count}: yerel simülasyon tamamlandı")
        status.set(f"{count} / 3 deneme")
        if count == 3:
            button.configure(state="disabled")
            status.set("3 / 3 — simülasyon limiti doldu")
    button = ttk.Button(root, text="Simülasyon denemesi", command=attempt)
    button.pack(pady=8)
    root.mainloop()

if __name__ == "__main__":
    main()
