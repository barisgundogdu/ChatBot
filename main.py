import json
from difflib import get_close_matches, SequenceMatcher
import tkinter as tk
from tkinter import simpledialog, messagebox
import re
import ast
import operator as op
from datetime import datetime
import os


# ------------------ KB HELPERS ------------------
def load_knowledge_base(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_knowledge_base(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_answer_for_question(question, kb):
    for q in kb["questions"]:
        if q["question"] == question:
            return q["answer"]
    return None


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def get_top_matches(user_question, questions, n=3, cutoff=0.45):
    matches = get_close_matches(user_question, questions, n=n, cutoff=cutoff)
    matches.sort(key=lambda q: similarity(user_question, q), reverse=True)
    return matches


# ------------------ LOAD KB ------------------
knowledge_base = load_knowledge_base("knowledge_base.json")

# Seçim bekleme durumu (Top-3 için)
pending_choices = None  # {"original": str, "choices": [str, ...]}

# Import seçim durumu (yedek seçtirmek için)
pending_import = None   # {"files": [filename1, filename2, ...]}


# ------------------ SESSION + LOG ------------------
session = {
    "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "user_messages": 0,
    "bot_messages": 0,
    "learned_count": 0,
    "history": []  # {"sender": "user/bot", "text": "...", "ts": "..."}
}

LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "chat.log")
os.makedirs(LOG_DIR, exist_ok=True)

EXPORT_DIR = "exports"
os.makedirs(EXPORT_DIR, exist_ok=True)


def write_log(sender: str, text: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {sender.upper()}: {text}\n")


def add_history(sender: str, text: str, keep_last: int = 20):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session["history"].append({"sender": sender, "text": text, "ts": ts})
    if len(session["history"]) > keep_last:
        session["history"] = session["history"][-keep_last:]


def export_knowledge_base():
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"knowledge_base_{ts}.json"
    path = os.path.join(EXPORT_DIR, filename)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(knowledge_base, f, indent=2, ensure_ascii=False)

    return path


def list_backups(limit: int = 10):
    files = [
        f for f in os.listdir(EXPORT_DIR)
        if f.startswith("knowledge_base_") and f.endswith(".json")
    ]
    files.sort(reverse=True)  # en yeni başta
    return files[:limit]


def import_backup_file(filename: str):
    """
    Verilen filename (exports içindeki) yedeği geri yükler.
    """
    global knowledge_base

    path = os.path.join(EXPORT_DIR, filename)

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return f"Yedek okunamadı: {e}"

    # format kontrolü
    if not isinstance(data, dict) or "questions" not in data or not isinstance(data["questions"], list):
        return "Yedek formatı hatalı (questions listesi bulunamadı)."

    try:
        save_knowledge_base("knowledge_base.json", data)
        knowledge_base = data
    except Exception as e:
        return f"Dosyaya yazılamadı: {e}"

    return f"Geri yüklendi ✅\n{path}"


# ------------------ MATH TOOL (SAFE) ------------------
_ALLOWED_OPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.Pow: op.pow,
    ast.Mod: op.mod,
    ast.USub: op.neg,
    ast.UAdd: op.pos,
}


def safe_eval(expr: str) -> float:
    node = ast.parse(expr, mode="eval")

    def _eval(n):
        if isinstance(n, ast.Expression):
            return _eval(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _ALLOWED_OPS:
            return _ALLOWED_OPS[type(n.op)](_eval(n.left), _eval(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _ALLOWED_OPS:
            return _ALLOWED_OPS[type(n.op)](_eval(n.operand))
        raise ValueError("Geçersiz ifade")

    return _eval(node)


def normalize_math_text(s: str) -> str:
    s = s.strip().lower()
    s = s.replace(" artı ", "+").replace(" arti ", "+")
    s = s.replace(" eksi ", "-")
    s = s.replace(" çarpı ", "*").replace(" carpi ", "*")
    s = s.replace(" bölü ", "/").replace(" bolu ", "/")
    s = s.replace(" üzeri ", "^").replace(" ussu ", "^")
    s = re.sub(r"[^0-9\.\+\-\*\/\(\)\^\%\s=]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def try_math(user_message: str):
    s = normalize_math_text(user_message)
    s = s.replace("^", "**").replace("=", "").strip()

    if not s:
        return None

    if re.fullmatch(r"[0-9\.\s\+\-\*\/\(\)\%]+(\*\*[0-9\.\s\+\-\*\/\(\)\%]+)*", s) is None:
        return None

    try:
        result = safe_eval(s)
        if isinstance(result, float) and result.is_integer():
            result = int(result)
        return f"Sonuç: {result}"
    except Exception:
        return "Bu işlemi hesaplayamadım 😅"


# ------------------ UI SETUP ------------------
window = tk.Tk()
window.title("Chatbot")
window.geometry("1100x750")

chat_container = tk.Frame(window)
chat_container.pack(fill="both", expand=True)

canvas = tk.Canvas(chat_container, bg="#f5f5f5", highlightthickness=0)
scrollbar = tk.Scrollbar(chat_container, orient="vertical", command=canvas.yview)

canvas.pack(side="left", fill="both", expand=True)
scrollbar.pack(side="right", fill="y")

canvas.configure(yscrollcommand=scrollbar.set)

chat_frame = tk.Frame(canvas, bg="#f5f5f5")
canvas.create_window((0, 0), window=chat_frame, anchor="nw", tags=("chatwin",))


def update_scrollregion():
    canvas.update_idletasks()
    canvas.configure(scrollregion=canvas.bbox("all"))


def resize_chat_frame(event):
    canvas.itemconfig("chatwin", width=event.width)
    update_scrollregion()


canvas.bind("<Configure>", resize_chat_frame)


def on_mousewheel(event):
    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


window.bind_all("<MouseWheel>", on_mousewheel)
chat_frame.bind("<Configure>", lambda e: update_scrollregion())


# ------------------ CHAT LOGIC ------------------
def add_message(text, sender="bot"):
    if sender == "user":
        session["user_messages"] += 1
    else:
        session["bot_messages"] += 1

    add_history(sender, text)
    write_log(sender, text)

    outer = tk.Frame(chat_frame, bg="#f5f5f5")
    outer.pack(fill=tk.X, pady=6)

    if sender == "user":
        inner = tk.Frame(outer, bg="#f5f5f5")
        inner.pack(anchor="e", padx=80)
        bg = "#dcf8c6"
    else:
        inner = tk.Frame(outer, bg="#f5f5f5")
        inner.pack(anchor="w", padx=80)
        bg = "#ffffff"

    msg = tk.Label(
        inner,
        text=text,
        bg=bg,
        fg="black",
        padx=12,
        pady=8,
        wraplength=700,
        justify="left",
        font=("Helvetica", 14)
    )
    msg.pack()

    update_scrollregion()
    canvas.yview_moveto(1.0)


def learn_new_answer(question):
    answer = simpledialog.askstring(
        "Bana öğret",
        f"{question}\n\nNasıl cevap vermeliyim?"
    )

    if answer:
        knowledge_base["questions"].append({"question": question, "answer": answer})
        save_knowledge_base("knowledge_base.json", knowledge_base)
        session["learned_count"] += 1
        return "Teşekkürler, yeni şeyler öğrendim 😊"

    return "Tamam."


def get_bot_response(user_message):
    global pending_choices, pending_import

    # ------------------ IMPORT SEÇİMİ BEKLENİYORSA ------------------
    if pending_import is not None:
        txt = user_message.strip().lower()

        if txt in ("iptal", "cancel", "vazgeç", "vazgec"):
            pending_import = None
            return "Import iptal edildi."

        if txt.isdigit():
            idx = int(txt) - 1
            files = pending_import["files"]
            if 0 <= idx < len(files):
                chosen = files[idx]

                confirm = messagebox.askyesno(
                    "Import",
                    f"Bu yedek geri yüklenecek:\n{chosen}\n\nDevam edilsin mi?"
                )
                if not confirm:
                    pending_import = None
                    return "İptal edildi."

                pending_import = None
                pending_choices = None  # karışmasın
                return import_backup_file(chosen)

        return "Lütfen listedeki bir numarayı yaz (örn: 1) veya 'iptal'."

    # ------------------ TOP-3 SEÇİMİ BEKLENİYORSA ------------------
    if pending_choices is not None:
        choice_text = user_message.strip().lower()

        if choice_text in ("1", "2", "3"):
            idx = int(choice_text) - 1
            choices = pending_choices["choices"]
            pending_choices = None
            if idx < len(choices):
                return get_answer_for_question(choices[idx], knowledge_base)
            return "Geçersiz seçim."

        if choice_text in ("4", "none", "hicbiri", "hiçbiri"):
            original = pending_choices["original"]
            pending_choices = None
            return learn_new_answer(original)

        if choice_text in ("iptal", "cancel", "vazgeç", "vazgec"):
            pending_choices = None
            return "Tamam, iptal ettim."

        return "Lütfen 1, 2, 3, 4 yaz (veya 'iptal')."

    # ------------------ COMMANDS ------------------
    cmd = user_message.strip().lower()

    if cmd == "/help":
        return (
            "Komutlar: /help, /stats, /clear, /session, /last, /export, /import\n"
            "Top-3 öneri: emin değilsem seçenek sunarım (1/2/3)\n"
            "4) Hiçbiri -> bana öğret\n"
            "Import: /import yaz -> liste gelir -> numara seç\n"
            "Matematik: 3+3, (2+3)*4, 10 eksi 11\n"
            "İptal: iptal"
        )

    if cmd == "/stats":
        return f"Bilgi tabanında {len(knowledge_base['questions'])} soru var."

    if cmd == "/session":
        return (
            f"Oturum başlangıcı: {session['started_at']}\n"
            f"Kullanıcı mesajı: {session['user_messages']}\n"
            f"Bot mesajı: {session['bot_messages']}\n"
            f"Bu oturum öğrenilen: {session['learned_count']}\n"
            f"Log dosyası: {LOG_FILE}"
        )

    if cmd == "/last":
        if not session["history"]:
            return "Henüz kayıt yok."
        lines = ["Son mesajlar:"]
        for item in session["history"][-10:]:
            who = "Sen" if item["sender"] == "user" else "Bot"
            lines.append(f"- {who}: {item['text']}")
        return "\n".join(lines)

    if cmd == "/export":
        path = export_knowledge_base()
        return f"Yedek alındı ✅\n{path}"

    if cmd == "/import":
        pending_choices = None  # karışmasın
        files = list_backups(limit=10)
        if not files:
            return "Hiç yedek yok. Önce /export yap."

        pending_import = {"files": files}

        lines = ["Hangi yedeği geri yükleyeyim? (numara yaz)"]
        for i, name in enumerate(files, start=1):
            lines.append(f"{i}) {name}")
        lines.append("İptal için: iptal")
        return "\n".join(lines)

    if cmd == "/clear":
        for w in chat_frame.winfo_children():
            w.destroy()
        update_scrollregion()
        pending_choices = None
        pending_import = None
        return "Sohbet temizlendi ✅"

    # ------------------ MATH TOOL ------------------
    math_ans = try_math(user_message)
    if math_ans:
        return math_ans

    # ------------------ KB MATCH ------------------
    all_questions = [q["question"] for q in knowledge_base["questions"]]
    top3 = get_top_matches(user_message, all_questions, n=3, cutoff=0.45)

    if top3:
        best = top3[0]
        score = similarity(user_message, best)

        if score >= 0.75:
            return get_answer_for_question(best, knowledge_base)

        pending_choices = {"original": user_message, "choices": top3}

        lines = ["Bunu mu demek istedin? (1/2/3/4 yaz)"]
        for i, q in enumerate(top3, start=1):
            lines.append(f"{i}) {q}")
        lines.append("4) Hiçbiri (bana öğret)")
        lines.append("İptal için: iptal")
        return "\n".join(lines)

    # ------------------ TEACH MODE ------------------
    teach = messagebox.askyesno(
        "Bilmiyorum",
        "Bu sorunun cevabını bilmiyorum, bana öğretmek ister misin?"
    )

    if teach:
        return learn_new_answer(user_message)

    return "Tamam, bunu öğrenmiyorum."


def send_message(event=None):
    msg = input_entry.get().strip()
    if not msg:
        return

    add_message(msg, sender="user")
    bot = get_bot_response(msg)
    add_message(bot, sender="bot")

    input_entry.delete(0, tk.END)


# ------------------ INPUT AREA ------------------
input_frame = tk.Frame(window, bg="#d0d0d0")
input_frame.pack(fill=tk.X, side="bottom")

input_entry = tk.Entry(input_frame, font=("Helvetica", 14), relief=tk.FLAT)
input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10, pady=10)
input_entry.bind("<Return>", send_message)

send_button = tk.Button(
    input_frame,
    text="Gönder",
    command=send_message,
    bg="#4a90e2",
    fg="white",
    font=("Helvetica", 12),
    relief=tk.FLAT
)
send_button.pack(side=tk.RIGHT, padx=10, pady=10)


# ------------------ STARTUP FIXES ------------------
window.after(300, lambda: add_message("Merhaba! Ben ChatBot 😊", sender="bot"))
window.after(200, lambda: input_entry.focus_force())

window.lift()
window.attributes("-topmost", True)
window.after(500, lambda: window.attributes("-topmost", False))

window.mainloop()
