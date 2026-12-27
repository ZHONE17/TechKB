# Linux systemd 服务管理

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

假设你在一台 Linux 服务器上部署了一个用 Java 编写的订单查询服务。调试时，你登录服务器，在终端里启动程序，看到它打印启动信息。程序运行起来的这个实例叫作**进程**，系统给它分配一个编号（PID）。此时同事打开订单页面，已经能查到数据了。

第二天服务器因维护重启。昨天运行的程序已经结束，应用文件还在磁盘上。如果此前只在终端里手动启动过它，开机后就没有订单服务进程来接收新的查询。要让用户在无人登录时也能用上服务，系统得知道开机时要启动哪个程序、用哪个账户运行，以及程序意外退出后要不要再试。

本文使用的 Ubuntu Server 22.04 把这些工作交给 **systemd**。它是 Linux 上常用的系统与服务管理器。管理员可以把启动命令、运行账户和重启策略写进服务的配置文件，再设置它随系统启动。以后即使管理员没有打开终端，systemd 也能按这些规则管理程序。

例如，管理员用 `systemctl` 请求启动服务，systemd 按配置启动 Java 进程。要了解这次启动发生了什么，可以用 `journalctl` 查系统收集到的日志。

**启动了进程，用户就能查到订单了吗？** Java 程序还要完成初始化，在指定端口等待连接，并能读到订单数据。管理器已经看到进程在运行时，应用可能还在准备。要确认用户能用，还得实际发出查询，核对返回的内容。

下文从在终端里启动程序讲起，介绍 systemd 怎样管理服务，再沿着一次启动过程，把配置文件中的规则和实际看到的进程、日志、接口响应对应起来。订单服务是教学示例，后文另列原部署实验。

## 二、核心知识速览

本文面向 Linux 运维、系统运维和技术支持，讨论系统级服务。**`systemctl status` 显示 `active (running)` 时，仍需核对运行的是哪个进程、启动走到了哪一步，以及真实请求能否成功。** 排查时还会用到 Linux 账户与文件权限、TCP 端口监听和 HTTP 请求。

| 掌握要求 | 合上笔记后应能做到 |
|---|---|
| **A · 必须熟记** | 用 `systemctl status` 看状态，`journalctl -u` 查日志，`ss` 查监听，`curl` 验接口 |
| **B · 必须理解** | 解释状态组合与业务就绪的差别，按失败阶段选择检查方法 |
| **C · 能够查阅** | 核对覆盖配置、环境文件语法、重启限制和回滚路径 |
| **D · 了解即可** | 识别套接字激活、定时触发和挂载单元 |

第三章至第五章介绍管理对象与启动过程。查配置看第六章，查命令看第七章。第八章至第十章讨论进程退出、故障和变更。复习时可直接做第十一章的自测。

## 三、终端进程与 systemd 系统服务

### 1. SSH 会话结束对前台进程和 nohup 后台进程的影响

**B · 必须理解**　首次调试时，在有 Java 环境和测试包的目录运行 `java -jar app.jar`，可以直接看到前台输出。SSH 会话结束时，进程可能受终端挂断或会话清理影响。

这里的 `-jar` 让 Java 从后面指定的应用包启动程序。远程登录使用的 SSH 会话有自己的终端。把程序放到后台解决的是终端能否继续接收命令，能否经受会话结束还取决于它对挂断信号的处理和系统清理策略。

下面是旧式后台启动的 Bash 对照例子。它会启动一个实例并覆盖日志，**不要对运行中的服务照抄**。

```bash
nohup java -jar app.jar > app.log 2>&1 &
```

- `nohup` 让程序启动时忽略挂断信号 SIGHUP。它挡不住主机重启或进程崩溃。
- `> app.log` 先把标准输出指向文件，通常会截断旧内容。
- `2>&1` 再让标准错误沿用此刻标准输出的去处。若先执行这一步，错误信息仍可能发往终端。
- `&` 让 Shell 在后台执行，终端可以继续接收命令。

后台启动后，仍要有人决定用哪个账户运行、何时启动、如何限制资源、到哪里查日志以及失败后怎么办。长期运行的服务需要一套可重复执行的管理规则。

### 2. systemd、服务进程与日志系统的分工

**B · 必须理解**　在本文的主机上，内核启动的第一个用户空间进程是系统管理器 systemd，PID 为 1。它用 **Unit（单元）** 表示受管对象。例如 `ssh.service` 和 `ops-java.service` 各有自己的规则和状态。实际处理 HTTP 请求的是 Java 进程。

从上到下读图。上半部分说明控制请求和配置怎样汇合，下半部分说明服务输出如何供人查询。

![systemctl、系统管理器、服务进程与日志的关系](../../assets/systemd%20管理器与服务进程.svg)

- `systemctl` 是管理客户端。它把启动、停止和查询请求交给管理器，退出客户端后服务仍可继续运行。
- `MainPID` 标出服务当前的主进程。本例直接运行前台 Java 程序，这个编号指向 Java 进程。进程重启后编号可能改变，旧编号也可能被系统复用。它既不能标识 Java 线程，也不能永久标识服务。
- `systemd-journald` 收集日志，`journalctl` 读取日志。应用若把详细错误写到独立文件，还要去该文件查证。日志查询没有结果时也要核对权限、时间范围和保留周期。

**为什么还需要控制组？** 假设订单服务为生成报表又启动了一个辅助进程。只统计主进程的资源用量，就会漏掉辅助进程的开销。

Linux 提供了把多个进程放在一起管理的机制，叫作控制组（control group，cgroup）。systemd 为服务建立控制组，服务派生的进程通常也在这个组中。这样就能以整个服务为单位跟踪进程，在启用相应控制器后还可以限制全组的资源用量。

图中 `MainPID` 指向一个进程，控制组框住的是一组进程。接下来的 Unit 则描述由管理器安排的工作，有些工作根本不需要常驻进程。

## 四、Unit 单元体系

### 1. 服务、套接字、定时器、挂载与目标单元

**B · 必须理解**　要能说明服务与目标的区别。单元名的后缀描述管理对象。服务只是其中一类。下面的名称用于说明关系，具体机器不一定装有这些单元。

| 类型 | 管理对象 | 例子与作用 |
|---|---|---|
| `.service` | 程序的生命周期 | `orders.service` 启动订单应用 |
| `.socket` | 监听套接字 | `demo.socket` 收到连接时可激活配套服务 |
| `.timer` | 时间条件 | `backup.timer` 到点触发备份任务 |
| `.mount` | 文件系统挂载 | `data.mount` 对应 `/data` |
| `.target` | 一组单元的同步点 | `multi-user.target` 组织多用户系统所需服务 |

**D · 了解即可**　套接字是程序收发数据的通信端点。采用套接字激活时，管理器先监听，收到连接后启动服务，程序需要能接收管理器传来的套接字。

定时器负责到点触发，实际备份由关联的服务执行。挂载单元负责把文件系统接入指定目录。

**B · 必须理解**　目标单元把相关工作组织在一起，可以没有自己的业务进程。因此目标已活动时，仍应分别验证组内服务的接口。

### 2. Unit 主文件的搜索顺序与补充配置

**C · 能够查阅**　Unit 是管理器里的对象，磁盘上的 Unit 文件提供定义。系统级服务排查时，先找主文件，再看补充配置（drop-in）。以下是常用位置，完整搜索路径依发行版和版本而异。

| 位置 | 常见用途 |
|---|---|
| `/etc/systemd/system/` | 管理员创建的持久定义和覆盖项 |
| `/run/systemd/system/` | 本次开机期间的运行时定义 |
| `/lib/systemd/system/` 或 `/usr/lib/systemd/system/` | 发行版软件包提供的单元 |

在这三类常见位置中，同名主文件通常按上表从上到下取优先者。还要合并适用的补充配置，例如在 `/etc/systemd/system/` 下新建 `orders.service.d/override.conf`。直接修改软件包文件可能在升级时丢失。

**B · 必须理解**　假设订单服务启动时给 Java 设置了 512 MiB 的最大堆。现在把启动命令里的 `-Xmx512m` 改成 `-Xmx1024m`，运行中的程序会立刻多出可用的堆空间吗？

1. 保存文件后，`systemctl cat orders` 能看到磁盘上的新命令，管理器可能仍记着旧定义。
2. 经授权执行 `systemctl daemon-reload` 后，管理器重新读取定义。用 `systemctl show orders -p ExecStart` 可核对它准备在下次启动时执行的命令。
3. 旧进程仍使用启动时的参数。核实内存预算、权限与业务中断风险后，受控重启服务，再检查新进程的启动参数和业务响应。

这个教学例子改变的是 Java 堆的上限，进程还有其他内存开销。第六章的配置示例另用 768 MiB。第七章第 2、5 节介绍查询和变更命令。

## 五、systemd 服务启动流程与就绪判定

服务器重启后，订单应用需要重新启动。它也许依赖一个本地服务，还要等自己的 Java 程序完成初始化。在这一过程中，管理器要回答三个问题：这次要安排哪些工作？做到哪一步算启动完成？当前读到的状态能支持什么判断？

### 1. 启动事务、依赖关系与启动顺序

**B · 必须理解**　收到启动请求后，systemd 按需加载定义，把相关单元和它们的启动任务放进同一个计划，这叫**启动事务**。依赖关系影响哪些单元会加入计划，顺序关系约束已经加入计划的任务谁先执行。

沿用订单应用，令 A 是订单服务，B 是它需要的一个本地辅助服务。先假定两者都没运行。下面分别比较 A 中的三条设置，B 的名称仅为机制示意。

| A 中的写法 | 对启动的影响 |
|---|---|
| `Wants=B.service` | 把 B 的启动任务也拉进来。没有额外顺序时，A 和 B 可以并行。B 启动失败通常不阻止 A |
| `Requires=B.service` | 把 B 的启动任务作为强依赖纳入同一事务。配合 `After=B.service` 时，B 启动失败会阻止 A 启动 |
| `After=B.service` | 两者都有启动任务时，A 等 B 的启动任务结束。仅写这条时，启动 A 不会同时拉起 B |

例如，只写 `After=B.service` 后手动请求启动订单服务，B 可能根本没被安排。想拉起 B 又想等 B 的启动任务结束，需要同时写相应的依赖和顺序。配置了启动先后关系的两者若一起停止，顺序通常反过来，让后启动的应用先退出。依赖被条件跳过、运行中消失和启动失败各有不同语义，复杂联动按本机的 `systemd.unit` 手册核对。

**原配置对照。** 原测试服务只写了 `After=network.target`，表达相对于网络管理相关目标的顺序。要等待本机联网过程的服务常配合使用 `Wants=network-online.target` 和 `After=network-online.target`。实际等到何种网络可用状态取决于本机网络管理器及等待服务，数据库是否接受连接要另测。

### 2. Type 对启动完成条件的影响

**B · 必须理解**　就算订单服务的启动任务排在辅助服务后面，也要弄清“等到哪一步”。`Type=` 决定管理器何时能把服务的启动动作视为完成。仍用订单应用来跟踪进度。管理器先派生进程，再执行 Java 程序。Java 虚拟机（JVM）随后加载应用，应用还要初始化并尝试处理请求。以下比较不考虑额外的启动后命令。

| 类型 | 管理器已经看到的进度 | 还需要哪个证据 |
|---|---|---|
| `simple` | 已派生主进程，可能尚未实际执行指定程序 | 先确认程序是否执行成功，再看初始化 |
| `exec` | 系统已成功执行指定程序 | JVM 和应用仍可能在初始化，继续查应用日志和接口 |
| `notify` | 支持此机制的程序发出了 `READY=1` | 通知由程序发出，覆盖了哪些依赖还需核实，业务仍需复测 |

把不会发通知的应用设为 `notify`，管理器可能一直等到超时。原部署有 Java 与容器依赖，把 Docker 的任务排在 Java 前面，也只说明启动任务的顺序。容器中的 MySQL 和 Redis 可能仍在准备。应用应按部署要求使用有限重试、连接超时和健康检查，之后还要从实际调用方发一个代表性查询。

### 3. 服务的加载、启用与运行状态

**A · 必须熟记**　读 `systemctl status` 时，分别找以下三个答案。前两项常出现在同一行，描述的是不同问题。

| 常见显示 | 此刻能回答的问题 |
|---|---|
| `loaded` | 管理器读到了这项单元的定义吗？ |
| `enabled` | 已按安装配置建立启用关系吗？ |
| `active (running)` | 管理器此刻把这项服务判为正在运行吗？ |

用同一订单服务走三步，下面是教学推演。① 定义被加载，管理员尚未启用或手动启动。② 仅建立启用关系后，可以同时看到 `enabled` 和 `inactive`；正常停止一个已启用的服务也可以得到这个组合。③ 如果另一台机器上的同一服务没有设自启，但管理员先手动启动了它，也可以同时看到 `disabled` 和 `active`。用第七章的检查命令核对实际状态。若状态是 `failed`，从该章第 3 节查失败日志及发生时间。

这三项状态留在管理器层。回到最初的问题，谁也不能只读 `active (running)` 就确认订单能查出来。先核对监听与相应日志，再从应用入口发起一次只读查询，看是否得到符合预期的业务结果。下一章把单元配置的规则、启用关系和进程启动分别写进实际能查用的位置。

## 六、Java 服务的 Unit 文件与环境配置

### 1. orders.service 的位置、读取者与文件结构

**B · 必须理解**　以下是系统级 Service Unit 文件 `/etc/systemd/system/orders.service` 的完整教学示例。它由原 Spring Boot 部署案例改写，替换了应用名、账户、路径和业务参数。请先读懂各节，再按第十章检查变更条件。

管理员维护下列文件，系统管理器加载服务定义，Java 程序接收启动参数和环境。各节用 `键=值` 写入配置。

- `[Unit]` 说明服务用途及依赖关系。
- `[Service]` 规定用什么身份、在哪里、怎样运行程序。
- `[Install]` 告诉启用工具应建立什么关系。

```ini
[Unit]
Description=Orders API
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=simple
User=orders
Group=orders
WorkingDirectory=/opt/orders
EnvironmentFile=/etc/orders/app.env
ExecStart=/usr/bin/java -Xms128m -Xmx768m -jar /opt/orders/app.jar
Restart=on-failure
RestartSec=10s

[Install]
WantedBy=multi-user.target
```

示例假设账户和组已经创建、程序在前台运行、应用自己配置监听地址和端口。下文用 `127.0.0.1:8084/health` 演示验证，这个地址需要替换为真实的只读接口。Unit 本身没有为 Java 打开这个端口。

### 2. orders.service 的关键配置项

先看它要等谁，再看谁用什么命令运行，最后看失败和下次开机如何处理。

#### ① Unit 节的服务描述和网络依赖

**B · 必须理解**　`[Unit]` 中的 `Description` 为状态和日志提供可读说明，管理时仍使用 `orders.service` 这个名称。

- `Wants` 请求一起启动联网目标。
- `After` 要求排在联网目标和 Docker 启动任务之后。这里没有请求拉起 Docker。若 Docker 没有启动任务，Java 仍可能先运行。

#### ② Service 节的身份、工作目录和启动命令

**B · 必须理解**　`[Service]` 中的 `Type=simple` 配合直接运行的前台程序。不要再为它加 `nohup` 和后台符号。

| 指令 | 本例的执行条件 |
|---|---|
| `User` | 用专用账户 orders 运行，减少应用出错时的权限范围 |
| `Group` | 选择运行主组。还需确认组权限是否允许访问文件 |
| `WorkingDirectory` | 进程先进入 `/opt/orders`，相对路径通常从这里解析 |
| `EnvironmentFile` | 在启动进程前读取本章第 3 节的环境文件 |
| `ExecStart` | 执行 Java，并按顺序传入虚拟机参数和应用包路径 |

**C · 能够查阅**　在 `ExecStart` 中，参数的位置决定由谁解释它。

- `/usr/bin/java` 是要执行的程序，需要执行权限。
- `-Xms128m` 指定初始堆大小。
- `-Xmx768m` 指定最大堆大小。线程栈、元空间等也占内存，最大堆只是进程预算的一部分。
- `-jar` 后面是 Java 要读取的 JAR。若 Java 已经执行却读不到包，先查 Java 报错。

管理器默认不把这一行交给 Shell。要使用管道或重定向，需明确使用解释器并处理引用和退出状态。

#### ③ 失败重启策略与 Install 节的启用关系

**B · 必须理解**　`[Service]` 中的 `Restart=on-failure` 规定哪些退出可以触发重启，`RestartSec=10s` 规定下一次尝试前等待多久。具体判断见第八章。

`[Install]` 中的 `WantedBy=multi-user.target` 供 `systemctl enable` 使用。它通常在该目标的 `.wants/` 目录下建立指向本单元的符号链接。以后启动到此目标时便会拉入本服务。只把这一行写进文件还没有建立链接。

### 3. Environment 与 EnvironmentFile 的取值顺序

**B · 必须理解**　在 SSH Shell 执行 `export APP_ENV=test`，通常会影响从这个 Shell 启动的子进程。系统服务由系统管理器启动，不能指望它自动继承当前登录会话的值。

在 `[Service]` 中可以直接写 `Environment=APP_ENV=test`，也可以像本例一样引用文件。下面是 `/etc/orders/app.env` 的教学内容，假定应用认识这两个变量。

```dotenv
APP_ENV=test
DB_HOST=127.0.0.1
```

启动前，管理器按环境文件语法读取键值，同名值会覆盖 `Environment=` 给出的值。它不执行 Bash 脚本。应用拿到变量后，可以用同一个 JAR 选择测试或生产配置、连接不同的数据库。应用自己的参数优先级还要查应用配置。

原环境实验的 `/etc/ops-env-lab/app.env` 属于 `root:root`，权限为 `600`。管理器可以读取它并传入变量，即使服务账户 `opsapp` 无法直接打开该文件。如果应用还会自行读其他文件，必须另查服务账户的读取权限。

**安全边界**　环境变量可能通过诊断信息或子进程泄露。原部署用环境文件传递数据库和 Redis 连接凭据。真实秘密应按环境采用受控凭据机制，禁止把值放入公开示例、命令输出或排障截图。

### 4. ops-java 和 hmdp 的实际部署参数

**C · 能够查阅**　后文引用的日志来自以下两套实验。教学配置 `orders.service` 未在这两套实验中部署。

**测试服务 ops-java**

- `/etc/systemd/system/ops-java.service` 的描述为 `Ops Java HTTP Test Service`，排在 `network.target` 之后。
- `opsapp` 在 `/opt/ops-java` 运行 `/usr/bin/java -jar /opt/ops-java/ops-http.jar`。
- 失败重启间隔 5 秒，停止码 143 的处理见第八章第 2 节。

**业务服务 hmdp**

- `/etc/systemd/system/hmdp.service` 使用 `hmdp-svc` 账户和同名组，工作目录为 `/opt/hmdp`，加载 `/etc/hmdp/hmdp.env`。
- 依赖写法和堆参数与 orders 相同，重启间隔 10 秒。
- 原命令在 `-jar` 后指定 `/opt/hmdp/hm-dianping-0.0.1-SNAPSHOT.jar`，随后传给应用的 `--spring.profiles.active=lab` 选择 Spring 实验配置。它与包名前由虚拟机读取的堆参数作用不同。

两套服务都采用 `Type=simple`、`Restart=on-failure` 和 `WantedBy=multi-user.target`。相同的策略不代表做过相同的测试。

## 七、常用管理与诊断命令

### 1. 用 systemctl 查询状态

**A · 必须熟记**　基本形式是 `systemctl 动作 单元名`。下文针对系统级服务，通常可以省略 `.service`。先做只读检查，记录时间和主进程编号。跨用户查询日志和进程详情可能需要授权。

先看测试服务的状态摘要。`--no-pager` 直接输出，`-l` 尽量完整显示长行，便于看到错误末尾。

```bash
systemctl status ops-java --no-pager -l
```

下面按原笔记整理为教学摘录，路径有所省略。

```text
Loaded: loaded (.../ops-java.service; enabled)
Active: active (running)
Main PID: 23512 (java)
```

第一行同时放了加载状态和启用关系。第二行给出当前状态和更具体的子状态。第三行给出主进程。要分别问“现在活动吗”和“下次会被目标拉起吗”，可以对业务服务单独查询。

```bash
systemctl is-active hmdp
systemctl is-enabled hmdp
```

典型结果依次为 `active` 和 `enabled`。如果前者是 `failed`，保留状态摘要，按本章第 3 节找首条错误。若后者是 `disabled`，先确认服务是否本应手动启动或由其他单元触发。

### 2. 用 systemctl cat 和 show 对照磁盘定义与运行属性

**C · 能够查阅**　检查配置改动时，将两种查询结果与第四章第 2 节的变更过程对照。

- `systemctl cat 单元名` 依次显示磁盘上的主文件和补充文件。
- `systemctl show 单元名 -p 属性` 读取管理器掌握的值。重复 `-p` 可以一次选择多个属性。

以下只读示例使用同一 Shell 里的变量 `unit`。输出可能含敏感参数，仅在授权范围内查看。

```bash
unit=orders.service
systemctl cat "$unit"
systemctl show "$unit" -p User -p WorkingDirectory -p ExecStart
systemctl show "$unit" -p ActiveState -p SubState -p Result
systemctl show "$unit" -p MainPID -p NRestarts -p Restart
```

将磁盘文件与第一条 `show` 的 `User`（运行账户）、`WorkingDirectory`（工作目录）和 `ExecStart`（启动命令）对照。如果路径仍旧，检查覆盖项和管理器是否已重读定义。后两条 `show` 查询正在运行的实例和近期结果。

| 运行属性 | 如何判读 |
|---|---|
| `ActiveState`、`SubState` | 例如 `active` 和 `running`，分别给出总体状态与细分状态 |
| `Result` | 服务运行结果，例如 `signal`，结合对应时段的退出记录判断 |
| `MainPID` | 当前主进程编号。`0` 表示目前没有可报告的主 PID |
| `Restart`、`NRestarts` | 配置的策略和管理器记录的自动重启次数，第八章第 4 节给出实证 |

### 3. 用 journalctl 按服务、开机和时间筛选日志

**A · 必须熟记**　`journalctl -u 单元名` 按服务查日志。以下读业务服务最近的记录，重点找首次报错以及它前一条正常信息。`sudo` 仅用于已授权的系统日志读取。

```bash
sudo journalctl -u hmdp -n 100 --no-pager
```

- `-u hmdp` 选择该单元相关记录。
- `-n 100` 限制最近的记录条数。堆栈换行时屏幕上的行数可能更多。
- `--no-pager` 不启动分页器，便于在终端回看输出。

**C · 能够查阅**　怀疑重启后失效时，先限定本次开机，再按故障时间缩小范围。下面是两种独立查询，时间按主机时钟替换。

```bash
journalctl -u orders.service -b -n 80 --no-pager
journalctl -u orders.service --since "09:10" --until "09:20"
```

- `-b` 不带编号时选择本次开机。
- `--since` 和 `--until` 限定起止时间，仅写时分时默认今天。核对日志时间与服务名，再找第一次失败。
- 若要边复现边观察，可用 `journalctl -u orders.service -f` 跟随新记录，按 Ctrl+C 退出。
- `journalctl -u orders.service -p warning` 只显示警告及更严重的消息。应用可能用普通级别写错误，追溯原因时应保留未筛选的上下文。第八章第 4 节和第九章第 2 节有日志实例。

### 4. 用 ss 查 TCP 监听，用 curl 验证 HTTP 接口

**A · 必须熟记**　服务显示运行中，接下来要确认是哪个程序在等待连接。Linux 的 `ss [选项] [过滤条件]` 能列出网络套接字。在服务所在主机执行，若应用运行在容器中，还要确认查询的是应用所在的网络环境。跨账户查看进程信息需要相应权限。

```bash
sudo ss -lntp 'sport = :8084'
```

`-lntp` 合写了四个短选项。可以先记住 `ss -lnt` 查 TCP 监听，需要查占用者时再加 `-p`。

| 写法 | 对输出的影响 |
|---|---|
| `-l` | 只列正在等待连接的监听套接字，状态列常见 `LISTEN` |
| `-n` | 地址和端口用数字显示，便于核对 8084 |
| `-t` | 限定 TCP，排除 UDP 等其他协议 |
| `-p` | 尝试显示使用套接字的进程名和 PID，权限不足时可能看不到 |
| `'sport = :8084'` | 按本地端口精确匹配，单引号把整个过滤条件传给 ss |

例如教学输出中若出现 `LISTEN … 127.0.0.1:8084 … java,pid=23512`，先把进程号与本次 `MainPID` 对照。本地地址为回环地址时，其他机器不能直接连接这个监听端点。没有匹配行时，核对端口、网络环境和应用启动日志。这里的 PID 只作读数示意。

**A · 必须熟记**　确认监听之后，用 `curl [选项] URL` 从同一网络环境访问无副作用的 HTTP 接口。

```bash
curl -i --max-time 10 http://127.0.0.1:8084/health
```

- `-i` 同时显示响应头和正文。先读状态行，再核对返回字段。
- `--max-time 10` 把这次请求的总时长限制在 10 秒。超时时要对齐请求日志和依赖耗时。

连接被拒绝时回查地址与监听。健康接口即使返回 200，也可能没有访问数据库，仍需核对代表性的只读业务请求。

### 5. systemctl 启停、自启与配置重载

**A · 必须熟记**　下表每行都是独立选择。系统级变更通常需要管理员权限，先确认目标、影响和窗口。停止或重启会中断正在处理的请求。

| 命令示例 | 作用与随后检查 |
|---|---|
| `sudo systemctl start ops-java` | 尝试启动，用 `is-active` 和日志确认 |
| `sudo systemctl stop ops-java` | 受控停止，核对进程退出及监听释放 |
| `sudo systemctl restart ops-java` | 停止再启动，原来未运行也会尝试启动，复查新进程与接口 |
| `sudo systemctl enable ops-java` | 建立启用关系，用 `is-enabled` 确认，另加 `--now` 会同时尝试启动 |

**B · 必须理解**　改动前先明确谁读取了文件。选错动作可能既中断业务又没有用上新配置。

| 改了什么 | 生效路径 |
|---|---|
| Unit、补充配置或其中的环境文件路径 | `sudo systemctl daemon-reload` 让管理器重读定义和依赖，再按需启动或重启 |
| 仅改环境文件的内容 | 通常直接受控重启，让新进程取得变量。原进程仍持旧值 |
| 应用自己的配置 | 先查单元和应用支持的重载方式。只在启动时读取的配置需要受控重启 |

以第六章的 `orders.service` 为例。`systemctl show orders.service -p CanReload` 只查询管理器是否能请求该服务重载。示例使用 `Type=simple`，没有定义重载命令 `ExecReload=`，按这份配置预期得到 `CanReload=no`。此时直接请求重载不会让 Java 读取新文件。

若另一台主机上的 `nginx.service` 返回 `CanReload=yes`，还需确认目标配置支持重载。完成预检并取得变更授权后，可用 `sudo systemctl reload nginx` 请求重载，再查错误日志并验证请求结果。

`daemon-reload` 本身不会重启 Java。应用重载也不能保证重建进程环境。具体变更和回退顺序见第十章。

**C · 能够查阅**　原 hmdp 部署把这几步分开做，便于判断是定义、启用关系还是启动出错。下面只用于回看首次部署的顺序，已有服务修改后要按上表选择动作。

```bash
sudo systemctl daemon-reload
sudo systemctl enable hmdp
sudo systemctl start hmdp
```

完成后用本章第 1 节的两条查询和第 3 节的日志核对。单独执行 `start` 不会替换已经运行的实例。

## 八、服务退出、信号与自动恢复

### 1. 进程退出码与终止信号

**B · 必须理解**　进程可以完成任务后正常返回，也可以因配置检查失败返回非零值。未捕获异常若导致 JVM 结束，管理器会看到进程退出。若仅有一个工作线程退出，主进程可能仍在。

信号是内核向进程传递事件的一种方式。下表采用原实验平台的信号编号。

| 信号 | 常见场景和处理 |
|---|---|
| SIGHUP（1） | 终端挂断。部分程序自行约定收到它时重读配置 |
| SIGINT（2） | 终端 Ctrl+C 通常向前台进程组发出中断 |
| SIGTERM（15） | 请求终止，程序可以捕获并清理 |
| SIGKILL（9） | 强制终止，程序无法捕获，来不及执行自身清理 |

**A · 必须熟记**　维护时优先使用获准的 `systemctl stop`。管理器知道这是一次停止任务，会按配置执行停止动作。常见默认流程先发 SIGTERM，应用有机会停止接收请求、关闭监听、释放连接并写完日志。停止超时后可能进一步强制结束进程。

直接对 PID 执行 `kill -9` 会绕开应用清理，可能丢失未落盘状态，还可能触发服务重启。内存耗尽时内核的 OOM Killer 也可能发 SIGKILL。仅看到信号 9 无法确认发送者，需对照操作记录和内核日志。

### 2. 退出码 143 与 SIGTERM 的区别

**B · 必须理解**　原 `ops-java` 停止时曾出现与 143 有关的异常状态。常见 Shell 约定用 128 加信号编号表示信号退出，因此 128 + 15 = 143。管理器能区分两种结果，以下是判读示意。

- `code=killed, status=15/TERM` 表示直接因信号终止。对本例这类非 oneshot 服务，SIGTERM 通常已属于干净退出信号。
- `code=exited, status=143` 表示程序返回数值 143。它可能在处理 SIGTERM 后这样退出，仅凭数字无法确定原因。

原测试对停止码 143 做了处理，在 `[Service]` 加入 `SuccessExitStatus=143`，随后看到 `Deactivated successfully.`。该指令把这个返回值也算作成功，会影响失败判定。套用到将 143 用作真实错误的应用会掩盖故障。

### 3. 重启条件、间隔和频率限制

**B · 必须理解**　`Restart=on-failure` 在主进程非零失败退出、异常信号或超时等符合条件时尝试重启。正常退出、已列为成功的结果、管理器主动执行的停止通常不会触发它。业务卡住但进程存活时，普通退出策略也可能完全没有动作。

**C · 能够查阅**　`RestartSec=5` 让管理器在下一次自动重启前等待约 5 秒。若每次启动都因同一个错误退出，等待只能拉开间隔。下列提示是反复启动失败时的推演示例。

```text
Start request repeated too quickly.
```

**C · 能够查阅**　在 `[Unit]` 中，`StartLimitIntervalSec` 设置统计窗口，`StartLimitBurst` 设置窗口内允许的启动次数。手动启动也可能计入。

先保存第一次报错和重启计数，修正配置，再等待窗口过去。若需要提前重试，经授权执行 `sudo systemctl reset-failed orders.service` 可清除失败状态和相关计数。之后仍需启动服务并验证接口。

### 4. 自动重启的调度日志、主 PID 与计数

**B · 必须理解**　原 `ops-java` 隔离实验先记录 `MainPID=23471`，再从外部向该测试进程发送 SIGKILL。以下是当次服务日志的先后顺序。这里只复盘已有证据，不在业务主机复现强杀。

```text
Main process exited, code=killed, status=9/KILL
Failed with result 'signal'.
Scheduled restart job, restart counter is at 1.
Started Ops Java HTTP Test Service.
```

前两行确定退出方式和管理器判定，第三行说明调度了自动重启，第四行显示启动任务完成。再核对当时的策略、主进程和计数。

```bash
systemctl show ops-java -p MainPID -p NRestarts -p Restart
```

原查询结果如下。

```text
Restart=on-failure
MainPID=23512
NRestarts=1
```

23471 变成 23512 说明这一过程中进程发生替换。结合自动调度日志和 `NRestarts=1`，才能把它归因于自动重启。单查 `systemctl show ops-java -p NRestarts` 不能用来统计手动 `restart` 次数。计数可重置，核对时保留时间范围。

**A · 必须熟记**　进程替换后按下面的顺序检查。这里沿用该测试服务的 18080 端口，给请求增加了总时限。

```bash
systemctl is-active ops-java
systemctl show ops-java -p MainPID
sudo ss -lntp 'sport = :18080'
curl -i --max-time 10 http://127.0.0.1:18080/health
sudo journalctl -u ops-java -n 30 --no-pager
```

按第七章第 1～4 节核对状态、PID、监听持有者、HTTP 结果和日志。若计数持续增加，回看第一次失败。若进程稳定而接口失败，转到第九章第 5 节。

### 5. ops-java 和 hmdp 的自启与重启验证范围

**B · 必须理解**　自动重启、开机启动和手动重启是三个不同的实验。

| 原记录 | 能确认的范围 |
|---|---|
| `ops-java` | 记录过 `enabled` 和上述异常退出后的自动重启。未完成整机重启后的业务验收 |
| `hmdp` 部署 | SSH 断开重连后仍在运行，手动重启成功，Ubuntu 重启后 Java 恢复并提供业务接口。未专门注入 Java 崩溃 |
| `hmdp` 后续巡检 | 主动停服场景看到 `NRestarts=0`，不能据此判定策略失效 |

## 九、服务启动失败与业务不可用的分阶段排查

### 1. 用服务状态和日志定位启动失败阶段

**A · 必须熟记**　先确认故障范围、服务名和时间。用第七章第 1 节的 `systemctl status` 取退出结果，用 `journalctl -u` 对齐同一轮启动。图中每一步都提供了下一项检查的依据。

![systemd 启动阶段与失败位置](../../assets/systemd%20启动阶段与失败位置.svg)

图按前台 Java 应用组织排查顺序。运行身份、目录和环境的具体准备步骤取决于配置。先找最后一个已证明成功的步骤，避免把所有 `failed` 都当作 Java 代码异常。

### 2. 环境文件加载与脚本变量校验失败

**B · 必须理解**　原实验让系统管理器按 `EnvironmentFile=/etc/ops-env-lab/app.env` 传入第六章第 3 节的两个测试值，再由服务的 `ExecStart` 调用检查脚本。下面保留原 Linux 非交互式 `/bin/sh` 脚本核心，只用于非敏感测试值。末行依赖支持 `infinity` 的 GNU sleep，会持续运行。

```sh
#!/bin/sh
set -eu

: "${APP_ENV:?缺少APP_ENV变量}"
: "${DB_HOST:?缺少DB_HOST变量}"

printf '应用环境: %s\n' "$APP_ENV"
printf '数据库地址: %s\n' "$DB_HOST"
exec /usr/bin/sleep infinity
```

1. `-e` 使这里未被条件处理的简单命令失败时退出，`-u` 对未设置的变量展开提供检查。
2. `:` 是空操作。Shell 在执行前先展开参数，`${变量:?消息}` 遇到未设置或空值时向标准错误报告并终止该非交互式 Shell。先查 APP_ENV，再查 DB_HOST。
3. 两者都有值时，`printf` 用 `%s` 输出测试值并换行。`exec` 用 sleep 替换当前 Shell，保持同一个 PID，方便观察进程。真实凭据不能这样打印。

**A · 必须熟记**　应能从日志区分“管理器没有读到文件”和“脚本拿到的变量缺失”。原实验分别改变文件和内容，下面三组日志与属性摘录展示不同的失败位置。

#### ① 必需的环境文件缺失

```text
Failed to load environment files:
No such file or directory
Failed with result 'resources'.
```

管理器在准备环境时就失败了。查已加载的路径、文件部署和管理器读取条件。`resources` 这个汇总值不足以证明内存不足。

#### ② 环境文件缺少 DB_HOST

```text
DB_HOST: 缺少DB_HOST变量
status=2/INVALIDARGUMENT
```

脚本已经开始运行并走到第二个检查。补回合法的 DB_HOST，再启动验证。`INVALIDARGUMENT` 是这里返回码 2 的显示名称，不能由此判定 Unit 语法有错。

**跨解释器对照**　此前用 Git Bash 的 POSIX 模式单独测试到打印步骤。两个变量各自缺失或为空的四种输入均在对应检查处退出，返回码为 1。两者有效时打印两行并返回 0。原实验与该次对照的判断依据都是变量名、报错和非零退出。对照没有启动服务或执行最后的 sleep。

#### ③ 可选环境文件缺失与 APP_ENV 校验失败

给 `[Service]` 配置 `EnvironmentFile=-/etc/ops-env-lab/app.env` 后，原实验查到 `ignore_errors=yes`。前导减号允许忽略文件缺失，文件存在时依然读取。移走文件后，脚本报 `APP_ENV: 缺少APP_ENV变量`。管理器放行了启动，应用仍要求第一个变量有值。

应根据实际契约恢复必需文件或提供可靠默认值。改指令要重读定义，仅改文件内容要让新进程读入。验证脱敏行为或启动日志，不能只看文件已存在。

### 3. 工作目录失败与执行程序失败

两类错误都可能发生在 Java 开始执行之前。区分它们的关键是管理器正在进入目录，还是正在执行文件。

#### ① 200/CHDIR 发生在切换目录时

**B · 必须理解**　原实验日志同时出现 `status=200/CHDIR` 和 `Changing to the requested working directory failed: Permission denied`。这次启动未到执行 Java 的步骤。

**C · 能够查阅**　用管理器属性核对服务账户和工作目录，再用 `namei` 的 `-l` 逐层列出路径的类型、权限和属主。

```bash
systemctl show ops-java -p User -p WorkingDirectory -p ExecStart
namei -l /opt/ops-java/ops-http.jar
```

对 `namei` 的每一级目录，按服务账户适用的那一组权限读取。

- `r` 允许列出目录项。
- `w` 涉及增删目录项，通常还需要 `x`。
- `x` 允许搜索和穿越。即使 JAR 可读，服务账户缺少上级目录的穿越权限也可能到不了文件。

还要查当时的挂载、服务命名空间和路径限制，只修明确缺失的授权。

**原实验根因待核。** 事后 `opsapp` 能进入目录、读取 JAR，独立的 `systemd-run` 工作目录测试也成功。若再现，应在同一时刻保存该服务完整上下文。后来的单独测试无法重建最初现场。

#### ② 203/EXEC 发生在执行目标时

**B · 必须理解**　原独立测试单元 `ops-exec-error-lab` 故意指向 `/opt/ops-java/not-exist-program`。日志记录 `status=203/EXEC`、`Failed to locate executable ...` 和 `No such file or directory`。

先查 `ExecStart` 的第一个程序。路径存在时，还要查执行权限、脚本首行的解释器、文件格式和挂载是否禁止执行。不要把 Java 已运行后报告的 JAR 缺失混入这一类。

实验将测试单元改为 `ExecStart=/usr/bin/sleep 300`，确认改动后依次执行以下两步。

```bash
sudo systemctl daemon-reload
sudo systemctl start ops-exec-error-lab
```

原记录显示 `Active: active (running)`，说明管理器当时将这个单元判为运行。沿用第五章的检查思路，要确认 `/usr/bin/sleep 300` 确实执行，可用 `systemctl show -p MainPID ops-exec-error-lab` 取得主进程号，再核对这个进程的命令行。原记录没有保留这项进程输出。若确认运行的是该命令，`300` 代表等待 300 秒后退出。实际业务还要恢复正确的启动命令并验证接口。

### 4. Java 端口绑定失败与占用进程查询

**A · 必须熟记**　遇到地址冲突，要能用 `ss` 查占用端口的进程。原 Java 实验在创建 `127.0.0.1:18080` 监听时出现以下异常。

```text
java.net.BindException: Address already in use
```

JVM 已经执行，故障发生在应用初始化。先找谁占用了目标地址。下面沿用原查找方法。`grep` 只是文本初筛，须核对完整本地端口，也可改用第七章第 4 节的精确过滤。

```bash
sudo ss -lntp | grep ':18080'
```

若输出类似 `LISTEN ... 127.0.0.1:18080 ... pid=23512`，用当前实际 PID 查询进程。这里的 23512 是判读示例，不能用另一次实验的 PID 认定占用者。

```bash
ps -fp 23512
```

`ps` 的 `-p` 按 PID 选择，`-f` 展开包括账户、父进程和命令行的完整格式。先确认是否为正常旧实例，再协调实例切换或修改冲突端口，同步检查调用方。直接杀掉占用者可能中断其他业务。

### 5. 服务为 active 时的业务故障定位

**B · 必须理解**　按第八章第 4 节末尾的组合检查，区分以下情况。

- 进程不断变化，端口时有时无。查自动重启记录、第一条异常、应用配置和内存证据。
- 进程稳定，暂时没有监听。看初始化进度、实际绑定地址和依赖连接重试。`simple` 下可能仍在启动。
- 有监听但返回错误或超时。将同一请求的时间和应用日志对齐，核对 MySQL、Redis、连接池和超时。Java 若一直存活，单靠 `on-failure` 可能等不到重启。
- 本机直连接口成功而外部失败。沿[网关与上游的对照路径](../../08-Web%20服务与中间件/Nginx/Nginx%20502%20与%20504%20故障排查.md)继续查入口、转发地址与网络范围。

修复后重放同一条只读请求，对比状态、数据和耗时，并观察是否再出现同类日志。若改动使范围扩大或无法在窗口内恢复，按第十章第 2 节回退。

## 十、服务配置变更与回滚

### 1. Unit 文件预检、发布与业务验收

**C · 能够查阅**　以下以已获授权的订单服务变更为例。先明确维护窗口、受影响的调用方和回滚条件。确认连接可以排空，有其他实例承接或允许短时中断。

1. 保存原主文件、覆盖项、环境文件及权限、应用版本、启用关系和运行状态。记录旧 PID、监听、接口响应和日志时间，敏感备份放在受控位置。
2. 逐项检查账户和组、目录穿越权限、Java 路径、JAR、内存、环境变量和端口。在匹配的测试环境预检候选单元，确认提示指向本单元还是依赖。

```bash
systemd-analyze verify /etc/systemd/system/orders.service
```

`verify` 检查指定文件和相关定义，可发现未知指令或部分执行路径错误。无报错仍须验证服务账户实际访问权限、应用初始化与接口。

**B · 必须理解**　发布后分两步确认变更。

1. 受控发布文件。根据第七章选择重读、启动或重启。若首次部署要求自启，确认 `[Install]` 后单独启用。若修改了安装关系，应核对旧链接和新目标，按计划重新建立关系。
2. 按第七章第 2 节比对磁盘文件和管理器的定义。确认服务正在运行，用当前非零 `MainPID` 按第九章第 4 节的 `ps` 示例查看 Java 命令行。以第四章的改动为例，若仍看到 `-Xmx512m`，先确认查到的是哪一轮启动的进程。命令行可能含敏感参数，留证前须脱敏。

最后核对启动日志、监听与只读请求。业务符合原基线后，继续观察一个能覆盖重试间隔的窗口。

### 2. 服务回滚与开机自启验证

**C · 能够查阅**　若新版本失败，先保留证据。按变更记录恢复原程序、单元、补充配置、环境文件及权限，撤回本次新增配置。定义变化后重新加载，恢复原启用关系和运行状态。原来停用的服务避免误启。再次核对日志、端口和原请求。

**C · 能够查阅**　验证开机自启另需获准的整机重启窗口。以下以测试服务 ops-java 为例。

1. 重启前用 `systemctl is-enabled ops-java` 保存启用关系。
2. 重启后用 `journalctl -b -u ops-java` 核对本次开机的启动过程，并排除人工补启动。
3. 核实目标依赖关系、Java 进程、TCP 监听、健康接口和代表性业务。未做整机重启时，只记录实际完成的检查。

## 十一、systemd 基础、命令与应用自测

### 1. 进程管理、命令默写与故障判断

1. **概念**　Unit、MainPID 和控制组分别描述什么？谁管理进程，谁收集日志？断开 SSH 后服务仍能运行，能证明它下次开机也会启动吗？
2. **命令**　默写当前状态、自启、主 PID、最近 30 条服务日志与 TCP 监听的查询命令。`systemctl show`、`journalctl`、`ss` 的 `-p` 各指什么？
3. **原理**　仅设自启而尚未启动，会看到哪组状态？为什么 `After=docker.service` 与 `Restart=on-failure` 都不能保证数据库可用？怎样区分尚未就绪和进程反复退出？
4. **应用**　环境文件变更后仍看到旧值，应查哪些证据？日志出现 `DB_HOST` 缺失时，启动已走到哪一步？
5. 新版本启动失败，依次看到目录、执行和端口三类错误。分别先查什么？修复后怎样证明业务已恢复？
6. 主 PID 变了，怎样证明管理器自动重启过？主动停止后计数为零是否异常？

### 2. 答案要点与章节定位

| 题号 | 回看位置与自检要点 |
|---|---|
| 1 | 第三章第 2 节、第四章第 1 节。单元是管理对象，主 PID 标识主进程，控制组跟踪一组进程。systemd 管理，journald 收集。自启证据见第八章第 5 节和第十章第 2 节 |
| 2 | 第七章第 1～4 节、第八章第 4 节末尾。三个 `-p` 分别选属性、筛日志优先级、显示进程 |
| 3 | 第五章第 1、2 节，第八章第 3、4 节与第九章第 5 节。还看第五章第 3 节，可能是 enabled 与 inactive。按任务顺序和重启策略无法判断数据库能否应答，要对照 PID、计数及请求 |
| 4 | 第六章第 3 节、第七章第 5 节、第九章第 2 节。区分加载定义、传值、脚本校验 |
| 5 | 第九章第 3、4 节和第十章第 1 节。依次核对目录穿越权限、执行目标、监听持有者，再验同一请求 |
| 6 | 第八章第 3～5 节。能把退出方式、调度日志与计数对应起来 |

## 十二、关联知识与核验依据

- 对照 [Shell 脚本与错误处理](../../09-编程语言与脚本/Shell%20脚本与错误处理.md) 复习变量、重定向和退出状态。跨主机访问时，可从 [Docker 网络机制](../../06-虚拟化与容器技术/Docker/Docker%20网络机制.md) 复习容器端口与主机入口。
- 实验依据为 Linux 运维专项深化第 3、4、16、17 节与问答、Linux 部署第 13 节与问答，以及自动巡检中的重启计数对照。实验数值和日志来自原记录。教学改写、判断示意与故障推演不计作实测。
- 下列 Ubuntu 22.04 手册用于补充机制和核对条件。目标主机先用 `systemd --version` 确认版本，并以本机对应手册为准。

- 管理器与依赖见 [systemd](https://manpages.ubuntu.com/manpages/jammy/en/man1/systemd.1.html)、[systemd.unit](https://manpages.ubuntu.com/manpages/jammy/en/man5/systemd.unit.5.html)。
- 启动、环境与停止见 [systemd.service](https://manpages.ubuntu.com/manpages/jammy/en/man5/systemd.service.5.html)、[systemd.exec](https://manpages.ubuntu.com/manpages/jammy/en/man5/systemd.exec.5.html)、[systemd.kill](https://manpages.ubuntu.com/manpages/jammy/en/man5/systemd.kill.5.html)。
- 状态、日志与预检见 [systemctl](https://manpages.ubuntu.com/manpages/jammy/en/man1/systemctl.1.html)、[journalctl](https://manpages.ubuntu.com/manpages/jammy/en/man1/journalctl.1.html)、[systemd-analyze](https://manpages.ubuntu.com/manpages/jammy/en/man1/systemd-analyze.1.html)。
- 进程分组和监听字段可查 [cgroups(7)](https://man7.org/linux/man-pages/man7/cgroups.7.html)、[ss(8)](https://man7.org/linux/man-pages/man8/ss.8.html) 和 [curl 选项](https://curl.se/docs/manpage.html)。
