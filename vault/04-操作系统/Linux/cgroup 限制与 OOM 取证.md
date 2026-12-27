---
title: cgroup 限制与 OOM 取证
type: 机制与原理
domain: 操作系统
status: 维护中
tags:
  - Linux
  - cgroup
  - OOM
  - JVM
  - Docker
---

# cgroup 限制与 OOM 取证

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

一台 Linux 服务器同时跑业务 API、报表和数据库。报表服务用一个 JVM，即使给 Java 堆写了 `-Xmx256m`，服务也可能在使用不到 256 MiB 堆时被杀。原因可以从另一本账找：管理员给整个报表服务套了一条 96 MiB 的内存边界。

这条边界由 cgroup（Control Group，控制组）实现。Linux 按进程所属的组来统计并约束资源，避免同一主机上的任务不受限制地争用。取证时先问「容量受限的是 JVM 内部、某个服务组，还是整个主机」。这三种问题的日志和处理动作各有重点。

## 二、核心知识速览

| 读数 | 能帮助确认什么 |
|---|---|
| `java.lang.OutOfMemoryError: Java heap space` | 堆分配无法满足，查堆、对象、GC 和应用设置 |
| `Result=oom-kill` 配合 `CONSTRAINT_MEMCG` | systemd 和内核都有证据指向控制组 OOM，继续关联时间、PID 和组 |
| `code=killed,status=9/KILL` | 此进程被 SIGKILL 终止，继续找信号来源 |
| `Exited (137)` | 可能对应 SIGKILL 状态约定，也可能是进程自己返回 137；核现场记录 |
| 容器 `OOMKilled=true` | Docker 记为一次 OOM 终止，仍查是容器限制还是宿主机压力 |
| `memory.events` 里 `oom_kill` 增长 | 该控制组统计的事件增加，按时间、进程和层级回读 |
| `No space left on device` | 查文件系统容量、inode 和挂载，另取内存证据 |

## 三、从服务进程所在的组找到实际资源边界

### 1. systemd 和容器把任务放在控制组

内核的 cgroup 按树组织进程。父组和子组可同时参与限制。CPU 控制器可设置相对权重、时间配额等；memory 控制器约束内存；io 和 pids 分别管理相应 I/O 与任务数。systemd 用 Unit 表达服务，把它们的进程放进相应 cgroup。容器运行时也会创建或加入组。最后的资源约束由内核执行。

~~~bash
stat -fc %T /sys/fs/cgroup
cat /sys/fs/cgroup/cgroup.controllers
~~~

`stat -f` 查看文件系统信息，`-c %T` 只输出类型。原实验返回 `cgroup2fs`，根目录上的 `cgroup.controllers` 列出 `cpu io memory pids ...`，说明环境采用 v2 并有这些控制器可用。控制器是否对目标子组生效，还要看层级与配置。cgroup v1 或混合环境的各控制器挂载方式不同，以下 v2 文件路径按本机实际替换。

### 2. MemoryCurrent、配置上限和父级有效限制

~~~bash
systemctl show ops-java -p MemoryCurrent -p MemoryMax -p ControlGroup
~~~

`-p` 选择 Unit 属性。`ControlGroup` 定位组，`MemoryCurrent` 是该组当前内存使用，在 v2 查看 `memory.current` 可提供内核侧读数。`MemoryMax` 是设置的硬上限；父组上限可能使实际能用的值更低。在支持的 systemd 版本再查 `EffectiveMemoryMax`，同时核父级和当前资源情况。

原 `ops-java` 的 `MemoryCurrent=40808448`，约 38.9 MiB，`MemoryMax=infinity`。这表示该 Unit 的此项配置未设硬上限，实际仍会受父组和主机的资源约束。进程的 RSS、整个组的内存和主机 `free -h` 也分别用在不同问题上。

## 四、为什么 256 MiB 最大堆会撞上 96 MiB 组上限

### 1. 内核统计的是整组，先尝试回收再处理分配压力

`-Xms` 设置 Java 初始堆，`-Xmx` 设置最大堆。一个 JVM 还需要线程栈、Metaspace（类信息等元数据）、直接缓冲、本地库和运行时开销。cgroup 内存还可能包含同组其他进程和计入组的文件缓存等。JVM 启动配置中的堆大小只覆盖其中一部分。

组内存申请到达硬上限时，内核尝试回收。如果还能释放可用页，任务可能继续，否则可能触发组内 OOM（Out of Memory）。这解释了 Java 堆还没用到最大值，组计数却已经碰顶的现象。是否终止、终止哪一进程需要看控制器设置和内核日志。

### 2. 原实验故意把 Java 放进受限临时 Unit

原实验在隔离来宾中用临时服务运行 `HeapOomDemo`。这个测试类不断分配约 1 MiB 的数组并保留引用，使内存占用持续增长，核心循环见 [JVM 运行环境与内存](../../10-软件开发与软件工程/Java/JVM%20运行环境与内存.md)。

以下保留原参数与类名，用户和工作目录用占位符表示。复做需要预先编译的测试类，并能从服务进程的类路径加载。只在获准的隔离机使用独立工作目录，核 Unit 名称无冲突，并确认内存与 Swap 限制生效。

~~~bash
sudo systemd-run \
  --unit=ops-cgroup-oom-lab \
  --uid=LAB_USER \
  --working-directory=/path/to/memory-lab \
  -p MemoryMax=96M \
  -p MemorySwapMax=0 \
  /usr/bin/java -Xms16m -Xmx256m HeapOomDemo
~~~

`systemd-run` 创建临时 Unit。`--uid` 指定身份，`--working-directory` 指定目录。

两个 `-p` 把最大内存设为 96 MiB、Swap 使用上限设为 0。要观察的对照是 `-Xmx256m` 与小得多的控制组上限。实验结束后确认该临时 Unit 与测试进程均已退出，保留日志。

~~~text
A process of this unit has been killed by the OOM killer.
Main process exited, code=killed, status=9/KILL
Failed with result 'oom-kill'.

oom-kill:constraint=CONSTRAINT_MEMCG
Memory cgroup out of memory:
Killed process 1602 (java)
~~~

前三行是服务日志，说明主进程收到 SIGKILL 且 systemd 识别 OOM 结果。后三行是原内核读数，定位到内存控制组并记录 Java 进程 PID。这组证据共同确认原实验是 cgroup OOM。JVM 自身的 `Java heap space` 则描述堆分配失败，可以发生在主机还有大量 RAM 时。

## 五、现场先还原退出时间，再追对应的限额

### 1. Linux 服务的状态、内核和 JVM 日志各自读取

~~~bash
systemctl status ops-java --no-pager -l
sudo journalctl -u ops-java -n 100 --no-pager
sudo journalctl -k -b --no-pager |
  grep -iE 'oom|killed process|out of memory'
systemctl show ops-java -p MemoryCurrent -p MemoryMax -p ControlGroup
~~~

`systemctl status -l` 让状态行不省略。

`journalctl -k` 看内核，加 `-b` 选本次启动。管道使用 `grep -iE` 以忽略大小写的正则缩小到可疑字样。如果匹配有结果，回到故障那段完整日志，关联时间、Unit、PID 和组路径。如果无结果，查启动周期、保留和权限，再核应用异常及运行平台的操作。日志检索的边界见[journald 与服务日志检索](journald%20与服务日志检索.md)。

很多 Shell 和平台用 `128 + 信号号` 表示信号中止，SIGKILL 为 9，所以结果可能为 137。它也可能来自人工强制终止、平台停止超时或其它管理动作，需要查这些事件是否发生过。

### 2. 控制组计数器是累计值，同一时段需对照增量

cgroup v2 可以在 `ControlGroup` 对应的目录读取 `memory.events`。例如原笔记给出 `max 12`、`oom 2`、`oom_kill 1`。

`max` 记录曾试图越过硬上限的次数，`oom` 记录达到限制而分配可能失败的情况。`oom_kill` 统计组内被任一 OOM killer 杀掉的进程，主机级 OOM 也可令它增长。`memory.events` 可包含下级事件，只看本组时用 `memory.events.local`。读数没有单个事件的时间戳，须和同组前后样本及日志对应，组重建或重启时注意重新定位。原材料未做专项计数器实验。

### 3. Docker 比较容器实际限制、主机和磁盘

原 Compose 实验给 App、MySQL、Redis 的内存限制分别为 1280 MiB、1 GiB、256 MiB。App 的 JVM 为 `-Xms128m -Xmx768m`，单次 Docker 读数 `330MiB / 1.25GiB`。

另一份原恢复实验用 `docker run --memory 1g --cpus 1` 给隔离 MySQL 约束。`--cpus 1` 是约一个逻辑 CPU 的调度配额，不绑定物理核心。Redis 的 `maxmemory` 是 Redis 内部策略，容器限制还涵盖其余容器消耗。

~~~bash
free -h
df -h
df -i
docker stats --no-stream
docker system df -v
docker compose ps -a --format json
sudo journalctl -k --since "30 min ago"
~~~

在故障所属 Compose 项目目录取 JSON 列表。原 `app` 是服务名。从 `Service`、`Name` 和 `ID` 确认候选实例，按该实例的 `.State.FinishedAt` 对齐准确退出时刻。若旧容器已删除，改用留存的运行时、内核和监控证据。以下值替换为选定的容器 ID。

~~~bash
id='故障实例容器ID'
docker container inspect --format '{{.HostConfig.Memory}}' "$id"
docker container inspect --format '{{json .State}}' "$id"
~~~

`.HostConfig.Memory` 以字节返回配置限制，原 App 的 1280 MiB 对应 `1342177280`。如果为 0，通常表示没有设置该项独立硬限制。

`.State` 中的 `OOMKilled`、`ExitCode` 和时间要匹配同一次退出，确认它与内核、宿主机及应用证据的关系。

- `docker stats --no-stream` 给当前一次资源样本。保留故障时段的监控，避免用重启后的内存低值否认峰值。
- `free -h` 读宿主机 `available`。`df -h` 看磁盘容量和挂载，`df -i` 看 inode 使用情况。
- `docker system df -v` 分类显示镜像、可写层、卷和构建缓存。磁盘异常还要查真实日志、数据库及备份目录。清理前先核归属、数据备份和回退依赖。

原 Docker 笔记验证资源配置及检查方式，未在该容器场景故意触发 OOM。

## 六、复习与资料依据

1. **B · 必须理解**　为什么 Java 最大堆 256 MiB、控制组限额 96 MiB，还没到堆上限就退出？

   组统计涵盖堆、直接内存、栈、元数据及其它计入内容。查限制、回收压力、服务结果和内核证据。见四章。
2. 容器 `Exited (137)`，下一步能直接把限制调大吗？

   先查 `OOMKilled` 与时间、内核和 JVM 日志，再核宿主机与控制组是否有余量。调整任何限额前记录原值和影响，复验原负载。见五章。
3. 查到 `oom_kill 1`，如何确认它与刚才的工单有关？

   对相同组找前后变化，按故障时间核 PID、内核消息和服务事件。见五.2。

实验依据包括 systemd 临时 Unit 的 cgroup OOM 实测、Docker 容器配置与故障日志，以及独立 MySQL 恢复容器的资源配额记录。`memory.events` 是原补充，Docker OOM 未注入。本轮未启动任何压力程序、容器或改动限额。

- [Linux cgroup v2 内核文档](https://docs.kernel.org/admin-guide/cgroup-v2.html) · [systemd 资源控制](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html) · [Docker 资源约束](https://docs.docker.com/engine/containers/resource_constraints/)
