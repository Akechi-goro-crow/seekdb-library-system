-- 数智系统综合应用实验 · 智能图书馆管理系统
-- 建表脚本：4 张业务表 + 主键 / 外键 / 检查约束 + 索引。
--
-- 使用说明：
--   1) 应用启动时 db.init_schema() 会重复执行本文件，所以全部语句必须是
--      “不存在才创建”的幂等形式，不能出现可执行的 DROP / TRUNCATE
--      （重建用的 DROP 只以注释形式留在文件末尾）。
--   2) 表结构变更请直接改本文件，并在 db._migrate() 里补一条老库 ALTER，
--      不要靠删库重建。
--   3) 字符集统一 utf8mb4，避免中文书名、简介写进去变问号。
--
-- 业务表全部使用 SeekDB 的 SQL 能力（MySQL 协议兼容）。

CREATE DATABASE IF NOT EXISTS library
    DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
USE library;

-- 1. 用户表
CREATE TABLE IF NOT EXISTS users (
    user_id      INT PRIMARY KEY AUTO_INCREMENT,
    username     VARCHAR(50)  NOT NULL,
    password     VARCHAR(200) NOT NULL,
    real_name    VARCHAR(50)  NOT NULL,
    role         VARCHAR(10)  NOT NULL DEFAULT 'reader',
    max_borrow   INT          NOT NULL DEFAULT 3,
    can_borrow   TINYINT      NOT NULL DEFAULT 1,
    created_at   DATETIME     NOT NULL,
    CONSTRAINT uk_users_username UNIQUE (username),
    CONSTRAINT ck_users_role CHECK (role IN ('admin', 'reader')),
    CONSTRAINT ck_users_max CHECK (max_borrow BETWEEN 1 AND 10)
);

-- 2. 图书类别表
CREATE TABLE IF NOT EXISTS category (
    cate_id  INT PRIMARY KEY AUTO_INCREMENT,
    name     VARCHAR(50) NOT NULL,
    CONSTRAINT uk_category_name UNIQUE (name)
);

-- 3. 图书表
CREATE TABLE IF NOT EXISTS book (
    book_id    INT PRIMARY KEY AUTO_INCREMENT,
    title      VARCHAR(200) NOT NULL,
    author     VARCHAR(100),
    cate_id    INT,
    subject    VARCHAR(200),          -- 主题，供语义检索
    intro      VARCHAR(1000),         -- 简介，供语义检索
    is_public  TINYINT NOT NULL DEFAULT 1,   -- 1 公开  0 仅管理员可见
    status     VARCHAR(10) NOT NULL DEFAULT 'on',  -- on 在架可借  off 已下架（保留借阅历史）
    total      INT NOT NULL DEFAULT 1,       -- 馆藏量
    available  INT NOT NULL DEFAULT 1,       -- 可借量
    created_at DATETIME NOT NULL,
    CONSTRAINT fk_book_cate FOREIGN KEY (cate_id) REFERENCES category (cate_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_book_available CHECK (available >= 0 AND available <= total),
    CONSTRAINT ck_book_total CHECK (total >= 0),
    CONSTRAINT ck_book_status CHECK (status IN ('on', 'off')),
    INDEX idx_book_cate (cate_id),
    INDEX idx_book_title (title),
    INDEX idx_book_status (status)
);

-- 4. 借阅记录表
CREATE TABLE IF NOT EXISTS borrow (
    borrow_id   INT PRIMARY KEY AUTO_INCREMENT,
    user_id     INT NOT NULL,
    book_id     INT NOT NULL,
    borrow_at   DATETIME NOT NULL,
    due_at      DATETIME NOT NULL,
    return_at   DATETIME,
    status      VARCHAR(12) NOT NULL DEFAULT 'borrowed',
    renew_count INT NOT NULL DEFAULT 0,
    CONSTRAINT fk_borrow_user FOREIGN KEY (user_id) REFERENCES users (user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_borrow_book FOREIGN KEY (book_id) REFERENCES book (book_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT ck_borrow_status CHECK (status IN ('borrowed', 'returned', 'lost', 'damaged')),
    CONSTRAINT ck_borrow_renew CHECK (renew_count BETWEEN 0 AND 2),
    INDEX idx_borrow_user_status (user_id, status),
    INDEX idx_borrow_book (book_id)
);

-- 索引说明（与 database_design.md“索引设计”一节对应）：
--   uk_users_username / uk_category_name  唯一索引，兼做登录、类别重名校验
--   idx_book_cate                          按类别筛选馆藏（books?cate=）
--   idx_book_title                         等值 / 前缀匹配；前后通配的 LIKE '%x%' 用不上
--   idx_book_status                        读者端只看在架（status='on'）
--   idx_borrow_user_status                 查某读者在借记录、统计是否达到借阅上限
--   idx_borrow_book                        按图书查借阅历史、热门图书统计、删除保护
--
-- 逾期统计（status='borrowed' AND due_at < NOW()）目前走全表扫描；数据量上万后
-- 可补 INDEX idx_borrow_status_due (status, due_at)。

-- 需要彻底重建时，取消下面几行注释后手动执行（会丢数据，切勿放进应用启动流程）。
-- DROP TABLE IF EXISTS borrow;
-- DROP TABLE IF EXISTS book;
-- DROP TABLE IF EXISTS category;
-- DROP TABLE IF EXISTS users;