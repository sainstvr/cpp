"""Coffee Control — a small, native Windows desktop demo for a coffee shop."""
from __future__ import annotations

import csv
import ctypes
import random
import sys
import time
from ctypes import wintypes
import threading
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

# Keep Tk widgets crisp on Windows high-DPI displays instead of allowing the
# desktop compositor to bitmap-scale the complete window.
if sys.platform == "win32":
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass

import tkinter as tk
from tkinter import ttk
from gigachat_client import GigaChatClient, GigaChatError

APP_DIR = Path(__file__).resolve().parent
DATA_FILE = APP_DIR / "sales.csv"
SEED = 142025
TODAY = date(2026, 12, 10)
MENU = [
    ("Эспрессо", "Кофе", 130), ("Американо", "Кофе", 160),
    ("Капучино", "Кофе", 240), ("Латте", "Кофе", 270),
    ("Раф", "Кофе", 310), ("Айс-латте", "Холодные напитки", 290),
    ("Лимонад", "Холодные напитки", 250), ("Чизкейк", "Десерты", 280),
    ("Круассан", "Еда", 190), ("Сэндвич", "Еда", 330),
    ("Брауни", "Десерты", 210), ("Матча-латте", "Холодные напитки", 320),
]
CATEGORIES = ["Все категории", "Кофе", "Холодные напитки", "Десерты", "Еда"]
PAYMENTS = ["Карта", "Наличные", "СБП"]
BG, CARD, INK, MUTED = "#F5F4EF", "#FFFFFF", "#1F3029", "#78827B"
GREEN, DEEP, ACCENT, LINE = "#37755B", "#173D30", "#D79A53", "#E7E8E1"


def make_sales() -> list[dict]:
    if DATA_FILE.exists():
        with DATA_FILE.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    rng = random.Random(SEED)
    sales = []
    start = TODAY - timedelta(days=179)
    weights = [0.18, 0.13, 0.22, 0.17, 0.07, 0.06, 0.04, 0.04, 0.04, 0.025, 0.015, 0.01]
    for offset in range(180):
        day = start + timedelta(days=offset)
        weekday = day.weekday()
        base = rng.randint(55, 75) if weekday != 3 else rng.randint(45, 59)
        for _ in range(base):
            hour = rng.choices(range(7, 22), weights=[2, 6, 9, 7, 3, 7, 10, 8, 4, 3, 4, 5, 4, 3, 2])[0]
            minute = rng.randrange(60)
            promo = int(rng.random() < 0.18)
            item_index = rng.choices(range(len(MENU)), weights=weights)[0]
            item, category, price = MENU[item_index]
            # Cold drinks are more likely in warmer months.
            if day.month in (5, 6, 7, 8, 9) and rng.random() < 0.28:
                item, category, price = rng.choice(MENU[5:7] + [MENU[11]])
            qty = 1 if rng.random() < 0.88 else 2
            paid = price * qty
            if promo:
                paid = round(paid * 0.9)
            sales.append({"datetime": datetime.combine(day, time(hour, minute)).strftime("%Y-%m-%d %H:%M:%S"),
                          "check_id": f"C{offset:03d}-{len(sales):06d}", "item": item, "category": category,
                          "qty": qty, "price": price, "total": paid, "promo": promo,
                          "payment": rng.choice(PAYMENTS)})
    rng.shuffle(sales)
    with DATA_FILE.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["datetime", "check_id", "item", "category", "qty", "price", "total", "promo", "payment"])
        w.writeheader(); w.writerows(sales)
    return sales


def n(v) -> float:
    return float(v)


class CoffeeControl(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Coffee Control | Помощник владельца кофейни")
        self.geometry("1480x940")
        self.minsize(1120, 760)
        self.state("zoomed")
        self.configure(bg=BG)
        self.sales = make_sales()
        self.gigachat = GigaChatClient(APP_DIR)
        self.api_scope_var = tk.StringVar(value=self.gigachat.options["scope"])
        self.api_model_var = tk.StringVar(value=self.gigachat.options["model"])
        self.api_key_var = tk.StringVar()
        self.api_status_var = tk.StringVar(value="Ключ сохранён" if self.gigachat.configured else "Ключ не настроен — доступны демонстрационные ответы")
        self.page = "Главная"
        self.period_var = tk.StringVar(value="30 дней")
        self.category_var = tk.StringVar(value="Все категории")
        self.promo_var = tk.StringVar(value="Все продажи")
        self._style()
        self._layout()
        # Let Windows apply the maximized client size before laying out cards.
        self.after(250, lambda: self.show_page("Главная"))

    def _style(self):
        s = ttk.Style(self); s.theme_use("clam")
        s.configure("TCombobox", padding=7, fieldbackground=CARD, background=CARD, foreground=INK, bordercolor=LINE)
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=INK, rowheight=36, borderwidth=0, font=("Segoe UI", 11))
        s.configure("Treeview.Heading", background="#F0F1EB", foreground=MUTED, font=("Segoe UI", 10, "bold"), relief="flat")
        s.map("Treeview", background=[("selected", "#E4EFE9")], foreground=[("selected", INK)])

    def _layout(self):
        self.sidebar = tk.Frame(self, bg=DEEP, width=320); self.sidebar.pack(side="left", fill="y"); self.sidebar.pack_propagate(False)
        tk.Label(self.sidebar, text="☕  COFFEE CONTROL", bg=DEEP, fg="white", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=22, pady=(28, 4))
        tk.Label(self.sidebar, text="ПАНЕЛЬ УПРАВЛЕНИЯ", bg=DEEP, fg="#A5B8AB", font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=28, pady=(0, 32))
        self.nav_buttons = {}
        for name, icon in [("Главная", "⌂"), ("Аналитика", "▥"), ("Меню", "☷"), ("Помощник", "✦"), ("Настройки", "⚙")]:
            b = tk.Button(self.sidebar, text=f"  {icon}    {name}", anchor="w", relief="flat", bd=0, padx=16, pady=15,
                          bg=DEEP, fg="#D8E3DB", activebackground="#28523F", activeforeground="white",
                          font=("Segoe UI", 12), command=lambda x=name: self.show_page(x))
            b.pack(fill="x", padx=12, pady=2); self.nav_buttons[name] = b
        tk.Frame(self.sidebar, bg="#315342", height=1).pack(fill="x", padx=22, pady=(28, 18))
        tk.Label(self.sidebar, text="ДЕМО-ДАННЫЕ", bg=DEEP, fg="#A5B8AB", font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=28)
        tk.Label(self.sidebar, text="Синтетические продажи\nбез подключения к сети", justify="left", bg=DEEP, fg="#D8E3DB", font=("Segoe UI", 9), pady=8).pack(anchor="w", padx=28)
        bottom=tk.Frame(self.sidebar,bg=DEEP); bottom.pack(side="bottom",fill="x",padx=24,pady=22)
        tk.Label(bottom,text="●  Система активна",bg=DEEP,fg="#9FD2AA",font=("Segoe UI",9)).pack(anchor="w")
        self.main = tk.Frame(self, bg=BG); self.main.pack(side="left", fill="both", expand=True)
        self.header = tk.Frame(self.main, bg=BG); self.header.pack(fill="x", padx=36, pady=(24, 6))
        self.header_title = tk.Label(self.header, text="", bg=BG, fg=INK, font=("Segoe UI", 26, "bold")); self.header_title.pack(side="left")
        self.header_sub = tk.Label(self.header, text="", bg=BG, fg=MUTED, font=("Segoe UI", 11)); self.header_sub.pack(side="left", padx=18, pady=(9,0))
        self.body = tk.Frame(self.main, bg=BG); self.body.pack(fill="both", expand=True, padx=36, pady=(14, 28))

    def _filtered(self):
        days = {"7 дней":7,"30 дней":30,"90 дней":90}[self.period_var.get()]
        cutoff = TODAY - timedelta(days=days-1)
        return [r for r in self.sales if datetime.strptime(r["datetime"], "%Y-%m-%d %H:%M:%S").date() >= cutoff
                and (self.category_var.get()=="Все категории" or r["category"]==self.category_var.get())
                and (self.promo_var.get()=="Все продажи" or int(r["promo"])==(1 if self.promo_var.get()=="Только акция" else 0))]

    def show_page(self, name):
        self.page=name
        for key,b in self.nav_buttons.items(): b.configure(bg="#28523F" if key==name else DEEP, fg="white" if key==name else "#D8E3DB")
        for w in self.body.winfo_children(): w.destroy()
        self.header_title.configure(text=name)
        self.header_sub.configure(text={"Главная":"Обзор показателей кофейни","Аналитика":"Продажи, спрос и загруженность","Меню":"Популярность позиций меню","Помощник":"Ответы по данным кофейни","Настройки":"Параметры демонстрации"}[name])
        {"Главная":self.home,"Аналитика":self.analytics,"Меню":self.menu_page,"Помощник":self.assistant_page,"Настройки":self.settings}[name]()

    def card(self,parent,padx=0,pady=0):
        f=tk.Frame(parent,bg=CARD,highlightbackground=LINE,highlightthickness=1); f.pack_propagate(False)
        return f

    def filters(self,parent):
        row=tk.Frame(parent,bg=BG); row.pack(fill="x",pady=(0,14))
        tk.Label(row,text="Период",bg=BG,fg=MUTED,font=("Segoe UI",9)).pack(side="left",padx=(0,6))
        p=ttk.Combobox(row,textvariable=self.period_var,values=["7 дней","30 дней","90 дней"],width=11,state="readonly");p.pack(side="left",padx=(0,18));p.bind("<<ComboboxSelected>>",lambda e:self.show_page(self.page))
        tk.Label(row,text="Категория",bg=BG,fg=MUTED,font=("Segoe UI",9)).pack(side="left",padx=(0,6))
        c=ttk.Combobox(row,textvariable=self.category_var,values=CATEGORIES,width=22,state="readonly");c.pack(side="left",padx=(0,18));c.bind("<<ComboboxSelected>>",lambda e:self.show_page(self.page))
        tk.Label(row,text="Акция",bg=BG,fg=MUTED,font=("Segoe UI",9)).pack(side="left",padx=(0,6))
        a=ttk.Combobox(row,textvariable=self.promo_var,values=["Все продажи","Только акция","Без акции"],width=15,state="readonly");a.pack(side="left");a.bind("<<ComboboxSelected>>",lambda e:self.show_page(self.page))

    def section(self,parent,title,sub=None):
        head=tk.Frame(parent,bg=CARD); head.pack(fill="x",padx=18,pady=(15,5)); tk.Label(head,text=title,bg=CARD,fg=INK,font=("Segoe UI",13,"bold")).pack(side="left")
        if sub: tk.Label(head,text=sub,bg=CARD,fg=MUTED,font=("Segoe UI",9)).pack(side="right")

    def home(self):
        self.filters(self.body); rows=self._filtered(); total=sum(n(r["total"]) for r in rows); checks=len(set(r["check_id"] for r in rows)); avg=total/checks if checks else 0
        cards=tk.Frame(self.body,bg=BG);cards.pack(fill="x",pady=(0,14))
        for title,val,note in [("Выручка",f"{total:,.0f} ₽".replace(","," "),"за выбранный период"),("Количество чеков",f"{checks:,}".replace(","," "),"оплаченных заказов"),("Средний чек",f"{avg:,.0f} ₽".replace(","," "),"выручка ÷ чеки"),("Позиций меню","12","в 4 категориях")]:
            c=tk.Frame(cards,bg=CARD,highlightbackground=LINE,highlightthickness=1);c.pack(side="left",fill="x",expand=True,padx=(0,12));c.configure(height=136);c.pack_propagate(False)
            tk.Label(c,text=title,bg=CARD,fg=MUTED,font=("Segoe UI",10)).pack(anchor="w",padx=18,pady=(17,2));tk.Label(c,text=val,bg=CARD,fg=INK,font=("Segoe UI",23,"bold")).pack(anchor="w",padx=18);tk.Label(c,text=note,bg=CARD,fg=MUTED,font=("Segoe UI",9)).pack(anchor="w",padx=18)
        mid=tk.Frame(self.body,bg=BG);mid.pack(fill="both",expand=True)
        chart=tk.Frame(mid,bg=CARD,highlightbackground=LINE,highlightthickness=1);chart.pack(side="left",fill="both",expand=True,padx=(0,12));chart.configure(width=570)
        self.section(chart,"Динамика продаж","выручка по дням")
        cv=tk.Canvas(chart,bg=CARD,highlightthickness=0,height=250);cv.pack(fill="both",expand=True,padx=10,pady=8);self.draw_daily(cv,rows)
        side=tk.Frame(mid,bg=CARD,highlightbackground=LINE,highlightthickness=1);side.pack(side="left",fill="both",expand=True);self.section(side,"Топ-5 товаров","по выручке")
        self.draw_top(side,rows)
        assist=tk.Frame(self.body,bg="#EAF1EB",highlightbackground="#D8E3D9",highlightthickness=1);assist.pack(fill="x",pady=(14,0))
        tk.Label(assist,text="✦  Помощник владельца",bg="#EAF1EB",fg=DEEP,font=("Segoe UI",11,"bold")).pack(anchor="w",padx=16,pady=(10,1))
        tk.Label(assist,text="Спросите о продажах, меню или загрузке. Например: «Почему в четверг выручка ниже?»",bg="#EAF1EB",fg="#55675A",font=("Segoe UI",9)).pack(anchor="w",padx=16,pady=(0,8))
        line=tk.Frame(assist,bg="#EAF1EB");line.pack(fill="x",padx=14,pady=(0,12));self.home_question=tk.Entry(line,font=("Segoe UI",10),relief="flat",bg="white");self.home_question.pack(side="left",fill="x",expand=True,ipady=8,padx=(0,8));self.home_question.bind("<Return>",lambda e:self.ask_from_home())
        tk.Button(line,text="Спросить  →",command=self.ask_from_home,bg=DEEP,fg="white",relief="flat",font=("Segoe UI",9,"bold"),padx=16,pady=7).pack(side="right")

    def draw_daily(self,cv,rows):
        cv.update_idletasks();w=max(cv.winfo_width(),420);h=max(cv.winfo_height(),220);cv.delete("all")
        sums=defaultdict(float)
        for r in rows:sums[r["datetime"][:10]]+=n(r["total"])
        vals=sorted(sums.items())[-30:];padl,padr,padt,padb=42,12,16,30;cw=w-padl-padr;ch=h-padt-padb
        if not vals:return
        vmax=max(v for _,v in vals) or 1
        for j in range(4):
            y=padt+ch*j/3;cv.create_line(padl,y,w-padr,y,fill=LINE);cv.create_text(padl-6,y,text=f"{vmax*(1-j/3)/1000:.0f}k",anchor="e",fill=MUTED,font=("Segoe UI",8))
        pts=[]
        for i,(_,v) in enumerate(vals):pts.extend([padl+(cw*i/max(1,len(vals)-1)),padt+ch*(1-v/vmax)])
        if len(pts)>=4:cv.create_line(*pts,fill=GREEN,width=3,smooth=True)
        for i in (0,len(vals)//2,len(vals)-1):
            x=padl+cw*i/max(1,len(vals)-1);cv.create_text(x,h-12,text=vals[i][0][5:],fill=MUTED,font=("Segoe UI",8))

    def draw_top(self,parent,rows):
        sums=Counter()
        for r in rows:sums[r["item"]]+=n(r["total"])
        items=sums.most_common(5);maxval=items[0][1] if items else 1
        for i,(name,val) in enumerate(items):
            row=tk.Frame(parent,bg=CARD);row.pack(fill="x",padx=18,pady=(13,0));tk.Label(row,text=f"{i+1:02d}",bg=CARD,fg=ACCENT,font=("Segoe UI",9,"bold")).pack(side="left",padx=(0,12));tk.Label(row,text=name,bg=CARD,fg=INK,font=("Segoe UI",10,"bold")).pack(side="left");tk.Label(row,text=f"{val:,.0f} ₽".replace(","," "),bg=CARD,fg=INK,font=("Segoe UI",10)).pack(side="right")
            bar=tk.Canvas(parent,bg=CARD,highlightthickness=0,height=7);bar.pack(fill="x",padx=(48,18),pady=(4,0));bar.update_idletasks();ww=max(bar.winfo_width(),150);bar.create_rectangle(0,1,ww,6,fill="#EEF0EA",outline="");bar.create_rectangle(0,1,ww*val/maxval,6,fill=GREEN,outline="")

    def analytics(self):
        self.filters(self.body);rows=self._filtered();wrap=tk.Frame(self.body,bg=BG);wrap.pack(fill="both",expand=True)
        heat=tk.Frame(wrap,bg=CARD,highlightbackground=LINE,highlightthickness=1);heat.pack(fill="both",expand=True);self.section(heat,"Тепловая карта спроса","число чеков · день недели × час")
        cv=tk.Canvas(heat,bg=CARD,highlightthickness=0,height=270);cv.pack(fill="x",expand=False,padx=18,pady=6);self.draw_heatmap(cv,rows)
        lower=tk.Frame(wrap,bg=BG);lower.pack(fill="both",expand=True,pady=(14,0))
        cat=tk.Frame(lower,bg=CARD,highlightbackground=LINE,highlightthickness=1);cat.pack(side="left",fill="both",expand=True,padx=(0,12));self.section(cat,"Доли категорий","по выручке")
        self.draw_categories(cat,rows)
        promo=tk.Frame(lower,bg=CARD,highlightbackground=LINE,highlightthickness=1);promo.pack(side="left",fill="both",expand=True);self.section(promo,"Акции и обычные дни","сравнение продаж")
        self.draw_promo(promo,rows)

    def draw_heatmap(self,cv,rows):
        cv.update_idletasks();cv.delete("all"); w=max(cv.winfo_width(),650); h=max(cv.winfo_height(),260); grid=[[0]*15 for _ in range(7)]
        for r in rows:
            d=datetime.strptime(r["datetime"],"%Y-%m-%d %H:%M:%S");grid[d.weekday()][max(0,min(14,d.hour-7))]+=1
        maxv=max(max(row) for row in grid) or 1; left,top=76,23;cw=(w-left-10)/15;ch=(h-top-8)/7
        for d in range(7):
            cv.create_text(4,top+ch*(d+.5),text=["Пн","Вт","Ср","Чт","Пт","Сб","Вс"][d],anchor="w",fill=MUTED,font=("Segoe UI",9))
            for hr in range(15):
                v=grid[d][hr];q=v/maxv;color="#EEF1EA" if q<.2 else "#D6E4D7" if q<.4 else "#A8C8AE" if q<.62 else "#669A72" if q<.82 else DEEP
                x=left+hr*cw;y=top+d*ch;cv.create_rectangle(x+2,y+2,x+cw-2,y+ch-2,fill=color,outline="")
                if cw>33:cv.create_text(x+cw/2,y+ch/2,text=str(v),fill="white" if q>=.62 else INK,font=("Segoe UI",8))
        for hr in range(15):cv.create_text(left+(hr+.5)*cw,top-9,text=f"{hr+7:02d}",fill=MUTED,font=("Segoe UI",8))

    def draw_categories(self,parent,rows):
        totals=Counter()
        for r in rows:totals[r["category"]]+=n(r["total"])
        grand=sum(totals.values()) or 1
        colors={"Кофе":GREEN,"Холодные напитки":"#89A878","Десерты":ACCENT,"Еда":"#AEB8AE"}
        cv=tk.Canvas(parent,bg=CARD,highlightthickness=0,height=60);cv.pack(fill="x",padx=18,pady=(10,2));cv.update_idletasks();x=0;w=max(cv.winfo_width(),220)
        for cat in ["Кофе","Холодные напитки","Десерты","Еда"]:
            ww=w*totals[cat]/grand;cv.create_rectangle(x,18,x+ww,40,fill=colors[cat],outline="");x+=ww
        for cat in ["Кофе","Холодные напитки","Десерты","Еда"]:
            row=tk.Frame(parent,bg=CARD);row.pack(fill="x",padx=18,pady=4);tk.Label(row,text="●",fg=colors[cat],bg=CARD).pack(side="left");tk.Label(row,text=cat,bg=CARD,fg=INK,font=("Segoe UI",9)).pack(side="left",padx=7);tk.Label(row,text=f"{totals[cat]/grand:.0%}",bg=CARD,fg=INK,font=("Segoe UI",9,"bold")).pack(side="right")

    def draw_promo(self,parent,rows):
        groups={0:[],1:[]}
        for r in rows:groups[int(r["promo"])].append(r)
        for key,label in [(1,"С акцией"),(0,"Без акции")]:
            rs=groups[key];checks=len(set(r["check_id"] for r in rs));rev=sum(n(r["total"]) for r in rs);avg=rev/checks if checks else 0
            box=tk.Frame(parent,bg="#F8F9F5");box.pack(fill="x",padx=18,pady=6);tk.Label(box,text=label,bg="#F8F9F5",fg=INK,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=12,pady=(8,2));tk.Label(box,text=f"{checks} чеков   ·   средний чек {avg:.0f} ₽",bg="#F8F9F5",fg=MUTED,font=("Segoe UI",9)).pack(anchor="w",padx=12,pady=(0,8))

    def menu_page(self):
        self.filters(self.body);rows=self._filtered();sums=Counter();qty=Counter()
        for r in rows:sums[r["item"]]+=n(r["total"]);qty[r["item"]]+=int(r["qty"])
        shell=tk.Frame(self.body,bg=CARD,highlightbackground=LINE,highlightthickness=1);shell.pack(fill="both",expand=True);self.section(shell,"Позиции меню","выручка и количество проданных штук")
        tree=ttk.Treeview(shell,columns=("item","cat","qty","revenue","share"),show="headings");tree.pack(fill="both",expand=True,padx=18,pady=14)
        for key,label,width in [("item","Позиция",260),("cat","Категория",220),("qty","Продано, шт.",160),("revenue","Выручка",200),("share","Доля выручки",180)]:tree.heading(key,text=label);tree.column(key,width=width,anchor="w" if key in ("cat","item") else "e")
        grand=sum(sums.values()) or 1
        for item,cat,price in sorted(MENU,key=lambda m:sums[m[0]],reverse=True):tree.insert("","end",values=(item,cat,qty[item],f"{sums[item]:,.0f} ₽".replace(","," "),f"{sums[item]/grand:.1%}"))

    def _scenario(self,question):
        q=question.lower().replace("ё","е")
        scenarios=[
            ({"четверг","ниже","упала","выручка","спад","день"},"thursday"),
            ({"позиции","больше","денег","топ","приносят","выручку"},"top"),
            ({"сотрудников","часы","часов","нагрузка","когда","персонал"},"staff"),
            ({"убрать","меню","слабые","непопулярные","позиции","продажи"},"remove"),
            ({"акции","акция","помогают","средний","чек","эффект"},"promo"),
            ({"заказать","закупки","неделю","прогноз","заказ","следующую"},"forecast"),
            ({"заработаю","прибыль","доход","месяц","месяце","налог","затраты","сколько"},"profit"),
            ({"налоговый","режим","налоги","выбрать","юридический","налог"},"tax"),
        ]
        matches=[]
        for keys,key in scenarios:
            count=sum(1 for word in keys if word in q)
            if count>=2:matches.append((count,key))
        if not matches:return None
        return max(matches)[1]

    def answer(self,question):
        rows=self._filtered(); kind=self._scenario(question)
        if not kind:
            # Explicit refusal for unrelated topics; clarify vague coffee topics.
            coffee_words=("кофе","продаж","выруч","чек","меню","акци","час","товар","позици","закуп","заказ")
            if not any(w in question.lower().replace("ё","е") for w in coffee_words):
                return "Вывод\nЭтот вопрос вне темы продаж и управления кофейней.\n\nОснование\nДемонстрационный помощник отвечает только по синтетическим продажам.\n\nЧто сделать\nСпросите о выручке, меню, акциях, закупках или загруженности.\n\nОтвет подготовлен заранее для демонстрации"
            return "Вывод\nУточните, пожалуйста, вопрос.\n\nОснование\nЧтобы ответить по данным, нужно понять период и показатель.\n\nЧто сделать\nСпросите, например: «Какие позиции приносят больше всего денег?»\n\nОтвет подготовлен заранее для демонстрации"
        if kind in ("profit","tax"):
            missing="затрат и себестоимости" if kind=="profit" else "налоговой и юридической информации"
            return f"Вывод\nПо имеющимся данным определить это нельзя.\n\nОснование\nВ наборе продаж нет {missing}; выручка не равна прибыли.\n\nЧто сделать\nПодготовьте недостающие данные и обсудите налоговый выбор с бухгалтером.\n\nОтвет подготовлен заранее для демонстрации"
        sums=Counter();qty=Counter(); hours=Counter(); dayrev=defaultdict(float);day_dates=defaultdict(set)
        for r in rows:
            sums[r["item"]]+=n(r["total"]);qty[r["item"]]+=int(r["qty"]);dt=datetime.strptime(r["datetime"],"%Y-%m-%d %H:%M:%S");hours[dt.hour]+=1;dayrev[dt.weekday()]+=n(r["total"]);day_dates[dt.weekday()].add(dt.date())
        if kind=="thursday":
            th=dayrev[3]/max(1,len(day_dates[3]))
            other=sum(dayrev[i] for i in [0,1,2,4])/max(1,sum(len(day_dates[i]) for i in [0,1,2,4]))
            pct=max(0,(other-th)/other*100) if other else 0; conclusion=f"В выбранном периоде четверг отстаёт от среднего рабочего дня примерно на {pct:.0f}% по выручке."
            basis="Это сравнение выручки по дням недели в фильтре дашборда. Данные не объясняют причину разницы."
            action="Проверьте гипотезу о внешнем факторе и сравните четверги до и после изменений рядом с кофейней."
        elif kind=="top":
            top=sums.most_common(3);conclusion="Больше всего выручки приносят: "+", ".join(f"{a} ({b:,.0f} ₽)".replace(","," ") for a,b in top)+"."
            basis="Сумма продаж рассчитана по каждой позиции за выбранный период."
            action="Сохраняйте доступность лидеров и оценивайте их маржу отдельно: себестоимость в наборе отсутствует."
        elif kind=="staff":
            peaks=sorted(hours.items(),key=lambda x:x[1],reverse=True)[:3];conclusion="Больше всего чеков в часы: "+", ".join(f"{h}:00 ({v})" for h,v in peaks)+"."
            basis="Считали число чеков по времени в выбранном периоде. В синтетических данных видны утренний и обеденный пики."
            action="Планируйте усиление смены около 8–10 и 12–14 часов, затем сверяйте нагрузку с реальными сменами."
        elif kind=="remove":
            low=sorted(sums.items(),key=lambda x:x[1])[:2];conclusion="Кандидаты на дополнительную проверку: "+", ".join(f"{a} ({b:,.0f} ₽)".replace(","," ") for a,b in low)+"."
            basis="У этих позиций минимальная выручка за выбранный период; это не учитывает маржинальность и роль в комбо."
            action="Проверьте списания, маржу и участие в наборах. Решение об исключении остаётся за владельцем."
        elif kind=="promo":
            groups={i:[r for r in rows if int(r["promo"])==i] for i in [0,1]};avgs={i:sum(n(r["total"]) for r in groups[i])/max(1,len(set(r["check_id"] for r in groups[i]))) for i in [0,1]}
            checks={i:len(set(r["check_id"] for r in groups[i])) for i in [0,1]};conclusion=f"С акцией: {checks[1]} чеков и средний чек {avgs[1]:.0f} ₽; без акции: {checks[0]} чеков и {avgs[0]:.0f} ₽."
            basis="Сравнение чеков с отметкой акции и без неё за выбранный период. Это наблюдение, не доказательство причинного эффекта."
            action="Сравните одинаковые дни недели и длительность кампаний, прежде чем оценивать эффект акции."
        else:
            top=sorted(qty.items(),key=lambda x:x[1],reverse=True)[:3];conclusion="По объёму продаж лидируют: "+", ".join(f"{a} ({b} шт.)" for a,b in top)+"."
            basis="Это простой ориентир по количеству за последние недели выбранного периода; сезонность и остатки не учтены."
            action="Используйте цифры как стартовую оценку, добавьте остатки и сроки поставки перед заказом."
        return f"Вывод\n{conclusion}\n\nОснование\n{basis}\n\nЧто сделать\n{action}\n\nОтвет подготовлен заранее для демонстрации"

    def ask_from_home(self):
        q=self.home_question.get().strip()
        if q:self.show_page("Помощник");self.question_entry.insert(0,q);self.send_question()

    def assistant_page(self):
        layout=tk.Frame(self.body,bg=BG);layout.pack(fill="both",expand=True)
        mode="GigaChat получает агрегаты выбранного фильтра." if self.gigachat.configured else "Пока ключ не добавлен, доступны подготовленные демонстрационные ответы."
        tk.Label(layout,text=mode+" История диалога хранится только в окне.",bg=BG,fg=MUTED,font=("Segoe UI",9)).pack(anchor="w",pady=(0,10))
        pane=tk.Frame(layout,bg=CARD,highlightbackground=LINE,highlightthickness=1);pane.pack(fill="both",expand=True)
        self.chat=tk.Text(pane,wrap="word",state="disabled",bg=CARD,fg=INK,relief="flat",font=("Segoe UI",10),padx=20,pady=14,spacing1=3,spacing3=8)
        scroll=ttk.Scrollbar(pane,orient="vertical",command=self.chat.yview);self.chat.configure(yscrollcommand=scroll.set);self.chat.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        self.chat.tag_configure("user",foreground=DEEP,font=("Segoe UI",10,"bold"));self.chat.tag_configure("bot",foreground=GREEN,font=("Segoe UI",10,"bold"));self.chat.tag_configure("body",foreground=INK)
        self.chat.configure(state="normal");self.chat.insert("end","☕  Помощник владельца\nЗадайте вопрос о продажах, товарах, акциях или загруженности.\n\n","bot");self.chat.configure(state="disabled")
        examples=tk.Frame(layout,bg=BG);examples.pack(fill="x",pady=8)
        for q in ["Почему в четверг выручка ниже?","Когда нужно больше сотрудников?","Помогают ли акции?"]:
            tk.Button(examples,text=q,command=lambda x=q:self.example(x),bg="#E8EEE8",fg=DEEP,relief="flat",font=("Segoe UI",8),padx=10,pady=6).pack(side="left",padx=(0,7))
        line=tk.Frame(layout,bg=BG);line.pack(fill="x");self.question_entry=tk.Entry(line,font=("Segoe UI",10),relief="flat",bg=CARD);self.question_entry.pack(side="left",fill="x",expand=True,ipady=11,padx=(0,8));self.question_entry.bind("<Return>",lambda e:self.send_question());tk.Button(line,text="Отправить",command=self.send_question,bg=DEEP,fg="white",relief="flat",font=("Segoe UI",9,"bold"),padx=18,pady=9).pack(side="right")

    def example(self,q):self.question_entry.delete(0,"end");self.question_entry.insert(0,q);self.send_question()
    def send_question(self):
        q=self.question_entry.get().strip()
        if not q:return
        self.chat.configure(state="normal");self.chat.insert("end",f"Вы  ·  {q}\n","user");self.question_entry.delete(0,"end")
        if not self.gigachat.configured:
            self.chat.insert("end","Помощник  ·  демонстрационный ответ\n","bot")
            self.chat.insert("end",self.answer(q)+"\n\n","body")
        else:
            self.chat.insert("end","Помощник  ·  GigaChat отвечает…\n","bot")
            self.chat.insert("end","Передаются только агрегированные показатели текущего фильтра.\n\n","body")
            threading.Thread(target=self._ask_live,args=(q,self._assistant_data(self._filtered()),self.api_scope_var.get(),self.api_model_var.get()),daemon=True).start()
        self.chat.configure(state="disabled");self.chat.see("end")

    def _assistant_data(self, rows):
        checks=len({r["check_id"] for r in rows}); revenue=sum(n(r["total"]) for r in rows)
        by_item=defaultdict(lambda:[0.0,0]);by_cat=defaultdict(float);by_day=defaultdict(float);by_hour=Counter();promos={0:[],1:[]}
        for r in rows:
            by_item[r["item"]][0]+=n(r["total"]);by_item[r["item"]][1]+=int(r["qty"]);by_cat[r["category"]]+=n(r["total"])
            dt=datetime.strptime(r["datetime"],"%Y-%m-%d %H:%M:%S");by_day[["Пн","Вт","Ср","Чт","Пт","Сб","Вс"][dt.weekday()]]+=n(r["total"]);by_hour[f"{dt.hour:02d}:00"]+=1;promos[int(r["promo"])].append(r)
        def group_stats(rs):
            count=len({r["check_id"] for r in rs});total=sum(n(r["total"]) for r in rs)
            return {"checks":count,"revenue_rub":round(total,2),"average_check_rub":round(total/count,2) if count else 0}
        products=[{"item":k,"revenue_rub":round(v[0],2),"qty":v[1]} for k,v in by_item.items()]
        return json.dumps({"period":"последние "+self.period_var.get(),"category_filter":self.category_var.get(),"promo_filter":self.promo_var.get(),"rows":len(rows),"revenue_rub":round(revenue,2),"checks":checks,"average_check_rub":round(revenue/checks,2) if checks else 0,"top_products_by_revenue":sorted(products,key=lambda x:x["revenue_rub"],reverse=True)[:5],"lowest_products_by_revenue":sorted(products,key=lambda x:x["revenue_rub"])[:5],"category_revenue_rub":dict(by_cat),"weekday_revenue_rub":dict(by_day),"hourly_checks":dict(by_hour),"promo":group_stats(promos[1]),"no_promo":group_stats(promos[0]),"limitations":"синтетические продажи; нет себестоимости, списаний, остатков, расписания и налоговых данных"},ensure_ascii=False)

    def _ask_live(self, question, data, scope, model):
        try: result=(True,self.gigachat.ask(question,data,scope=scope,model=model))
        except Exception as exc: result=(False,str(exc))
        self.after(0,lambda:self._show_live_result(*result))

    def _show_live_result(self, ok, text):
        if not hasattr(self,"chat") or not self.chat.winfo_exists():return
        self.chat.configure(state="normal");self.chat.insert("end","GigaChat\n" if ok else "Не удалось получить ответ\n","bot");self.chat.insert("end",text+"\n\n","body");self.chat.configure(state="disabled");self.chat.see("end")

    def settings(self):
        box=tk.Frame(self.body,bg=CARD,highlightbackground=LINE,highlightthickness=1);box.pack(fill="x",pady=(0,14));self.section(box,"Данные и демонстрация")
        for title,value in [("Период набора данных","180 дней · фиксированный seed 142025"),("Объём","8 000+ строк продаж · 12 позиций меню"),("Источник","Синтетические данные · CSV в папке приложения"),("Помощник","8 готовых сценариев и подключаемый GigaChat")]:
            row=tk.Frame(box,bg=CARD);row.pack(fill="x",padx=18,pady=7);tk.Label(row,text=title,bg=CARD,fg=MUTED,font=("Segoe UI",9)).pack(side="left");tk.Label(row,text=value,bg=CARD,fg=INK,font=("Segoe UI",9,"bold")).pack(side="right")
        api=tk.Frame(self.body,bg=CARD,highlightbackground=LINE,highlightthickness=1);api.pack(fill="x",pady=(0,14));self.section(api,"GigaChat API","Подключение языковой модели")
        pad=tk.Frame(api,bg=CARD);pad.pack(fill="x",padx=18,pady=(4,16))
        tk.Label(pad,text="Authorization key",bg=CARD,fg=MUTED,font=("Segoe UI",9)).grid(row=0,column=0,sticky="w",pady=5)
        self.api_key_entry=tk.Entry(pad,textvariable=self.api_key_var,show="•",font=("Segoe UI",10),relief="solid",bd=1,width=55)
        self.api_key_entry.grid(row=0,column=1,columnspan=2,sticky="ew",padx=10,pady=5)
        self.api_key_entry.bind("<Control-v>",self._paste_key_event)
        self.api_key_entry.bind("<Control-V>",self._paste_key_event)
        self.api_key_entry.bind("<Shift-Insert>",self._paste_key_event)
        self.api_key_entry.bind("<Button-3>",self._key_context_menu)
        tk.Button(pad,text="Вставить из буфера",command=self.paste_gigachat_key,bg="#E8EEE8",fg=DEEP,relief="flat",padx=10,pady=5).grid(row=0,column=3,sticky="e",padx=6,pady=5)
        tk.Label(pad,text="Тип доступа",bg=CARD,fg=MUTED,font=("Segoe UI",9)).grid(row=1,column=0,sticky="w",pady=5)
        ttk.Combobox(pad,textvariable=self.api_scope_var,values=["GIGACHAT_API_PERS","GIGACHAT_API_B2B","GIGACHAT_API_CORP"],state="readonly",width=22).grid(row=1,column=1,sticky="w",padx=10,pady=5)
        tk.Label(pad,text="Модель",bg=CARD,fg=MUTED,font=("Segoe UI",9)).grid(row=1,column=2,sticky="e",pady=5)
        ttk.Combobox(pad,textvariable=self.api_model_var,values=["GigaChat-2-Lite","GigaChat-2","GigaChat-2-Pro","GigaChat-2-Max"],state="readonly",width=20).grid(row=1,column=3,sticky="w",padx=10,pady=5)
        tk.Label(pad,textvariable=self.api_status_var,bg=CARD,fg=GREEN,font=("Segoe UI",9)).grid(row=2,column=0,columnspan=4,sticky="w",pady=(5,8))
        actions=tk.Frame(pad,bg=CARD);actions.grid(row=3,column=0,columnspan=4,sticky="w")
        tk.Button(actions,text="Сохранить настройки",command=self.save_gigachat_settings,bg=DEEP,fg="white",relief="flat",padx=12,pady=7).pack(side="left",padx=(0,7))
        tk.Button(actions,text="Проверить соединение",command=self.check_gigachat,bg="#E8EEE8",fg=DEEP,relief="flat",padx=12,pady=7).pack(side="left",padx=7)
        tk.Button(actions,text="Удалить ключ",command=self.delete_gigachat_key,bg="#F3E8E5",fg="#8A4437",relief="flat",padx=12,pady=7).pack(side="left",padx=7)
        tk.Label(pad,text="Ключ шифруется средствами Windows для текущего пользователя. Он отправляется Сберу только при проверке соединения и вопросах к GigaChat. Передаются агрегаты, не строки CSV. Расходы и лимиты зависят от тарифа проекта.",bg=CARD,fg=MUTED,wraplength=950,justify="left",font=("Segoe UI",9)).grid(row=4,column=0,columnspan=4,sticky="w",pady=(10,0));pad.columnconfigure(1,weight=1)
        note=tk.Frame(self.body,bg="#F0E9DE");note.pack(fill="x");tk.Label(note,text="Важно",bg="#F0E9DE",fg=INK,font=("Segoe UI",10,"bold")).pack(anchor="w",padx=16,pady=(12,2));tk.Label(note,text="Показатели демонстрационные и не описывают реальный бизнес. Выручка не учитывает себестоимость и не равна прибыли.",bg="#F0E9DE",fg="#5E574D",wraplength=900,justify="left",font=("Segoe UI",9)).pack(anchor="w",padx=16,pady=(0,12))

    def save_gigachat_settings(self):
        try:
            self.gigachat.save_options(self.api_scope_var.get(),self.api_model_var.get())
            if self.api_key_var.get().strip():self.gigachat.save_key(self.api_key_var.get())
            self.api_key_var.set("");self.api_status_var.set("Ключ сохранён и зашифрован локально" if self.gigachat.configured else "Настройки сохранены; ключ не задан")
        except (GigaChatError,OSError) as exc:self.api_status_var.set(str(exc))

    def paste_gigachat_key(self,event=None):
        # Invoke the same Tcl helper used by Tk's built-in Ctrl+V binding.
        before=self.api_key_var.get()
        self.api_key_entry.focus_set()
        try:
            self.tk.call("tk::EntryPaste",str(self.api_key_entry))
        except tk.TclError:
            # Fallback for Tk builds without the helper.
            try:
                value=self.clipboard_get()
                self.api_key_entry.insert("insert",value)
            except tk.TclError:
                pass
        self.after(80,lambda:self._report_paste(before))

    def _paste_key_event(self,event=None):
        self.paste_gigachat_key()
        return "break"

    def _key_context_menu(self,event):
        menu=tk.Menu(self,tearoff=0)
        menu.add_command(label="Вставить",command=self.paste_gigachat_key)
        menu.tk_popup(event.x_root,event.y_root)
        return "break"

    def _report_paste(self,before):
        value=self.api_key_var.get()
        if value != before and len(value.strip())>=20:
            self.api_status_var.set(f"Текст вставлен ({len(value.strip())} символов). Нажмите «Сохранить настройки».")
        elif value != before:
            self.api_status_var.set("Текст появился в поле, но он короче ожидаемого Authorization key.")
        else:
            self.api_status_var.set("Вставка не изменила поле. Скопируйте ключ, щёлкните в поле и нажмите Ctrl+V.")

    def check_gigachat(self):
        key=self.api_key_var.get().strip() or self.gigachat.authorization_key
        if not key:self.api_status_var.set("Сначала вставьте Authorization key");return
        self.api_status_var.set("Проверяем соединение…");scope=self.api_scope_var.get()
        def worker():
            try:result=self.gigachat.test_connection(key,scope)
            except Exception as exc:result=str(exc)
            self.after(0,lambda:self.api_status_var.set(result))
        threading.Thread(target=worker,daemon=True).start()

    def delete_gigachat_key(self):
        self.gigachat.clear_key();self.api_key_var.set("");self.api_status_var.set("Ключ удалён; используются демонстрационные ответы")


if __name__ == "__main__":
    app=CoffeeControl()
    app.mainloop()
