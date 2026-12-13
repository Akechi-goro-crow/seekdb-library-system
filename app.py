"""智能图书馆管理系统 · Flask 主程序

业务：图书/读者管理、借还续借、统计、角色权限
智能：SeekDB 中文语义找书
"""
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db
import indexer

app = Flask(__name__)
app.secret_key = "seekdb-library-demo-key"

BORROW_DAYS = 30
RENEW_DAYS = 30
MAX_RENEW = 2


# ---------------- 登录与权限 ----------------

def current_user():
    return session.get("user")


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not current_user():
            flash("请先登录", "error")
            return redirect(url_for("login", next=request.path))
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u = current_user()
        if not u or u["role"] != "admin":
            abort(403)
        return fn(*a, **kw)
    return wrapper


@app.context_processor
def inject_user():
    return {"user": current_user(), "now": datetime.now()}


@app.errorhandler(403)
def forbidden(e):
    return render_template("403.html"), 403


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = db.query_one(
            "SELECT user_id, username, password, real_name, role, max_borrow, can_borrow "
            "FROM users WHERE username=%s", (username,))
        if not row or not check_password_hash(row["password"], password):
            flash("用户名或密码错误", "error")
        else:
            session["user"] = {
                "user_id": row["user_id"], "username": row["username"],
                "real_name": row["real_name"], "role": row["role"],
                "max_borrow": row["max_borrow"], "can_borrow": row["can_borrow"],
            }
            return redirect(request.args.get("next") or url_for("index"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
def index():
    return redirect(url_for("books") if current_user() else url_for("login"))


# ---------------- 图书管理 ----------------

@app.route("/books")
@login_required
def books():
    u = current_user()
    q = request.args.get("q", "").strip()
    cate = request.args.get("cate", "")
    sql = ("SELECT b.*, c.name AS cate_name FROM book b "
           "LEFT JOIN category c ON b.cate_id = c.cate_id WHERE 1=1")
    args = []
    if u["role"] != "admin":
        sql += " AND b.is_public = 1 AND b.status = 'on'"
    if q:
        sql += " AND (b.title LIKE %s OR b.author LIKE %s)"
        args += [f"%{q}%", f"%{q}%"]
    if cate:
        sql += " AND b.cate_id = %s"
        args.append(cate)
    sql += " ORDER BY b.book_id"
    rows = db.query_all(sql, tuple(args))
    cates = db.query_all("SELECT * FROM category ORDER BY cate_id")
    readers_list = []
    if u["role"] == "admin":
        readers_list = db.query_all(
            "SELECT user_id, real_name FROM users WHERE role='reader' AND can_borrow=1 "
            "ORDER BY user_id")
    return render_template("books.html", books=rows, cates=cates, q=q, cate=cate,
                           readers=readers_list)


@app.route("/books/new", methods=["GET", "POST"])
@admin_required
def book_new():
    cates = db.query_all("SELECT * FROM category ORDER BY cate_id")
    if request.method == "POST":
        try:
            total = int(request.form.get("total") or 0)
        except ValueError:
            flash("馆藏量必须是整数", "error")
            return render_template("book_form.html", book=request.form, cates=cates)
        title = request.form.get("title", "").strip()
        if not title:
            flash("书名不能为空", "error")
            return render_template("book_form.html", book=request.form, cates=cates)
        if total < 0:
            flash("馆藏量不能为负", "error")
            return render_template("book_form.html", book=request.form, cates=cates)
        _, book_id = db.execute(
            "INSERT INTO book(title,author,cate_id,subject,intro,is_public,total,available,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (title, request.form.get("author", "").strip() or None,
             request.form.get("cate_id") or None,
             request.form.get("subject", "").strip() or None,
             request.form.get("intro", "").strip() or None,
             1 if request.form.get("is_public") else 0,
             total, total, datetime.now()))
        indexer.upsert_book(db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,)))
        flash("图书已录入，并同步到语义索引", "ok")
        return redirect(url_for("books"))
    return render_template("book_form.html", book=None, cates=cates)


@app.route("/books/<int:book_id>/edit", methods=["GET", "POST"])
@admin_required
def book_edit(book_id):
    book = db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,))
    if not book:
        abort(404)
    cates = db.query_all("SELECT * FROM category ORDER BY cate_id")
    if request.method == "POST":
        try:
            total = int(request.form.get("total") or 0)
            borrowed_out = book["total"] - book["available"]
        except ValueError:
            flash("馆藏量必须是整数", "error")
            return render_template("book_form.html", book=request.form, cates=cates)
        if total < borrowed_out:
            flash(f"馆藏量不能小于当前在借数量（{borrowed_out} 本）", "error")
            return render_template("book_form.html", book=request.form, cates=cates)
        db.execute(
            "UPDATE book SET title=%s,author=%s,cate_id=%s,subject=%s,intro=%s,"
            "is_public=%s,total=%s,available=%s WHERE book_id=%s",
            (request.form.get("title", "").strip(),
             request.form.get("author", "").strip() or None,
             request.form.get("cate_id") or None,
             request.form.get("subject", "").strip() or None,
             request.form.get("intro", "").strip() or None,
             1 if request.form.get("is_public") else 0,
             total, total - borrowed_out, book_id))
        indexer.upsert_book(db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,)))
        flash("图书已更新，索引已同步", "ok")
        return redirect(url_for("books"))
    return render_template("book_form.html", book=book, cates=cates)


@app.route("/books/<int:book_id>/delete", methods=["POST"])
@admin_required
def book_delete(book_id):
    book = db.query_one("SELECT title FROM book WHERE book_id=%s", (book_id,))
    if not book:
        abort(404)
    # 有借阅历史就保留下架，不物理删除，否则会破坏借阅记录和外键
    row = db.query_one("SELECT COUNT(*) AS c FROM borrow WHERE book_id=%s", (book_id,))
    if row["c"] > 0:
        flash(f"《{book['title']}》有 {row['c']} 条借阅历史，不能删除，请改为下架", "error")
        return redirect(url_for("books"))
    db.execute("DELETE FROM book WHERE book_id=%s", (book_id,))
    indexer.delete_book(book_id)
    flash("图书已删除，索引已移除", "ok")
    return redirect(url_for("books"))


@app.route("/books/<int:book_id>/off", methods=["POST"])
@admin_required
def book_off_shelf(book_id):
    """下架：图书不再对读者展示和出借，但借阅历史与向量都保留。"""
    book = db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,))
    if not book:
        abort(404)
    db.execute("UPDATE book SET status='off' WHERE book_id=%s", (book_id,))
    # 同步索引：可见性变为不可检索，避免读者搜到下架图书
    indexer.upsert_book(db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,)))
    flash(f"《{book['title']}》已下架，读者端不再展示，借阅历史保留", "ok")
    return redirect(url_for("books"))


@app.route("/books/<int:book_id>/on", methods=["POST"])
@admin_required
def book_on_shelf(book_id):
    book = db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,))
    if not book:
        abort(404)
    db.execute("UPDATE book SET status='on' WHERE book_id=%s", (book_id,))
    indexer.upsert_book(db.query_one("SELECT * FROM book WHERE book_id=%s", (book_id,)))
    flash(f"《{book['title']}》已重新上架，索引已同步", "ok")
    return redirect(url_for("books"))


# ---------------- 智能找书 ----------------

@app.route("/search")
@login_required
def search():
    u = current_user()
    q = request.args.get("q", "").strip()
    is_admin = u["role"] == "admin"
    results = []
    if q:
        hits = indexer.search(q, n_results=8, reader_visible=not is_admin)
        if hits:
            ids = [h[0] for h in hits]
            dist = dict(hits)
            ph = ",".join(["%s"] * len(ids))
            sql = ("SELECT b.*, c.name AS cate_name FROM book b "
                   "LEFT JOIN category c ON b.cate_id=c.cate_id "
                   f"WHERE b.book_id IN ({ph})")
            # 向量只负责"像不像"，可见性以业务表当次查询为准：
            # 即使索引没同步上，这里也会把下架/转内部的图书挡掉
            if not is_admin:
                sql += " AND b.is_public = 1 AND b.status = 'on'"
            rows = db.query_all(sql, tuple(ids))
            by_id = {r["book_id"]: r for r in rows}
            results = [dict(by_id[i], distance=dist[i]) for i in ids if i in by_id]
    readers_list = []
    if is_admin:
        readers_list = db.query_all(
            "SELECT user_id, real_name FROM users WHERE role='reader' AND can_borrow=1 "
            "ORDER BY user_id")
    return render_template("search.html", q=q, results=results, readers=readers_list)


# ---------------- 借 还 续 ----------------

def _reader_snapshot(user_id):
    return db.query_one(
        "SELECT user_id, real_name, max_borrow, can_borrow FROM users WHERE user_id=%s",
        (user_id,))


@app.route("/borrow", methods=["POST"])
@admin_required
def borrow():
    """借书只由管理员办理（读者端没有入口）。"""
    u = current_user()
    book_id = request.form.get("book_id", type=int)
    user_id = request.form.get("user_id", type=int) or u["user_id"]
    try:
        with db.transaction() as cur:
            cur.execute("SELECT user_id,real_name,max_borrow,can_borrow FROM users "
                        "WHERE user_id=%s FOR UPDATE", (user_id,))
            reader = cur.fetchone()
            if not reader:
                raise ValueError("读者不存在")
            if not reader["can_borrow"]:
                raise ValueError("该读者借阅资格已被冻结")

            cur.execute("SELECT COUNT(*) AS c FROM borrow WHERE user_id=%s AND status='borrowed'",
                        (user_id,))
            if cur.fetchone()["c"] >= reader["max_borrow"]:
                raise ValueError(f"已达借阅上限（{reader['max_borrow']} 本）")

            cur.execute("SELECT borrow_id FROM borrow WHERE user_id=%s AND book_id=%s "
                        "AND status='borrowed'", (user_id, book_id))
            if cur.fetchone():
                raise ValueError("该书尚未归还，不能重复借阅")

            cur.execute("SELECT title,available,status FROM book WHERE book_id=%s FOR UPDATE",
                        (book_id,))
            book = cur.fetchone()
            if not book:
                raise ValueError("图书不存在")
            if book["status"] != "on":
                raise ValueError("该书已下架，不能出借")
            if book["available"] <= 0:
                raise ValueError("库存不足，已无可借副本")

            now = datetime.now()
            cur.execute("UPDATE book SET available = available - 1 WHERE book_id=%s", (book_id,))
            cur.execute("INSERT INTO borrow(user_id,book_id,borrow_at,due_at,status,renew_count) "
                        "VALUES (%s,%s,%s,%s,'borrowed',0)",
                        (user_id, book_id, now, now + timedelta(days=BORROW_DAYS)))
        flash(f"已为 {reader['real_name']} 办理《{book['title']}》，"
              f"应还日期 {now + timedelta(days=BORROW_DAYS):%Y-%m-%d}", "ok")
    except ValueError as e:
        flash(f"借阅失败：{e}", "error")
    except Exception as e:
        flash(f"借阅失败（事务已回滚）：{e}", "error")
    return redirect(request.referrer or url_for("books"))


@app.route("/return/<int:borrow_id>", methods=["POST"])
@admin_required
def return_book(borrow_id):
    """还书只由管理员办理。"""
    try:
        with db.transaction() as cur:
            cur.execute("SELECT * FROM borrow WHERE borrow_id=%s FOR UPDATE", (borrow_id,))
            rec = cur.fetchone()
            if not rec:
                raise ValueError("借阅记录不存在")
            if rec["status"] != "borrowed":
                raise ValueError("该记录已结清，不能重复归还")
            now = datetime.now()
            cur.execute("UPDATE borrow SET status='returned', return_at=%s WHERE borrow_id=%s",
                        (now, borrow_id))
            cur.execute("UPDATE book SET available = available + 1 WHERE book_id=%s",
                        (rec["book_id"],))
        overdue = ""
        if now > rec["due_at"]:
            overdue = f"，逾期 {(now - rec['due_at']).days} 天"
        flash(f"归还成功{overdue}", "ok")
    except ValueError as e:
        flash(f"归还失败：{e}", "error")
    return redirect(request.referrer or url_for("all_borrows"))


@app.route("/renew/<int:borrow_id>", methods=["POST"])
@admin_required
def renew(borrow_id):
    """续借只由管理员办理。"""
    try:
        with db.transaction() as cur:
            cur.execute("SELECT * FROM borrow WHERE borrow_id=%s FOR UPDATE", (borrow_id,))
            rec = cur.fetchone()
            if not rec:
                raise ValueError("借阅记录不存在")
            if rec["status"] != "borrowed":
                raise ValueError("只有未归还的记录可以续借")
            now = datetime.now()
            if now > rec["due_at"]:
                raise ValueError("已逾期，不能续借，请先归还")
            if rec["renew_count"] >= MAX_RENEW:
                raise ValueError(f"续借次数已达上限（{MAX_RENEW} 次）")
            new_due = rec["due_at"] + timedelta(days=RENEW_DAYS)
            cur.execute("UPDATE borrow SET due_at=%s, renew_count=renew_count+1 WHERE borrow_id=%s",
                        (new_due, borrow_id))
        flash(f"续借成功，应还日期 {new_due:%Y-%m-%d}", "ok")
    except ValueError as e:
        flash(f"续借失败：{e}", "error")
    return redirect(request.referrer or url_for("all_borrows"))


@app.route("/my")
@login_required
def my_borrows():
    u = current_user()
    rows = db.query_all(
        "SELECT r.*, b.title, b.author, c.name AS cate_name FROM borrow r "
        "JOIN book b ON r.book_id=b.book_id LEFT JOIN category c ON b.cate_id=c.cate_id "
        "WHERE r.user_id=%s ORDER BY r.status='borrowed' DESC, r.borrow_at DESC",
        (u["user_id"],))
    return render_template("my_borrows.html", rows=rows)


# ---------------- 管理员：读者与借阅台账 ----------------

@app.route("/readers")
@admin_required
def readers():
    rows = db.query_all(
        "SELECT u.*, (SELECT COUNT(*) FROM borrow r WHERE r.user_id=u.user_id "
        "AND r.status='borrowed') AS borrowing FROM users u ORDER BY u.user_id")
    return render_template("readers.html", rows=rows)


@app.route("/readers/new", methods=["POST"])
@admin_required
def reader_new():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    real_name = request.form.get("real_name", "").strip()
    if not (username and password and real_name):
        flash("账号、姓名、密码都不能为空", "error")
        return redirect(url_for("readers"))
    if db.query_one("SELECT 1 AS x FROM users WHERE username=%s", (username,)):
        flash("账号已存在", "error")
        return redirect(url_for("readers"))
    try:
        db.execute("INSERT INTO users(username,password,real_name,role,max_borrow,can_borrow,created_at) "
                   "VALUES (%s,%s,%s,'reader',%s,1,%s)",
                   (username, generate_password_hash(password), real_name,
                    request.form.get("max_borrow", type=int) or 3, datetime.now()))
        flash("读者已添加", "ok")
    except Exception as e:
        flash(f"添加失败：{e}", "error")
    return redirect(url_for("readers"))


@app.route("/readers/<int:user_id>/toggle", methods=["POST"])
@admin_required
def reader_toggle(user_id):
    row = db.query_one("SELECT username, can_borrow, role FROM users WHERE user_id=%s", (user_id,))
    if not row:
        abort(404)
    if row["role"] == "admin":
        flash("管理员账号不参与借阅资格开关", "error")
        return redirect(url_for("readers"))
    db.execute("UPDATE users SET can_borrow=%s WHERE user_id=%s",
               (0 if row["can_borrow"] else 1, user_id))
    flash(f"{row['username']} 借阅资格已{'冻结' if row['can_borrow'] else '恢复'}", "ok")
    return redirect(url_for("readers"))


@app.route("/borrows")
@admin_required
def all_borrows():
    status = request.args.get("status", "")
    sql = ("SELECT r.*, b.title, u.username, u.real_name, "
           "(r.status='borrowed' AND r.due_at < NOW()) AS is_overdue FROM borrow r "
           "JOIN book b ON r.book_id=b.book_id JOIN users u ON r.user_id=u.user_id")
    args = []
    if status:
        sql += " WHERE r.status=%s"
        args.append(status)
    sql += " ORDER BY r.borrow_id DESC"
    rows = db.query_all(sql, tuple(args))
    return render_template("admin_borrows.html", rows=rows, status=status)


@app.route("/borrows/<int:borrow_id>/mark", methods=["POST"])
@admin_required
def mark_lost(borrow_id):
    status = request.form.get("status")
    if status not in ("lost", "damaged"):
        abort(400)
    try:
        with db.transaction() as cur:
            cur.execute("SELECT * FROM borrow WHERE borrow_id=%s FOR UPDATE", (borrow_id,))
            rec = cur.fetchone()
            if not rec:
                raise ValueError("记录不存在")
            if rec["status"] != "borrowed":
                raise ValueError("只有未归还的记录可以登记丢失/损坏")
            cur.execute("UPDATE borrow SET status=%s, return_at=%s WHERE borrow_id=%s",
                        (status, datetime.now(), borrow_id))
            # 丢失/损坏不返还库存
        flash("已登记，库存不作返还", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("all_borrows"))


# ---------------- 统计 ----------------

@app.route("/stats")
@admin_required
def stats():
    by_cate = db.query_all(
        "SELECT c.name, COUNT(b.book_id) AS kinds, COALESCE(SUM(b.total),0) AS total, "
        "COALESCE(SUM(b.available),0) AS available FROM category c "
        "LEFT JOIN book b ON b.cate_id=c.cate_id GROUP BY c.cate_id, c.name ORDER BY c.cate_id")
    hot = db.query_all(
        "SELECT b.title, COUNT(*) AS times FROM borrow r JOIN book b ON r.book_id=b.book_id "
        "GROUP BY b.book_id, b.title ORDER BY times DESC LIMIT 5")
    summary = db.query_one(
        "SELECT (SELECT COUNT(*) FROM book) AS book_kinds, "
        "(SELECT COALESCE(SUM(total),0) FROM book) AS copies, "
        "(SELECT COUNT(*) FROM users WHERE role='reader') AS readers, "
        "(SELECT COUNT(*) FROM borrow WHERE status='borrowed') AS borrowing, "
        "(SELECT COUNT(*) FROM borrow WHERE status='borrowed' AND due_at < NOW()) AS overdue")
    status_count = db.query_all("SELECT status, COUNT(*) AS c FROM borrow GROUP BY status")
    return render_template("stats.html", by_cate=by_cate, hot=hot,
                           summary=summary, status_count=status_count)


# ---------------- 启动 ----------------

def bootstrap():
    db.init_schema()
    if not db.query_one("SELECT 1 AS x FROM users LIMIT 1"):
        import seed
        seed.seed()
    books_all = db.query_all("SELECT * FROM book")
    if books_all:
        try:
            import indexer as ix
            if not ix.collection().count():
                ix.rebuild(books_all)
        except Exception as e:
            print("索引初始化跳过:", e)


if __name__ == "__main__":
    bootstrap()
    app.run(debug=True, port=5000)