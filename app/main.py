import os
import re
import secrets
import hashlib
import unicodedata
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine, String, Text, Integer, Boolean, DateTime, ForeignKey, inspect, text, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session
from starlette.middleware.sessions import SessionMiddleware
from markupsafe import Markup
from markdown_it import MarkdownIt


def database_url():
    url = os.getenv("DATABASE_URL", "sqlite:///./dao_thuat_tam.db")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url

DB_URL = database_url()
engine = create_engine(DB_URL, pool_pre_ping=True, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    slug: Mapped[str] = mapped_column(String(140), nullable=False, default="")
    description: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(String(500), default="")
    content: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id"), nullable=True)
    # Legacy database column retained for compatibility with older schemas.
    category_name: Mapped[str] = mapped_column("category", String(100), nullable=False, default="")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    discussion_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    # Legacy column retained for compatibility with the existing PostgreSQL table.
    legacy_locked: Mapped[bool] = mapped_column("locked", Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    author = relationship("User")
    category = relationship("Category")

class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("comments.id"), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    user = relationship("User")

class ArticleMute(Base):
    __tablename__ = "article_mutes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class Notice(Base):
    __tablename__ = "site_notices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[str] = mapped_column(String(600))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(engine)

# Additive migrations for older installations. Existing data is preserved.
def migrate():
    additions = {
        "users": [("role", "VARCHAR(20) NOT NULL DEFAULT 'member'"), ("is_active", "BOOLEAN NOT NULL DEFAULT TRUE"), ("created_at", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")],
        "categories": [("slug", "VARCHAR(140)"), ("description", "VARCHAR(300) NOT NULL DEFAULT ''"), ("created_at", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")],
        "articles": [("excerpt", "VARCHAR(500) NOT NULL DEFAULT ''"), ("category_id", "INTEGER"), ("category", "VARCHAR(100) NOT NULL DEFAULT ''"), ("is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"), ("discussion_locked", "BOOLEAN NOT NULL DEFAULT FALSE"), ("locked", "BOOLEAN NOT NULL DEFAULT FALSE"), ("created_at", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")],
        "comments": [("parent_id", "INTEGER"), ("is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"), ("created_at", "TIMESTAMP DEFAULT CURRENT_TIMESTAMP")],
    }
    with engine.begin() as conn:
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        for table, cols in additions.items():
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col, ddl in cols:
                if col not in existing:
                    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{col}" {ddl}'))

migrate()

# Keep the legacy articles.category column populated for older database schemas.
with engine.begin() as conn:
    conn.execute(text("""
        UPDATE articles
        SET category = COALESCE(
            (SELECT categories.name
             FROM categories
             WHERE categories.id = articles.category_id),
            category,
            ''
        )
        WHERE category IS NULL OR category = ''
    """))

# Backfill slug values for databases created by older versions.
def slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value or "chuyen-muc"

with engine.begin() as conn:
    rows = conn.execute(text("SELECT id, name, slug FROM categories ORDER BY id")).mappings().all()
    used = {str(row["slug"]) for row in rows if row["slug"]}
    for row in rows:
        if not row["slug"]:
            base = slugify(row["name"])
            candidate = base
            suffix = 2
            while candidate in used:
                candidate = f"{base}-{suffix}"
                suffix += 1
            used.add(candidate)
            conn.execute(text("UPDATE categories SET slug = :slug WHERE id = :id"), {"slug": candidate, "id": row["id"]})

DEFAULT_CATEGORIES = [
    ("Đạo Đức Kinh", "Khảo luận tư tưởng và những chương mục của Đạo Đức Kinh."),
    ("Đạo gia", "Tư tưởng, nhân vật và dòng chảy Đạo gia."),
    ("Võ học", "Võ thuật truyền thống, lý luận và rèn luyện."),
    ("Đạo và Thuật", "Tư duy, phương pháp và ứng dụng trong đời sống."),
    ("Tạp luận", "Những ghi chép và suy ngẫm khác."),
]

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 310000).hex()
    return f"pbkdf2_sha256${salt}${digest}"

def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$", 2)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 310000).hex()
        return secrets.compare_digest(actual, digest)
    except Exception:
        return False

def bootstrap():
    db = SessionLocal()
    try:
        for name, description in DEFAULT_CATEGORIES:
            if not db.scalar(select(Category).where(Category.name == name)):
                db.add(Category(name=name, slug=slugify(name), description=description))
        username = os.getenv("ADMIN_USERNAME", "").strip()
        password = os.getenv("ADMIN_PASSWORD", "")
        if username and password:
            if not re.fullmatch(r"[A-Za-z0-9_]{3,40}", username) or len(password) < 12:
                raise RuntimeError("ADMIN_USERNAME phải gồm 3–40 ký tự chữ/số/_ và ADMIN_PASSWORD tối thiểu 12 ký tự.")
            admin = db.scalar(select(User).where(User.username == username))
            if admin:
                admin.role, admin.is_active = "admin", True
            else:
                db.add(User(username=username, password_hash=hash_password(password), role="admin", is_active=True))
        db.commit()
    finally:
        db.close()
bootstrap()

app = FastAPI(title="Đạo Thuật Tâm", description="Thư viện tư tưởng và không gian bàn đàm đạo")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "dev-only-change-this-secret"), same_site="lax", https_only=bool(os.getenv("RENDER")))
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Render article bodies as safe Markdown. Raw HTML is disabled to prevent injected markup.
markdown_parser = MarkdownIt("default", {"html": False, "breaks": True, "linkify": False}).enable(["table", "strikethrough"])

def render_markdown(value: str) -> Markup:
    return Markup(markdown_parser.render(value or ""))

templates.env.filters["markdown"] = render_markdown


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def current_user(request: Request, db: Session):
    uid = request.session.get("user_id")
    if not uid:
        return None
    user = db.get(User, uid)
    if not user or not user.is_active:
        request.session.clear()
        return None
    return user

def render(request: Request, name: str, context: dict, status_code: int = 200):
    return templates.TemplateResponse(name, {"request": request, **context}, status_code=status_code)

def ctx(request: Request, db: Session, me=None):
    me = me if me is not None else current_user(request, db)
    notices = db.scalars(select(Notice).where(Notice.is_active == True).order_by(Notice.created_at.desc())).all()
    return {"me": me, "notices": notices}

def staff(user):
    return bool(user and user.role in ("admin", "moderator"))
def admin_only(user):
    return bool(user and user.role == "admin")
def go(path: str):
    return RedirectResponse(path, status_code=303)

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    counts = {c.id: db.scalar(select(Article.id).where(Article.category_id == c.id, Article.is_deleted == False).limit(1)) for c in categories}
    totals = {c.id: len(db.scalars(select(Article.id).where(Article.category_id == c.id, Article.is_deleted == False)).all()) for c in categories}
    return render(request, "index.html", {**ctx(request, db), "categories": categories, "totals": totals})

@app.get("/category/{category_id}", response_class=HTMLResponse)
def category_page(category_id: int, request: Request, db: Session = Depends(get_db)):
    category = db.get(Category, category_id)
    if not category:
        raise HTTPException(404, "Không tìm thấy chuyên mục")
    articles = db.scalars(select(Article).where(Article.category_id == category_id, Article.is_deleted == False).order_by(Article.created_at, Article.id)).all()
    return render(request, "category.html", {**ctx(request, db), "category": category, "articles": articles})

@app.get("/article/{article_id}", response_class=HTMLResponse)
def article_page(article_id: int, request: Request, db: Session = Depends(get_db)):
    article = db.get(Article, article_id)
    if not article or article.is_deleted:
        raise HTTPException(404, "Không tìm thấy bài viết")
    me = current_user(request, db)
    muted = bool(me and db.scalar(select(ArticleMute.id).where(ArticleMute.article_id == article_id, ArticleMute.user_id == me.id)))
    comments = db.scalars(select(Comment).where(Comment.article_id == article_id, Comment.is_deleted == False).order_by(Comment.created_at, Comment.id)).all()
    roots = [c for c in comments if c.parent_id is None]
    replies = {}
    for c in comments:
        if c.parent_id is not None:
            replies.setdefault(c.parent_id, []).append(c)
    return render(request, "article.html", {**ctx(request, db, me), "article": article, "comments": roots, "replies": replies, "muted": muted})

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "auth.html", {**ctx(request, db), "mode": "register", "error": None})

@app.post("/register")
def register(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,40}", username) or len(password) < 8:
        return render(request, "auth.html", {**ctx(request, db), "mode": "register", "error": "Tên đăng nhập 3–40 ký tự chữ/số/_; mật khẩu tối thiểu 8 ký tự."}, 400)
    if db.scalar(select(User).where(User.username == username)):
        return render(request, "auth.html", {**ctx(request, db), "mode": "register", "error": "Tên đăng nhập đã tồn tại."}, 400)
    user = User(username=username, password_hash=hash_password(password), role="member", is_active=True)
    db.add(user); db.commit(); request.session["user_id"] = user.id
    return go("/")

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "auth.html", {**ctx(request, db), "mode": "login", "error": None})

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == username.strip()))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return render(request, "auth.html", {**ctx(request, db, None), "mode": "login", "error": "Tên đăng nhập hoặc mật khẩu chưa đúng."}, 400)
    request.session["user_id"] = user.id
    return go("/admin" if staff(user) else "/")

@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return go("/")

@app.get("/write", response_class=HTMLResponse)
def write_page(request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not me: return go("/login")
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    return render(request, "write.html", {**ctx(request, db, me), "categories": categories, "article": None, "error": None})

@app.post("/write")
def write_article(request: Request, title: str = Form(...), excerpt: str = Form(""), content: str = Form(...), category_id: int = Form(...), db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not me: return go("/login")
    category = db.get(Category, category_id)
    if not category: raise HTTPException(400, "Chuyên mục không hợp lệ")
    article = Article(title=title.strip(), excerpt=excerpt.strip(), content=content.strip(), category_id=category_id, category_name=category.name, author_id=me.id, discussion_locked=False, legacy_locked=False)
    db.add(article); db.commit(); db.refresh(article)
    return go(f"/article/{article.id}")

@app.get("/article/{article_id}/edit", response_class=HTMLResponse)
def edit_page(article_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or article.is_deleted: raise HTTPException(404)
    if article.author_id != me.id and not staff(me): raise HTTPException(403)
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    return render(request, "write.html", {**ctx(request, db, me), "categories": categories, "article": article, "error": None})

@app.post("/article/{article_id}/edit")
def edit_article(article_id: int, request: Request, title: str = Form(...), excerpt: str = Form(""), content: str = Form(...), category_id: int = Form(...), db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or (article.author_id != me.id and not staff(me)): raise HTTPException(403)
    category = db.get(Category, category_id)
    if not category: raise HTTPException(400, "Chuyên mục không hợp lệ")
    article.title = title.strip()
    article.excerpt = excerpt.strip()
    article.content = content.strip()
    article.category_id = category_id
    article.category_name = category.name
    article.legacy_locked = article.discussion_locked
    db.commit(); return go(f"/article/{article_id}")

@app.post("/article/{article_id}/delete")
def delete_article(article_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or (article.author_id != me.id and not staff(me)): raise HTTPException(403)
    article.is_deleted = True; db.commit(); return go("/")

@app.post("/article/{article_id}/discussion")
def toggle_discussion(article_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or (article.author_id != me.id and not staff(me)): raise HTTPException(403)
    article.discussion_locked = not article.discussion_locked
    article.legacy_locked = article.discussion_locked
    db.commit(); return go(f"/article/{article_id}")

@app.post("/article/{article_id}/comment")
def add_comment(article_id: int, request: Request, content: str = Form(...), parent_id: Optional[int] = Form(None), db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or article.is_deleted: raise HTTPException(404)
    if article.discussion_locked: raise HTTPException(403, "Bàn đàm đạo đã tạm khóa")
    if db.scalar(select(ArticleMute.id).where(ArticleMute.article_id == article_id, ArticleMute.user_id == me.id)):
        raise HTTPException(403, "Ông/bà hiện không thể tham gia bàn đàm đạo của bài viết này")
    if parent_id:
        parent = db.get(Comment, parent_id)
        if not parent or parent.article_id != article_id: raise HTTPException(400, "Phản hồi không hợp lệ")
    db.add(Comment(article_id=article_id, user_id=me.id, parent_id=parent_id, content=content.strip())); db.commit()
    return go(f"/article/{article_id}#discussion")

@app.post("/article/{article_id}/mute/{user_id}")
def mute_user(article_id: int, user_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or (article.author_id != me.id and not staff(me)): raise HTTPException(403)
    if user_id == me.id: raise HTTPException(400, "Không thể tự cấm ngôn chính mình")
    if not db.scalar(select(ArticleMute.id).where(ArticleMute.article_id == article_id, ArticleMute.user_id == user_id)):
        db.add(ArticleMute(article_id=article_id, user_id=user_id)); db.commit()
    return go(f"/article/{article_id}#discussion")

@app.post("/article/{article_id}/unmute/{user_id}")
def unmute_user(article_id: int, user_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db); article = db.get(Article, article_id)
    if not me: return go("/login")
    if not article or (article.author_id != me.id and not staff(me)): raise HTTPException(403)
    mute = db.scalar(select(ArticleMute).where(ArticleMute.article_id == article_id, ArticleMute.user_id == user_id))
    if mute: db.delete(mute); db.commit()
    return go(f"/article/{article_id}#discussion")

@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not staff(me): return go("/login") if not me else (_ for _ in ()).throw(HTTPException(403, "Tài khoản không có quyền quản trị"))
    users = db.scalars(select(User).order_by(User.created_at.desc())).all() if admin_only(me) else []
    articles = db.scalars(select(Article).order_by(Article.created_at.desc())).all()
    categories = db.scalars(select(Category).order_by(Category.name)).all() if admin_only(me) else []
    notices = db.scalars(select(Notice).order_by(Notice.created_at.desc())).all() if admin_only(me) else []
    return render(request, "admin.html", {**ctx(request, db, me), "users": users, "articles": articles, "categories": categories, "all_notices": notices, "user_count": db.query(User).count(), "article_count": db.query(Article).filter(Article.is_deleted == False).count()})

@app.post("/admin/users/{user_id}/role")
def change_role(user_id: int, request: Request, role: str = Form(...), db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    if role not in ("member", "moderator", "admin"): raise HTTPException(400)
    user = db.get(User, user_id)
    if user and user.id != me.id: user.role = role; db.commit()
    return go("/admin")

@app.post("/admin/users/{user_id}/status")
def change_status(user_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    user = db.get(User, user_id)
    if user and user.id != me.id: user.is_active = not user.is_active; db.commit()
    return go("/admin")

@app.post("/admin/categories")
def add_category(request: Request, name: str = Form(...), description: str = Form(""), db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    name = name.strip()
    if name and not db.scalar(select(Category).where(Category.name == name)):
        db.add(Category(name=name, slug=slugify(name), description=description.strip())); db.commit()
    return go("/admin")

@app.post("/admin/categories/{category_id}/delete")
def delete_category(category_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    category = db.get(Category, category_id)
    if category:
        for a in db.scalars(select(Article).where(Article.category_id == category_id)).all(): a.category_id = None
        db.delete(category); db.commit()
    return go("/admin")

@app.post("/admin/notices")
def add_notice(request: Request, title: str = Form(...), content: str = Form(...), db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    db.add(Notice(title=title.strip(), content=content.strip())); db.commit(); return go("/admin")

@app.post("/admin/notices/{notice_id}/toggle")
def toggle_notice(notice_id: int, request: Request, db: Session = Depends(get_db)):
    me = current_user(request, db)
    if not admin_only(me): raise HTTPException(403)
    notice = db.get(Notice, notice_id)
    if notice: notice.is_active = not notice.is_active; db.commit()
    return go("/admin")