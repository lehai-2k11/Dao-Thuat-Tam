import os, re, time, hashlib, secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import create_engine, String, Text, DateTime, ForeignKey, Boolean, Integer, select, desc
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dao_thuat_tam.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80), default="Tạp luận")
    excerpt: Mapped[str] = mapped_column(String(350), default="")
    content: Mapped[str] = mapped_column(Text)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    author: Mapped[User] = relationship()

class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("comments.id"), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    user: Mapped[User] = relationship()
    parent: Mapped[Optional["Comment"]] = relationship(remote_side="Comment.id")

class ArticleMute(Base):
    __tablename__ = "article_mutes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)
app = FastAPI(title="Đạo Thuật Tâm")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "change-this-secret-before-deploying"))
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def current_user(request: Request, db: Session):
    uid = request.session.get("uid")
    return db.get(User, uid) if uid else None

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()

def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return secrets.compare_digest(test.hex(), digest_hex)
    except Exception:
        return False

def page(request, db, name, **context):
    return templates.TemplateResponse(name, {"request": request, "me": current_user(request, db), **context})

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with SessionLocal() as db:
        articles = db.scalars(select(Article).order_by(desc(Article.created_at))).all()
        return page(request, db, "index.html", articles=articles)

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    with SessionLocal() as db:
        return page(request, db, "register.html", error=None)

@app.post("/register")
def register(request: Request, username: str = Form(...), password: str = Form(...)):
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,40}", username) or len(password) < 8:
        with SessionLocal() as db:
            return page(request, db, "register.html", error="Tên đăng nhập 3–40 ký tự (chữ, số, _); mật khẩu tối thiểu 8 ký tự.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == username)):
            return page(request, db, "register.html", error="Tên đăng nhập đã tồn tại.")
        user = User(username=username, password_hash=hash_password(password))
        db.add(user); db.commit(); db.refresh(user)
        request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    with SessionLocal() as db:
        return page(request, db, "login.html", error=None)

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.strip()))
        if not user or not verify_password(password, user.password_hash):
            return page(request, db, "login.html", error="Tên đăng nhập hoặc mật khẩu không đúng.")
        request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)

@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)

@app.get("/write", response_class=HTMLResponse)
def write_page(request: Request):
    with SessionLocal() as db:
        if not current_user(request, db): return RedirectResponse("/login", status_code=303)
        return page(request, db, "write.html", error=None)

@app.post("/write")
def write_article(request: Request, title: str = Form(...), category: str = Form("Tạp luận"),
                  excerpt: str = Form(""), content: str = Form(...)):
    with SessionLocal() as db:
        me = current_user(request, db)
        if not me: return RedirectResponse("/login", status_code=303)
        title, category, content = title.strip(), category.strip()[:80], content.strip()
        if not title or not content:
            return page(request, db, "write.html", error="Tiêu đề và nội dung không được để trống.")
        article = Article(author_id=me.id, title=title[:180], category=category or "Tạp luận",
                          excerpt=excerpt.strip()[:350], content=content)
        db.add(article); db.commit(); db.refresh(article)
        return RedirectResponse(f"/article/{article.id}", status_code=303)

@app.get("/article/{article_id}", response_class=HTMLResponse)
def article_page(request: Request, article_id: int):
    with SessionLocal() as db:
        article = db.get(Article, article_id)
        if not article: raise HTTPException(404, "Không tìm thấy bài viết")
        comments = db.scalars(select(Comment).where(Comment.article_id == article_id).order_by(Comment.created_at)).all()
        muted_ids = set(db.scalars(select(ArticleMute.user_id).where(ArticleMute.article_id == article_id)).all())
        return page(request, db, "article.html", article=article, comments=comments,
                    muted_ids=muted_ids, error=None)

@app.post("/article/{article_id}/comment")
def add_comment(request: Request, article_id: int, content: str = Form(...), parent_id: Optional[int] = Form(None)):
    with SessionLocal() as db:
        me = current_user(request, db)
        article = db.get(Article, article_id)
        if not article: raise HTTPException(404)
        if not me: return RedirectResponse("/login", status_code=303)
        muted = db.scalar(select(ArticleMute).where(ArticleMute.article_id == article_id, ArticleMute.user_id == me.id))
        if article.locked or muted:
            raise HTTPException(403, "Bài viết đã khóa đàm đạo hoặc tài khoản của bạn bị cấm ngôn tại bài này.")
        content = content.strip()
        if not content or len(content) > 4000: raise HTTPException(400, "Nội dung phải từ 1 đến 4000 ký tự.")
        if parent_id:
            parent = db.get(Comment, parent_id)
            if not parent or parent.article_id != article_id: raise HTTPException(400, "Phản hồi không hợp lệ.")
        db.add(Comment(article_id=article_id, user_id=me.id, parent_id=parent_id, content=content))
        db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)

@app.post("/article/{article_id}/mute/{user_id}")
def mute_user(request: Request, article_id: int, user_id: int):
    with SessionLocal() as db:
        me = current_user(request, db); article = db.get(Article, article_id)
        if not me: return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id: raise HTTPException(403, "Chỉ tác giả mới có quyền quản lý.")
        if user_id == me.id: raise HTTPException(400, "Không thể tự cấm ngôn chính mình.")
        if not db.scalar(select(ArticleMute).where(ArticleMute.article_id == article_id, ArticleMute.user_id == user_id)):
            db.add(ArticleMute(article_id=article_id, user_id=user_id)); db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)

@app.post("/article/{article_id}/unmute/{user_id}")
def unmute_user(request: Request, article_id: int, user_id: int):
    with SessionLocal() as db:
        me = current_user(request, db); article = db.get(Article, article_id)
        if not me: return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id: raise HTTPException(403, "Chỉ tác giả mới có quyền quản lý.")
        mute = db.scalar(select(ArticleMute).where(ArticleMute.article_id == article_id, ArticleMute.user_id == user_id))
        if mute: db.delete(mute); db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)

@app.post("/article/{article_id}/lock")
def toggle_lock(request: Request, article_id: int):
    with SessionLocal() as db:
        me = current_user(request, db); article = db.get(Article, article_id)
        if not me: return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id: raise HTTPException(403)
        article.locked = not article.locked; db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)
