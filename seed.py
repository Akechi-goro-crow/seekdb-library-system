"""初始化测试数据：类别、图书、账号、少量借阅记录。"""
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

import db
import indexer


CATEGORIES = ["科幻", "文学", "计算机", "教材", "历史"]

BOOKS = [
    # title, author, cate, subject, intro, public, total
    ("三体", "刘慈欣", "科幻", "外星文明 宇宙社会学 硬科幻",
     "人类文明与三体文明长达数百年的宇宙博弈，涉及黑暗森林法则与文明存续。", 1, 3),
    ("神经漫游者", "威廉·吉布森", "科幻", "赛博朋克 人工智能 未来社会",
     "网络空间时代的开山之作，讲述黑客在人工智能主导的未来社会中的冒险。", 1, 2),
    ("仿生人会梦见电子羊吗", "菲利普·迪克", "科幻", "人工智能 人造生命 伦理",
     "探讨人与仿生人的界限，追问在人工智能高度发达的未来社会何为人类。", 1, 2),
    ("银河帝国：基地", "阿西莫夫", "科幻", "心理史学 帝国兴衰 宏大叙事",
     "用数学预测文明走向，讲述银河帝国崩塌后的重建之路。", 1, 2),
    ("活着", "余华", "文学", "苦难 生命 中国当代",
     "一个农民在时代变迁中的苦难与坚韧，讲述人如何承受生命之重。", 1, 3),
    ("百年孤独", "马尔克斯", "文学", "魔幻现实主义 家族史 拉美",
     "布恩迪亚家族七代人的传奇，魔幻现实主义代表作。", 1, 2),
    ("数据库系统概念", "西尔伯沙茨", "教材", "关系模型 SQL 事务 索引",
     "数据库课程经典教材，讲解关系模型、SQL、事务与索引的设计原理。", 1, 4),
    ("算法导论", "科尔曼", "教材", "算法 数据结构 复杂度",
     "系统讲解算法设计与分析方法，覆盖排序、图论、动态规划等内容。", 1, 4),
    ("操作系统概念", "西尔伯沙茨", "教材", "进程 内存 文件系统",
     "操作系统原理教材，讲解进程调度、内存管理、文件系统与并发控制。", 1, 3),
    ("深入理解计算机系统", "布赖恩特", "计算机", "汇编 缓存 链接 系统",
     "从程序员视角讲解计算机系统的底层运作，涵盖汇编、缓存与链接。", 1, 2),
    ("Python 编程从入门到实践", "埃里克·马瑟斯", "计算机", "Python 入门 项目实战",
     "面向零基础的 Python 教程，配合小项目讲解语法与常用库。", 1, 3),
    ("Flask Web 开发", "米格尔·格林伯格", "计算机", "Web 框架 Python 后端",
     "讲解用 Flask 构建 Web 应用的完整流程，包括模板、表单与数据库。", 1, 2),
    ("万历十五年", "黄仁宇", "历史", "明代 官僚制度 大历史观",
     "以 1587 年为切口，剖析明代政治制度与人物命运。", 1, 2),
    ("枪炮、病菌与钢铁", "贾雷德·戴蒙德", "历史", "文明起源 地理 人类史",
     "从地理与生态角度解释不同大陆文明发展速度的差异。", 1, 2),
    ("馆藏内部修复手册", "本馆编", "教材", "古籍修复 内部资料",
     "内部使用的图书修复与保管规范，不对读者开放检索。", 0, 1),
]

USERS = [
    ("admin", "admin123", "张馆长", "admin", 10),
    ("alice", "123456", "李小明", "reader", 3),
    ("bob", "123456", "王芳", "reader", 3),
    ("carol", "123456", "赵磊", "reader", 2),
]


def seed():
    now = datetime.now()
    cate_id = {}
    for name in CATEGORIES:
        _, cid = db.execute("INSERT INTO category(name) VALUES (%s)", (name,))
        cate_id[name] = cid

    book_ids = {}
    for title, author, cate, subject, intro, public, total in BOOKS:
        _, bid = db.execute(
            "INSERT INTO book(title,author,cate_id,subject,intro,is_public,status,total,available,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,'on',%s,%s,%s)",
            (title, author, cate_id[cate], subject, intro, public, total, total, now))
        book_ids[title] = bid

    # 一本已下架的书：读者看不到、检索不到，但保留可演示的"下架"状态
    _, off_id = db.execute(
        "INSERT INTO book(title,author,cate_id,subject,intro,is_public,status,total,available,created_at) "
        "VALUES (%s,%s,%s,%s,%s,1,'off',%s,%s,%s)",
        ("计算机导论（旧版）", "本馆编", cate_id["教材"],
         "计算机基础 旧版教材 已停用", "内容已被新版取代，保留馆藏记录不再出借。", 2, 2, now))
    book_ids["计算机导论（旧版）"] = off_id

    user_ids = {}
    for username, pwd, real_name, role, max_borrow in USERS:
        _, uid = db.execute(
            "INSERT INTO users(username,password,real_name,role,max_borrow,can_borrow,created_at) "
            "VALUES (%s,%s,%s,%s,%s,1,%s)",
            (username, generate_password_hash(pwd), real_name, role, max_borrow, now))
        user_ids[username] = uid

    # 两条在借记录：一条正常，一条已逾期，方便演示
    demo = [
        ("alice", "活着", now - timedelta(days=10), now + timedelta(days=20)),
        ("bob", "数据库系统概念", now - timedelta(days=40), now - timedelta(days=10)),
        ("alice", "三体", now - timedelta(days=60), now - timedelta(days=30)),
    ]
    for username, title, bat, due in demo:
        with db.transaction() as cur:
            cur.execute("SELECT available FROM book WHERE book_id=%s FOR UPDATE", (book_ids[title],))
            if cur.fetchone()["available"] <= 0:
                continue
            cur.execute("UPDATE book SET available = available - 1 WHERE book_id=%s",
                        (book_ids[title],))
            cur.execute(
                "INSERT INTO borrow(user_id,book_id,borrow_at,due_at,status,renew_count) "
                "VALUES (%s,%s,%s,%s,'borrowed',0)",
                (user_ids[username], book_ids[title], bat, due))
    # 把逾期那条改成已归还，留一条正常在借
    db.execute("UPDATE borrow SET status='returned', return_at=%s WHERE book_id=%s",
               (now - timedelta(days=5), book_ids["三体"]))
    db.execute("UPDATE book SET available = available + 1 WHERE book_id=%s", (book_ids["三体"],))

    books_all = db.query_all("SELECT * FROM book")
    n = indexer.rebuild(books_all)
    print(f"已初始化：{len(CATEGORIES)} 个类别、{len(BOOKS)} 本图书、{len(USERS)} 个账号，向量索引 {n} 条")
    print("管理员 admin/admin123，读者 alice/123456、bob/123456、carol/123456")


if __name__ == "__main__":
    db.init_schema()
    seed()