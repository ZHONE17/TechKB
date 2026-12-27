---
title: JVM 运行环境与内存
type: 机制与原理
domain: 软件开发与软件工程
status: 维护中
tags:
  - Java
  - JVM
  - OOM
---

# JVM 运行环境与内存

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

在原 Ubuntu 实验里，运行 `ops-http.jar` 之后，访问 `http://127.0.0.1:18080/health` 得到 `200 OK`，正文只有两个字母 `OK`。这样一条请求，先要有 Java 能加载 JAR，再要有进程开着端口，最后还要执行到能够返回正文的代码。

下面从这个 JAR 出发，先把三个证据对到同一个进程，再用一个明确标注的简化处理函数追踪请求中的局部变量和对象。理解请求结束后哪些对象还活着，再看原材料中的独立堆耗尽实验。它能解释为什么服务器明明还有内存，Java 仍会报告内存不足。

## 二、核心知识速览

| 对象或现象 | 对应问题 |
|---|---|
| JDK、JRE、JVM | 编译和诊断用什么工具，字节码在哪里运行 |
| 进程、监听、HTTP | 程序是否存在，是否在正确端口服务，真实路径是否响应 |
| 堆、栈、堆外 | 对象、调用帧和进程其他内存分别占用哪里 |
| Java heap space | 在堆上申请对象失败，结合留存对象和堆上限检查 |
| 内核或 cgroup OOM | 核进程所处范围的限制及内核杀进程证据 |

**B · 必须理解**　先问故障停在哪一步。连 HTTP 请求都送不到时，先核进程和监听。如果 JVM 已经报告对象分配失败，就查堆及对象的引用链。如果进程直接消失，就到操作系统侧查终止记录。

## 三、从 Java 源码到 Linux 上的 Java 进程

### 1. 字节码、运行时与工具

`javac` 把 Java 源码编译为 .class 字节码，`jar` 能将类、资源和清单打包。`java` 启动器启动 JVM，JVM 加载并校验类。热点路径可由即时编译器 JIT 转成机器指令。适配目标平台的 JVM 能运行兼容的字节码，原生依赖、文件路径和运行时版本仍要按平台验证。

| 工具或组件 | 用途 |
|---|---|
| JDK | 开发工具包，带运行环境及 javac、jar 等工具 |
| JRE | Java 运行环境，含 JVM 和运行类库。Java 8 常有单独分发，后续版本按发行版选择 |
| java | 启动 JVM 执行主类或可运行 JAR |
| jstack | 采集 Java 线程栈 |
| jstat | 采样 JVM 统计信息，例如 GC |
| jcmd | 向支持的目标 JVM 请求诊断，具体命令查目标版本 |

原 Linux 示例以 `java -jar /opt/ops-java/ops-http.jar` 启动。JVM 需要先找到入口类和依赖，才能执行监听端口的代码。普通 JAR 也可能需要另外指定 classpath 和主类。宿主用 PID 标识运行这个 JAR 的进程，进程终止时其中的 JVM 也结束。接下来就用这个 PID 将命令行和监听关联起来。

### 2. 区分版本、命令路径和包索引

**C · 能够查阅**　在目标运行用户的环境先只读确认。原实验 `java`、`javac` 均报告 `1.8.0_504`，命令入口 `/usr/bin/java`。若入口为符号链接，可继续用 `readlink -f` 查最终路径。终端与服务的环境可不同。

~~~bash
java -version
javac -version
command -v java
command -v javac
command -v jstack
~~~

`command not found` 时核 PATH、用户环境与是否安装。APT 环境用 `dpkg -l` 查看已安装包，`apt-cache search openjdk` 查索引已有候选。原记录曾遇到 `Unable to locate package`，随后安装 Java 8。核发行版、仓库和包名，获准刷新时使用 `apt update` 更新索引。`UnsupportedClassVersionError` 要核编译目标与运行时兼容性。`Unable to access jarfile` 则用 `ls -l` 查真实路径、属主与运行用户能否读取。

### 3. 按进程、监听和 HTTP 三层验证

**A · 必须熟记**　先找到运行目标 JAR 的 PID，再查这个 PID 是否监听预期地址和端口，最后用该地址请求实际路径。以下沿用原 Ubuntu 回环实验的检查顺序，另为 curl 加了 5 秒时限。在已确认的实验来宾执行，需要时由获准的管理员查看监听所属进程。

~~~bash
ps -ef | grep '[j]ava'
sudo ss -lntp | grep ':18080'
curl -i --max-time 5 http://127.0.0.1:18080/health
~~~

第一条查命令行中的 JAR 路径及对应 PID，避免把其他 Java 进程算进去。第二条核准确的本地地址、端口及进程，筛选结果仍须核完整字段。第三条检查 HTTP 状态及正文。原实验观察如下，省略其余响应头。

~~~text
HTTP/1.1 200 OK

OK
~~~

| 查看什么 | 示例读法 |
|---|---|
| 进程 | 已核准目标主机上用 `ps -ef` 查 Java 启动行、用户和 JAR 路径 |
| 监听 | 用 `ss -lntp` 查 TCP 监听，核地址、端口及与 PID 的对应，显示进程信息可能需权限 |
| 请求 | 从相应网络位置用 `curl -i --max-time 5 http://127.0.0.1:18080/health` 读状态和内容 |

`ps -e` 枚举全部进程，`-f` 使用完整格式。`ss -lntp` 依次选监听、数字地址、TCP 和进程字段。`curl -i` 显示响应头。

监听 `127.0.0.1:18080` 时，客户端需要能到达同一网络命名空间内的回环入口。监听 `0.0.0.0:18080` 时，还能接受发往本机 IPv4 接口的连接。其他主机能否到达，要结合路由、防火墙及端口映射。

进程已出现但 `Connection refused`，优先查是否完成监听，以及地址和端口能否对上。404 查路由，500 查应用执行日志，`curl: (3)` 查 URL 格式。回环健康接口通过后，再从使用方的实际路径请求业务接口。

## 四、对象留在堆里，调用帧留在线程栈上

### 1. 堆、栈和 JVM 进程内存

现在把刚才的 `/health` 请求拆成两个教学步骤。假设处理方法 `handleHealth` 调用 `buildBody` 生成响应字节，再把字节交给 HTTP 输出。方法名与对象关系是讲解用的，不取自原 JAR 的源码。

~~~text
线程进入 handleHealth，建立对应栈帧
    调用 buildBody，建立新栈帧，在堆中分配响应数组
    buildBody 返回，内层帧撤销，外层仍持有返回的数组引用
handleHealth 写完 OK 并返回，外层帧随后撤销
~~~

栈帧保存局部变量及本次调用的信息。引用可以保存在帧里，数组对象通常在堆里。如果输出也已用完数组，且没有其他地方保存它的引用，这个对象就可以在后续 GC 中被回收。深递归会累积栈帧，耗尽栈时可能出现 StackOverflowError。

`-Xms` 和 `-Xmx` 在原 HotSpot 实验分别设置初始和最大 Java 堆。线程栈、类元数据、JIT 代码缓存、直接缓冲区与 JVM 原生分配等还会占用进程内存。JDK 8 HotSpot 类元数据使用 Metaspace。RSS 描述当前映射的驻留页，口径也不同于堆上限和 cgroup 总内存。计划容器内存时给这些开销留余量。

### 2. GC Roots 与保留数组

**B · 必须理解**　垃圾收集器从线程、运行时持有的类或其他根引用等 GC Roots 追踪对象。强引用链仍可到达的普通对象通常仍被保留，局部方法结束后也要看是否另有引用。GC 回收不可达对象，使堆空间可复用。

再看一个变化。假设服务为调试把每次响应留在长期存活的列表中，即使请求结束，仍可能沿着「GC Root → 列表 → 响应数组」找到它。原笔记的独立程序 HeapOomDemo 用下面的循环单独验证了这个机制。每次分配约 1 MiB 并保留引用，暂停约 100 ms 只会减慢增长。原 HTTP 示例没有进行这项变更。

~~~java
List<byte[]> blocks = new ArrayList<>();
while (true) {
    blocks.add(new byte[1024 * 1024]);
    Thread.sleep(100);
}
~~~

## 五、从错误文本及系统日志区分内存故障

### 1. 原 32 MiB 堆耗尽实验

堆内存实验用历史命令 `timeout 20s java -Xms16m -Xmx32m HeapOomDemo > heap-oom.log 2>&1` 运行独立测试类。复做前，可用 JDK 8 将四.2 的核心循环放入有 `main` 入口的 `HeapOomDemo` 并编译，确认当前类路径能加载它。自行补齐的测试类可能得到不同的栈行号。

GNU timeout 到时默认发 TERM，重做放在有资源上限的隔离环境，需要硬时限时再设 KILL 后备。`>` 指向标准输出文件，`2>&1` 将错误也并入该文件，使用新的受限日志路径。实验日志是主线程 `OutOfMemoryError: Java heap space`，栈定位 `HeapOomDemo.java:14`，退出码 1。退出码需与文字及采样时刻一起读。

用同一个测试类对照两份原记录，可看清哪一层先达到限制。

| 原实验条件 | 观察到的结果 | 怎样判断 |
|---|---|---|
| 初始堆 16 MiB，最大堆 32 MiB | 退出码 1，`Java heap space`，堆分配位置在第 14 行。当时 available 约 3.3 GiB，未找到对应内核 OOM Kill | JVM 已启动，堆内对象申请达到这次堆预算 |
| 初始堆 16 MiB，最大堆 256 MiB，组内存上限 96 MiB，无组交换空间 | systemd 记录 `status=9/KILL`，内核日志含 `CONSTRAINT_MEMCG` | 操作系统先触发控制组的限制 |

第二份实测的完整检查记录见 [cgroup 限制与 OOM 取证](../../04-操作系统/Linux/cgroup%20限制与%20OOM%20取证.md)。

### 2. Java OOM 类型与采集对象

| 错误线索 | 下一步 |
|---|---|
| Java heap space | 核堆大小、实际请求量、GC 后留存对象与引用链 |
| GC overhead limit exceeded | 大量时间花在 GC 且回收甚少，结合 GC 日志和负载 |
| Metaspace | 核类加载器、类数量和元数据上限 |
| Direct buffer memory | 核直接缓冲区、堆外分配和归还 |
| unable to create native thread | 核线程数、进程及容器限制、栈和原生内存余量 |

要判断对象为什么堆积，先核故障时间和运行参数。原笔记举了三种情况。只配 128 MiB、正常负载实际需要约 512 MiB 时，复核堆预算和代表性负载。一次加载大集合或并发突然增高时，看增长是否只发生在该时间窗。相似负载下，GC 后留存仍逐轮升高时，再追缓存或其他长期引用。持续留存只是线索，确认对象已无使用需求仍被持有，才支持泄漏判断。

**C · 能够查阅**　Heap Dump 用于看堆对象、占用和引用链。采集前核空间、停顿影响、权限和受限存储。HotSpot 可预先配置 `-XX:+HeapDumpOnOutOfMemoryError` 和 `-XX:HeapDumpPath=/path/to/dumps`，放在主类或 `-jar` 前。将路径换成批准且可写的专用绝对目录，先核该版本会在哪些 OOM 条件下生成转储，再对齐 JVM 日志与文件时间。原实验未采 Heap Dump。

线程栈用于看调用、状态及锁，取证步骤见 [高 CPU 线程定位](高%20CPU%20线程定位.md)。

## 六、复习与资料依据

1. 安装了 Java 后为什么仍可能无法启动 JAR？核命令、JAR 路径权限、入口、依赖与字节码版本。见第三章。
2. 集合仍引用数组，为什么调小每秒分配次数不能释放内存？对象的可达性没变，见四.2。
3. 堆上限 32 MiB，进程 RSS 是否必在 32 MiB 内？线程栈和堆外资源还有占用，结合四.1 和第五章判断。
4. 用同一个 HeapOomDemo，为什么一次退出 1，另一次被内核杀掉？从日志中的堆错误、控制组限制及内核记录判断哪一层先触发。见五.1。

实测来自 Java 运行环境检查、HTTP 接口验证和堆耗尽实验。 [Java 8 开发工具](https://docs.oracle.com/javase/8/docs/technotes/tools/) · [Java 8 内存故障排查](https://docs.oracle.com/javase/8/docs/technotes/guides/troubleshoot/memleaks002.html)
