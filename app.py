import json, os, re, secrets, time, urllib.parse, urllib.request
from collections import defaultdict, deque
from datetime import date, timedelta
import pymysql
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()
app = Flask(__name__, static_folder="static")
app.secret_key = os.getenv("SECRET_KEY", "dev-change-me")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)
ADMIN = os.getenv("ADMIN_EMAIL", "").strip().lower()  # this email becomes the admin when it signs in
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
CFG = dict(host=os.getenv("DB_HOST", "localhost"), port=int(os.getenv("DB_PORT", 3306)),
           user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", ""))
NAME = os.getenv("DB_NAME", "librivault")

TABLES = [
 "CREATE TABLE IF NOT EXISTS users(id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(80) NOT NULL, email VARCHAR(120) NOT NULL UNIQUE, pw VARCHAR(255) NOT NULL, created TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
 "CREATE TABLE IF NOT EXISTS books(id INT AUTO_INCREMENT PRIMARY KEY, title VARCHAR(200) NOT NULL, author VARCHAR(120) NOT NULL, genre VARCHAR(40) NOT NULL, pub_year INT NOT NULL, isbn VARCHAR(20) NOT NULL UNIQUE, cover_id INT NULL, price INT NOT NULL, stock INT NOT NULL DEFAULT 25, INDEX(genre), INDEX(pub_year))",
 "CREATE TABLE IF NOT EXISTS orders(id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, total INT NOT NULL, card_last4 CHAR(4), pay_ref VARCHAR(20), created TIMESTAMP DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(user_id) REFERENCES users(id))",
 "CREATE TABLE IF NOT EXISTS order_items(id INT AUTO_INCREMENT PRIMARY KEY, order_id INT NOT NULL, book_id INT NOT NULL, qty INT NOT NULL, price INT NOT NULL, FOREIGN KEY(order_id) REFERENCES orders(id), FOREIGN KEY(book_id) REFERENCES books(id))",
 "CREATE TABLE IF NOT EXISTS wishlist(user_id INT NOT NULL, book_id INT NOT NULL, PRIMARY KEY(user_id,book_id), FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(book_id) REFERENCES books(id))",
 "CREATE TABLE IF NOT EXISTS loans(id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, book_id INT NOT NULL, due DATE NOT NULL, returned DATETIME NULL, FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(book_id) REFERENCES books(id))",
]
# upgrades for databases created by the first version; errors (column exists) are ignored
MIGR = ["ALTER TABLE books MODIFY isbn VARCHAR(20) NOT NULL", "ALTER TABLE books ADD COLUMN cover_id INT NULL",
        "ALTER TABLE orders ADD COLUMN card_last4 CHAR(4)", "ALTER TABLE orders ADD COLUMN pay_ref VARCHAR(20)"]

# title|author|genre|first published|ISBN-13 (used for Open Library covers)|price in INR
SEED = """
Pride and Prejudice|Jane Austen|Classic|1813|9780141439518|299
The Great Gatsby|F. Scott Fitzgerald|Classic|1925|9780743273565|279
Brave New World|Aldous Huxley|Classic|1932|9780060850524|349
1984|George Orwell|Classic|1949|9780451524935|349
The Catcher in the Rye|J.D. Salinger|Classic|1951|9780316769488|329
To Kill a Mockingbird|Harper Lee|Classic|1960|9780061120084|399
The Hobbit|J.R.R. Tolkien|Fantasy|1937|9780547928227|449
The Fellowship of the Ring|J.R.R. Tolkien|Fantasy|1954|9780544003415|549
A Game of Thrones|George R.R. Martin|Fantasy|1996|9780553593716|599
Harry Potter and the Sorcerer's Stone|J.K. Rowling|Fantasy|1997|9780590353427|499
Circe|Madeline Miller|Fantasy|2018|9780316556347|499
Foundation|Isaac Asimov|Sci-Fi|1951|9780553293357|399
Fahrenheit 451|Ray Bradbury|Sci-Fi|1953|9781451673319|329
Dune|Frank Herbert|Sci-Fi|1965|9780441013593|549
The Hitchhiker's Guide to the Galaxy|Douglas Adams|Sci-Fi|1979|9780345391803|349
Neuromancer|William Gibson|Sci-Fi|1984|9780441569595|429
Station Eleven|Emily St. John Mandel|Sci-Fi|2014|9780804172448|449
Project Hail Mary|Andy Weir|Sci-Fi|2021|9780593135204|599
Murder on the Orient Express|Agatha Christie|Mystery|1934|9780062693662|299
The Da Vinci Code|Dan Brown|Mystery|2003|9780307474278|399
Gone Girl|Gillian Flynn|Mystery|2012|9780307588371|449
The Silent Patient|Alex Michaelides|Mystery|2019|9781250301697|449
A Brief History of Time|Stephen Hawking|Science|1988|9780553380163|449
Cosmos|Carl Sagan|Science|1980|9780345539434|499
Sapiens|Yuval Noah Harari|Science|2011|9780062316097|549
Thinking, Fast and Slow|Daniel Kahneman|Science|2011|9780374533557|499
Man's Search for Meaning|Viktor E. Frankl|Self-Help|1946|9780807014271|299
The Alchemist|Paulo Coelho|Self-Help|1988|9780062315007|349
The Power of Habit|Charles Duhigg|Self-Help|2012|9780812981605|449
Atomic Habits|James Clear|Self-Help|2018|9780735211292|499
Meditations|Marcus Aurelius|Philosophy|180|9780812968255|299
Born a Crime|Trevor Noah|Biography|2016|9780399588174|449
Educated|Tara Westover|Biography|2018|9780399590504|449
Becoming|Michelle Obama|Biography|2018|9781524763138|599
Midnight's Children|Salman Rushdie|Indian Writing|1981|9780812976533|549
The God of Small Things|Arundhati Roy|Indian Writing|1997|9780812979657|449
Pachinko|Min Jin Lee|Fiction|2017|9781455563937|499
Where the Crawdads Sing|Delia Owens|Fiction|2018|9780735219090|449
The Midnight Library|Matt Haig|Fiction|2020|9780525559474|399
Klara and the Sun|Kazuo Ishiguro|Fiction|2021|9780593318171|449
Frankenstein|Mary Shelley|Classic|1818|9780141439471|299
Jane Eyre|Charlotte Brontë|Classic|1847|9780141441146|299
Wuthering Heights|Emily Brontë|Classic|1847|9780141439556|279
Moby-Dick|Herman Melville|Classic|1851|9780142437247|349
Crime and Punishment|Fyodor Dostoevsky|Classic|1866|9780143107637|399
Dracula|Bram Stoker|Classic|1897|9780141439846|299
Animal Farm|George Orwell|Classic|1945|9780451526342|249
Lord of the Flies|William Golding|Classic|1954|9780399501487|329
One Hundred Years of Solitude|Gabriel García Márquez|Classic|1967|9780060883287|449
Slaughterhouse-Five|Kurt Vonnegut|Classic|1969|9780385333849|379
Beloved|Toni Morrison|Fiction|1987|9781400033416|449
Life of Pi|Yann Martel|Fiction|2001|9780156027328|399
The Kite Runner|Khaled Hosseini|Fiction|2003|9781594631931|399
The Book Thief|Markus Zusak|Fiction|2005|9780375842207|449
The Road|Cormac McCarthy|Fiction|2006|9780307387899|399
Americanah|Chimamanda Ngozi Adichie|Fiction|2013|9780307455925|449
Ender's Game|Orson Scott Card|Sci-Fi|1985|9780812550702|399
Snow Crash|Neal Stephenson|Sci-Fi|1992|9780553380958|449
The Left Hand of Darkness|Ursula K. Le Guin|Sci-Fi|1969|9780441478125|399
The Martian|Andy Weir|Sci-Fi|2011|9780553418026|449
Ready Player One|Ernest Cline|Sci-Fi|2011|9780307887436|399
The Lion, the Witch and the Wardrobe|C.S. Lewis|Fantasy|1950|9780064404990|299
The Name of the Wind|Patrick Rothfuss|Fantasy|2007|9780756404741|499
Mistborn: The Final Empire|Brandon Sanderson|Fantasy|2006|9780765311788|499
And Then There Were None|Agatha Christie|Mystery|1939|9780062073488|299
The Girl with the Dragon Tattoo|Stieg Larsson|Mystery|2005|9780307454546|449
Guns, Germs, and Steel|Jared Diamond|History|1997|9780393354324|499
The Diary of a Young Girl|Anne Frank|Biography|1947|9780553296983|299
Long Walk to Freedom|Nelson Mandela|Biography|1994|9780316548182|499
Steve Jobs|Walter Isaacson|Biography|2011|9781451648539|549
Deep Work|Cal Newport|Self-Help|2016|9781455586691|449
Rich Dad Poor Dad|Robert T. Kiyosaki|Self-Help|1997|9781612680194|349
The 7 Habits of Highly Effective People|Stephen R. Covey|Self-Help|1989|9781982137274|449
Clean Code|Robert C. Martin|Technology|2008|9780132350884|599
The Pragmatic Programmer|Andrew Hunt|Technology|1999|9780135957059|649
Zero to One|Peter Thiel|Technology|2014|9780804139298|449
Homo Deus|Yuval Noah Harari|Science|2015|9780062464316|549
Wings of Fire|A.P.J. Abdul Kalam|Indian Writing|1999|9788173711466|299
The White Tiger|Aravind Adiga|Indian Writing|2008|9781416562603|399
The Prince|Niccolò Machiavelli|Philosophy|1532|9780140449150|249
Milk and Honey|Rupi Kaur|Poetry|2014|9781449474256|349
"""

def db():
    return pymysql.connect(database=NAME, charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, **CFG)

def init_db():
    try:  # managed hosts often pre-create the database and forbid CREATE DATABASE
        c = pymysql.connect(**CFG)
        c.cursor().execute(f"CREATE DATABASE IF NOT EXISTS `{NAME}` CHARACTER SET utf8mb4")
        c.close()
    except pymysql.MySQLError:
        pass
    con = db()
    with con.cursor() as k:
        for s in TABLES:
            k.execute(s)
        for s in MIGR:
            try:
                k.execute(s)
            except pymysql.MySQLError:
                pass
        rows = [l.split("|") for l in SEED.strip().splitlines()]
        k.executemany("INSERT IGNORE INTO books(title,author,genre,pub_year,isbn,price) VALUES(%s,%s,%s,%s,%s,%s)", rows)
    con.commit()
    con.close()

def err(msg, code=400):
    return jsonify(error=msg), code

@app.get("/")
def home():
    return send_from_directory("static", "index.html")

@app.get("/api/books")
def books():
    g, q, s = request.args.get("genre", ""), request.args.get("q", "").strip(), request.args.get("sort", "new")
    sql, a = "SELECT id,title,author,genre,pub_year,isbn,cover_id,price,stock FROM books WHERE 1=1", []
    if g and g != "All":
        sql += " AND genre=%s"; a.append(g)
    if q:
        sql += " AND (title LIKE %s OR author LIKE %s)"; a += [f"%{q}%"] * 2
    sql += {"new": " ORDER BY pub_year DESC,title", "old": " ORDER BY pub_year ASC,title"}.get(s, " ORDER BY title")
    con = db()
    try:
        with con.cursor() as k:
            k.execute(sql, a); rows = k.fetchall()
            k.execute("SELECT genre,COUNT(*) n FROM books GROUP BY genre ORDER BY genre")
            genres = k.fetchall()
    finally:
        con.close()
    return jsonify(books=rows, genres=genres)

def start(uid, name, email):
    c = session.get("csrf") or secrets.token_urlsafe(16)
    session.clear()
    session.update(uid=uid, name=name, csrf=c, admin=bool(ADMIN) and email == ADMIN)
    return jsonify(name=name, admin=session["admin"])

@app.post("/api/register")
def register():
    d = request.get_json(silent=True) or {}
    n, e, p = (d.get("name") or "").strip()[:80], (d.get("email") or "").strip().lower()[:120], d.get("password") or ""
    if not n or "@" not in e or len(p) < 8:
        return err("Enter your name, a valid email and a password of 8+ characters.")
    con = db()
    try:
        with con.cursor() as k:
            k.execute("SELECT id FROM users WHERE email=%s", (e,))
            if k.fetchone():
                return err("That email already has an account.", 409)
            k.execute("INSERT INTO users(name,email,pw) VALUES(%s,%s,%s)", (n, e, generate_password_hash(p)))
            uid = k.lastrowid
        con.commit()
    finally:
        con.close()
    return start(uid, n, e)

@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    con = db()
    try:
        with con.cursor() as k:
            k.execute("SELECT id,name,pw FROM users WHERE email=%s", ((d.get("email") or "").strip().lower(),))
            u = k.fetchone()
    finally:
        con.close()
    if not u or not check_password_hash(u["pw"], d.get("password") or ""):
        return err("Wrong email or password.", 401)
    return start(u["id"], u["name"], (d.get("email") or "").strip().lower())

@app.post("/api/logout")
def logout():
    c = session.get("csrf")
    session.clear()
    session["csrf"] = c
    return jsonify(ok=True)

@app.get("/api/me")
def me():
    session.setdefault("csrf", secrets.token_urlsafe(16))
    return jsonify(name=session.get("name"), admin=session.get("admin", False), csrf=session["csrf"])

@app.post("/api/checkout")
def checkout():
    uid = session.get("uid")
    if not uid:
        return err("Please sign in to buy.", 401)
    body = request.get_json(silent=True) or {}
    want = {}
    for it in body.get("items") or []:
        try:
            i = int(it["id"]); want[i] = want.get(i, 0) + max(1, min(int(it["qty"]), 10))
        except (KeyError, TypeError, ValueError):
            return err("Bad cart.")
    if not want:
        return err("Your cart is empty.")
    con = db()
    try:
        with con.cursor() as k:
            k.execute(f"SELECT id,title,price,stock FROM books WHERE id IN ({','.join(['%s'] * len(want))}) FOR UPDATE", list(want))
            rows = k.fetchall()
            if len(rows) != len(want):
                return err("A book in your cart is no longer available.")
            total = 0
            for r in rows:
                if r["stock"] < want[r["id"]]:
                    return err(f"Only {r['stock']} left of {r['title']}.", 409)
                total += r["price"] * want[r["id"]]
            ok, last4, ref = charge(body.get("card") or {})
            if not ok:
                return err(last4, 402)
            k.execute("INSERT INTO orders(user_id,total,card_last4,pay_ref) VALUES(%s,%s,%s,%s)", (uid, total, last4, ref))
            oid = k.lastrowid
            for r in rows:
                k.execute("INSERT INTO order_items(order_id,book_id,qty,price) VALUES(%s,%s,%s,%s)", (oid, r["id"], want[r["id"]], r["price"]))
                k.execute("UPDATE books SET stock=stock-%s WHERE id=%s", (want[r["id"]], r["id"]))
        con.commit()
    finally:
        con.close()
    return jsonify(order=oid, total=total, last4=last4, ref=ref)

@app.get("/api/orders")
def orders():
    uid = session.get("uid")
    if not uid:
        return err("Please sign in.", 401)
    con = db()
    try:
        with con.cursor() as k:
            k.execute("""SELECT o.id,o.total,o.card_last4,DATE_FORMAT(o.created,'%%d %%b %%Y') d,
                GROUP_CONCAT(CONCAT(b.title,' x',i.qty) SEPARATOR ', ') items
                FROM orders o JOIN order_items i ON i.order_id=o.id JOIN books b ON b.id=i.book_id
                WHERE o.user_id=%s GROUP BY o.id ORDER BY o.id DESC""", (uid,))
            rows = k.fetchall()
    finally:
        con.close()
    return jsonify(orders=rows)


def luhn(n):
    s = 0
    for i, d in enumerate(map(int, reversed(n))):
        d = d * 2 if i % 2 else d
        s += d - 9 if d > 9 else d
    return s % 10 == 0

def charge(c):
    """Demo gateway: validates like a real one but moves no money and never stores the full card."""
    n = re.sub(r"\D", "", str(c.get("number", "")))
    if not 13 <= len(n) <= 19 or not luhn(n):
        return False, "That card number is not valid.", None
    m = re.fullmatch(r"(\d\d)\s*/\s*(\d\d)", str(c.get("exp", "")).strip())
    if not m or not 1 <= int(m[1]) <= 12:
        return False, "Use the expiry as MM/YY.", None
    t = date.today()
    if (2000 + int(m[2]), int(m[1])) < (t.year, t.month):
        return False, "That card has expired.", None
    if not re.fullmatch(r"\d{3,4}", str(c.get("cvc", ""))):
        return False, "Enter the 3 digit security code.", None
    if n == "4000000000000002":
        return False, "The test bank declined this card.", None
    return True, n[-4:], "TXN" + secrets.token_hex(5).upper()

HITS = defaultdict(deque)

@app.before_request
def guard():
    """CSRF token check and per-IP rate limit (in memory, per process) for every API POST."""
    if request.method != "POST" or not request.path.startswith("/api/"):
        return
    if not session.get("csrf") or request.headers.get("X-CSRF") != session.get("csrf"):
        return err("Session expired. Refresh the page and try again.", 403)
    limit = 8 if request.path in ("/api/login", "/api/register") else 60
    q, now = HITS[(request.remote_addr, request.path)], time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        return err("Too many attempts. Wait a minute and try again.", 429)
    q.append(now)

def bid():
    try:
        return int((request.get_json(silent=True) or {}).get("id", 0))
    except (TypeError, ValueError):
        return 0

@app.post("/api/wish")
def wish():
    uid, i = session.get("uid"), bid()
    if not uid:
        return err("Please sign in.", 401)
    con = db()
    try:
        with con.cursor() as k:
            k.execute("DELETE FROM wishlist WHERE user_id=%s AND book_id=%s", (uid, i))
            on = k.rowcount == 0
            if on:
                k.execute("INSERT INTO wishlist(user_id,book_id) VALUES(%s,%s)", (uid, i))
        con.commit()
    except pymysql.MySQLError:
        return err("Book not found.", 404)
    finally:
        con.close()
    return jsonify(on=on)

@app.post("/api/borrow")
def borrow():
    uid, i = session.get("uid"), bid()
    if not uid:
        return err("Please sign in.", 401)
    con = db()
    try:
        with con.cursor() as k:
            k.execute("SELECT COUNT(*) n FROM loans WHERE user_id=%s AND returned IS NULL", (uid,))
            if k.fetchone()["n"] >= 3:
                return err("You can borrow up to 3 books at a time.", 409)
            k.execute("SELECT 1 FROM loans WHERE user_id=%s AND book_id=%s AND returned IS NULL", (uid, i))
            if k.fetchone():
                return err("You already have this book.", 409)
            k.execute("UPDATE books SET stock=stock-1 WHERE id=%s AND stock>0", (i,))
            if not k.rowcount:
                return err("No copies available.", 409)
            due = date.today() + timedelta(days=14)
            k.execute("INSERT INTO loans(user_id,book_id,due) VALUES(%s,%s,%s)", (uid, i, due))
        con.commit()
    finally:
        con.close()
    return jsonify(due=due.strftime("%d %b %Y"))

@app.post("/api/return")
def give_back():
    uid, i = session.get("uid"), bid()
    if not uid:
        return err("Please sign in.", 401)
    con = db()
    try:
        with con.cursor() as k:
            k.execute("SELECT book_id FROM loans WHERE id=%s AND user_id=%s AND returned IS NULL", (i, uid))
            r = k.fetchone()
            if not r:
                return err("Loan not found.", 404)
            k.execute("UPDATE loans SET returned=NOW() WHERE id=%s", (i,))
            k.execute("UPDATE books SET stock=stock+1 WHERE id=%s", (r["book_id"],))
        con.commit()
    finally:
        con.close()
    return jsonify(ok=True)

@app.get("/api/shelf")
def shelf():
    uid = session.get("uid")
    if not uid:
        return err("Please sign in.", 401)
    con = db()
    try:
        with con.cursor() as k:
            k.execute("""SELECT l.id,b.title,DATE_FORMAT(l.due,'%%d %%b %%Y') due,l.due<CURDATE() late
                FROM loans l JOIN books b ON b.id=l.book_id WHERE l.user_id=%s AND l.returned IS NULL ORDER BY l.due""", (uid,))
            loans = k.fetchall()
            k.execute("SELECT b.id,b.title,b.author FROM wishlist w JOIN books b ON b.id=w.book_id WHERE w.user_id=%s", (uid,))
            w = k.fetchall()
    finally:
        con.close()
    for l in loans:
        l["late"] = bool(l["late"])
    return jsonify(loans=loans, wish=[b["id"] for b in w], wishbooks=w)

def admin_only():
    return None if session.get("admin") else err("Admins only.", 403)

@app.get("/api/admin/ol")
def ol_search():
    if (e := admin_only()):
        return e
    u = "https://openlibrary.org/search.json?" + urllib.parse.urlencode(
        {"q": request.args.get("q", ""), "limit": 10, "fields": "title,author_name,first_publish_year,cover_i,isbn"})
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "LibriVault/1.0"}), timeout=8) as r:
            docs = json.load(r).get("docs", [])
    except Exception:
        return err("Open Library is not reachable right now.", 502)
    return jsonify(results=[{"title": d["title"], "author": (d.get("author_name") or ["Unknown"])[0],
                             "year": d.get("first_publish_year"), "cover_id": d.get("cover_i"),
                             "isbn": next((x for x in d.get("isbn", []) if len(x) == 13), None)} for d in docs if d.get("title")])

@app.post("/api/admin/book")
def add_book():
    if (e := admin_only()):
        return e
    d = request.get_json(silent=True) or {}
    con = db()
    try:
        isbn = d.get("isbn") or f"ol{d.get('cover_id') or secrets.token_hex(5)}"
        with con.cursor() as k:
            k.execute("INSERT IGNORE INTO books(title,author,genre,pub_year,isbn,cover_id,price,stock) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                      (d["title"][:200], d["author"][:120], str(d.get("genre") or "Fiction")[:40], int(d.get("year") or 0),
                       isbn, d.get("cover_id"), int(d["price"]), int(d.get("stock", 10))))
            added = k.rowcount
        con.commit()
    except (KeyError, TypeError, ValueError, pymysql.MySQLError):
        return err("Check the book details.")
    finally:
        con.close()
    return jsonify(ok=True) if added else err("That book is already in the catalogue.", 409)

try:
    init_db()
except pymysql.MySQLError as e:
    print("Database not ready:", e)

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 8000)))
