"""Tombola natalizia: finestra di controllo (PC) + finestra di proiezione.
Solo libreria standard; Pillow (pip install pillow) serve solo per l'immagine di sfondo."""

import glob
import json
import math
import os
import random
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None

CFG = "tombola_config.json"
DEFAULT = {
    "mode": "manual",  # "manual": clicchi i numeri sul PC | "auto": estrae il programma (tasto Estrai / barra spaziatrice)
    "numbers": 100,
    "show_prize": True,  # mostra sul proiettore per cosa si gioca
    "animation_ms": 4000,  # per quanto tempo il numero estratto resta in grande prima della tabella
    "snow": True,  # neve che cade sul proiettore
    "projector_geometry": "1280x720+0+0",  # LxA+X+Y: X = larghezza del monitor principale
    "projector_fullscreen": False,  # F11 sulla finestra di proiezione per alternare
}
PRIZES = ["Ambo", "Terna", "Quaterna", "Cinquina", "Tombola"]
BG, CELL, RED, GOLD, WHITE, DIM = (
    "#0d3b2e",
    "#17604a",
    "#c8102e",
    "#ffd24a",
    "#ffffff",
    "#7fb59f",
)
LIGHTS = [RED, GOLD, WHITE, "#3fa6e0"]
FRAME = 33  # ms per fotogramma
NEVE = 80
FONT = "Comic Sans MS"


def load_cfg():
    user = json.load(open(CFG)) if os.path.exists(CFG) else {}
    cfg = {k: user.get(k, v) for k, v in DEFAULT.items()}
    if cfg != user:
        json.dump(cfg, open(CFG, "w"), indent=2)
    return cfg


class Tombola:
    def __init__(self, root):
        self.root, self.cfg = root, load_cfg()
        self.drawn, self.prize, self.busy, self.t, self.num, self.bg, self.frame = (
            [],
            0,
            False,
            0,
            0,
            False,
            0,
        )
        self.bg_key = self.bg_tk = None
        self.flakes = [
            [
                random.random(),
                random.random(),
                random.uniform(1, 2.2) if i < 60 else random.uniform(2.5, 4.2),
                random.uniform(0.0015, 0.003)
                if i < 60
                else random.uniform(0.004, 0.007),
                random.uniform(0, 6.28),
            ]
            for i in range(NEVE)
        ]
        os.makedirs("runs", exist_ok=True)
        self.path = self.new_path()

        # --- proiezione ---
        self.proj = tk.Toplevel(root)
        self.proj.title("Tombola - Proiezione")
        self.proj.geometry(self.cfg["projector_geometry"])
        self.proj.protocol("WM_DELETE_WINDOW", root.destroy)
        self.proj.bind(
            "<F11>",
            lambda e: self.proj.attributes(
                "-fullscreen", not self.proj.attributes("-fullscreen")
            ),
        )
        self.cv = tk.Canvas(self.proj, bg=BG, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        if self.cfg["projector_fullscreen"]:
            self.proj.update()
            self.proj.attributes("-fullscreen", True)

        # --- controllo ---
        root.title("Tombola - Controllo")
        top = tk.Frame(root)
        top.pack(pady=6)
        self.pv = tk.IntVar(value=0)
        for i, p in enumerate(PRIZES):
            tk.Radiobutton(
                top,
                text=p,
                variable=self.pv,
                value=i,
                indicatoron=False,
                padx=10,
                pady=4,
                command=self.set_prize,
            ).pack(side="left", padx=2)
        grid = tk.Frame(root)
        grid.pack(padx=8, pady=4)
        self.cells = {}
        for n in range(1, (self.cfg["numbers"] + 1)):
            l = tk.Label(
                grid,
                text=n,
                width=4,
                height=2,
                relief="raised",
                font=("Helvetica", 14, "bold"),
            )
            l.grid(row=(n - 1) // 10, column=(n - 1) % 10, padx=1, pady=1)
            l.bind("<Button-1>", lambda e, n=n: self.click(n))
            self.cells[n] = l
        self.info = tk.Label(root, font=("Helvetica", 12))
        self.info.pack()
        self.silent = tk.BooleanVar()
        for row in (
            (
                (("Estrai (spazio)", self.extract),)
                if self.cfg["mode"] == "auto"
                else ()
            ),
            (("Annulla ultimo", self.undo), ("Sfondo on/off", self.toggle_bg)),
            (("Carica...", self.load_dialog), ("Nuova partita", self.new)),
        ):
            bar = tk.Frame(root)
            bar.pack(pady=3)
            for txt, cmd in row:
                tk.Button(bar, text=txt, command=cmd).pack(side="left", padx=4)
            if row and row[0][0] == "Annulla ultimo":
                tk.Checkbutton(
                    bar,
                    text="Aggiunta silenziosa (senza animazione)",
                    variable=self.silent,
                ).pack(side="left")
        if self.cfg["mode"] == "auto":
            root.bind("<space>", lambda e: self.extract())

        self.refresh()
        self.loop()
        runs = sorted(glob.glob(os.path.join("runs", "tombola_*.json")))
        if runs:
            root.update()
            if messagebox.askyesno(
                "Ripristino",
                f"Riprendere l'ultima partita?\n{os.path.basename(runs[-1])}",
            ):
                self.load(runs[-1])

    # --- persistenza ---
    def new_path(self):
        return os.path.join(
            "runs", datetime.now().strftime("tombola_%Y-%m-%d_%H-%M-%S.json")
        )

    def save(self):
        tmp = self.path + ".tmp"
        json.dump({"prize": self.prize, "drawn": self.drawn}, open(tmp, "w"))
        os.replace(
            tmp, self.path
        )  # scrittura atomica: niente file corrotti in caso di crash

    def load(self, path):
        try:
            d = json.load(open(path))
            drawn = [int(n) for n in d["drawn"]]
            assert len(set(drawn)) == len(drawn) and all(
                1 <= n <= self.cfg["numbers"] for n in drawn
            )
            prize = int(d.get("prize", 0))
        except Exception as e:
            return messagebox.showerror("Errore", f"File non valido: {e}")
        self.path, self.drawn, self.prize = path, drawn, min(prize, len(PRIZES) - 1)
        self.pv.set(self.prize)
        self.refresh()

    def load_dialog(self):
        p = (
            None
            if self.busy
            else filedialog.askopenfilename(
                initialdir="runs", filetypes=[("Partita", "*.json")]
            )
        )
        if p:
            self.load(p)

    # --- logica ---
    def click(self, n):
        if self.busy or n in self.drawn:
            return
        if self.silent.get():
            self.add(n)
        elif self.cfg["mode"] == "manual":
            self.extract(n)

    def add(self, n):
        self.drawn.append(n)
        self.save()
        self.refresh()

    def extract(self, n=None):
        if self.busy or len(self.drawn) >= self.cfg["numbers"]:
            return

        if n is None:
            available = [
                x for x in range(1, self.cfg["numbers"] + 1) if x not in self.drawn
            ]
            if not available:
                return
            n = random.choice(available)

        if n in self.drawn or not 1 <= n <= self.cfg["numbers"]:
            return

        self.add(n)

        self.num = n
        self.t = 0
        self.bg = False

        duration = max(0, int(self.cfg["animation_ms"]))

        self.busy = duration > 0

        if self.busy:
            self.animation_start = time.monotonic()
            self.root.after(duration, self.finish_animation)

    def undo(self):
        if not self.busy and self.drawn:
            self.drawn.pop()
            self.save()
            self.refresh()

    def new(self):
        if not self.busy and messagebox.askyesno(
            "Nuova partita", "Azzerare i numeri estratti?"
        ):
            self.path, self.drawn, self.prize = self.new_path(), [], 0
            self.pv.set(0)
            self.refresh()

    def set_prize(self):
        self.prize = self.pv.get()
        if self.drawn:
            self.save()

    def bg_file(s):
        return next(
            (
                f
                for f in ("background.png", "background.jpg", "background.jpeg")
                if os.path.exists(f)
            ),
            None,
        )

    def toggle_bg(self):
        if self.busy:
            return
        if not self.bg and (Image is None or not self.bg_file()):
            return messagebox.showerror(
                "Sfondo",
                "Serve Pillow (pip install pillow) e un file background.png/jpg "
                "nella cartella da cui lanci il programma.",
            )
        self.bg, self.bg_key = not self.bg, None

    def finish_animation(self):
        if not self.busy:
            return

        self.t = self.cfg["animation_ms"]
        self.busy = False
        self.draw()

    # --- grafica ---
    def refresh(self):
        last = self.drawn[-1] if self.drawn else None
        for n, l in self.cells.items():
            l.config(
                bg=GOLD if n == last else RED if n in self.drawn else "#e8e8e8",
                fg="black" if n == last else "white" if n in self.drawn else "black",
            )
        self.info.config(
            text=f"Estratti: {len(self.drawn)}/{self.cfg['numbers']}  Ultimo: {last or '-'}"
        )

    def loop(self):
        self.frame += 1

        # Aggiornamento neve soltanto se attiva
        if self.cfg["snow"]:
            for f in self.flakes:
                f[1] += f[3]

                if f[1] > 1:
                    f[1] = 0
                    f[0] = random.random()

        if self.busy:
            self.t = min(
                self.cfg["animation_ms"],
                (time.monotonic() - self.animation_start) * 1000,
            )

        self.draw()
        self.root.after(FRAME, self.loop)

    def bauble(self, x, y, R, fill, width=None):
        cv = self.cv
        cv.create_rectangle(
            x - R * 0.2, y - R * 1.2, x + R * 0.2, y - R * 0.9, fill=GOLD, outline=""
        )
        cv.create_oval(
            x - R,
            y - R,
            x + R,
            y + R,
            fill=fill,
            outline=GOLD,
            width=width or max(2, int(R * 0.05)),
        )
        cv.create_oval(
            x - R * 0.6,
            y - R * 0.7,
            x - R * 0.25,
            y - R * 0.4,
            fill="#e85a70",
            outline="",
        )

    def pill(self, x1, y1, x2, y2, **kw):
        r = (y2 - y1) / 2
        self.cv.create_polygon(
            x1 + r,
            y1,
            x1 + r,
            y1,
            x2 - r,
            y1,
            x2 - r,
            y1,
            x2,
            y1,
            x2,
            y1 + r,
            x2,
            y1 + r,
            x2,
            y2 - r,
            x2,
            y2 - r,
            x2,
            y2,
            x2 - r,
            y2,
            x2 - r,
            y2,
            x1 + r,
            y2,
            x1 + r,
            y2,
            x1,
            y2,
            x1,
            y2 - r,
            x1,
            y2 - r,
            x1,
            y1 + r,
            x1,
            y1 + r,
            x1,
            y1,
            smooth=True,
            **kw,
        )

    def draw(self):
        cv = self.cv
        W, H = cv.winfo_width(), cv.winfo_height()
        cv.delete("all")
        if self.bg and not self.busy:
            if self.bg_key != (W, H):
                im = Image.open(self.bg_file()).convert("RGB")
                k = max(W / im.width, H / im.height)
                im = im.resize((math.ceil(im.width * k), math.ceil(im.height * k)))
                l, t = (im.width - W) // 2, (im.height - H) // 2
                self.bg_tk, self.bg_key = (
                    ImageTk.PhotoImage(im.crop((l, t, l + W, t + H))),
                    (W, H),
                )
            return cv.create_image(0, 0, anchor="nw", image=self.bg_tk)

        # ghirlanda
        gh = H * 0.05
        pts = [
            (i * W / 24, gh * (0.15 + 2.8 * (i % 6 / 6) * (1 - i % 6 / 6)))
            for i in range(25)
        ]

        cv.create_line(pts, fill="#3fa66f", width=3, smooth=True)

        for i, (x, y) in enumerate(pts):
            r = gh * 0.17

            # Alternanza dei colori
            base = LIGHTS[(i + self.frame // 8) % len(LIGHTS)]

            # Luminosità indipendente per ogni lampadina
            brightness = 0.72 + 0.28 * (
                0.5 + 0.5 * math.sin(self.frame * 0.12 + i * 0.8)
            )

            color = "#" + "".join(
                f"{int(int(base[j : j + 2], 16) * brightness):02x}" for j in (1, 3, 5)
            )

            cv.create_oval(
                x - r, y + gh * 0.1, x + r, y + gh * 0.1 + 2 * r, fill=color, outline=""
            )

        # premio in palio
        y0 = gh
        if self.cfg["show_prize"]:
            bar, w = H * 0.11, W

            x1, y1 = w * 0.05, y0 + 6
            x2, y2 = w * 0.95, y0 + bar - 6

            # bordo esterno dorato
            self.pill(x1, y1, x2, y2, fill="#b68b35", outline="#fff0bd", width=2)

            # interno rosso
            self.pill(
                x1 + 4,
                y1 + 4,
                x2 - 4,
                y2 - 4,
                fill="#8f1725",
                outline="#d9aa48",
                width=2,
            )

            # decorazioni laterali
            for x in (x1 + bar * 0.45, x2 - bar * 0.45):
                cy_banner = (y1 + y2) / 2
                d = bar * 0.075
                cv.create_polygon(
                    x,
                    cy_banner - d,
                    x + d,
                    cy_banner,
                    x,
                    cy_banner + d,
                    x - d,
                    cy_banner,
                    fill=GOLD,
                    outline="",
                )

            # premio
            cv.create_text(
                W / 2,
                y0 + bar * 0.5,
                text=PRIZES[self.prize].upper(),
                fill=WHITE,
                font=(FONT, -int(min(bar * 0.37, w / 6.5)), "bold"),
            )

            y0 += bar

        bh, cx, cy = H - y0, W / 2, y0 + (H - y0) / 2
        m = min(W, bh)

        bh, cx, cy = H - y0, W / 2, y0 + (H - y0) / 2
        m = min(W, bh)

        if self.busy:
            R = m * 0.3 * (1 - (1 - min(1, self.t / 500)) ** 3)

            # pulsazione delicata
            R *= 1 + 0.012 * math.sin(self.frame * 0.10)

            self.bauble(cx, cy + R * 0.1, R, RED, width=max(3, int(R * 0.06)))

            cv.create_text(
                cx,
                cy + R * 0.1,
                text=self.num,
                fill=WHITE,
                font=(FONT, -max(8, int(R)), "bold"),
            )

            # luci rotanti
            for k in range(12):
                b = self.t * 0.003 + k * math.pi / 6
                x = cx + R * 1.45 * math.cos(b)
                y = cy + R * 1.45 * math.sin(b)
                r = R * 0.09

                color = LIGHTS[(k + self.frame // 6) % len(LIGHTS)]

                cv.create_oval(x - r, y - r, x + r, y + r, fill=color, outline="")
        else:  # tabella
            cw, ch, last = (
                W / 10,
                bh / math.ceil(self.cfg["numbers"] / 10),
                self.drawn[-1] if self.drawn else None,
            )
            for n in range(1, (self.cfg["numbers"] + 1)):
                r_, c_ = divmod(n - 1, 10)
                x, y, r, on = (
                    (c_ + 0.5) * cw,
                    y0 + (r_ + 0.5) * ch,
                    min(cw, ch) * 0.46,
                    n in self.drawn,
                )
                if n == last:
                    r *= 1.03 + 0.04 * math.sin(self.frame * 0.2)
                cv.create_oval(
                    x - r,
                    y - r,
                    x + r,
                    y + r,
                    width=3 if n == last else 2,
                    fill=GOLD if n == last else RED if on else CELL,
                    outline=WHITE if n == last else GOLD if on else "",
                )
                cv.create_text(
                    x,
                    y,
                    text=n,
                    font=(FONT, -int(r * 0.9), "bold"),
                    fill=BG if n == last else WHITE if on else DIM,
                )

        # neve
        for fx, fy, r, _, ph in self.flakes if self.cfg["snow"] else ():
            x, y = (fx + 0.01 * math.sin(self.frame * 0.03 + ph)) * W, fy * H
            cv.create_oval(x - r, y - r, x + r, y + r, fill=WHITE, outline="")


if __name__ == "__main__":
    root = tk.Tk()
    Tombola(root)
    root.mainloop()
