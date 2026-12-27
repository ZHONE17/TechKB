---
title: 高 CPU 线程定位
type: 故障排查
domain: 软件开发与软件工程
status: 维护中
tags:
  - Java
  - Linux
  - CPU
---

# 高 CPU 线程定位

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

Java 进程的 CPU 很高时，可能只有一个线程在持续执行，也可能多个工作线程同时变忙。Linux 能告诉你哪个线程消耗 CPU，Java 的线程转储能告诉你那个线程调用了哪些方法。把两份读数用同一次运行的线程 ID 接起来，就能从整机症状追到代码。

## 二、核心知识速览

| 证据 | 含义 |
|---|---|
| PID | 从 Linux 选择待调查的 Java 进程，也是 jstack 的附加目标 |
| TID | 从该进程的线程列表取到的 Linux 线程号 |
| nid | 原 HotSpot 线程转储中的十六进制本地线程号 |
| CPU 与线程状态 | 前者来自时间窗口，后者是采样时的状态，要按实例和时刻比对 |
| 栈帧 | 定位采样中的方法、文件与源码行，再回看负载和调用路径 |

## 三、用 Linux 采样从 PID 找到热 TID

### 1. 核实目标进程与 CPU 口径

先用 `top` 和 `uptime` 观察整机 CPU 与负载，再定位消耗来源。Linux 的 CPU、负载和内存通用读法见 [进程、负载与内存诊断](../../04-操作系统/Linux/进程、负载与内存诊断.md)。用 `ps -eo pid,lstart,user,pcpu,comm --sort=-pcpu` 查看候选进程、启动时间和用户。ps 的 %CPU 是进程生命周期平均。top 的刷新读数用于观察区间消耗，连续看数次，并考虑 CPU 核数以及 top 的显示模式。确认 Java 是该时段的消耗来源后，再进入线程层。

### 2. 线程视图与 PID、TID 对照

在 Linux 上，原 Java 8 HotSpot 的平台线程对应本地线程。`top -H -p "$java_pid"` 限定已批准的 Java 进程并切到线程视图，此时 PID 列显示各线程的 TID。交互 top 可用 H 切换线程显示。批量采样可用 `top -b -H -d 1 -n 3 -p "$java_pid"`，`-b` 输出非交互文本，`-d` 给刷新间隔，`-n` 限制快照数。首屏与后续刷新观察窗口不同，优先对照多轮刷新。若用默认 Irix 模式，单线程约 100% 通常相当于占用一个逻辑 CPU 的时间份额。

`ps -L -p "$java_pid" -o pid,tid,pcpu,comm` 列线程，PID 对应进程，TID 对应线程。热度采样时同时记时间戳、进程启动时间和可见命名空间。在容器中诊断用同一 PID 视图，进程重启后重新取号。

原第一轮使用 `top -H -b -d 1 -n 2 -p 38837`，截取的读数如下，省略用户列。

~~~text
PID    %CPU COMMAND
38852  99.9 cpu-burn-worker
38837   0.0 java
38838   0.0 java
38839   0.0 GC task thread#
~~~

命令里的 `-p 38837` 选择 Java 进程，输出第一列在线程视图中显示线程编号。这里应带走两个读数。用 `38837` 附加 JVM，用 `38852` 找转储中的热点线程。`ps -L` 的两列可以辅助核对两者所属关系。

## 四、用 JDK 转储把线程号连到代码

### 1. 附加目标 JVM，验证转储是否有效

**C · 能够查阅**　附加前确认运行用户、权限、PID 可见性和工具版本与目标兼容。以下片段为 Linux 教学用法，`java_pid` 是已核准实例 PID，`trace_dir` 是已确认属主和空间的受限目录。采样会影响目标，应控制频率和持续时间。转储可能含敏感运行信息，只在获准的终端和目录中查看。

~~~bash
umask 077
trace_file=$(mktemp "$trace_dir/java-threads.XXXXXXXX") || exit 1
if jstack -l "$java_pid" > "$trace_file"; then
    test -s "$trace_file" || exit 1
    head -n 12 "$trace_file"
else
    printf 'jstack 失败，保留受限制的诊断文件。\n' >&2
    exit 1
fi
~~~

`-l` 增加 ownable synchronizer 等锁信息。原实验还用 `ls -lh` 看大小，`wc -l` 看行数，`head` 看转储头。应检查命令退出状态、合法转储头和正文。重定向会先建文件。

第一轮误把热 TID `38852` 传给 jstack，原输出为 `Unable to open socket file: target process not responding or HotSpot VM not loaded`。结合上一步的 PID/TID，先把附加目标纠正为 JVM 进程。若已经核对目标正确，同类消息还要查进程存活、用户权限、命名空间及 JVM 是否允许附加。

### 2. 把十进制 TID 转为 nid

复跑后 Linux 会重新分配编号。原记录要依照两轮分别查。

| 原实验 | JVM PID | 热线程 TID | 转储对应的 nid | 留下的证据 |
|---|---|---|---|---|
| 第一轮 | 38837 | 38852 | `0x97c4` | 线程 CPU 及编号转换 |
| 第二轮 | 本段原记录未列 | 38998 | `0x9856` | 找到测试线程并定位到源码第 13 行 |

以下数值来自实验，现场应换成本轮线程号，并确认 `trace_file` 属于当前目标。

~~~bash
printf '0x%x\n' 38852
printf '0x%x\n' 38998
printf '%d\n' 0x9856
grep -n -A 12 -E 'nid=0x9856([[:space:]]|$)' "$trace_file"
~~~

`%x` 把数值显示为十六进制，`%d` 可读回十进制。`grep -n` 给行号，`-A 12` 附后文，`-E` 使用扩展正则。边界条件避免匹配更长的 nid。找不到时核进程有没有重启、线程是否退出、视图是否一致，再重新采样。

### 3. 从线程头、Java 状态读到业务位置

原第二轮获得如下摘要，`#9` 是 Java 转储编号，`nid` 才用于和本地 TID 对照。栈顶在采样时最接近正在执行的位置，往下是调用者。

~~~text
"cpu-burn-worker" #9 ... nid=0x9856 runnable
java.lang.Thread.State: RUNNABLE
    at CpuThreadDemo.lambda$main$0(CpuThreadDemo.java:13)
    at CpuThreadDemo$$Lambda$1.run(Unknown Source)
    at java.lang.Thread.run(Thread.java:750)
~~~

| Java 状态 | 如何读 |
|---|---|
| NEW | 尚未启动 |
| RUNNABLE | 正运行或可运行，也可能等操作系统资源 |
| BLOCKED | 等待进入或重新进入监视器锁 |
| WAITING | 无指定时限地等待另一个动作 |
| TIMED_WAITING | 带时限地等待，例如 sleep |
| TERMINATED | 执行已经结束 |

**B · 必须理解**　RUNNABLE 是快照状态，CPU 高需同一线程在多次窗口内的采样证据。大量 BLOCKED 时从持锁线程和请求路径找原因。若附加失败或目标栈缺失，先修取证链再判断代码。

## 五、用源码、多次采样和 GC 数据缩小原因

### 1. 原忙循环能解释高 CPU

原隔离实验让名为 cpu-burn-worker 的线程用 `System.nanoTime()` 计经过时间，在约 180 秒内反复判断时限并增加计数。循环期间不主动休眠或等待 I/O。原代码在命名线程的主体中执行以下有界循环，`nanoTime()` 的返回值用于计算经过时间。

~~~java
long end = System.nanoTime() + 180L * 1_000_000_000L;
long count = 0;
while (System.nanoTime() < end) {
    count++;
}
~~~

首轮 top 记录该线程约 99.9%。重启程序后使用第二轮 nid 定位到 `CpuThreadDemo.java:13`。结合源码，热点来自测试线程的持续计算。有限时长的计算循环也会持续用 CPU。

### 2. 现场复查多次栈和 GC 增量

同一运行可先取 3 份栈，间隔约 3 秒并同时记 CPU 快照，按现场允许的诊断负载调整。每次独立保留文件和退出状态。热点若在多次采样中反复命中同一调用路径，结合源码和输入再判断循环、计算、序列化或连接重试。首帧短暂无变化不足以证明死循环，出现变化也需确认工作是否有进展。报表计算、请求并发增长及启动期间 JIT 编译都可能产生正常的高 CPU。确认因果并修复后，用同类请求复测 CPU、延迟和错误率。

原笔记的多次采样是教学方法，改写成下面的 Bash 片段。启动前沿用四.1 的目标及受限目录，每次附加前复核进程的启动时间。任一轮失败即保留已有结果并停止。

~~~bash
: "${java_pid:?}" "${trace_dir:?}"
umask 077
started=$(ps -p "$java_pid" -o lstart=) || exit 1
test -n "$started" || exit 1
for sample in 1 2 3; do
    current=$(ps -p "$java_pid" -o lstart=) || exit 1
    test "$current" = "$started" || exit 1
    snapshot=$(mktemp "$trace_dir/jstack.$sample.XXXXXXXX") || exit 1
    if jstack -l "$java_pid" > "$snapshot"; then
        test -s "$snapshot" || exit 1
        printf '%s %s\n' "$(date -Is)" "$snapshot"
    else
        rc=$?
        exit "$rc"
    fi
    if [ "$sample" -lt 3 ]; then sleep 3; fi
done
~~~

此处 3 秒是相邻两次采集之间的等待，实际间隔还包含附加和取证耗时。继续核转储头，并只将同一运行与相邻时段的线程 CPU 快照交叉对照。

疑似 GC 时，用与目标兼容的 Java 8 工具 `jstat -gcutil "$java_pid" 1000 5` 读取 5 次采样，间隔 1000 ms。YGC 与 FGC 是累计次数，YGCT、FGCT 和 GCT 是相关累计耗时。看同一采样窗的差值，再对照 GC 线程 CPU、堆使用和日志。原补充以 YGC 100→130 示范增量，未进行 GC 专项实测。若整机忙但 Java 并非来源，回到系统调度和资源取证。若应用排队但线程主要等待，继续核连接池、锁和依赖。

## 六、复习与资料依据

1. 为什么 jstack 接收 PID？它附加整个 JVM，再用线程的 nid 读到对应栈。见第四章。
2. 线程重启后仍可用原 nid 搜索吗？先重新确认实例、时间和 TID。见四.2。
3. 如何证明 RUNNABLE 线程确实消耗 CPU？把多次线程 CPU 数据、同次转储和调用路径对齐，再判因。见三至五章。

依据是 Java 高 CPU 线程定位的两轮实验和原始栈摘要。多次采样、GC 与锁分支是诊断方法。 [Java 8 jstack](https://docs.oracle.com/javase/8/docs/technotes/tools/unix/jstack.html) · [Java 8 jstat](https://docs.oracle.com/javase/8/docs/technotes/tools/unix/jstat.html) · [Java 线程状态](https://docs.oracle.com/javase/8/docs/api/java/lang/Thread.State.html)
