-- 智能图书馆演示数据（纯 SQL 版本，内容与 seed.py 一致）。
--
-- 执行顺序：先执行 schema.sql，再在空的 library 数据库中执行本文件一次。
-- 内容规模：5 个类别、16 本图书（含 1 本内部资料、1 本已下架）、4 个账号、
--           3 条借阅记录（1 条正常在借、1 条逾期在借、1 条已归还）。
-- 示例登录：管理员 admin/admin123；读者 alice/123456、bob/123456、carol/123456。
--
-- password 列是 Werkzeug 生成的 scrypt 哈希（已按上述密码逐个校验通过），不是明文；
-- 应用内新增读者由 generate_password_hash() 生成，格式相同。
-- 本文件只写关系表；图书向量由应用启动时按馆藏创建（SQL 写不了 Collection）。
-- 不要重复执行：这里显式指定了主键，二次执行会与已有数据冲突。

USE library;
SET NAMES utf8mb4;                           -- 手工导入时避免中文乱码
START TRANSACTION;

-- 1. 类别（cate_id 1~5）
INSERT INTO category (cate_id, name) VALUES
(1, '科幻'),
(2, '文学'),
(3, '计算机'),
(4, '教材'),
(5, '历史');

-- 2. 账号：1 管理员 + 3 读者，max_borrow 分别是 10 / 3 / 3 / 2
INSERT INTO users (user_id, username, password, real_name, role, max_borrow, can_borrow, created_at) VALUES
(1, 'admin',
 'scrypt:32768:8:1$HVhNADRPLUexMaKL$d4d3eb7ac33e09144785fa98b6d51884d3521170d2368a6e1a86cfc253149a76f0a31ef6f26c2cacd093157dd9272bc1e8f487ddc5ec0a630da146b61f3eb46e',
 '张馆长', 'admin', 10, 1, NOW()),
(2, 'alice',
 'scrypt:32768:8:1$5T1bAlkO9kihNdjX$e2531d5a080240f832e43d8736f56b30cd428890bcff5b28e0a9d87f2f6b89a1bc7c0fbc6bdd77d4ecba16a1fdd737a0f855bb52a95d43d8c0c74c2af9732e8b',
 '李小明', 'reader', 3, 1, NOW()),
(3, 'bob',
 'scrypt:32768:8:1$SKbfqQhFxfFjhyXD$6f5d73c7cc3c0f089d64bf58f0057999d7ed3d60d9577953bf6e0dcddf28be2a15f60aec512d380b83ebf0c6bee0d96ed2807dddba3c9f3b434bf8b78d1de399',
 '王芳', 'reader', 3, 1, NOW()),
(4, 'carol',
 'scrypt:32768:8:1$BuHBd3Ww1pZF9r0K$ebc8692014d9be7e52ed90fbed7d940d35d936eb71ff816177827311509f6108b2ea9a1d5a13d9b5adade97c7407188d5f16347884ec7d994a1b9675b76f6653',
 '赵磊', 'reader', 2, 1, NOW());

-- 3. 图书：1~14 公开在架；15 仅管理员可见（is_public=0）；16 已下架（status='off'）
--    available 已扣除借阅记录中的在借册数，与下方 borrow 数据对应。
INSERT INTO book
(book_id, title, author, cate_id, subject, intro, is_public, status, total, available, created_at) VALUES
(1, '三体', '刘慈欣', 1, '外星文明 宇宙社会学 硬科幻',
 '人类文明与三体文明长达数百年的宇宙博弈，涉及黑暗森林法则与文明存续。',
 1, 'on', 3, 3, NOW()),
(2, '神经漫游者', '威廉·吉布森', 1, '赛博朋克 人工智能 未来社会',
 '网络空间时代的开山之作，讲述黑客在人工智能主导的未来社会中的冒险。',
 1, 'on', 2, 2, NOW()),
(3, '仿生人会梦见电子羊吗', '菲利普·迪克', 1, '人工智能 人造生命 伦理',
 '探讨人与仿生人的界限，追问在人工智能高度发达的未来社会何为人类。',
 1, 'on', 2, 2, NOW()),
(4, '银河帝国：基地', '阿西莫夫', 1, '心理史学 帝国兴衰 宏大叙事',
 '用数学预测文明走向，讲述银河帝国崩塌后的重建之路。',
 1, 'on', 2, 2, NOW()),
(5, '活着', '余华', 2, '苦难 生命 中国当代',
 '一个农民在时代变迁中的苦难与坚韧，讲述人如何承受生命之重。',
 1, 'on', 3, 2, NOW()),
(6, '百年孤独', '马尔克斯', 2, '魔幻现实主义 家族史 拉美',
 '布恩迪亚家族七代人的传奇，魔幻现实主义代表作。',
 1, 'on', 2, 2, NOW()),
(7, '数据库系统概念', '西尔伯沙茨', 4, '关系模型 SQL 事务 索引',
 '数据库课程经典教材，讲解关系模型、SQL、事务与索引的设计原理。',
 1, 'on', 4, 3, NOW()),
(8, '算法导论', '科尔曼', 4, '算法 数据结构 复杂度',
 '系统讲解算法设计与分析方法，覆盖排序、图论、动态规划等内容。',
 1, 'on', 4, 4, NOW()),
(9, '操作系统概念', '西尔伯沙茨', 4, '进程 内存 文件系统',
 '操作系统原理教材，讲解进程调度、内存管理、文件系统与并发控制。',
 1, 'on', 3, 3, NOW()),
(10, '深入理解计算机系统', '布赖恩特', 3, '汇编 缓存 链接 系统',
 '从程序员视角讲解计算机系统的底层运作，涵盖汇编、缓存与链接。',
 1, 'on', 2, 2, NOW()),
(11, 'Python 编程从入门到实践', '埃里克·马瑟斯', 3, 'Python 入门 项目实战',
 '面向零基础的 Python 教程，配合小项目讲解语法与常用库。',
 1, 'on', 3, 3, NOW()),
(12, 'Flask Web 开发', '米格尔·格林伯格', 3, 'Web 框架 Python 后端',
 '讲解用 Flask 构建 Web 应用的完整流程，包括模板、表单与数据库。',
 1, 'on', 2, 2, NOW()),
(13, '万历十五年', '黄仁宇', 5, '明代 官僚制度 大历史观',
 '以 1587 年为切口，剖析明代政治制度与人物命运。',
 1, 'on', 2, 2, NOW()),
(14, '枪炮、病菌与钢铁', '贾雷德·戴蒙德', 5, '文明起源 地理 人类史',
 '从地理与生态角度解释不同大陆文明发展速度的差异。',
 1, 'on', 2, 2, NOW()),
(15, '馆藏内部修复手册', '本馆编', 4, '古籍修复 内部资料',
 '内部使用的图书修复与保管规范，不对读者开放检索。',
 0, 'on', 1, 1, NOW()),
(16, '计算机导论（旧版）', '本馆编', 4, '计算机基础 旧版教材 已停用',
 '内容已被新版取代，保留馆藏记录不再出借。',
 1, 'off', 2, 2, NOW());

-- 4. 借阅记录：3 条覆盖“正常在借 / 逾期在借 / 已归还”三种展示状态
--    1) alice 借《活着》，10 天前借出，20 天后到期      —— 正常在借
--    2) bob   借《数据库系统概念》，40 天前借出，已逾期 —— 逾期在借
--    3) alice 借《三体》，60 天前借出，5 天前归还       —— 已归还
INSERT INTO borrow
(borrow_id, user_id, book_id, borrow_at, due_at, return_at, status, renew_count) VALUES
(1, 2, 5, DATE_SUB(NOW(), INTERVAL 10 DAY), DATE_ADD(NOW(), INTERVAL 20 DAY), NULL, 'borrowed', 0),
(2, 3, 7, DATE_SUB(NOW(), INTERVAL 40 DAY), DATE_SUB(NOW(), INTERVAL 10 DAY), NULL, 'borrowed', 0),
(3, 2, 1, DATE_SUB(NOW(), INTERVAL 60 DAY), DATE_SUB(NOW(), INTERVAL 30 DAY),
    DATE_SUB(NOW(), INTERVAL 5 DAY), 'returned', 0);

COMMIT;

-- 5. 初始化自检：库存不变量应为 available + 在借/丢损 = total，下面应返回 0 行
SELECT b.book_id, b.title, b.total, b.available,
       (SELECT COUNT(*) FROM borrow r
         WHERE r.book_id = b.book_id AND r.status IN ('borrowed', 'lost', 'damaged')) AS out_count
FROM book b
WHERE b.available + (SELECT COUNT(*) FROM borrow r
                      WHERE r.book_id = b.book_id
                        AND r.status IN ('borrowed', 'lost', 'damaged')) <> b.total;
