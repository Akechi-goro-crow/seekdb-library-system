-- 智能图书馆 · 关键业务 SQL
--
-- 使用前提：已执行 schema.sql（建表）与 seed.sql（演示数据）。
-- 本文件分五部分：
--   一、基础数据维护（增 / 删 / 改）
--   二、业务查询（多表 JOIN、聚合统计、参数化查询）
--   三、事务示例（借书 / 还书 / 续借 / 丢损登记）
--   四、索引验证（EXPLAIN）
--   五、一致性核对
--
-- 约定：
--   * @xxx 是演示用的会话变量；应用里对应 db.query_all(sql, args) 的 %s 占位符，
--     由 pymysql 绑定参数，不拼接字符串。
--   * 标注【应用对应】的语句就是 app.py 里实际执行的 SQL，可直接对照代码。
--   * 写示例会改动演示数据，只读演示时跳过“一”和“三”。

USE library;

-- =====================================================================
-- 一、基础数据维护（增 / 删 / 改）
-- =====================================================================

-- 1.1 新增图书：可借量初始等于馆藏量；插入成功后应用再写一条向量
--     【应用对应】app.book_new()
INSERT INTO book (title, author, cate_id, subject, intro, is_public, status, total, available, created_at)
VALUES ('深度学习', '古德费洛', 3, '神经网络 表示学习 深度学习',
        '系统介绍深度学习的数学基础、典型网络结构与训练方法。',
        1, 'on', 2, 2, NOW());
SELECT LAST_INSERT_ID() AS new_book_id;

-- 1.2 修改馆藏量：必须保持“可借量 = 新馆藏量 - 当前在借数量”，
--     新馆藏量不得小于在借数量。下面的 WHERE 条件不满足时更新 0 行。
--     【应用对应】app.book_edit()
SET @book_id  := 8;                       -- 算法导论
SET @new_total := 5;
SELECT total - available INTO @out_count FROM book WHERE book_id = @book_id;
UPDATE book
   SET total = @new_total, available = @new_total - @out_count
 WHERE book_id = @book_id
   AND @new_total >= @out_count;
SELECT ROW_COUNT() AS updated_rows;        -- 0 表示被“馆藏量小于在借”拦住

-- 1.3 修改书目信息（不涉及馆藏量）
UPDATE book
   SET author = '科尔曼 等', subject = '算法 数据结构 复杂度 图论'
 WHERE book_id = 8;

-- 1.4 下架 / 上架：不删数据、不动库存，借阅历史保留
--     【应用对应】app.book_off_shelf() / app.book_on_shelf()
UPDATE book SET status = 'off' WHERE book_id = 16;
UPDATE book SET status = 'on'  WHERE book_id = 16;

-- 1.5 新增读者：password 必须是 Werkzeug 哈希，不能存明文
--     下面这条是 generate_password_hash('dave123') 的真实结果，可直接登录。
--     【应用对应】app.reader_new()
INSERT INTO users (username, password, real_name, role, max_borrow, can_borrow, created_at)
VALUES ('dave',
        'scrypt:32768:8:1$OaOeMXhiKxT5zXHf$94dfb191aaf69a8162054359f7213703fb29b1794541aa1a92ba4562326d87ea3293436406d2081e82b7411f230148ee941d24d5a74f01f1eec2056a6f46df13',
        '孙悦', 'reader', 3, 1, NOW());

-- 1.6 冻结 / 恢复借阅资格
--     【应用对应】app.reader_toggle()
SET @reader_id := 4;
UPDATE users SET can_borrow = 0 WHERE user_id = @reader_id AND role = 'reader';
UPDATE users SET can_borrow = 1 WHERE user_id = @reader_id AND role = 'reader';

-- 1.7 删除图书：只允许删除“没有任何借阅历史”的图书，
--     NOT EXISTS 是应用层“先查 COUNT 再删”的 SQL 版防线。
--     【应用对应】app.book_delete()

-- (1) 《活着》(book_id=5) 有借阅历史，应删除 0 行
SET @book_id := 5;
DELETE FROM book
 WHERE book_id = @book_id
   AND NOT EXISTS (SELECT 1 FROM borrow WHERE borrow.book_id = @book_id);
SELECT ROW_COUNT() AS deleted_rows;        -- 0：有借阅历史，应改为下架

-- (2) 1.1 刚录入、没有任何历史的那本，应删除 1 行（重复执行时变为 0）
SET @book_id := 17;
DELETE FROM book
 WHERE book_id = @book_id
   AND NOT EXISTS (SELECT 1 FROM borrow WHERE borrow.book_id = @book_id);
SELECT ROW_COUNT() AS deleted_rows;        -- 1：删除成功（同时应删除其向量）

-- =====================================================================
-- 二、业务查询
-- =====================================================================

-- 2.1 读者端馆藏目录：图书 LEFT JOIN 类别，按书名 / 作者模糊筛选，只看公开且在架
--     【应用对应】app.books()（读者视角）
SELECT b.book_id, b.title, b.author, c.name AS cate_name,
       b.total, b.available, b.is_public, b.status
FROM book AS b
LEFT JOIN category AS c ON c.cate_id = b.cate_id
WHERE b.is_public = 1
  AND b.status = 'on'
  AND (b.title LIKE '%人工智能%' OR b.author LIKE '%刘慈欣%')
ORDER BY b.book_id;

-- 2.2 管理员端馆藏：不加可见性过滤，能看到内部图书与已下架图书
SELECT b.book_id, b.title, b.author, c.name AS cate_name,
       b.is_public, b.status, b.total, b.available
FROM book AS b
LEFT JOIN category AS c ON c.cate_id = b.cate_id
ORDER BY b.book_id;

-- 2.3 读者的个人借阅记录：三表 JOIN，按“在借优先 + 借出时间倒序”
--     【应用对应】app.my_borrows()
SET @user_id := 2;                         -- alice
SELECT r.borrow_id, b.title, b.author, c.name AS cate_name,
       r.borrow_at, r.due_at, r.return_at, r.status, r.renew_count
FROM borrow AS r
JOIN users AS u    ON u.user_id = r.user_id
JOIN book  AS b    ON b.book_id = r.book_id
LEFT JOIN category AS c ON c.cate_id = b.cate_id
WHERE r.user_id = @user_id
ORDER BY r.status = 'borrowed' DESC, r.borrow_at DESC;

-- 2.4 管理员借阅台账：多表 JOIN + 逾期标记，可按状态筛选
--     【应用对应】app.all_borrows()
SELECT r.borrow_id, u.username, u.real_name, b.title,
       r.borrow_at, r.due_at, r.return_at, r.status, r.renew_count,
       (r.status = 'borrowed' AND r.due_at < NOW()) AS is_overdue
FROM borrow AS r
JOIN book  AS b ON b.book_id = r.book_id
JOIN users AS u ON u.user_id = r.user_id
ORDER BY r.borrow_id DESC;

-- 2.5 按类别汇总馆藏：种类、总册数、可借册数（聚合 + LEFT JOIN 保留空类别）
--     【应用对应】app.stats() 的 by_cate
SELECT c.cate_id, c.name AS category,
       COUNT(b.book_id)                 AS book_kinds,
       COALESCE(SUM(b.total), 0)        AS total_copies,
       COALESCE(SUM(b.available), 0)    AS available_copies,
       COALESCE(SUM(b.total - b.available), 0) AS out_copies
FROM category AS c
LEFT JOIN book AS b ON b.cate_id = c.cate_id
GROUP BY c.cate_id, c.name
ORDER BY c.cate_id;

-- 2.6 热门图书 TOP5：按累计借阅次数排序（LEFT JOIN 时 0 次的也会出现）
--     【应用对应】app.stats() 的 hot（应用用 INNER JOIN，只列有借阅记录的书）
SELECT b.book_id, b.title, COUNT(r.borrow_id) AS borrow_count
FROM book AS b
LEFT JOIN borrow AS r ON r.book_id = b.book_id
GROUP BY b.book_id, b.title
ORDER BY borrow_count DESC, b.book_id
LIMIT 5;

-- 2.7 逾期未还清单：在借且已过应还日期
SELECT r.borrow_id, u.username, u.real_name, b.title, r.due_at,
       DATEDIFF(NOW(), r.due_at) AS overdue_days
FROM borrow AS r
JOIN users AS u ON u.user_id = r.user_id
JOIN book  AS b ON b.book_id = r.book_id
WHERE r.status = 'borrowed' AND r.due_at < NOW()
ORDER BY r.due_at;

-- 2.8 借书前的资格预检查：资格、上限、是否重复借阅、库存，一条 SQL 看全
--     【应用对应】app.borrow() 事务内的四次查询（这里合并展示）
SET @user_id := 2, @book_id := 2;
SELECT u.user_id, u.real_name, u.can_borrow, u.max_borrow,
       (SELECT COUNT(*) FROM borrow r
         WHERE r.user_id = u.user_id AND r.status = 'borrowed') AS borrowing,
       (SELECT COUNT(*) FROM borrow r
         WHERE r.user_id = u.user_id AND r.book_id = @book_id
           AND r.status = 'borrowed') AS same_book_active
FROM users AS u
WHERE u.user_id = @user_id;
SELECT book_id, title, status, total, available FROM book WHERE book_id = @book_id;

-- 2.9 统计总览：图书种类 / 馆藏册数 / 读者人数 / 在借 / 逾期
--     【应用对应】app.stats() 的 summary
SELECT (SELECT COUNT(*) FROM book)                                    AS book_kinds,
       (SELECT COALESCE(SUM(total), 0) FROM book)                     AS copies,
       (SELECT COUNT(*) FROM users WHERE role = 'reader')             AS readers,
       (SELECT COUNT(*) FROM borrow WHERE status = 'borrowed')        AS borrowing,
       (SELECT COUNT(*) FROM borrow
         WHERE status = 'borrowed' AND due_at < NOW())                AS overdue;

-- 2.10 借阅记录状态分布
--      【应用对应】app.stats() 的 status_count
SELECT status, COUNT(*) AS c FROM borrow GROUP BY status ORDER BY status;

-- 2.11 读者列表 + 当前在借数（相关子查询）
--      【应用对应】app.readers()
SELECT u.user_id, u.username, u.real_name, u.role, u.max_borrow, u.can_borrow,
       (SELECT COUNT(*) FROM borrow r
         WHERE r.user_id = u.user_id AND r.status = 'borrowed') AS borrowing
FROM users AS u
ORDER BY u.user_id;

-- 2.12 读者借阅次数排行（借阅量统计，含已归还）
SELECT u.user_id, u.username, u.real_name,
       COUNT(r.borrow_id) AS borrow_times,
       SUM(r.status = 'borrowed') AS still_out
FROM users AS u
JOIN borrow AS r ON r.user_id = u.user_id
WHERE u.role = 'reader'
GROUP BY u.user_id, u.username, u.real_name
ORDER BY borrow_times DESC, u.user_id;

-- 2.13 语义检索命中后回查业务表：用向量返回的 book_id 取最新馆藏信息，
--      并再次确认“公开 + 在架”，防止索引残留导致越权。
--      【应用对应】app.search()；把 IN 列表换成 Collection 返回的编号。
SELECT b.book_id, b.title, b.author, c.name AS cate_name,
       b.is_public, b.status, b.total, b.available, b.intro
FROM book AS b
LEFT JOIN category AS c ON c.cate_id = b.cate_id
WHERE b.book_id IN (2, 3, 4)
  AND b.is_public = 1
  AND b.status = 'on'
ORDER BY FIELD(b.book_id, 2, 3, 4);

-- 2.14 删除前的借阅历史检查
SELECT COUNT(*) AS history_count FROM borrow WHERE book_id = 5;

-- =====================================================================
-- 三、事务示例
--     应用里由 db.transaction() 包裹（begin → 执行 → commit，异常 rollback），
--     下面是与 app.py 一致的等价 SQL。借书按“先读者、后图书”的顺序加锁，
--     避免并发借书时互相等待造成死锁；还书/续借/丢损只锁借阅记录行。
-- =====================================================================

-- 3.1 借书事务（app.borrow）
SET @user_id := 2, @book_id := 2;
START TRANSACTION;

-- (1) 锁定读者行：同一读者的并发借书在这里串行化
SELECT user_id, real_name, max_borrow, can_borrow
FROM users WHERE user_id = @user_id FOR UPDATE;

-- (2) 校验借阅资格、在借数量是否达到上限
SELECT COUNT(*) AS borrowing
FROM borrow WHERE user_id = @user_id AND status = 'borrowed';

-- (3) 校验没有重复借阅同一本书
SELECT borrow_id
FROM borrow WHERE user_id = @user_id AND book_id = @book_id AND status = 'borrowed';

-- (4) 锁定图书行：同一本书的并发借还在这里串行化
SELECT title, available, status
FROM book WHERE book_id = @book_id FOR UPDATE;

-- (5) 扣库存 + 写借阅记录（应还日期 = 借出时间 + 30 天）
UPDATE book SET available = available - 1 WHERE book_id = @book_id;
INSERT INTO borrow (user_id, book_id, borrow_at, due_at, status, renew_count)
VALUES (@user_id, @book_id, NOW(), DATE_ADD(NOW(), INTERVAL 30 DAY), 'borrowed', 0);

COMMIT;
-- 任一步校验不通过：ROLLBACK;（应用抛 ValueError，由 db.transaction 回滚）

-- 3.2 还书事务（app.return_book）：锁定借阅记录 → 置为已还 → 库存 +1
SET @borrow_id := 1;                       -- 对应图书 book_id=5（《活着》）
START TRANSACTION;
SELECT borrow_id, book_id, status, due_at
FROM borrow WHERE borrow_id = @borrow_id FOR UPDATE;
UPDATE borrow SET status = 'returned', return_at = NOW()
 WHERE borrow_id = @borrow_id AND status = 'borrowed';
UPDATE book SET available = available + 1 WHERE book_id = 5;
COMMIT;

-- 3.3 续借事务（app.renew）：锁定记录 → 校验未逾期且未达上限 → 应还日期顺延 30 天
--     这里用 3.1 刚产生的借阅记录；若沿用 3.2 已归还的 1 号记录，更新会是 0 行。
SET @borrow_id := 4;
START TRANSACTION;
SELECT borrow_id, status, due_at, renew_count
FROM borrow WHERE borrow_id = @borrow_id FOR UPDATE;
UPDATE borrow
   SET due_at = DATE_ADD(due_at, INTERVAL 30 DAY),
       renew_count = renew_count + 1
 WHERE borrow_id = @borrow_id
   AND status = 'borrowed'
   AND due_at >= NOW()
   AND renew_count < 2;
COMMIT;
-- ROW_COUNT() = 0 说明已逾期或已续借 2 次，应回滚并提示

-- 3.4 丢失 / 损坏登记（app.mark_lost）：结清记录但不返还库存
--     这里拿 bob 的逾期记录（borrow_id=2）演示
SET @borrow_id := 2;
START TRANSACTION;
UPDATE borrow SET status = 'lost', return_at = NOW()
 WHERE borrow_id = @borrow_id AND status = 'borrowed';
COMMIT;
-- total 不变、available 不增：该册已不在馆，馆藏总量需要管理员另行核减

-- =====================================================================
-- 四、索引验证（EXPLAIN）
-- =====================================================================

-- 4.1 读者在借记录：命中 idx_borrow_user_status (user_id, status)
EXPLAIN SELECT borrow_id FROM borrow
WHERE user_id = 2 AND status = 'borrowed';

-- 4.2 图书借阅历史 / 热门统计：命中 idx_borrow_book (book_id)
EXPLAIN SELECT borrow_id FROM borrow WHERE book_id = 7;

-- 4.3 类别筛选：命中 idx_book_cate (cate_id)
EXPLAIN SELECT book_id, title FROM book WHERE cate_id = 1;

-- 4.4 书名前缀查询：命中 idx_book_title (title)，type=range
EXPLAIN SELECT book_id, title FROM book WHERE title LIKE '数据库%';

-- 4.5 书名前后通配：索引失效，全表扫描 —— 数据量大时应改前缀匹配或全文索引
EXPLAIN SELECT book_id, title FROM book WHERE title LIKE '%数据库%';

-- 4.6 登录：命中 uk_users_username，且唯一索引保证账号不重复
EXPLAIN SELECT user_id, password FROM users WHERE username = 'alice';

-- =====================================================================
-- 五、一致性核对
-- =====================================================================

-- 5.1 库存不变量：available + 在借/丢损 = total
--     正常时每行 check_result 都应为 OK；出现 MISMATCH 说明扣减/恢复库存出了问题。
--     （丢失、损坏不返还库存，所以要把 lost / damaged 也算进“不在架”）
SELECT b.book_id, b.title, b.total, b.available,
       (SELECT COUNT(*) FROM borrow r
         WHERE r.book_id = b.book_id
           AND r.status IN ('borrowed', 'lost', 'damaged')) AS out_count,
       CASE WHEN b.available + (SELECT COUNT(*) FROM borrow r
                                 WHERE r.book_id = b.book_id
                                   AND r.status IN ('borrowed', 'lost', 'damaged')) = b.total
            THEN 'OK' ELSE 'MISMATCH' END AS check_result
FROM book AS b
ORDER BY b.book_id;

-- 5.2 同一读者对同一本书是否出现多条“在借”记录（正常应为 0 行）
SELECT user_id, book_id, COUNT(*) AS active_count
FROM borrow
WHERE status = 'borrowed'
GROUP BY user_id, book_id
HAVING COUNT(*) > 1;

-- 5.3 借阅记录引用不存在的图书或读者（外键约束下正常应为 0 行）
SELECT r.borrow_id
FROM borrow AS r
LEFT JOIN book  AS b ON b.book_id = r.book_id
LEFT JOIN users AS u ON u.user_id = r.user_id
WHERE b.book_id IS NULL OR u.user_id IS NULL;

-- 5.4 可借量越界（CHECK 约束下正常应为 0 行）
SELECT book_id, title, total, available
FROM book
WHERE available < 0 OR available > total;
