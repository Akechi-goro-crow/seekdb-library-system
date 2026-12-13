# 智能图书馆管理系统（基于 SeekDB）

按组内《阶段性实验报告》实现的综合应用：**业务数据全部走 SeekDB 的 SQL（关系表 + 事务），
智能找书走 SeekDB 的向量检索**，两者用 `book_id` 关联。

## 一、怎么跑起来

```powershell
cd <解压目录>
venv\Scripts\python.exe app.py
# 浏览器打开 http://127.0.0.1:5000
```

首次启动会自动建库、建表、灌入测试数据并建向量索引（约 20 秒，要加载中文向量模型）。

账号：

| 角色 | 账号 | 密码 | 借阅上限 |
|---|---|---|---|
| 管理员 | admin | admin123 | — |
| 读者 | alice | 123456 | 3 |
| 读者 | bob | 123456 | 3 |
| 读者 | carol | 123456 | 2 |

端到端自测（会重建数据库）：

```powershell
venv\Scripts\python.exe smoke_test.py
```

## 二、目录

```
library\
├── app.py            Flask 路由、权限装饰器、借还续借业务逻辑
├── db.py             SeekDB SQL 访问层：连接、查询、事务、建库建表
├── indexer.py        向量层：图书文本入库、增删改同步、语义检索
├── seed.py           初始化类别/图书/账号/示例借阅（应用启动时用）
├── seed.sql          纯 SQL 版演示数据（内容与 seed.py 一致）
├── schema.sql        四张业务表 + 约束 + 索引
├── queries.sql       关键业务 SQL：增删改、查询、事务、索引验证
├── smoke_test.py     50 项端到端测试
├── database_design.md   数据库设计文档（需求/ER/关系模式/表/约束/索引）
├── 系统功能说明.md      业务流程、权限划分、异常处理、智能功能
├── templates\        Jinja2 页面（9 个页面 + 基模板）
└── static\style.css
```

## 三、数据库设计

四张表：`users`、`category`、`book`、`borrow`。

- **主键**：各表 `*_id` 自增主键
- **外键**：`book.cate_id → category.cate_id`；`borrow.user_id → users.user_id`；`borrow.book_id → book.book_id`
- **约束**：
  - `users.username` 唯一（登录账号不重复）
  - `CHECK (role IN ('admin','reader'))`、`CHECK (max_borrow BETWEEN 1 AND 10)`
  - `CHECK (available >= 0 AND available <= total)` —— 可借量永远落在 0～馆藏量之间
  - `CHECK (status IN ('borrowed','returned','lost','damaged'))`、`CHECK (renew_count BETWEEN 0 AND 2)`
- **索引**：
  - `idx_borrow_user_status (user_id, status)` —— 查"某人当前在借"和统计借阅上限时用
  - `idx_borrow_book` —— 某书借阅历史、热门统计、删除前历史检查
  - `idx_book_cate`、`idx_book_title`、`idx_book_status` —— 类别筛选、书名筛选、在架过滤
  - `uk_users_username`、`uk_category_name` —— 唯一索引
  - 共 7 个（2 个唯一 + 5 个普通）

**必须用事务的场景：借书、还书、续借**

借书在一个事务里依次做：锁定读者（`FOR UPDATE`）→ 校验资格和上限 → 查重复借阅 →
锁定图书行并校验库存 → 扣减 `available` → 插入 `borrow` 记录。任一步失败整体回滚，
不会出现"扣了库存却没有借阅记录"。

## 四、功能和任务书要求的对应

| 任务书要求 | 实现位置 |
|---|---|
| 至少 3 张有实际关联的表 | 4 张表，含 3 个外键 |
| 增删改查 | 图书增删改查、读者新增、借阅记录增查 |
| 多表 JOIN | 馆藏列表 `book JOIN category`；借阅台账 `borrow JOIN book JOIN users` |
| 聚合统计 | 统计页：分类藏书、热门图书 TOP5、逾期数、状态分布 |
| 索引设计 | `idx_borrow_user_status` 等 7 个（2 个唯一 + 5 个普通） |
| 事务与一致性 | 借书/还书/续借全部包在事务里 |
| 两类角色 + 权限 | 管理员 / 读者；图书录入修改、下架上架、借书还书续借、读者管理、统计页仅管理员，读者只读公开馆藏和自己的借阅记录 |
| 异常处理 | 见下 |
| 智能功能关联业务数据 | 语义检索命中的 `book_id` 回查业务表，带出类别和实时可借量 |
| 检索遵守权限 | 读者检索时 `where={"is_public":1,"status":1}` 在**检索阶段**过滤，命中后回查业务表再确认 `is_public=1 AND status='on'` |
| 检索数据同步 | 图书增/改/下架/上架调用 `upsert_book`，删除调用 `delete_book` |

已实现的异常拦截（测试全部覆盖）：

未登录跳转、越权 403、读者调用借还续借接口、重复借阅、超过借阅上限、借阅资格冻结、
库存不足、出借已下架图书、重复归还、逾期不能续借、续借次数上限、删除有借阅历史的图书、
馆藏量小于在借数量、馆藏量非整数或为负、账号重复。

## 五、和阶段性报告的两处出入（建议改报告，或告诉我改代码）

1. **运行环境**：报告写的是 WSL2（Ubuntu 24.04）+ Python 3.12。实测 Windows 原生 +
   Python 3.11 完全可用（补装 `pylibseekdb` 即可跑嵌入式），所以当前实现是 Windows 原生。
   如果坚持写 WSL2，代码本身不用改，装个 Ubuntu 把目录拷过去就能跑。
2. **Python 版本**：报告写 3.12，实际环境是 3.11.9。影响不大，改报告里一个数字即可。

## 六、还没做的

- 阶段二实验 3 的实验记录（中文语义查询，代码逻辑已在 `indexer.py` 里，缺一份独立的过程记录）
- 最终实验报告（ER 图、测试用例表、录屏讲解）
- 图书封面上传（报告里没要求，可不做）
