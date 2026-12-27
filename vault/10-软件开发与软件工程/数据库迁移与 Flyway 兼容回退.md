---
title: 数据库迁移与 Flyway 兼容回退
type: 机制与原理
domain: 软件开发与软件工程
status: 维护中
tags:
  - Flyway
  - MySQL
  - 数据库迁移
---

# 数据库迁移与 Flyway 兼容回退

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

黑马点评（HMDP）的 MySQL 数据库里已有商铺和分类数据。下一版应用需要新增字段，Flyway 可以按版本把数据库推进一步。发布后如果要切回上一版应用，数据库仍处于新结构，原 SQL 能否读写需要单独验证。下面从初始化和迁移历史开始，再用临时表看改名为什么会让旧查询失败。

## 二、核心知识速览

| 对象或动作 | 要核对的证据 |
|---|---|
| 初始化导入 | 目标为空且获准，脚本对象、清理语句和样本数据已核 |
| 基线 | 已有结构认可到哪个版本，后续哪些迁移待执行 |
| Flyway 历史 | 版本、脚本、校验和、时间、成功状态与当前实际结构 |
| 应用回退 | 上一版程序的真实读写和校验能否兼容当前数据 |
| 数据恢复 | 这是结构修正、数据补偿，还是隔离恢复及时间点恢复 |

## 三、用初始化脚本和 Flyway 描述结构演进

### 1. 已有结构怎样建立基线

初始化 SQL 用于建立基础表及示例数据，Flyway 的版本化脚本负责后续增量。HMDP 首次部署时，先在隔离的空实验库核 `hmdp.sql` 的 DROP 范围并导入，得到 10 张基础表、14 条商铺和 10 条分类。导入与增量都要先确认实例、库名、账号及备份恢复条件。

Flyway 的 baseline 告诉迁移工具“认可现有数据库已处于这条起点”。它写基线记录，跳过该版本及更低的版本化迁移。原实验将基线版本设置为 0。对于非空且尚无历史表的既有目标，`baselineOnMigrate` 可在迁移前自动写入基线，开启前先对照结构、版本和目标实例。该设置会减少误指向其他非空库时的默认保护，须按本次交付范围使用。完成后原记录为基线加 V1 至 V19，共 20 条成功记录；基线行可无脚本校验和。

### 2. MySQL 8.4 导入修正和兼容告警

原初始化 SQL 有两处 `DEFAULT '0000-00-00 00:00:00'`。原记录指出该默认值在 MySQL 8.4 的相应 SQL 模式下可能不被接受，并记录了两处兼容调整。原实验保留原件，用单独的 `hmdp-mysql84.sql` 修正对应默认值后重新完成初始化。现场先核有效 sql_mode 和列定义，按数据语义选择支持的默认值，避免全局放宽检查。正式导入前先用独立实例验证，不在真实库尝试原 DROP 行。

原 Flyway 6.4.4 对 MySQL 8.4 给出数据库版本超出已测试范围的告警，当次迁移成功。成功日志只覆盖当次迁移和使用场景。版本升级须在对应数据库版本验证初始化、增量、验证与旧应用回退。另一次恢复实验将备份导入同一 MySQL 实例中另建的 `hmdp_restore_test`，并核对数据，见 [逻辑备份与隔离恢复](../07-数据库技术/MySQL/逻辑备份与隔离恢复.md)。

## 四、把 JAR 中的迁移文件和历史记录对上

### 1. 查实际制品、目标库与历史字段

**C · 能够查阅**　从获准的实际运行制品列出 JAR 条目，用 `jar tf` 或 `python3 -m zipfile -l` 查看 `BOOT-INF/classes/db/migration`。例如从已核产物目录运行 `python3 -m zipfile -l app.jar | grep 'BOOT-INF/classes/db/migration/'`，读版本和文件说明。无匹配时先确认 JAR 可读，再核资源是否被打包和是否改用了其他 locations。制品条目只说明可用脚本，执行历史仍要去目标库查看。原项目实际验证 V1 到 V19，V20 是后续兼容讨论的假设。外部迁移位置可能覆盖默认位置，应核运行配置。

原在 MySQL 容器内用 TCP 回环连接实例。先从获准的 Compose context、绝对文件和项目锁定对应容器，再使用已核准的只读账号。命令形式为 `mysql --protocol=tcp -h 127.0.0.1 -u "$approved_user" -p -D hmdp`。127.0.0.1 指客户端所在容器的回环，`-p` 提示输入密码，`-D` 选默认库。若见 1045，先核实际实例、账号与来源。登录后以 `SELECT DATABASE()` 和批准的实例标识核对目标。以下查询针对已验证的目标库及历史表，采用只读权限。

~~~sql
SELECT installed_rank, version, description, checksum,
       installed_on, execution_time, success
FROM flyway_schema_history
ORDER BY installed_rank;
~~~

| 字段 | 要读出的信息 |
|---|---|
| installed_rank | 安装顺序 |
| version | 迁移版本，基线另有标记 |
| description | 迁移描述 |
| checksum | Flyway 记录的脚本校验值，可能为负；基线可能为 NULL |
| installed_on | 安装时间 |
| execution_time | 执行用时，历史表通常以毫秒记录 |
| success | 历史记录的执行结果，需结合结构和应用复验 |

原日志记录 `Successfully validated 20 migrations`、hmdp 当前版本 19、`No migration necessary.`，商铺仍 14 条。正式验收还需核字段、索引和业务结果。

### 2. 已执行的版本脚本为何保留

Flyway 通过元数据和校验和发现本地脚本与已应用记录的差异。若在发布后改写已跑过的 V19，不同实例可能拥有同一版本号却有不同结构。一般保留已执行文件，新增更高版本的修正迁移，先比较真实结构、历史和产物。`Migration checksum mismatch` 是原教学分支，未在原实验注入。`repair` 可调整历史元数据，实际表结构仍需审计和修复；审批前核各环境应用结果，并保存历史与当前状态。

## 五、让旧应用和新数据库共同可用

### 1. 扩展、迁移、收缩依次验证

假设旧版本读取 `nickname`，新版想用 `display_name`。如果上线时直接把列改名，旧版回退后仍查原列。先新增字段让两版结构兼容，再回填历史数据、决定双写及并发冲突处理，验证旧读、新读和两边写入。观察并对账后切读路径，所有旧版及回退窗口均结束且获批后再删旧字段。还要验证旧版本的 Flyway 对较新历史和校验配置的真实行为。

| 结构变化 | 需考虑的兼容检查 |
|---|---|
| 新增可空字段 | 旧版本写入可否继续，列映射是否依赖固定结构 |
| 新增有合理默认值字段 | 旧写入省略该列时的语义，回填及索引影响 |
| 新增独立业务表 | 对既有读写的影响及迁移资源 |
| 新增普通索引 | 资源占用、构建时锁和执行计划 |
| 新增无默认值 NOT NULL 字段 | 旧 INSERT 是否遗漏该列 |
| 新增唯一约束 | 原有重复数据及并发写入冲突 |
| 修改字段类型 | 转换、截断、范围和旧程序类型 |
| 重命名或删除旧字段 | 旧读写是否仍按旧列名执行 |
| 删除旧业务表 | 旧程序和数据保留需求是否已解除 |

### 2. 同一实验会话观察改名和兼容增加

仅在批准的隔离 MySQL 8.4 测试实例中，使用新的专用会话、独立测试库和唯一临时表名。确认无待提交事务，无同名常规业务表。每阶段单独执行，结果不符时停下核查。原实测使用以下结构，返回 `1 | test-user`。

~~~sql
CREATE TEMPORARY TABLE m4_schema_test (
    id INT PRIMARY KEY,
    nickname VARCHAR(50)
);
INSERT INTO m4_schema_test (id, nickname) VALUES (1, 'test-user');
SELECT id, nickname FROM m4_schema_test;
~~~

接着将同一临时表的列改为 `display_name`。这一步已验证成功后单独执行旧查询 `SELECT id, nickname FROM m4_schema_test;`，原记录报 `ERROR 1054 (42S22): Unknown column 'nickname' in 'field list'`。数据库还可能通过连接与 `SELECT 1` 探测，旧 SQL 却失败。

~~~sql
ALTER TABLE m4_schema_test RENAME COLUMN nickname TO display_name;
~~~

原实验反向将列名改回 nickname，旧查询恢复，再做兼容增加及一次回填。

~~~sql
ALTER TABLE m4_schema_test RENAME COLUMN display_name TO nickname;
SELECT id, nickname FROM m4_schema_test;
ALTER TABLE m4_schema_test ADD COLUMN display_name VARCHAR(50);
UPDATE m4_schema_test SET display_name = nickname;
SELECT id, nickname, display_name FROM m4_schema_test;
~~~

结果为 `1 | test-user | test-user`。这是一次复制数据的验证。正常结束时在同一会话用 `DROP TEMPORARY TABLE m4_schema_test` 清理专用表。原实验另对实际业务表及迁移历史分别抽查记录数 14 和 20。未执行假设的 V20、真实业务表 DDL、持续双写或应用切换。

## 六、依据结构和有效写入选择回退范围

**B · 必须理解**　DDL 改结构，如 ALTER TABLE，MySQL 多类 DDL 会隐式提交。DML 改数据，如 UPDATE，事务表仍在未提交事务时可以回滚。DQL 查询数据，如 SELECT。`CREATE/DROP TEMPORARY TABLE` 自身无法由事务回滚，通常不触发隐式提交，`ALTER TABLE` 在临时表上也会隐式提交。本实验未演练显式事务回滚。

| 现场情况 | 回退前核查及方案 |
|---|---|
| 数据库未变更 | 核依赖、配置和旧制品，再按流程回退应用 |
| 新结构兼容旧应用 | 先在预演中核真实旧读写、迁移校验、鉴权和关键查询 |
| 新结构不兼容 | 评估兼容修正后再回退，或前向修复应用 |
| 结构异常但数据未丢失 | 对照结构和现有数据，优先可验证的反向或兼容 DDL |
| 部分字段或记录误删 | 从独立副本提取所需数据并审查补偿操作 |
| 数据大范围丢失或损坏 | 隔离恢复基线并核日志链和时点 |
| 发布后已有合法写入 | 选择保护现状、提取、合并并对账的方案，不直接用旧库覆盖 |

变更前保全当前数据和回放材料，核影响范围与维护窗口，再由 DBA、研发与业务确认。恢复后验结构、版本、关联、接口和对账。时间点、RPO 与 RTO 的取证见 [Binlog 与时间点恢复](../07-数据库技术/MySQL/Binlog%20与时间点恢复.md)。

## 七、复习与资料依据

1. 基线记录与 V1 脚本有何区别？基线承认已有结构，版本化迁移实际执行变更。见第三章。
2. 为什么表、端口和连接都正常，旧程序仍不能用？旧查询需要的列已改名。见第五章。
3. 数据库已出现新交易，回退应用时如何保护它们？保存现状，核旧应用兼容性及恢复对账方案。见第六章。

依据是 HMDP 首次部署中的数据库初始化及 Flyway 迁移，以及容器化交付中的版本回退记录。 [Flyway 历史表](https://documentation.red-gate.com/flyway/flyway-concepts/migrations/flyway-schema-history-table) · [Flyway 基线设置](https://documentation.red-gate.com/flyway/reference/configuration/flyway-namespace/flyway-baseline-on-migrate-setting) · [MySQL 8.4 隐式提交](https://dev.mysql.com/doc/refman/8.4/en/implicit-commit.html)
