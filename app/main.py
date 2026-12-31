import hashlib
import os
import re
import secrets
from datetime import UTC, datetime
from typing import Optional

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    desc,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)
from starlette.middleware.sessions import SessionMiddleware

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
    role: Mapped[str] = mapped_column(String(20), default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )


class Article(Base):
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80), default="Tạp luận")
    excerpt: Mapped[str] = mapped_column(String(350), default="")
    content: Mapped[str] = mapped_column(Text)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    author: Mapped[User] = relationship()


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("comments.id"), nullable=True
    )
    content: Mapped[str] = mapped_column(Text)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    user: Mapped[User] = relationship()
    parent: Mapped[Optional["Comment"]] = relationship(remote_side="Comment.id")


class ArticleMute(Base):
    __tablename__ = "article_mutes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id"), nullable=True
    )
    comment_id: Mapped[int | None] = mapped_column(
        ForeignKey("comments.id"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    reporter: Mapped[User] = relationship()


class SiteNotice(Base):
    __tablename__ = "site_notices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    content: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )


class AdminLog(Base):
    __tablename__ = "admin_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(120))
    detail: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    actor: Mapped[User | None] = relationship()


Base.metadata.create_all(engine)


# Additive migrations: keep existing records and tables.
def migrate_existing_database():
    additions = {
        "users": [
            ("role", "VARCHAR(20) NOT NULL DEFAULT 'member'"),
            ("is_active", "BOOLEAN NOT NULL DEFAULT TRUE"),
        ],
        "articles": [
            ("is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
        "comments": [
            ("is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ],
        "categories": [
            ("created_at", "TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP"),
        ],
    }

    with engine.begin() as conn:
        inspector = inspect(conn)

        for table, columns in additions.items():
            existing = {column["name"] for column in inspector.get_columns(table)}

            for name, definition in columns:
                if name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
                    )


migrate_existing_database()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        test = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1
        )
        return secrets.compare_digest(test.hex(), digest_hex)
    except Exception:
        return False


def bootstrap_admin():
    username = os.getenv("ADMIN_USERNAME", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not username or not password:
        return
    if not re.fullmatch(r"[A-Za-z0-9_]{3,40}", username) or len(password) < 12:
        raise RuntimeError(
            "ADMIN_USERNAME phải 3-40 ký tự chữ/số/_ và ADMIN_PASSWORD tối thiểu 12 ký tự."
        )
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user:
            user.role, user.is_active = "admin", True
        else:
            user = User(
                username=username,
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
            db.add(user)
        db.commit()


bootstrap_admin()

with SessionLocal() as _db:
    if not _db.scalar(select(Category.id).limit(1)):
        _db.add_all(
            [
                Category(name=n)
                for n in [
                    "Đạo Đức Kinh",
                    "Đạo gia",
                    "Võ học",
                    "Đạo và Thuật",
                    "Tạp luận",
                ]
            ]
        )
        _db.commit()

app = FastAPI(title="Đạo Thuật Tâm")
secret_key = os.getenv("SECRET_KEY")
if not secret_key and os.getenv("RENDER"):
    raise RuntimeError(
        "Thiếu SECRET_KEY trên Render. Hãy thêm biến môi trường SECRET_KEY."
    )
app.add_middleware(
    SessionMiddleware, secret_key=secret_key or "local-development-only-change-me"
)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

DEFAULT_CATEGORIES = ["Đạo Đức Kinh", "Đạo gia", "Võ học", "Đạo và Thuật", "Tạp luận"]


def current_user(request: Request, db: Session):
    uid = request.session.get("uid")
    if not uid:
        return None
    user = db.get(User, uid)
    if user and not user.is_active:
        request.session.clear()
        return None
    return user


def page(request, db, name, **context):
    me = current_user(request, db)
    notices = db.scalars(
        select(SiteNotice)
        .where(SiteNotice.is_active == True)
        .order_by(desc(SiteNotice.created_at))
        .limit(3)
    ).all()
    categories = db.scalars(select(Category).order_by(Category.name)).all()
    names = [c.name for c in categories] or DEFAULT_CATEGORIES
    return templates.TemplateResponse(
        name,
        {
            "request": request,
            "me": me,
            "notices": notices,
            "categories": names,
            **context,
        },
    )


def require_login(request, db):
    me = current_user(request, db)
    if not me:
        raise HTTPException(401, "Vui lòng đăng nhập.")
    return me


def require_staff(request, db, admin_only=False):
    me = require_login(request, db)
    allowed = ("admin",) if admin_only else ("admin", "moderator")
    if me.role not in allowed:
        raise HTTPException(403, "Bạn không có quyền thực hiện thao tác này.")
    return me


def log_action(db, actor, action, detail=""):
    db.add(
        AdminLog(
            actor_id=actor.id if actor else None, action=action, detail=detail[:500]
        )
    )


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with SessionLocal() as db:
        articles = db.scalars(
            select(Article)
            .where(Article.is_deleted == False)
            .order_by(desc(Article.created_at))
        ).all()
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
            return page(
                request,
                db,
                "register.html",
                error="Tên đăng nhập 3–40 ký tự (chữ, số, _); mật khẩu tối thiểu 8 ký tự.",
            )
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == username)):
            return page(request, db, "register.html", error="Tên đăng nhập đã tồn tại.")
        user = User(username=username, password_hash=hash_password(password))
        db.add(user)
        db.commit()
        db.refresh(user)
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
        if (
            not user
            or not user.is_active
            or not verify_password(password, user.password_hash)
        ):
            return page(
                request,
                db,
                "login.html",
                error="Tên đăng nhập, mật khẩu không đúng hoặc tài khoản đã bị khóa.",
            )
        request.session.clear()
        request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@app.get("/write", response_class=HTMLResponse)
def write_page(request: Request):
    with SessionLocal() as db:
        if not current_user(request, db):
            return RedirectResponse("/login", status_code=303)
        return page(request, db, "write.html", error=None)


@app.post("/write")
def write_article(
    request: Request,
    title: str = Form(...),
    category: str = Form("Tạp luận"),
    excerpt: str = Form(""),
    content: str = Form(...),
):
    with SessionLocal() as db:
        me = current_user(request, db)
        if not me:
            return RedirectResponse("/login", status_code=303)
        title, category, content = title.strip(), category.strip()[:80], content.strip()
        if not title or not content:
            return page(
                request,
                db,
                "write.html",
                error="Tiêu đề và nội dung không được để trống.",
            )
        article = Article(
            author_id=me.id,
            title=title[:180],
            category=category or "Tạp luận",
            excerpt=excerpt.strip()[:350],
            content=content,
        )
        db.add(article)
        db.commit()
        db.refresh(article)
        return RedirectResponse(f"/article/{article.id}", status_code=303)


@app.get("/article/{article_id}", response_class=HTMLResponse)
def article_page(request: Request, article_id: int):
    with SessionLocal() as db:
        article = db.get(Article, article_id)
        if not article or article.is_deleted:
            raise HTTPException(404, "Không tìm thấy bài viết")
        comments = db.scalars(
            select(Comment)
            .where(Comment.article_id == article_id, Comment.is_deleted == False)
            .order_by(Comment.created_at)
        ).all()
        muted_ids = set(
            db.scalars(
                select(ArticleMute.user_id).where(ArticleMute.article_id == article_id)
            ).all()
        )
        return page(
            request,
            db,
            "article.html",
            article=article,
            comments=comments,
            muted_ids=muted_ids,
        )


@app.post("/article/{article_id}/comment")
def add_comment(
    request: Request,
    article_id: int,
    content: str = Form(...),
    parent_id: int | None = Form(None),
):
    with SessionLocal() as db:
        me = current_user(request, db)
        article = db.get(Article, article_id)
        if not article or article.is_deleted:
            raise HTTPException(404)
        if not me:
            return RedirectResponse("/login", status_code=303)
        if not me.is_active:
            raise HTTPException(403)
        muted = db.scalar(
            select(ArticleMute).where(
                ArticleMute.article_id == article_id, ArticleMute.user_id == me.id
            )
        )
        if article.locked or muted:
            raise HTTPException(
                403, "Bài viết đã khóa đàm đạo hoặc bạn bị cấm ngôn tại bài này."
            )
        content = content.strip()
        if not content or len(content) > 4000:
            raise HTTPException(400, "Nội dung phải từ 1 đến 4000 ký tự.")
        if parent_id:
            parent = db.get(Comment, parent_id)
            if not parent or parent.article_id != article_id or parent.is_deleted:
                raise HTTPException(400, "Phản hồi không hợp lệ.")
        db.add(
            Comment(
                article_id=article_id,
                user_id=me.id,
                parent_id=parent_id,
                content=content,
            )
        )
        db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)


@app.post("/article/{article_id}/mute/{user_id}")
def mute_user(request: Request, article_id: int, user_id: int):
    with SessionLocal() as db:
        me = current_user(request, db)
        article = db.get(Article, article_id)
        if not me:
            return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id:
            raise HTTPException(403, "Chỉ tác giả mới có quyền quản lý.")
        if user_id == me.id:
            raise HTTPException(400, "Không thể tự cấm ngôn chính mình.")
        if not db.scalar(
            select(ArticleMute).where(
                ArticleMute.article_id == article_id, ArticleMute.user_id == user_id
            )
        ):
            db.add(ArticleMute(article_id=article_id, user_id=user_id))
            db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)


@app.post("/article/{article_id}/unmute/{user_id}")
def unmute_user(request: Request, article_id: int, user_id: int):
    with SessionLocal() as db:
        me = current_user(request, db)
        article = db.get(Article, article_id)
        if not me:
            return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id:
            raise HTTPException(403, "Chỉ tác giả mới có quyền quản lý.")
        mute = db.scalar(
            select(ArticleMute).where(
                ArticleMute.article_id == article_id, ArticleMute.user_id == user_id
            )
        )
        if mute:
            db.delete(mute)
            db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)


@app.post("/article/{article_id}/lock")
def toggle_lock(request: Request, article_id: int):
    with SessionLocal() as db:
        me = current_user(request, db)
        article = db.get(Article, article_id)
        if not me:
            return RedirectResponse("/login", status_code=303)
        if not article or article.author_id != me.id:
            raise HTTPException(403)
        article.locked = not article.locked
        db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)


@app.post("/article/{article_id}/report")
def report_article(request: Request, article_id: int, reason: str = Form(...)):
    with SessionLocal() as db:
        me = require_login(request, db)
        article = db.get(Article, article_id)
        if not article or article.is_deleted:
            raise HTTPException(404)
        reason = reason.strip()[:500]
        if not reason:
            raise HTTPException(400, "Vui lòng nêu lý do báo cáo.")
        db.add(Report(reporter_id=me.id, article_id=article_id, reason=reason))
        db.commit()
    return RedirectResponse(f"/article/{article_id}#discussion", status_code=303)


@app.post("/comment/{comment_id}/report")
def report_comment(request: Request, comment_id: int, reason: str = Form(...)):
    with SessionLocal() as db:
        me = require_login(request, db)
        comment = db.get(Comment, comment_id)
        if not comment or comment.is_deleted:
            raise HTTPException(404)
        reason = reason.strip()[:500]
        if not reason:
            raise HTTPException(400)
        db.add(
            Report(
                reporter_id=me.id,
                comment_id=comment_id,
                article_id=comment.article_id,
                reason=reason,
            )
        )
        db.commit()
    return RedirectResponse(
        f"/article/{comment.article_id}#discussion", status_code=303
    )


@app.post("/article/{article_id}/edit")
def edit_article(
    request: Request,
    article_id: int,
    title: str = Form(...),
    category: str = Form(...),
    excerpt: str = Form(""),
    content: str = Form(...),
):
    with SessionLocal() as db:
        me = require_login(request, db)
        article = db.get(Article, article_id)
        if not article or article.is_deleted:
            raise HTTPException(404)
        if article.author_id != me.id and me.role not in ("admin", "moderator"):
            raise HTTPException(403)
        if not title.strip() or not content.strip():
            raise HTTPException(400)
        article.title, article.category = (
            title.strip()[:180],
            category.strip()[:80] or "Tạp luận",
        )
        article.excerpt, article.content = excerpt.strip()[:350], content.strip()
        db.commit()
    return RedirectResponse(f"/article/{article_id}", status_code=303)


@app.post("/article/{article_id}/delete")
def delete_article(request: Request, article_id: int):
    with SessionLocal() as db:
        me = require_login(request, db)
        article = db.get(Article, article_id)
        if not article:
            raise HTTPException(404)
        if article.author_id != me.id and me.role not in ("admin", "moderator"):
            raise HTTPException(403)
        article.is_deleted = True
        log_action(
            db, me, "Đưa bài viết vào thùng rác", f"#{article.id} {article.title}"
        )
        db.commit()
    return RedirectResponse("/", status_code=303)


@app.post("/comment/{comment_id}/delete")
def delete_comment(request: Request, comment_id: int):
    with SessionLocal() as db:
        me = require_login(request, db)
        comment = db.get(Comment, comment_id)
        if not comment:
            raise HTTPException(404)
        article = db.get(Article, comment.article_id)
        if (
            comment.user_id != me.id
            and me.role not in ("admin", "moderator")
            and (not article or article.author_id != me.id)
        ):
            raise HTTPException(403)
        comment.is_deleted = True
        log_action(db, me, "Ẩn bình luận", f"Bình luận #{comment.id}")
        db.commit()
    return RedirectResponse(
        f"/article/{comment.article_id}#discussion", status_code=303
    )


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, tab: str = "overview"):
    with SessionLocal() as db:
        me = require_staff(request, db)
        users = db.scalars(
            select(User).order_by(desc(User.created_at)).limit(200)
        ).all()
        articles = db.scalars(
            select(Article)
            .where(Article.is_deleted == False)
            .order_by(desc(Article.created_at))
            .limit(200)
        ).all()
        trash_articles = db.scalars(
            select(Article)
            .where(Article.is_deleted == True)
            .order_by(desc(Article.created_at))
            .limit(100)
        ).all()
        comments = db.scalars(
            select(Comment)
            .where(Comment.is_deleted == False)
            .order_by(desc(Comment.created_at))
            .limit(100)
        ).all()
        reports = db.scalars(
            select(Report).order_by(desc(Report.created_at)).limit(200)
        ).all()
        categories = db.scalars(select(Category).order_by(Category.name)).all()
        notices = db.scalars(
            select(SiteNotice).order_by(desc(SiteNotice.created_at)).limit(50)
        ).all()
        logs = db.scalars(
            select(AdminLog).order_by(desc(AdminLog.created_at)).limit(100)
        ).all()
        stats = {
            "users": db.scalar(select(func.count(User.id))) or 0,
            "articles": db.scalar(
                select(func.count(Article.id)).where(Article.is_deleted == False)
            )
            or 0,
            "comments": db.scalar(
                select(func.count(Comment.id)).where(Comment.is_deleted == False)
            )
            or 0,
            "reports": db.scalar(
                select(func.count(Report.id)).where(Report.status == "open")
            )
            or 0,
        }
        return page(
            request,
            db,
            "admin.html",
            tab=tab,
            users=users,
            articles=articles,
            trash_articles=trash_articles,
            comments=comments,
            reports=reports,
            admin_categories=categories,
            admin_notices=notices,
            logs=logs,
            stats=stats,
        )


@app.post("/admin/users/{user_id}/role")
def admin_user_role(request: Request, user_id: int, role: str = Form(...)):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        user = db.get(User, user_id)
        if not user:
            raise HTTPException(404)
        if user.id == me.id:
            raise HTTPException(400, "Không thể tự thay đổi quyền của chính mình.")
        if role not in ("member", "moderator"):
            raise HTTPException(400)
        user.role = role
        log_action(db, me, "Thay đổi vai trò", f"{user.username}: {role}")
        db.commit()
    return RedirectResponse("/admin?tab=users", status_code=303)


@app.post("/admin/users/{user_id}/status")
def admin_user_status(request: Request, user_id: int, status: str = Form(...)):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        user = db.get(User, user_id)
        if not user:
            raise HTTPException(404)
        if user.id == me.id:
            raise HTTPException(400, "Không thể tự khóa tài khoản của mình.")
        user.is_active = status == "active"
        log_action(
            db,
            me,
            "Thay đổi trạng thái tài khoản",
            f"{user.username}: {'active' if user.is_active else 'locked'}",
        )
        db.commit()
    return RedirectResponse("/admin?tab=users", status_code=303)


@app.post("/admin/articles/{article_id}/restore")
def restore_article(request: Request, article_id: int):
    with SessionLocal() as db:
        me = require_staff(request, db)
        article = db.get(Article, article_id)
        if not article:
            raise HTTPException(404)
        article.is_deleted = False
        log_action(db, me, "Khôi phục bài viết", f"#{article.id} {article.title}")
        db.commit()
    return RedirectResponse("/admin?tab=trash", status_code=303)


@app.post("/admin/articles/{article_id}/purge")
def purge_article(request: Request, article_id: int):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        article = db.get(Article, article_id)
        if not article:
            raise HTTPException(404)
        if not article.is_deleted:
            raise HTTPException(400, "Chỉ xóa vĩnh viễn bài trong thùng rác.")
        db.query(ArticleMute).filter(ArticleMute.article_id == article_id).delete()
        db.query(Report).filter(Report.article_id == article_id).delete()
        db.query(Comment).filter(Comment.article_id == article_id).delete()
        title = article.title
        db.delete(article)
        log_action(db, me, "Xóa vĩnh viễn bài viết", title)
        db.commit()
    return RedirectResponse("/admin?tab=trash", status_code=303)


@app.post("/admin/comments/{comment_id}/restore")
def restore_comment(request: Request, comment_id: int):
    with SessionLocal() as db:
        me = require_staff(request, db)
        comment = db.get(Comment, comment_id)
        if not comment:
            raise HTTPException(404)
        comment.is_deleted = False
        log_action(db, me, "Khôi phục bình luận", f"#{comment.id}")
        db.commit()
    return RedirectResponse("/admin?tab=comments", status_code=303)


@app.post("/admin/reports/{report_id}/status")
def report_status(request: Request, report_id: int, status: str = Form(...)):
    with SessionLocal() as db:
        me = require_staff(request, db)
        report = db.get(Report, report_id)
        if not report:
            raise HTTPException(404)
        if status not in ("open", "reviewed", "dismissed"):
            raise HTTPException(400)
        report.status = status
        log_action(db, me, "Cập nhật báo cáo", f"#{report.id}: {status}")
        db.commit()
    return RedirectResponse("/admin?tab=reports", status_code=303)


@app.post("/admin/categories")
def add_category(request: Request, name: str = Form(...)):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        name = name.strip()[:80]
        if not name:
            raise HTTPException(400)
        if not db.scalar(select(Category).where(Category.name == name)):
            db.add(Category(name=name))
            log_action(db, me, "Tạo chuyên mục", name)
            db.commit()
    return RedirectResponse("/admin?tab=categories", status_code=303)


@app.post("/admin/categories/{category_id}/delete")
def delete_category(request: Request, category_id: int):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        category = db.get(Category, category_id)
        if not category:
            raise HTTPException(404)
        # Existing articles retain their category label.
        name = category.name
        db.delete(category)
        log_action(db, me, "Xóa chuyên mục", name)
        db.commit()
    return RedirectResponse("/admin?tab=categories", status_code=303)


@app.post("/admin/notices")
def add_notice(request: Request, title: str = Form(...), content: str = Form(...)):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        title, content = title.strip()[:180], content.strip()
        if not title or not content:
            raise HTTPException(400)
        db.add(SiteNotice(title=title, content=content, created_by=me.id))
        log_action(db, me, "Đăng thông báo", title)
        db.commit()
    return RedirectResponse("/admin?tab=notices", status_code=303)


@app.post("/admin/notices/{notice_id}/toggle")
def toggle_notice(request: Request, notice_id: int):
    with SessionLocal() as db:
        me = require_staff(request, db, admin_only=True)
        notice = db.get(SiteNotice, notice_id)
        if not notice:
            raise HTTPException(404)
        notice.is_active = not notice.is_active
        log_action(db, me, "Thay đổi thông báo", notice.title)
        db.commit()
    return RedirectResponse("/admin?tab=notices", status_code=303)
