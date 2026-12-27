# Linux 应用部署与交付验收

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

假设 Windows 浏览器打开黑马点评（HMDP），首页能出来，商铺分类却没有显示。首页是磁盘上的静态文件，分类要等 Java 查询数据后才能显示。要判断部署是否成功，先沿着一次分类请求看它实际走到了哪一层。

在 HMDP 首次部署实验中，Windows 上的前后端源码最终在 Ubuntu 来宾上提供网页和 API。先准备依赖并传送 JAR，再以前台启动和分类接口作为第一道验收。随后交给 systemd 托管 Java，配置 Nginx 入口，最后重启 Ubuntu 验证恢复。正文还用一个 Java 健康接口和一次 Redis 停服实验对照不同层面的验证。

## 二、核心知识速览

**A · 必须熟记**　Linux 运维排查部署问题时，从出错的业务入口反查组件，再选择验证命令。从浏览器看到的路径开始，同一条分类请求可以分别核直连 Java、经过 Nginx 和 Windows 浏览器三处结果。

| 交付时要回答的疑问 | 直接证据 |
|---|---|
| 服务器适合运行这一版吗 | 发行版、架构、资源、监听和依赖清单 |
| 目标机启动的是这次构建吗 | 构建与测试状态、JAR 摘要、实际服务命令行 |
| 分类为什么出不来 | 分类直连和代理的 HTTP 状态与正文，配合同一时间窗的日志 |
| 关闭 SSH 或重启后还能工作吗 | Unit、容器、监听和真实路径的恢复结果 |
| 交付后能不能接手或回退 | 可定位的版本、配置、运行身份、回归和备份恢复记录 |

## 三、浏览器的一次分类请求怎样返回 JSON

### 1. HMDP 的静态入口与 Java 上游

原实验从 Windows 11 浏览器访问 VMware NAT 来宾 `192.168.100.129` 的 80 端口。地址是实验时的记录，复做先核来宾实际地址。首页的 HTML、CSS、JavaScript 和图片由 Nginx 从 `/var/www/hmdp/` 读取，首页出现时，Java 可以还未收到请求。

JavaScript 请求商铺分类时路径才继续向后走。

~~~text
Windows 浏览器         GET /api/shop-type/list
         ↓
Ubuntu 上的 Nginx :80    匹配 /api/，把这段前缀去掉
         ↓
Spring Boot :8084     GET /shop-type/list，由 hmdp.service 管理
         ↓
按业务访问 MySQL 或 Redis，再经 Nginx 把状态和 JSON 返回浏览器
~~~

Nginx 把请求传给 Java，Java 对它而言是上游。Java 主动访问的 MySQL 和 Redis 是 Java 的下游依赖。向浏览器发布的是 Nginx 的入口。`0.0.0.0:80` 表示本网络命名空间的所有 IPv4 接口有监听，Windows 能否到达仍取决于网络路径和过滤规则。路径改写的原配置及两个对照输出见 [Nginx 请求匹配与资源映射](../08-Web%20服务与中间件/Nginx/请求匹配与资源映射.md)。

### 2. Ubuntu 主机的回环端口与容器端口

在原部署里，Java 8 执行 Spring Boot 的 JAR，进程直接在 Ubuntu 主机网络运行。Docker Engine 管理容器，Compose 按项目管理 MySQL 和 Redis。Java 的连接目的地是 Ubuntu **主机**的回环地址。

| Java 配置中的目标 | 数据实际到哪儿 | 主要用途 |
|---|---|---|
| `127.0.0.1:3306` | MySQL 容器的 3306 | 保存店铺、分类和用户等业务数据 |
| `127.0.0.1:6380` | Redis 容器的 6379 | 缓存及相关业务功能 |

例如 Redis 的历史映射 `127.0.0.1:6380:6379` 按「主机地址、主机端口、容器端口」读取。若以后 Java 换到容器，那个进程的 `127.0.0.1` 指它自己所在的网络命名空间。两个容器在同一获准的 Compose 网络时，可以按实际服务名和容器端口连接。每个实例上都应核实际发布范围，内部依赖无需直接作为浏览器入口。 [Docker 网络机制](../06-虚拟化与容器技术/Docker/Docker%20网络机制.md)

## 四、先核服务器和依赖，再准备可交付的 JAR

### 1. 把资源、网卡和监听对到本次部署

收到源码时，先读构建文件和配置，找出目标 Java、Spring Boot、MySQL、Redis 版本、初始化与迁移文件，以及浏览器使用的 API 前缀。然后在确认过的 Ubuntu 来宾以只读方式做预检。下面是原笔记的命令。

~~~bash
cat /etc/os-release
uname -m
free -h
df -h /
ip -br addr
ip route
sudo ss -lntp
~~~

| 命令 | 看什么，怎样用来决定下一步 |
|---|---|
| `cat /etc/os-release`、`uname -m` | 核发行版和 CPU 架构，再选软件包与容器镜像。原笔记参考读数为 Ubuntu 22.04.5 LTS、x86_64 |
| `free -h`、`df -h /` | `-h` 以易读单位显示。内存看 `available`，磁盘看挂载点和可用空间。原 HMDP 来宾记录约 3.8 GiB 内存、根文件系统约 48 GB |
| `ip -br addr`、`ip route` | `-br` 简洁显示接口与地址，再核默认路由和 Windows 实际使用的来宾地址 |
| `ss -lntp` | `-l` 查监听，`-n` 用数字显示，`-t` 限 TCP，`-p` 查所属进程，必要时由获准管理员查询 |

同一台来宾上的 MySQL、Redis、Java、Nginx 都要占内存。Java 最大堆只是其中一部分，给运行栈、堆外和其他服务留出余量。根目录空间紧张时先用 `df` 确定是哪一处挂载，再用 `du` 调查该挂载下的目标目录大小，避免把另一处挂载的用量算进来。 [JVM 运行环境与内存](../10-软件开发与软件工程/Java/JVM%20运行环境与内存.md) · [文件系统容量、inode 与磁盘满](../05-存储与数据保障/文件系统容量、inode%20与磁盘满.md)

原笔记在端口预检给了以下**参考读数**，省略部分列。

~~~text
LISTEN  0  511  0.0.0.0:80       ... nginx
LISTEN  0  100  127.0.0.1:8084   ... java
~~~

80 与 8084 各有一条监听。若在首次启动前看见目标端口已被其他进程持有，先查它是什么，确认是否为原服务或不同应用。即便地址和进程都符合预期，业务还要在对应路径单独验收。

### 2. 先用小服务读懂进程、端口与 HTTP 三层

为了单独看清「服务、监听、HTTP」三层，可以用一项只有健康接口的 Java 小服务作对照。这个实验从 Windows PowerShell 经 SSH 管理 Ubuntu Server 22.04.5，来宾有 4 个逻辑 CPU、约 3.8 GiB 内存、约 48 GB 的 LVM + ext4 根文件系统。

Java 8 运行的服务是 `ops-java.service`，用户 `opsapp`，JAR 为 `/opt/ops-java/ops-http.jar`，原监听地址是 `127.0.0.1:18080`。原实验从 Ubuntu 本机发出以下请求。

~~~bash
curl -i http://127.0.0.1:18080/health
~~~

实测响应如下。

~~~text
HTTP/1.1 200 OK

OK
~~~

这组读数可以练习「先对服务与进程，再对地址与 HTTP」的判断。HMDP 在后续章节使用 `hmdp.service` 与 `8084`，业务路径换成 `/shop-type/list`。 [Java 小服务的三层验证](../10-软件开发与软件工程/Java/JVM%20运行环境与内存.md)

### 3. 确认 MySQL、Redis 已可用并验证传送的 JAR

先确定需要哪些依赖及它们的数据库名、账号、网络和卷。原 HMDP 需要 MySQL 与 Redis 再进入 Java 初次验证。Compose 中 `Up (healthy)` 说明当时的容器探针通过，Java 实际来源还要分别核账号与依赖操作。初始化 SQL 只在批准的目标按流程使用，Flyway 迁移前核现有历史、权限及可恢复备份。 [Compose 编排与健康检查](../06-虚拟化与容器技术/Docker/Compose%20编排与健康检查.md) · [数据库迁移与 Flyway 兼容回退](../10-软件开发与软件工程/数据库迁移与%20Flyway%20兼容回退.md)

原项目在 Windows 选择 Java 8 用 Maven 构建，再把 JAR 传给 Ubuntu。测试代码的方法签名不匹配，实验包跳过了测试编译与执行，交付记录保留这一点。传输前后对实际 JAR 用 SHA-256 比对，Linux 端原命令是 `sha256sum`。摘要一致后，把将要启动的文件路径和用户权限一并核对。以下三个障碍影响的层次各异。

| 原部署问题 | 怎样处理并验证 |
|---|---|
| Ubuntu 上 Docker 镜像仓库连接受阻 | 追到 daemon 的代理路径，原实验经 SSH 反向转发使 daemon 可用宿主代理，回验 Engine 的访问与镜像拉取 |
| Maven 测试编译不匹配 | 原实验生成测试未执行的 JAR，摘要用于核传输。正式测试仍需单独完成 |
| MySQL 8.4 下旧 SQL 默认时间值需兼容调整 | 保留原脚本，使用修订的初始化 SQL，在原实验完成后续 Flyway 迁移并核历史 |

分层细节保留在 [Dockerfile 与镜像构建](../06-虚拟化与容器技术/Docker/Dockerfile%20与镜像构建.md) · [Maven 构建与 Spring Boot 配置](../10-软件开发与软件工程/Java/Maven%20构建与%20Spring%20Boot%20配置.md)。

## 五、从前台试运行转到 systemd 托管

### 1. 从前台日志追到分类接口的第一个 200

按最终部署的目录复做前台检查时，先进入 `/opt/hmdp`，确认当前用户可读 JAR 并核对摘要。`--spring.profiles.active=lab` 选择实验配置，让 `/opt/hmdp/config/application-lab.yml` 参与加载。

用获准的方式向当前启动进程提供所需变量，只核是否提供，别打印凭据。后文 Unit 的 `EnvironmentFile=` 由 systemd 读取，手动启动时需另核当前进程能获得的配置。[Maven 构建与 Spring Boot 配置](../10-软件开发与软件工程/Java/Maven%20构建与%20Spring%20Boot%20配置.md)

启动可能执行 Flyway，只可连接已获准且验证过恢复路径的实验库。先确认 8084 空闲，避免与在跑的 Unit 冲突。原笔记记录了近似的启动命令：

~~~bash
java -Xms128m -Xmx768m -jar hm-dianping-0.0.1-SNAPSHOT.jar --spring.profiles.active=lab
~~~

- `-Xms128m` 与 `-Xmx768m` 分别设置堆的初始值和最大值，放在 `-jar` 之前。
- `-jar` 指向可运行制品，相对路径从启动目录解析。
- `--spring.profiles.active=lab` 交给 Spring Boot 选择实验配置。

启动涉及配置、依赖、迁移、框架初始化和 Web 监听。日志顺序随应用配置变化，有些依赖到首次业务访问才会使用。

原笔记给出的**成功日志样式**如下。

~~~text
Tomcat started on port(s): 8084
Started HmDianPingApplication
~~~

从日志核对版本、配置和实际监听。如果报版本不兼容，先核运行的 Java 和 JAR。如果报迁移或认证失败，先保留日志、核实际目标库与权限。如果端口已被用，再对照持有者。原首次前台启动后实测直连 `/shop-type/list` 得 HTTP 200 和分类数据，证明这条业务路径走通。完整对照命令在六.2。

### 2. 把已验证的运行条件写进 hmdp.service

终端里走通以后，先结束获准的前台试运行并确认端口释放。systemd 按 Unit（服务定义）启动独立的 Java 进程，不依附操作员的 SSH 会话。原文件为 `/etc/systemd/system/hmdp.service`，关键字段如下，不包含环境文件内容。

~~~ini
[Unit]
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=simple
User=hmdp-svc
Group=hmdp-svc
WorkingDirectory=/opt/hmdp
EnvironmentFile=/etc/hmdp/hmdp.env
ExecStart=/usr/bin/java -Xms128m -Xmx768m -jar /opt/hmdp/hm-dianping-0.0.1-SNAPSHOT.jar --spring.profiles.active=lab
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
~~~

把前台已验证的条件逐项对回去。工作目录决定相对路径，`ExecStart` 绑定实际 Java 和 JAR。让 `hmdp-svc` 能进入目录、读取制品和必要配置，但只开放需要写入的位置。环境文件由系统服务管理器按 Unit 读取，限制其本地访问，诊断时核变量是否提供，避免把值写进工单或日志。Nginx 的运行用户只需读静态资源和运行所需文件。 [文件权限、服务账户与检查工具](../04-操作系统/Linux/文件权限、服务账户与检查工具.md)

原流程在 Unit 变更获批、保留原配置且依赖已验证后，按下列顺序操作。每步核结果，再决定是否继续。

1. `sudo systemctl daemon-reload` 重读 Unit。发现服务定义错误时先修复。
2. `sudo systemctl enable hmdp` 安装开机自启关联。用 `systemctl is-enabled hmdp` 检查是否为 enabled。
3. `sudo systemctl start hmdp` 发起本次启动。用 `systemctl is-active hmdp` 看状态，随后核监听和真实请求。

`Type=simple` 下，服务可早于业务就绪显示 active。`After=docker.service` 只在两者都有启动任务时规定先后次序，仍需独立确认 MySQL 就绪。 [Linux systemd 服务管理](../04-操作系统/Linux/Linux%20systemd%20服务管理.md) · [systemd 单元依赖](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html)

## 六、用同一条请求分开验收 Java、代理和浏览器

### 1. 先把服务状态和这一轮监听对上

**A · 必须熟记**　在原 Ubuntu 实验来宾，用以下只读检查核 systemd 和监听。

~~~bash
systemctl is-active nginx hmdp docker
sudo ss -lntp | grep -E ':(80|8084|3306|6380)\b'
~~~

第一条逐项读三个状态。多 Unit 的 `is-active` 有任一项 active 时即可返回 0，自动验收要逐个核。第二条先按原端口作文本初筛，再按本地地址、完整端口和进程核对。只剩 80 的监听时，可以优先查 Java，哪怕浏览器仍能打开首页。`ps` 用于核实际 PID 和命令行，`systemctl status hmdp` 用于核 Unit 和最近日志。 [systemctl 状态查询](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html#is-active%20PATTERN%E2%80%A6)

容器状态要从同一个获准的本地 Engine、Compose 项目和实例读取。原记录的 Compose 目录是 Ubuntu 上的 `~/ops-lab/linux-hmdp/compose`，实例名为 `hmdp-lab-mysql-1` 和 `hmdp-lab-redis-1`。常规检查用 `sudo docker compose ps`，排查时加 `-a` 让已退出的实例也出现在结果里。

下面的定向形式用 `context` 选择 Docker 上下文、用 `project` 固定项目名、用 `compose_file` 指定 Compose 文件的绝对路径。`env_file` 是 Compose 为配置插值读取的变量文件的绝对路径，Java Unit 使用其单独的 `EnvironmentFile=`。

~~~bash
(
    : "${context:?}" "${project:?}" "${compose_file:?}" "${env_file:?}"
    docker --context "$context" compose -p "$project" -f "$compose_file" \
        --env-file "$env_file" ps -a mysql redis
)
~~~

核容器与服务身份、发布地址、运行态及探针。配置不符时先核对实际 Engine 与项目；再以当前项目的容器健康状态作判断。[Compose 项目如何组织服务和资源](../06-虚拟化与容器技术/Docker/Compose%20编排与健康检查.md)

### 2. 对照三次 HTTP，再回到 Windows 浏览器

原 Nginx 配置把 `/api/shop-type/list` 转发为 `/shop-type/list`。部署时先核对目标服务和配置，保留原副本，再用 `sudo nginx -t`。原笔记列出的通过读数为 `syntax is ok` 和 `test is successful`。

只有校验通过才 `sudo systemctl reload nginx` 并从原入口复测。加载或复测失败时保留日志，并按核准的旧配置回退。 [Nginx 日志、配置变更与回滚](../08-Web%20服务与中间件/Nginx/日志、配置变更与回滚.md)

以下是原实验在 Ubuntu 用的三条命令，由静态入口到后端直连和代理。只在核过地址及接口的测试环境运行。

~~~bash
curl -sS -o /dev/null -w 'Frontend=%{http_code}\n' http://127.0.0.1/
curl -sS -o /dev/null -w 'Backend=%{http_code}\n' http://127.0.0.1:8084/shop-type/list
curl -sS -o /dev/null -w 'Proxy=%{http_code}\n' http://127.0.0.1/api/shop-type/list
~~~

`-sS` 隐去进度并保留 curl 错误，`-o /dev/null` 丢弃正文，`-w` 输出带标签的 HTTP 状态。原笔记的**正常参考**是三行 `Frontend=200`、`Backend=200`、`Proxy=200`。自动判定时要同时核连接的退出状态和 HTTP 码，单个 curl 退出 0 可以伴随 HTTP 401 或 500。

读到 Backend=200、Proxy=404 时，范围缩到两条路径的差异，先确认 Nginx 匹配的站点、转发 URI 与 Java 实收路径。两路都返回 200 时，再用原 `curl -i http://127.0.0.1:8084/shop-type/list` 展开响应头和正文，核分类 JSON，代理也同样回读。

最后由 Windows 浏览器进来操作首页、分类、图片及店铺列表。原记录实测直连返回分类、浏览器分类图标与图片和相关请求正常。

原部署还有一条反例。未登录时，直连 `/blog/7` 与代理请求均为 HTTP 401。对照 `LoginInterceptor` 发现这是该路径的登录要求。验收时按事先约定的鉴权策略判断，登录后还要用获准账号验业务，不把未登录的 401 判成服务未启动。

### 3. 用日志解释为何首页能开而详情超时

为了验证同一部署中哪些接口依赖 Redis，故障实验主动停止了该项目的 Redis 容器。容器显示 Exited，Java 仍 active，商铺分类返回 200，商铺详情却超时。此时先从出错的详情请求找时间，再看三处日志。

| 到哪里找 | 这一步希望得到的证据 |
|---|---|
| Nginx 的 `/var/log/nginx/access.log`、`error.log` | 同一请求路径、状态和上游阶段。看到 `connect() failed (111: Connection refused) ... while connecting to upstream` 时，先核 Java 的实际监听和地址 |
| `sudo journalctl -u hmdp -n 100 --no-pager` | `-u` 选 Unit，`-n` 给最近条数。按现场时间缩小范围，核 Java 启动、应用和依赖错误 |
| 同一 Compose 项目的 `docker compose logs` | 看 MySQL 或 Redis 自身何时启动、退出或报错。从六.1 的同一 context、文件及项目定向取证 |

原实验还在 Ubuntu 来宾执行了以下取证。第一条筛宿主 Redis 的发布端口，第二条从 hmdp 的最近 120 条日志保留与 Redis 相关的线索。只在受控终端查看，分享时处理敏感内容。若故障较早，按实际时段重查，不能从筛选无输出判断无故障。

~~~bash
ss -lnt | grep ':6380 '
sudo journalctl -u hmdp -n 120 --no-pager | grep -Ei 'redis|lettuce|timeout'
~~~

在同一次故障中，Java 日志留下了以下片段。

~~~text
RedisCommandTimeoutException
Command timed out after 1 minute(s)
Cannot reconnect to 127.0.0.1:6380
Connection refused
~~~

日志中的一分钟是 Redis 客户端的命令超时。原记录里的 curl 只等该 HTTP 请求 10 秒，两者属于不同阶段。对上 Redis 容器的退出和本地端口，再回到出错的商铺详情。原记录未保留详情 URI，记录了恢复 Redis 后容器回到 healthy、详情返回 HTTP 200。

复做时从浏览器的网络面板记录详情请求的 URI 和身份验证要求，保持商铺、登录状态及超时设置一致，才能比较恢复前后的响应。

另一次 MySQL 认证实验中，Java 启动时的 JDBC 连接尝试抵达 MySQL，服务器返回 1045。Java 未完成启动，浏览器经 Nginx 得到 502。这两条证据连起来，才将范围缩到 Java 的连库身份与配置。 [Redis 实测与恢复](../07-数据库技术/Redis/连接、缓存与持久化.md) · [MySQL 认证与探针对照](../07-数据库技术/MySQL/连接、认证与初始化.md) · [Nginx 502 与 504 故障排查](../08-Web%20服务与中间件/Nginx/Nginx%20502%20与%20504%20故障排查.md)

## 七、重启回验与交付记录

### 1. 重启前确认恢复安排，重启后重走原请求

原环境用 systemd 自启 Nginx、Docker 和 Java，用 Compose 给 MySQL/Redis 配置容器重启策略。主机重启会清掉原来运行的进程，这些组件的恢复各有条件。容器策略作用于相应的容器实例，Java 的 `Restart=on-failure` 作用于它自己的退出。启动次序和容器探针就绪要分别检查。

原记录有三组不同证据。SSH 断开再连，Java 服务还在。手工重启 hmdp 成功。Ubuntu 整机重启后，复查了服务状态、容器健康及 HTTP 接口，确认基本开机恢复。记录没有给出每个组件就绪的精确先后。现场复做前应有维护窗口、受控入口和可验证的回退方案，保留重启前后证据。恢复后按六.1 核三项 Unit、容器、监听，再按六.2 查分类正文与用户入口。 [Docker 容器重启策略](https://docs.docker.com/engine/containers/start-containers-automatically/)

### 2. 将依赖、验收证据和未完成项交给接手人

交付单可按这次分类请求反写。写明访问入口、上游 URI、正式 JAR 摘要和测试状态，列服务名、运行用户、配置位置、依赖地址及数据卷。附上本次检查时间、服务和监听读数、业务内容与重启结果。遇到异常时，下个值班人就能从同一路径再取证。空间问题附 `free`、`df` 或 `du` 的对应目标，制品问题附 `sha256sum`。

交付后仍按最小权限管理服务和凭据。Shell 脚本由 cron 定时触发巡检和备份，故障时从 journalctl 与容器日志取证，持续增长的日志由 logrotate 处理。MySQL 用 mysqldump 导出逻辑备份，用 mysql 将 SQL 导入核准的恢复目标。

首次部署在 Flyway 迁移前保留了 `~/ops-lab/linux-hmdp/backups/hmdp-pre-flyway.sql`，当次只核了文件、权限与校验信息。首次部署的备份文件仍待恢复验证。另一次演练将该次备份导入测试库，结构和业务数据通过抽查。新发布回退前要核旧应用与现有结构是否兼容，并保护合法新写入。 [逻辑备份与隔离恢复](../07-数据库技术/MySQL/逻辑备份与隔离恢复.md) · [logrotate 与持续写入](../04-操作系统/Linux/logrotate%20与持续写入.md)

首次部署实验验证了浏览器业务及整机重启后的恢复。独立重复部署、HTTPS、生产级告警、完整生产回退和 Java 崩溃后的自动恢复均未在这次部署中验证。故障注入、数据库恢复和巡检是另外的实验，各自以正文中列出的读数为准。

## 八、复习与实验依据

1. **B · 必须理解**　浏览器首页打开，为什么还得访问 `/api/shop-type/list`？页首可直接由 Nginx 返回。分类经过 Java 与必要依赖，须核两处路径和 JSON。见三.1、六.2。
2. `systemctl is-active hmdp` 为 active，8084 却未监听。下一条证据是什么？先核这次 PID 与启动日志，判断是在读配置、等待依赖还是启动失败，最后复测原路径。见五.1、六.1。
3. 未登录时直连与代理的 `/blog/7` 均为 401，如何区分故障？检查真实路径和鉴权预期。按原规则验证登录状态后再验业务。见六.2。
4. 重启后 Nginx 正常、分类 200、详情超时。可否直接交付？对照详情请求时刻的 Nginx、Java 和 Redis 状态。恢复后从原入口复测详情，并把结果与分类读数一起登记。见六.3、七.1。

实验依据来自原始学习笔记中的 Java 健康接口、HMDP 首次部署与重启、Redis 停服及 MySQL 认证故障记录。文中标出了参考输出和实测范围。本轮未重跑这些部署或变更主机服务。
