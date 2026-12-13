"""端到端冒烟测试：权限收紧 / 检索准确性 / 下架与删除

规则（按题目调整后）：
- 读者只能看公开且在架的馆藏、只能看自己的借阅记录
- 借书、还书、续借全部由管理员办理
- 统计页仅管理员可访问
- 读者检索结果还要回业务表确认仍公开在架
- 有借阅历史的图书只能下架，不能删除
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db
shutil.rmtree(db.DB_FILE, ignore_errors=True)

import app as appmod
appmod.bootstrap()
app = appmod.app
app.config["TESTING"] = True

ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  [PASS] {name}")
    else:
        fail += 1
        print(f"  [FAIL] {name} {extra}")


def login(c, u, p):
    return c.post("/login", data={"username": u, "password": p}, follow_redirects=True)


def uid(username):
    return db.query_one("SELECT user_id FROM users WHERE username=%s", (username,))["user_id"]


def bid(title):
    return db.query_one("SELECT book_id FROM book WHERE title=%s", (title,))["book_id"]


print("== 1. 登录与页面入口 ==")
c = app.test_client()
check("未登录访问馆藏被重定向", c.get("/books", follow_redirects=False).status_code == 302)

r = login(c, "alice", "123456")
html = r.get_data(as_text=True)
check("读者登录成功", "李小明" in html)
check("读者没有读者管理入口", "读者管理" not in html)
check("读者没有借阅台账入口", "借阅台账" not in html)
check("读者没有统计入口", "统计" not in html)

print("\n== 2. 读者权限边界 ==")
check("读者访问读者管理被拒", c.get("/readers").status_code == 403)
check("读者访问借阅台账被拒", c.get("/borrows").status_code == 403)
check("读者访问统计页被拒", c.get("/stats").status_code == 403)
check("读者不能下架图书", c.post(f"/books/{bid('活着')}/off").status_code == 403)
check("读者不能删除图书", c.post(f"/books/{bid('活着')}/delete").status_code == 403)
check("读者不能录入图书", c.get("/books/new").status_code == 403)

html = c.get("/books").get_data(as_text=True)
check("读者看不到内部图书", "馆藏内部修复手册" not in html)
check("读者看不到已下架图书", "计算机导论（旧版）" not in html)
check("读者馆藏页无借出按钮", "借出" not in html)

print("\n== 3. 读者不能自己借还 ==")
book_id = bid("神经漫游者")
check("读者借书被拒", c.post("/borrow", data={"book_id": book_id}).status_code == 403)
rec = db.query_one("SELECT borrow_id FROM borrow WHERE user_id=%s AND status='borrowed' LIMIT 1",
                   (uid("alice"),))
check("读者还书被拒", c.post(f"/return/{rec['borrow_id']}").status_code == 403)
check("读者续借被拒", c.post(f"/renew/{rec['borrow_id']}").status_code == 403)

print("\n== 4. 读者只能看自己的借阅记录 ==")
html = c.get("/my").get_data(as_text=True)
check("自己的记录可见", "活着" in html)
check("看不到别人的记录", "数据库系统概念" not in html)
check("读者端提示由管理员办理", "由管理员办理" in html)

print("\n== 5. 管理员办理借出 ==")
a = app.test_client()
login(a, "admin", "admin123")
check("管理员统计页可访问", a.get("/stats").status_code == 200)
check("管理员台账可访问", a.get("/borrows").status_code == 200)
check("管理员能看到下架图书", "计算机导论（旧版）" in a.get("/books").get_data(as_text=True))

before = db.query_one("SELECT available FROM book WHERE book_id=%s", (book_id,))["available"]
r = a.post("/borrow", data={"book_id": book_id, "user_id": uid("carol")}, follow_redirects=True)
check("管理员代读者借出成功", "已为" in r.get_data(as_text=True))
after = db.query_one("SELECT available FROM book WHERE book_id=%s", (book_id,))["available"]
check("库存已扣减", after == before - 1)
r = a.post("/borrow", data={"book_id": book_id, "user_id": uid("carol")}, follow_redirects=True)
check("同一读者重复借阅被拦截", "不能重复借阅" in r.get_data(as_text=True))

r = a.post("/borrow", data={"book_id": bid("计算机导论（旧版）"), "user_id": uid("carol")},
           follow_redirects=True)
check("已下架图书不能出借", "已下架" in r.get_data(as_text=True))

print("\n== 6. 管理员办理归还与续借 ==")
new_rec = db.query_one(
    "SELECT borrow_id FROM borrow WHERE user_id=%s AND book_id=%s AND status='borrowed'",
    (uid("carol"), book_id))["borrow_id"]
r = a.post(f"/return/{new_rec}", follow_redirects=True)
check("归还成功", "归还成功" in r.get_data(as_text=True))
check("归还后库存恢复",
      db.query_one("SELECT available FROM book WHERE book_id=%s", (book_id,))["available"] == before)
r = a.post(f"/return/{new_rec}", follow_redirects=True)
check("重复归还被拦截", "不能重复归还" in r.get_data(as_text=True))

live = db.query_one("SELECT borrow_id FROM borrow WHERE status='borrowed' AND due_at > NOW() LIMIT 1")
r = a.post(f"/renew/{live['borrow_id']}", follow_redirects=True)
check("续借成功", "续借成功" in r.get_data(as_text=True))

over = db.query_one("SELECT borrow_id FROM borrow WHERE status='borrowed' AND due_at < NOW() LIMIT 1")
if over:
    r = a.post(f"/renew/{over['borrow_id']}", follow_redirects=True)
    check("逾期记录不能续借", "已逾期" in r.get_data(as_text=True))

print("\n== 7. 检索权限与准确性 ==")
html = c.get("/search?q=计算机基础旧版教材").get_data(as_text=True)
check("读者检索不到下架图书", "计算机导论（旧版）" not in html)
html = c.get("/search?q=古籍修复与内部保管").get_data(as_text=True)
check("读者检索不到内部图书", "馆藏内部修复手册" not in html)
html = a.get("/search?q=计算机基础旧版教材").get_data(as_text=True)
check("管理员能检索到下架图书", "计算机导论（旧版）" in html)
check("管理员检索结果标注已下架", "已下架" in html)

html = c.get("/search?q=想找讨论人工智能与未来社会的科幻小说").get_data(as_text=True)
check("语义检索正常返回", "相似度距离" in html)
check("读者检索页无借出按钮", "借出" not in html)

print("\n== 8. 改名后索引同步 ==")
wb = bid("万历十五年")
r = a.post(f"/books/{wb}/edit", data={
    "title": "万历十五年（增订本）", "author": "黄仁宇", "cate_id": "5",
    "subject": "明代 官僚制度 大历史观", "intro": "以 1587 年为切口剖析明代政治制度。",
    "total": "2", "is_public": "on"}, follow_redirects=True)
check("改名成功", "图书已更新" in r.get_data(as_text=True))
html = c.get("/search?q=万历十五年增订本").get_data(as_text=True)
check("按新书名能检索到", "万历十五年（增订本）" in html)

print("\n== 9. 下架与上架 ==")
r = a.post(f"/books/{wb}/off", follow_redirects=True)
check("下架成功", "已下架" in r.get_data(as_text=True))
check("读者馆藏看不到下架书", "万历十五年（增订本）" not in c.get("/books").get_data(as_text=True))
check("读者检索不到下架书",
      "万历十五年（增订本）" not in c.get("/search?q=万历十五年").get_data(as_text=True))
r = a.post(f"/books/{wb}/on", follow_redirects=True)
check("重新上架成功", "上架" in r.get_data(as_text=True))
check("上架后读者可见", "万历十五年（增订本）" in c.get("/books").get_data(as_text=True))

print("\n== 10. 删除保护 ==")
r = a.post(f"/books/{bid('活着')}/delete", follow_redirects=True)
check("有借阅历史的图书禁止删除", "不能删除" in r.get_data(as_text=True))
check("图书仍然存在", db.query_one("SELECT 1 AS x FROM book WHERE title='活着'") is not None)

a.post("/books/new", data={"title": "临时测试用书", "author": "无", "cate_id": "2",
                           "subject": "临时 测试", "intro": "仅用于删除测试。",
                           "total": "1", "is_public": "on"}, follow_redirects=True)
tmp = bid("临时测试用书")
check("新书可被检索到", "临时测试用书" in a.get("/search?q=临时测试").get_data(as_text=True))
r = a.post(f"/books/{tmp}/delete", follow_redirects=True)
check("无历史的新书可删除", "已删除" in r.get_data(as_text=True))
check("删除后检索不到", "临时测试用书" not in a.get("/search?q=临时测试").get_data(as_text=True))

print(f"\n结果：{ok} 通过 / {fail} 失败")