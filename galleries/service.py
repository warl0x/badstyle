"""Private BADSTYLE photo delivery. Serve as service:application behind HTTPS."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import warnings
import zipfile
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.util import FileWrapper

from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(os.environ["GALLERY_DATA"]).resolve()
ADMIN = os.environ["GALLERY_ADMIN_KEY"]
HERE = Path(__file__).resolve().parent
if len(ADMIN) < 32 or ROOT.is_relative_to(HERE.parent):
    raise RuntimeError("Use a long random admin key and private storage outside the website.")
ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
DB = ROOT / "catalog.sqlite"
with closing(sqlite3.connect(DB)) as setup:
    setup.executescript("""
        CREATE TABLE IF NOT EXISTS galleries (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, total INTEGER NOT NULL,
            digest TEXT NOT NULL, ready INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS photos (
            gallery TEXT, slot INTEGER, name TEXT NOT NULL, ext TEXT NOT NULL,
            PRIMARY KEY(gallery,slot)
        );
    """)
BASE = "/galleries/"
LIMIT = 64 * 1024 * 1024
TYPES = {"JPEG": ("jpg","image/jpeg"), "PNG": ("png","image/png"), "WEBP": ("webp","image/webp")}
MIMES = dict(TYPES.values())


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def read_body(env, limit):
    size = int(env.get("CONTENT_LENGTH") or 0)
    if not 0 < size <= limit:
        raise Problem("413 Content Too Large", "Empty file or upload limit exceeded.")
    data = env["wsgi.input"].read(size)
    if len(data) != size:
        raise Problem("400 Bad Request", "Upload interrupted. Please retry.")
    return data


def route(env, start, db):
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]
    headers = [("Cache-Control", "private, no-store"), ("Referrer-Policy","no-referrer"),
               ("X-Content-Type-Options","nosniff"), ("X-Robots-Tag","noindex, nofollow"),
               ("Content-Security-Policy","default-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")]

    def reply(data, extra=()):
        body = json.dumps(data).encode()
        start("200 OK", headers + list(extra) + [("Content-Type","application/json"),("Content-Length",str(len(body)))])
        return [body]

    def file(path, mime, download=None):
        handle = path.open("rb")
        extra = [("Content-Type", mime), ("Content-Length", str(os.fstat(handle.fileno()).st_size))]
        if download:
            extra.append(("Content-Disposition", 'attachment; filename="' + download + '"'))
        start("200 OK", headers + extra)
        return FileWrapper(handle, 128 * 1024)

    def missing():
        raise Problem("404 Not Found","Gallery unavailable. Check your private link.")

    def admin():
        if not hmac.compare_digest(env.get("HTTP_AUTHORIZATION","").encode(), ("Bearer "+ADMIN).encode()):
            raise Problem("403 Forbidden", "Check the studio access key.")

    assets = {"":("index.html","text/html"), "studio":("studio.html","text/html"),
              "gallery.js":("gallery.js","text/javascript"), "studio.js":("studio.js","text/javascript"),
              "style.css":("style.css","text/css")}
    key = path.removeprefix(BASE)
    if path.startswith(BASE) and method == "GET" and key in assets:
        name,mime = assets[key]
        return file(HERE/name, mime)
    if key == "api/new" and method == "POST":
        admin()
        obj = json.loads(read_body(env, 4096))
        title, total = obj.get("title"), obj.get("total")
        if not isinstance(title,str) or not title.strip() or len(title)>120 or type(total)!=int or not 1<=total<=300:
            raise Problem("400 Bad Request","Give the shoot a name and select 1–300 photos.")
        gid, token = secrets.token_hex(12), secrets.token_urlsafe(32)
        (ROOT/gid).mkdir(mode=0o700)
        with db:
            db.execute("INSERT INTO galleries VALUES (?,?,?,?,0)",(gid,title.strip(),total,digest(token)))
        return reply({"id":gid,"token":token})

    match = re.fullmatch(r"/galleries/api/([0-9a-f]{24})/(open|publish|info|zip|upload/[0-9]{1,3}|thumb/[0-9]{1,3}|photo/[0-9]{1,3})", path)
    if not match:
        missing()
    gid, action = match.groups()
    directory = ROOT/gid
    gallery = db.execute("SELECT * FROM galleries WHERE id=?", (gid,)).fetchone()
    if not gallery:
        missing()
    if method == "POST" and (action.startswith("upload/") or action == "publish"):
        admin()
        if action == "publish":
            with db:
                db.execute("BEGIN IMMEDIATE")
                if (directory/"originals.zip").exists() and db.execute("SELECT ready FROM galleries WHERE id=?",(gid,)).fetchone()[0]:
                    return reply({"ready":True})
                photos = db.execute("SELECT * FROM photos WHERE gallery=? ORDER BY slot",(gid,)).fetchall()
                if len(photos) != gallery["total"]:
                    raise Problem("409 Conflict","Upload all selected photos before publishing.")
                with zipfile.ZipFile(directory/"originals.part","w",allowZip64=True) as archive:
                    for p in photos:
                        archive.write(directory/f"{p['slot']}.original", p["name"])
                os.replace(directory/"originals.part",directory/"originals.zip")
                db.execute("UPDATE galleries SET ready=1 WHERE id=?",(gid,))
            return reply({"ready":True})
        slot = int(action.split("/")[1])
        if not 0 <= slot < gallery["total"] or gallery["ready"]:
            raise Problem("409 Conflict","This gallery cannot accept that upload.")
        content = read_body(env,LIMIT)
        original = parse_qs(env.get("QUERY_STRING","")).get("name",["photo"])[0]
        with tempfile.TemporaryDirectory(dir=directory) as td:
            source,thumb = Path(td)/"source",Path(td)/"thumb"
            source.write_bytes(content)
            try:
                with warnings.catch_warnings(), Image.open(source) as im:
                    warnings.simplefilter("error",Image.DecompressionBombWarning)
                    if im.format not in TYPES or im.width*im.height > 80_000_000:
                        raise ValueError()
                    ext,_ = TYPES[im.format]
                    im.draft("RGB",(1400,1400))
                    preview = ImageOps.exif_transpose(im)
                    preview.thumbnail((900,900))
                    preview.convert("RGB").save(thumb,"JPEG",quality=82)
            except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError,Image.DecompressionBombWarning):
                raise Problem("415 Unsupported Media Type","Choose a JPEG, PNG or WebP under 80 megapixels.")
            stem = re.sub(r"[^A-Za-z0-9_-]+","-",Path(original).stem)[:80].strip("-") or "photo"
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT ready FROM galleries WHERE id=?",(gid,)).fetchone()[0]:
                    raise Problem("409 Conflict","Gallery already published.")
                if not db.execute("SELECT 1 FROM photos WHERE gallery=? AND slot=?",(gid,slot)).fetchone():
                    os.replace(source,directory/f"{slot}.original")
                    os.replace(thumb,directory/f"{slot}.jpg")
                    db.execute("INSERT INTO photos VALUES(?,?,?,?)",(gid,slot,f"{slot+1:03d}-{stem}.{ext}",ext))
        return reply({"uploaded":True})

    if not gallery["ready"]:
        missing()
    cookie_name = "gallery_" + gid
    if action=="open" and method=="POST":
        token = json.loads(read_body(env,1024)).get("token","")
        if not isinstance(token,str) or not hmac.compare_digest(digest(token),gallery["digest"]):
            missing()
        cookie = f"{cookie_name}={token}; Path={BASE}api/{gid}/; HttpOnly; Secure; SameSite=Strict"
        return reply({"open":True},[("Set-Cookie",cookie)])
    cookies = SimpleCookie()
    cookies.load(env.get("HTTP_COOKIE",""))
    value = cookies[cookie_name].value if cookie_name in cookies else ""
    if method!="GET" or not hmac.compare_digest(digest(value),gallery["digest"]):
        missing()
    if action=="info":
        photos = [dict(r) for r in db.execute("SELECT slot,name FROM photos WHERE gallery=? ORDER BY slot",(gid,))]
        return reply({"title":gallery["title"],"photos":photos})
    if action=="zip":
        return file(directory/"originals.zip","application/zip","BADSTYLE-originals.zip")
    if action.startswith(("thumb/","photo/")):
        mode,slot = action.split("/")
        p = db.execute("SELECT * FROM photos WHERE gallery=? AND slot=?",(gid,int(slot))).fetchone()
        if not p:
            missing()
        if mode=="thumb":
            return file(directory/f"{p['slot']}.jpg","image/jpeg")
        return file(directory/f"{p['slot']}.original",MIMES[p["ext"]],p["name"] if env.get("QUERY_STRING")=="download" else None)
    missing()


def application(env, start):
    try:
        with closing(sqlite3.connect(DB,timeout=90)) as db:
            db.row_factory = sqlite3.Row
            return route(env,start,db)
    except (Problem, ValueError, AttributeError) as exc:
        status = exc.status if isinstance(exc,Problem) else "400 Bad Request"
        message = exc.message if isinstance(exc,Problem) else "Invalid request."
        start(status,[("Content-Type","application/json"),("Cache-Control","no-store")])
        return [json.dumps({"error":message}).encode()]
