---
type: 代码与脚本
domain: 自动化运维与 DevOps
tags:
  - Linux
  - 巡检
  - 业务校验
---

# Linux 自动巡检与业务校验

[知识库首页](../00-知识库导航/知识库首页.md) · [知识掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

值班时点开店铺分类，网页能出来，分类数据也能加载。要让服务器定时做同样的检查，先得告诉它哪些结果算通过。如果只记下 Java 进程还在，数据库不可用时可能仍报正常。如果只看 HTTP 200，接口在正文里写了业务失败也会漏掉。

原实验以 Ubuntu 上的黑马点评 HMDP 为对象。初版 `check_server.sh` 检查 Java、分类 HTTP 响应和磁盘。后来 `check_server_v2.sh` 保留代理分类入口，并增加端口、网络、依赖协议与分类数据校验。先沿一次分类请求确定每层正常的样子，再看脚本怎样分别记录失败。脚本参数、引号和退出码可回查 [Shell 脚本与错误处理](../09-编程语言与脚本/Shell%20脚本与错误处理.md)。

## 二、核心知识速览

- **A · 必须熟记**　独立检查要继续执行，最后用统一退出码报告结果。写清哪一项失败，保留必要但经脱敏的证据。
- **B · 必须理解**　服务、端口、网络、依赖协议、HTTP 和业务字段各有通过标准。curl 退出、HTTP 状态和 JSON 业务结果应分别检查。
- **C · 能够查阅**　按目标服务查 Unit、监听、HTTP 路径及数据库身份。对选择出的文件系统，先校验读数再比较阈值。
- **D · 了解即可**　调度、日志和告警将单机脚本变成持续任务。完整远程监控、自愈和恢复目标要另行验证。

## 三、从分类请求定义巡检对象和预期

### 1. 区分 Nginx 入口、Java 上游和 Docker 中间件

实验架构中，浏览器先请求 Nginx 的 80 端口。前端首页可以直接由 Nginx 返回。获取分类需要请求 `/api/shop-type/list`。代理去掉 `/api/`，由监听 `127.0.0.1:8084` 的 Spring Boot 应用处理 `/shop-type/list`。

Java 由 `hmdp.service` 管理，以 `hmdp-svc` 运行。应用从 `/etc/hmdp/hmdp.env` 等位置加载配置。原环境使用 `hmdp-lab-*` 中间件容器，Java 访问的 MySQL 和 Redis 端口分别发布到宿主机 `127.0.0.1:3306` 与 `127.0.0.1:6380`，Redis 容器内端口为 6379。另一套 `hmdp-docker-lab-*` 是独立交付实验，具有各自的容器、网络和卷。查询前应核实际 Engine、项目文件、项目名和容器身份，尤其是在管理员与普通任务用户可能使用不同 Engine 时。 [Linux 应用部署与交付验收](../11-系统运维与企业%20IT/Linux%20应用部署与交付验收.md)

### 2. 服务、监听、协议和业务数据的正常条件

| 检查点 | 原实验的正常标准或示例 |
|---|---|
| 主机资源 | 根文件系统使用率低于约定阈值。主机 CPU、内存、网络也可通过 `top`、`free`、`ip` 查看，原初版脚本只自动检查了磁盘 |
| 进程及服务 | `systemctl is-active` 逐个核 Nginx 与 Java，部署验收还单独核 Docker。必要时从 `status` 或 `ps` 对照 PID |
| 端口 | `ss` 显示 Nginx 80 和 Java 8084 有符合设计的监听；部署验收同时核 3306 与 6380 的入口 |
| 网络 | `ip addr` 核 Docker 网桥 IPv4，`ip route get` 核发往实际容器 IP 的接口和源地址 |
| 依赖 | MySQL 认证后能执行 SQL，关键表可查询；Redis 认证后回复 `PONG` |
| HTTP | 开首页、分类直连和 Nginx 代理分别得到约定状态 |
| 业务 | 分类 API 返回预期的非空数据，浏览器按真实入口与身份显示分类、图片和列表 |

以原环境为例，在获准的 Ubuntu 主机用 `systemctl is-active nginx` 和 `systemctl is-active hmdp` **分别**核活动状态。检测多个名字时，单一退出码无法证明每个服务都是 active，需检查逐项状态。用 `systemctl status hmdp --no-pager` 查看主进程、启动状态和近期日志。`--no-pager` 直接输出。批量脚本可调用带 `--quiet` 的单服务 `is-active`，以其退出码取代状态文字。

~~~bash
ss -Hlnt 'sport = :80'
ss -Hlnt 'sport = :8084'
~~~

`-H` 去表头，`-l` 只列监听，`-n` 显示数字地址与端口，`-t` 检查 TCP。零退出而无匹配行代表本次没看到监听，命令报错则应记采集失败。原脚本主要检查是否有监听。若要确认是预期进程，使用 `sudo ss -lntp 'sport = :8084'` 核对应地址、持有者和服务 PID。Docker 发布端口可能通过网络转发实现，宿主机是否出现用户态监听行受配置影响，应结合目标实际连通和容器端的监听来判断。

使用正确项目的 `docker compose ps` 时，`Up` 表示容器处于运行状态。若配置了 Healthcheck（容器健康探针），还要看健康结果，原部署将 MySQL、Redis 的 `Up (healthy)` 作为容器层参考。对数据库进一步执行鉴权和只读查询，再核 Java 的实际业务请求。容器可用与应用使用的身份、库或数据正确是两次验证。

### 3. 首页、直连、代理与登录规则

下面三条是原部署验收的只读请求，适用本机 80 默认站点确为 HMDP、Java 上游为同机 8084 的情况。存在按域名匹配、HTTPS 或不同网络环境时，以实际获准目标和配置代入。

~~~bash
curl -sS -o /dev/null -w 'Frontend=%{http_code}\n' http://127.0.0.1/
curl -sS -o /dev/null -w 'Backend=%{http_code}\n' http://127.0.0.1:8084/shop-type/list
curl -sS -o /dev/null -w 'Proxy=%{http_code}\n' http://127.0.0.1/api/shop-type/list
~~~

`-sS` 隐去常规进度而保留错误，`-o /dev/null` 丢弃正文，`-w` 以指定格式输出状态。原记录列出的正常参考是 Frontend、Backend、Proxy 都为 200。展开业务证据可用 `curl -i http://127.0.0.1:8084/shop-type/list` 看头和正文，对代理也同样核分类数据，再进 Windows 浏览器操作首页、分类和列表。

原记录曾在未登录访问 `/blog/7` 时直连和代理均收到 401，后端 `LoginInterceptor`（登录检查）解释了返回值。401 先核身份认证，403 核对访问规则与授权。404 要结合实际资源与路径。例如原前端曾出现可选 Source Map（调试映射）文件 404 和 Vue 开发模式提示，当时应按实际业务操作确认影响。500 查处理端异常，502 或 504 查代理记录的上游接入或响应阶段。检查标准要随路径和身份一起维护。

## 四、初版 check_server.sh 如何报告失败

初版从 `failed=0` 开始。先用 `systemctl is-active --quiet hmdp` 检查目标服务，再访问 Nginx 的分类接口，最后读根文件系统使用率。失败项输出对应错误并设 `failed=1`，剩下的独立检查继续执行。`exit "$failed"` 让上层在该脚本的约定下拿到 0（各检查通过）或 1（至少一项异常）。

原 HTTP 命令使用 `curl -sS --max-time 5 -o /dev/null -w 'HTTP: %{http_code}\n' http://127.0.0.1/api/shop-type/list`，把单次等待限制在 5 秒。相比三.3，它适合周期任务。状态 `000` 是 curl 未取得有效 HTTP 状态时的显示值。原正常环境三项通过、脚本退出 0。将测试 URL 改到未监听的 18085 后，原记录 curl 退出 7，脚本仍能汇总并退出 1。

根目录检查按原代码使用 `df -P / | awk 'NR==2 {gsub("%","",$5); print $5}'`。其中 `df -P /` 取根目录所属文件系统的 POSIX 格式输出，第二行第五列是使用比例，`gsub` 去掉百分号。例如 `15` 表示使用率 15%，与 `DISK_THRESHOLD=80` 比较。用于脚本时必须额外检查 `df` 本身的退出状态及空值，避免 awk 成功覆盖前段失败。下一版还要按实际业务路径选择挂载点。

自动化资料同时记录了三个独立工作对象。巡检脚本用于 Java、HTTP 和磁盘检查；`backup_mysql.sh` 做手工逻辑备份，原隔离恢复验到 21 张表及关键数据；`hmdp-mysql-backup.sh` 交由 root 定时，日志由轮转配置管理。将自动备份和巡检分开，方便界定各自的身份、周期、退出码与恢复目标。

## 五、V2 分别校验依赖、HTTP 与业务正文

### 1. MySQL 验证认证与关键业务表

在已确认的原实验主机和项目中，用获准的只读数据库身份连本机发布端口。原凭据文件在巡检账户的 `$HOME/.config/hmdp-monitor/mysql.cnf`。部署时应核文件仅授权账户可读、实际使用的选项文件和客户端配置优先级。不要将口令放进命令行、命令跟踪或检查日志。下面的配置文件需要已有正确的客户端配置。相关选项的生效范围可查 [MySQL 连接、认证与初始化](../07-数据库技术/MySQL/连接、认证与初始化.md)。

~~~bash
mysql --defaults-extra-file="$HOME/.config/hmdp-monitor/mysql.cnf" \
    --protocol=TCP --connect-timeout=3 -h 127.0.0.1 -P 3306 -D hmdp -N -B \
    -e 'SELECT 1;'
~~~

`--defaults-extra-file` 放在前面，`--protocol=TCP` 选择传输协议，`-h` 和 `-P` 固定地址与端口，`-D` 选库。`-N` 去列名，`-B` 选批处理格式。`-e` 执行 SQL 后退出。预期输出 `1`。原实验进一步在同一 hmdp 库执行 `SELECT COUNT(*) FROM tb_shop_type;`，分类表返回 10 条。这个数与原数据有关，项目有正常新增时需按业务条件更新验收预期。

`--connect-timeout` 限制连接阶段，若要控制客户端总时长，可在外层按既有调度设计使用 `timeout`。客户端到时退出后，服务端查询是否仍在运行，需要根据现场验证。

### 2. Redis 验证认证和 PONG

原 V2 使用本机 6380 的 Redis，凭据在巡检用户的受保护文件 `$HOME/.config/hmdp-monitor/redis.pass`。下面是只读检查的独立教学片段。开始前固定实际实例和授权账户，确认私密文件归本任务所有、权限受限。此命令使用默认账户的凭据。若实例设置了专用 ACL 用户，应按 Redis CLI 版本加 `--user` 并核对用户授权。

~~~bash
check_redis() {
    local pass_file="$HOME/.config/hmdp-monitor/redis.pass"
    local password output rc
    if [[ ! -f "$pass_file" || ! -r "$pass_file" || ! -s "$pass_file" ]]; then
        printf '%s\n' 'Redis 凭据文件缺失、不可读或为空' >&2
        return 1
    fi
    if ! password=$(cat -- "$pass_file") || [[ -z "$password" ]]; then
        printf '%s\n' 'Redis 凭据读取失败或为空' >&2
        return 1
    fi
    if output=$(REDISCLI_AUTH="$password" timeout 5s \
        redis-cli -h 127.0.0.1 -p 6380 PING 2>&1); then
        if [[ "$output" == PONG ]]; then
            printf '%s\n' 'Redis 协议检查正常'
            return 0
        fi
        printf '%s\n' 'Redis 响应不符合预期' >&2
    else
        rc=$?
        printf 'Redis 命令失败，退出码 %s\n' "$rc" >&2
    fi
    return 1
}
~~~

`-f`、`-r`、`-s` 依次检查文件类型、可读与非空，`-z` 判断读到的变量是否为空。命令替换保存输出，`2>&1` 将诊断也归入这次检查，但本例日志只给脱敏类别。`REDISCLI_AUTH` 只传给该命令树，仍应保护可访问进程环境的权限。巡检任务应关闭会回显凭据的命令跟踪。只有退出成功且得到预期的 `PONG` 才算通过。`NOAUTH`、`WRONGPASS`、拒绝和超时都需要独立处置。主脚本可用 `if ! check_redis; then FAILED=1; fi` 写入失败标志。

### 3. curl 退出码、HTTP 状态和私有响应文件

V2 保存本次响应，再按层判断。以下是可以放在只做单次分类探测的 Bash 进程里的教学示例，预期 `validate_shop_json.py` 已按五.4 审阅并放在实际的检查目录。将示例绝对路径替换为该文件的真实路径。主脚本需要检查多项时，可保留为专用子脚本或在显式子 Shell 中运行，再把失败交给汇总。若改成普通函数，须以 return 和函数自己的文件清理管理作用域。

~~~bash
RESPONSE_FILE=$(mktemp) || exit 1
trap 'rm -f -- "$RESPONSE_FILE"' EXIT
VALIDATOR=/opt/hmdp-monitor/validate_shop_json.py

if status=$(curl -sS --connect-timeout 3 --max-time 10 \
    -o "$RESPONSE_FILE" -w '%{http_code}' \
    http://127.0.0.1/api/shop-type/list); then
    if [[ "$status" != 200 ]]; then
        printf '分类 API 状态 %s\n' "$status" >&2
        exit 1
    fi
else
    curl_status=$?
    printf '传输失败，curl=%s，HTTP=%s\n' "$curl_status" "$status" >&2
    exit 1
fi
python3 "$VALIDATOR" < "$RESPONSE_FILE"
~~~

`mktemp` 为本次检查独立创建私有文件，`trap` 在脚本退出时清理。此时 `-o` 写正文，`-w` 只输出状态给变量。`--connect-timeout 3` 限连接阶段，`--max-time 10` 限整个请求。脚本最终返回校验器退出码。若调用者还要解析它，应约定 0 为通过、非零为失败。

| curl 退出码 | 判断 |
|---|---|
| 0 | 客户端传输成功完成，仍须读 HTTP 状态 |
| 6／7 | 目标主机名解析失败／未能连接主机或代理 |
| 22 | 使用 `-f` 等策略时遇到 HTTP 错误响应。如原停 Java 后的代理 502 |
| 28 | 达到超时限制，可能在建连、等待或传输阶段 |

默认收到 HTTP 502 也可能退出 0。本例保留状态供日志判断，未启用 `-f`。若收到 200 但正文为 `{"success":false,"errorMsg":"数据库查询失败","data":null}`，还是分类失败。

### 4. Python 校验分类数据的结构

`validate_shop_json.py` 通过标准输入读响应并解析。原笔记提供以下简化逻辑。它要求 JSON 顶层为对象，`success` 为布尔值 true 且 `data` 为非空数组，这正是本次分类探针的正常标准。

~~~python
import json
import sys

try:
    result = json.load(sys.stdin)
except (ValueError, TypeError):
    sys.exit(1)

if not isinstance(result, dict):
    sys.exit(1)

data = result.get("data")
if result.get("success") is not True or not isinstance(data, list) or not data:
    sys.exit(1)

sys.exit(0)
~~~

例如 `{"success":true,"data":[{"id":1}]}` 返回 0。`"success":"true"` 是字符串，`"data":[]` 是空数组，这两种输入都会被拒绝。Shell 根据退出码记录分类结果。`grep 'success' response.json` 只能找到字样，无法验证布尔类型或结构。如果其他接口允许合法空列表，应另定义通过条件。

### 5. 磁盘边界与多项检查汇总

在 V2 中，`df -P /` 给根挂载的容量比例，校验第五列提取的结果为合法十进制整数后再比较阈值。原实验使用率约 20%，阈值为 20% 时触发，21% 时通过，验证了**大于等于**的边界。磁盘实际未填满。正式巡检还应核对如备份目录所在文件系统、剩余容量、inode 可用量和增长趋势。

V2 将服务、端口、Docker 网桥、MySQL、Redis、HTTP、JSON 与磁盘分别检查。典型结构是用 `FAILED=0` 开始，每个检查失败时写清类别，把 `FAILED` 设为 1。之后继续其他独立项，最后 `exit "$FAILED"`。例如以下汇总片段在 V2 主脚本中执行。先按五.2 定义 `check_redis`，再把五.3 的 HTTP 校验逻辑保存为实际路径对应的专用子脚本。

~~~bash
FAILED=0
if ! systemctl is-active --quiet nginx; then
    printf '%s\n' 'Nginx 服务异常' >&2
    FAILED=1
fi
if ! systemctl is-active --quiet hmdp; then
    printf '%s\n' 'Java 服务异常' >&2
    FAILED=1
fi
if ! check_redis; then
    FAILED=1
fi
if ! /bin/bash /opt/hmdp-monitor/check_shop_http.sh; then
    FAILED=1
fi
exit "$FAILED"
~~~

假设 Nginx 和 Redis 两项失败，Java 状态仍然会检查，HTTP 子脚本也会执行并给出入口证据。子脚本的 exit 只结束自己的检查，主脚本最终返回 1。正式版会以相同方式加入网络、MySQL 和资源检查。如果输入参数无效或关键依赖没有安装，应明确记录无法执行并退出。部署脚本遇必要前置失败要停止实际变更，巡检则尽可能多保留只读证据。

## 六、实测故障、恢复验收与巡检改进

### 1. 停服实测和受控逻辑测试

| 类型 | 原记录的触发和观察 |
|---|---|
| 实际停 Nginx | 80 不再监听，访问入口 curl 退出 7 |
| 实际停 Java | Nginx 仍在，上游失败令代理返回 502。启用 `-f` 的 curl 返回 22 |
| 实际停 MySQL | Java 仍可能 active，数据库连接借用等待导致请求超时。原对照中 curl 总时间 10 秒，HikariCP（应用的数据库连接池）获取连接约 30 秒才到时。原对照的客户端先返回 28，未必收到网关发来的 504 |
| 实际停 Redis | V2 协议检查失败，Java 日志有连接异常。早期 HMDP 的停 Redis 实测中，主机与 Java 仍运行，8084 仍监听，分类 200，依赖 Redis 的商铺详情超时 |
| 实际停两项加阈值模拟 | Nginx、Redis 同时停，降低磁盘告警阈值，V2 继续并报告多项异常 |
| 纯输入模拟 | 非法 JSON、业务失败、空数组和类型错误均被拒绝。错误网桥或路由预期通过测试参数模拟 |
| 运行环境测试 | 从另一目录调用检查脚本，仍能靠脚本目录定位或绝对路径找到辅助文件 |

要定位 curl 28，比较同一接口的代理与直连、实际监听和同一时间的 Nginx/Java 日志（如按窗口查 `sudo journalctl -u hmdp --since "10 minutes ago" --no-pager`），再核 MySQL、Redis 的协议响应。只有确认等待发生在哪一段，才能讨论调整超时。 [MySQL 连接池与慢查询诊断](../07-数据库技术/MySQL/连接池与慢查询诊断.md)

### 2. 业务恢复时复查服务、接口和数据

`systemctl show hmdp -p ActiveState -p SubState -p Restart -p NRestarts` 可分别读活动状态、子状态、重启策略及自动重启次数。原 `NRestarts=0` 并不能单独判断策略失效。`Restart=on-failure` 对相关异常退出起作用，管理员主动停止通常不触发这项重启。Java 主进程还在时，数据库或 Redis 阻塞也不会自动触发普通进程重启策略。

| 要恢复的故障 | 回验重点 |
|---|---|
| Nginx 502 | 实际监听、Java 直连、Nginx 代理、业务响应与代理新日志 |
| 端口冲突 | 原冲突持有者处置符合预期，新服务监听正确，HTTP 业务通过 |
| MySQL 认证 | 使用实际配置的身份登录、查关键表，复测 Java 启动和业务 |
| Redis 停止 | 协议响应、容器健康、原受影响接口与响应内容 |
| 日志权限 | 文件权限符合设计，目标运行身份能写出预期日志 |
| 数据库恢复 | 表结构、关键数据和业务查询抽样达到验收标准 |

重启 hmdp 可能是经批准的临时恢复动作。先保存必要的失败现场，再确认操作是否适用。复测顺序按服务 → 监听和网络 → MySQL/Redis 实际握手与协议 → HTTP 与业务正文 → 日志和脚本退出码。原故障实验恢复了相关服务，并重新验证了巡检。正式事件还要核受影响用户的原入口并记录残留问题。 [综合排障、远程支持与工单闭环](../11-系统运维与企业%20IT/综合排障、远程支持与工单闭环.md)

### 3. 网桥失效之后补什么检查

原 VMware 挂起恢复相关故障中，借助 `ip monitor`、原网桥与路由基线、系统日志和 VMware Tools 配置缩小范围。网络恢复后，把桥接 IPv4 和到真实容器的选路结果加入巡检。新增检查先写明预期接口、源地址和故障提示，再用错误预期做受控测试。现场维护要从运行配置发现网桥与容器的实际身份。 [Docker 网络机制](../06-虚拟化与容器技术/Docker/Docker%20网络机制.md)

巡检报告异常时，先保留现场并判断原因。若以后为明确可恢复的故障加自愈，需要约束目标清单、重试上限、冷却时间、互斥和失败停止条件，并以业务复验确认结果。原实验实现的是检测、留证和备份恢复基础。

## 七、脚本产出、运行边界与复习

### 1. 单机巡检和备份如何交给调度

原工程的巡检逻辑是 `check_server_v2.sh` 与 `validate_shop_json.py`，外层 `run_check_server.sh` 负责互斥、总超时、日志和告警。普通用户 crontab 每 5 分钟巡检，细节写进 `check_server_v2.log`，本机失败可经 logger 按标签回查系统记录。原实验配置 `/etc/logrotate.d/hmdp-check-v2`。网络监控日志用于复查网桥异常。MySQL、Redis 凭据分别来自 `mysql.cnf` 和 `redis.pass`，应限制读取权限。

备份由 `hmdp-mysql-backup-v2.sh` 导出、压缩、校验与发布。`hmdp-mysql-retention.sh` 检查保留规则，`hmdp-mysql-backup-run.sh` 串联备份与清理并保护失败场景。原 root crontab 留回滚副本并配置每日任务。产物为 `hmdp.sql.gz`、`SHA256SUMS`、独立恢复容器和卷。日志为 `hmdp-mysql-backup.log`，使用 `/etc/logrotate.d/hmdp-mysql-backup` 配置轮转。备份脚本、账号和目录与巡检各有自己的权限与检查条件。

### 2. 哪些场景在原实验实际执行

| 范围 | 原记录的验证结果 |
|---|---|
| 巡检工程 | Shell 参数、引用、退出码及严格模式已实操。综合巡检经过故障测试。Docker 网桥异常实际排查和恢复，并加入防复发检查 |
| 调度与日志 | 实测 Cron 环境差异、flock 锁与 timeout、分级日志及系统日志记录。隔离日志真实轮转，正式配置预演 |
| 依赖 | MySQL、Redis 鉴权和协议已核，停服故障已注入并恢复。MySQL PROCESSLIST 与慢查询没有在这轮完整验收。Redis RDB/AOF 的预定异常专项也未完成，另有容器关闭和重建实证 |
| 备份 | 手动及临时 Cron 周期成功。gzip、摘要和隔离恢复已核，隔离目录验证了保留和异常保护。锁冲突和目标不存在等前置失败已测，中途失败与无效备份导入未完整验证 |
| 配置完成待触发 | 日常备份已配置，未验证首次正式周期。正式目录删除未实际触发。最后修订的失败告警分支只通过语法检查 |
| 更广泛能力 | 异机备份、远程告警、PITR（时间点恢复）、自愈及任务漏执行监控未完整实现。模拟面试已取消，原问题仅用于复习 |

上述实操是在指导下完成。复杂脚本的独立设计能力需要另行验证。本文中的 Bash 和 Python 示例均交代为历史命令或教学片段。

### 3. 复习与资料依据

1. Java active、8084 监听、分类请求仍超时，应拿哪几条证据？比时间一致的代理和直连，再看应用日志和依赖协议。见五.1、六.1。
2. curl 退出 0、HTTP 200，什么还会使巡检失败？分类正文无效、业务布尔值为 false 或数组空。见五.3、五.4。
3. Nginx 和 Redis 同时不可用，脚本怎样留下两个原因？分开检查和记录，不同项更新同一个失败标志，最后统一退出。见五.5。
4. 巡检收到了 Redis 错误，可以做什么？先核目标、鉴权、服务与日志；若有批准的恢复动作，复验原受影响业务。见五.2、六.2。

依据为 HMDP 部署验证、Linux 项目故障巡检及 Shell 自动化原笔记；另参照 Nginx 诊断笔记的客户端与上游超时对照。curl 参数见 [curl 使用手册](https://curl.se/docs/manpage.html)。本文整理时未访问原应用或执行停服。
