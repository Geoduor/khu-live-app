"""KHU's magazine and news: posts are read right and as plain text, only what KHU still has is shown, a flood of new posts
waits for the admin, a bad answer changes nothing, the admin can hide a post, and each picture is kept here in two small sizes."""
import io, json, os, sys, tempfile, logging
logging.getLogger("apscheduler").setLevel(logging.ERROR)
os.environ["ADMIN_TOKEN"] = "tok-123"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database as db
if not os.environ.get("DATABASE_URL"):
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
import main
import khu_news as kn
from fastapi.testclient import TestClient

fails = []
def check(label, ok, why=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  {why}" if why and not ok else ""))
    if not ok: fails.append(label)

db.init_db()
main.scheduler.pause()
K, ADMIN = "https://www.kenyahockeyunion.org", {"x-admin-token": "tok-123"}
UP = f"{K}/wp-content/uploads"
c = TestClient(main.app)

def post(i, when, title, pdf="", text="", image=True, host=K):
    body = f'<p><a href="{UP}/{pdf}">{pdf.rsplit("/", 1)[-1][:-4]}</a><a href="{UP}/{pdf}" class="wp-block-file__button" download>Download</a></p>' if pdf else text
    media = [{"media_details": {"sizes": {k: {"source_url": f"{UP}/{when[:7].replace('-', '/')}/p{i}-{size}.jpg"} for k, size in (("medium", "300x200"), ("medium_large", "768x511"), ("full", "full"))}}}]
    return {"id": i, "date": f"{when}T10:00:00", "link": f"{host}/{i}/", "title": {"rendered": title}, "content": {"rendered": body}, **({"_embedded": {"wp:featuredmedia": media}} if image else {})}
one = lambda *a, **k: (kn.parse([post(*a, **k)]) or [None])[0]

print("1. Reading a post")
x = one(4746, "2026-12-21", "EIGHTH IN THE WORLD.", "2026/12/Hockey-Jamii-Issue-15-Christmas-Copy-.pdf")
check("a magazine with a headline of its own", x == {"id": 4746, "kind": "magazine", "title": "Eighth in the World", "date": "2026-12-21", "issue": 15, "url": f"{K}/4746/",
      "pdf": f"{UP}/2026/12/Hockey-Jamii-Issue-15-Christmas-Copy-.pdf", "text": "", "image": f"{UP}/2026/12/p4746-300x200.jpg", "cover": f"{UP}/2026/12/p4746-768x511.jpg"}, x)
want = [("Monthly Hockey Jamii", "SEPTEMBER-2026-HOCKEY-JAMII-012.pdf", "2026-09-09", "Hockey Jamii, September 2026", 12),
        ("Monthly HOCKEY JAMII &#8211;  EDITION 10", "HOCKEY-JAMII-JUNE-EDITION-10-FC-PUB.pdf", "2026-07-09", "Hockey Jamii, June 2026", 10),
        ("January 2026 Monthly Hockey Jamii", "jan-2026-Hockey-Jamii-006-PUB.pdf", "2026-02-05", "Hockey Jamii, January 2026", 6),
        ("Hockey Jamii: November 2025 Edition", "NOVEMBER-2025-Hockey-Jamii-PUB-FC-1.pdf", "2025-12-06", "Hockey Jamii, November 2025", 0),
        ("Monthly Hockey Jamii", "DEC-HOCKEY-JAMII-005.pdf", "2026-01-06", "Hockey Jamii, December 2025", 5),
        ("Hockey Jamii", "Hockey-Jamii-Christmas.pdf", "2026-12-21", "Hockey Jamii, December 2026", 0)]
got = [(one(1, on, title, f"2026/01/{pdf}")["title"], one(1, on, title, f"2026/01/{pdf}")["issue"]) for title, pdf, on, *_ in want]
check("the others are named after their month; a number only where KHU gives one", got == [(t, n) for *_, t, n in want], got)
x = one(5, "2026-11-06", "Peter Obalo Umpires the Hero Asian Champions Trophy Final", "2026/11/Peter-Obalo-Congratulations.pdf")
check("another PDF is news", (x["kind"], x["issue"], x["text"]) == ("news", 0, ""))
long = "<p>By Kelvin Mwangi<br>The Kenya Hockey Union elections &amp; the new team <b>are done</b>.</p><script>alert(1)</script>" + "<p>word word word</p>" * 40
x = one(6, "2025-07-30", "Kenya Hockey Union&#8217;s &lt;b&gt;AGM&lt;/b&gt;", text=long.replace("<script>alert(1)</script>", ""))
check("a news text: only the first lines, as plain text", x["title"] == "Kenya Hockey Union’s <b>AGM</b>" and x["text"].startswith("By Kelvin Mwangi The Kenya Hockey Union elections & the new team are done. word") and len(x["text"]) <= kn.EXCERPT + 1 and x["text"].endswith("word…"), x)
check("nothing to read, or not on KHU's site: left out", [one(7, "2023-04-21", "Match Day 3", text="You must be logged in to view this content."), one(8, "2026-01-01", "Hello", text=long, host="https://evil.example")] == [None, None])
check("no picture is fine", (one(9, "2026-01-01", "Text", text=long, image=False)["image"], one(9, "2026-01-01", "Text", text=long, image=False)["cover"]) == ("", ""))
check("capitals of names stay", kn.headline("KHU AND FIH AGREE ON U21 CUP FOR UK") == "KHU and FIH Agree on U21 Cup for UK" and kn.headline("Kenya Hockey Union") == "Kenya Hockey Union")

print("2. Keeping up with KHU")
site = [post(i, f"2026-{i:02}-10", "Monthly Hockey Jamii", f"2026/{i:02}/Hockey-Jamii-Issue-{i}.pdf") for i in range(1, 11)]
asked, answer = [], {"now": site}
def fetch(url):
    if isinstance(answer["now"], Exception): raise answer["now"]
    return answer["now"]
size = lambda url: asked.append(url) or 11_300_000
main._khu_json, main._khu_file_size = fetch, size
main._news_job()
items = c.get("/api/news").json()["items"]
check("the first reading takes everything, newest first", [x["issue"] for x in items] == list(range(10, 0, -1)) and items[0]["bytes"] == 11_300_000 and "hidden" not in items[0], items[:1])
asked.clear(); main._news_job()
check("the size of a PDF is asked once", asked == [])
answer["now"] = [post(11, "2026-11-10", "A NEW ONE", "2026/11/Hockey-Jamii-Issue-11.pdf"), *site[1:]]
main._news_job(); items = c.get("/api/news").json()["items"]
check("a new post comes, one KHU deleted goes", [x["issue"] for x in items] == [11, 10, 9, 8, 7, 6, 5, 4, 3, 2] and items[0]["title"] == "A New One" and len(asked) == 1)
answer["now"] = [post(11, "2026-11-10", "Corrected title", "2026/11/Hockey-Jamii-Issue-11.pdf"), *site[1:]]
main._news_job()
check("a corrected title shows", c.get("/api/news").json()["items"][0]["title"] == "Corrected title")
for bad in (ConnectionError("x"), [], site[:2], [{"id": 1}]):
    answer["now"] = bad; main._news_job()
check("no answer, an empty or a broken one changes nothing", len(c.get("/api/news").json()["items"]) == 10)

print("3. The admin")
spam = [post(100 + i, "2026-12-01", f"Best casino {i}", text=long) for i in range(6)]
answer["now"] = [*spam, post(11, "2026-11-10", "Corrected title", "2026/11/Hockey-Jamii-Issue-11.pdf"), *site[1:]]
main._news_job()
check("more than five new posts at once wait", len(c.get("/api/news").json()["items"]) == 10 and c.get("/api/admin/news", headers=ADMIN).json()["held"] == 6)
check("only the admin can see that, read or hide", [c.get("/api/admin/news").status_code, c.post("/api/admin/news/read").status_code, c.post("/api/admin/news/11/hide").status_code] == [401, 401, 401])
r = c.post("/api/admin/news/read", headers=ADMIN)
check("the button takes them", r.status_code == 200 and len(c.get("/api/news").json()["items"]) == 16 and c.get("/api/admin/news", headers=ADMIN).json()["held"] == 0, r.json())
check("hide and show one", c.post("/api/admin/news/100/hide", headers=ADMIN).status_code == 200 and 100 not in [x["id"] for x in c.get("/api/news").json()["items"]]
      and next(x for x in c.get("/api/admin/news", headers=ADMIN).json()["items"] if x["id"] == 100)["hidden"] is True)
main._news_job()
check("a hidden post stays hidden after the next reading", 100 not in [x["id"] for x in c.get("/api/news").json()["items"]])
c.post("/api/admin/news/100/show", headers=ADMIN)
check("and can come back", 100 in [x["id"] for x in c.get("/api/news").json()["items"]] and c.post("/api/admin/news/999/hide", headers=ADMIN).status_code == 404 and c.post("/api/admin/news/100/delete", headers=ADMIN).status_code == 404)
answer["now"] = ConnectionError("x")
check("the button says so when KHU does not answer", c.post("/api/admin/news/read", headers=ADMIN).status_code == 502)

print("4. The pictures")
from PIL import Image
def drawing(w, h, kind="JPEG", top="red", mode="RGB"):
    """The top third in one colour, the rest blue."""
    im = Image.new(mode, (w, h), "blue"); im.paste(Image.new(mode, (w, h // 3), top), (0, 0))
    out = io.BytesIO(); im.save(out, kind); return out.getvalue()
def seen(raw):
    im = Image.open(io.BytesIO(raw)); r, g, b = im.convert("RGB").getpixel((im.width // 2, im.height // 2))
    return im.format, im.size, "red" if r > 200 > g + b else "blue" if b > 200 > r + g else "white" if min(r, g, b) > 240 else (r, g, b)
def refused(raw):
    try: kn.cut(raw); return False
    except Exception: return True
x = kn.cut(drawing(768, 2400))
check("two small WebP pictures, a tall one cut from the top", (seen(x["small"]), seen(x["cover"])) == (("WEBP", (288, 216), "red"), ("WEBP", (720, 405), "red")), (seen(x["small"]), seen(x["cover"])))
x = kn.cut(drawing(300, 169, "PNG"))
check("a picture smaller than that is not blown up", (seen(x["small"])[1], seen(x["cover"])[1]) == ((225, 169), (300, 169)), (seen(x["small"]), seen(x["cover"])))
check("GIF and WebP are read; what is see-through becomes white", seen(kn.cut(drawing(400, 300, "GIF"))["small"])[2] == "blue" and seen(kn.cut(drawing(400, 300, "WEBP"))["small"])[2] == "blue"
      and seen(kn.cut(drawing(300, 900, "PNG", (0, 0, 0, 0), "RGBA"))["small"])[2] == "white")
check("anything else is refused: an SVG, a TIFF, a page, half a file, a picture of 9 million points", all(map(refused, (b"<svg xmlns='http://www.w3.org/2000/svg'/>", drawing(400, 300, "TIFF"), b"<html>", drawing(768, 511)[:900], b"", drawing(3000, 3001, "PNG")))))

def try_address(url):
    try: main._khu_picture(url); return "asked"
    except ValueError: return "refused"
    except Exception: return "asked"
main._download_logo, main.polite_delay = lambda url: (b"x", "image/png"), lambda: None
check("only pictures on KHU's site are asked for", [try_address(u) for u in (f"{UP}/a.jpg", f"{K}/wp-admin/x.jpg", "https://evil.example/wp-content/a.jpg", "http://169.254.169.254/wp-content/a")] == ["asked", "refused", "refused", "refused"])

site = [post(i, f"2026-{i:02}-10", f"Post {i}", f"2026/{i:02}/Hockey-Jamii-Issue-{i}.pdf") for i in range(1, 6)]
wanted, files = [], {f"{UP}/2026/{i:02}/p{i}-768x511.jpg": drawing(768, 511 + i) for i in range(1, 6)}
def picture_of(url):
    wanted.append(url)
    if isinstance(files[url], Exception): raise files[url]
    return files[url]
main._khu_picture = picture_of
def read(posts):
    wanted.clear(); answer["now"] = posts; main._news_job(accept=True); main._news_pictures_job()
    return {x["id"]: x.get("pic", "") for x in c.get("/api/news").json()["items"]}
get = lambda pic, size="small": c.get(f"/api/news/pic/{pic}-{size}.webp")
def sql(line):
    conn = db.get_connection()
    try: done = conn.execute(line); found = done.fetchall() if line.startswith("SELECT") else []; conn.commit(); return found
    finally: conn.close()
sql("DELETE FROM khu_news"); kn._items = None
files[f"{UP}/2026/05/p5-768x511.jpg"] = ConnectionError("slow"); files[f"{UP}/2026/04/p4-768x511.jpg"] = b"<html>one moment</html>"
pics = read(site)
check("each post's picture is fetched once; one that fails holds up nothing", len(wanted) == 5 and [bool(pics[i]) for i in range(1, 6)] == [True, True, True, False, False], pics)
r = get(pics[1]); cover = get(pics[1], "cover")
check("served as a picture that a phone may keep and that cannot run as a page", r.status_code == cover.status_code == 200 and (seen(r.content)[1], seen(cover.content)[1]) == ((288, 216), (720, 405))
      and r.headers["content-type"] == "image/webp" and "max-age=604800" in r.headers["cache-control"] and "sandbox" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff", dict(r.headers))
files[f"{UP}/2026/05/p5-768x511.jpg"] = files[f"{UP}/2026/04/p4-768x511.jpg"] = drawing(768, 511)
again = read(site)
check("the next reading asks only for those that are missing", len(wanted) == 2 and all(again.values()) and {i: again[i] for i in (1, 2, 3)} == {i: pics[i] for i in (1, 2, 3)}, wanted)
new = post(1, "2026-01-10", "Post 1", "2026/01/Hockey-Jamii-Issue-1.pdf")
new["_embedded"]["wp:featuredmedia"][0]["media_details"]["sizes"]["medium_large"]["source_url"] = f"{UP}/2026/01/better.jpg"
files[f"{UP}/2026/01/better.jpg"] = drawing(768, 511, top="white")
after = read([new, *site[1:]])
check("another picture on KHU's site gets another address, and the old one is gone", wanted == [f"{UP}/2026/01/better.jpg"] and after[1] not in ("", pics[1]) and get(after[1]).status_code == 200 and get(pics[1]).status_code == 404)
c.post("/api/admin/news/2/hide", headers=ADMIN)
check("a hidden post's picture is not given out", get(pics[2]).status_code == 404)
c.post("/api/admin/news/2/show", headers=ADMIN)
check("...and comes back with the post", get(pics[2]).status_code == 200)
read([new, *site[2:]])
rows = lambda: {r["post_id"] for r in sql("SELECT post_id FROM khu_news_pics")}
check("a post KHU deleted takes its picture with it", get(pics[2]).status_code == 404 and 2 not in rows() and 3 in rows(), rows())
check("no other name finds anything", [c.get(f"/api/news/pic/{n}").status_code for n in ("x", "3-small.webp", f"{pics[3]}-large.webp", f"{pics[3]}-small.png", "3-00000000-small.webp", f"{pics[3]}-small.webp%00")] == [404] * 6)
def vanishing(url):  # KHU deletes the post while its picture is on the way
    answer["now"] = [new, *site[2:]]; main._news_job(accept=True); return drawing(768, 511)
extra = post(6, "2026-06-10", "Post 6", "2026/06/Hockey-Jamii-Issue-6.pdf"); answer["now"] = [new, *site[2:], extra]; main._news_job(accept=True)
main._khu_picture = vanishing; main._news_pictures_job()
check("a post that went meanwhile does not come back", 6 not in [x["id"] for x in c.get("/api/news").json()["items"]] and 6 not in rows())
def elsewhere(url):  # another server notices it: this one still has the post in its memory
    sql("DELETE FROM khu_news WHERE id = 6"); return drawing(768, 511)
answer["now"] = [new, *site[2:], extra]; main._news_job(accept=True)
main._khu_picture = elsewhere; there = [x["id"] for x in kn.shown(db)]; main._news_pictures_job()
check("...nor when another server noticed it", 6 in there and 6 not in [x["id"] for x in c.get("/api/news").json()["items"]] and 6 not in rows() and not sql("SELECT id FROM khu_news WHERE id = 6"))

print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
