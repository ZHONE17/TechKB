---
title: journald 与服务日志检索
type: 操作指南
domain: 操作系统
status: 维护中
tags:
  - Linux
  - systemd
  - journald
---

# journald 与服务日志检索

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

用户说「Java 服务刚才打不开」，你登录机器后看到 `systemctl status ops-java` 显示在运行。服务可能已被 systemd 重新拉起，用户报的那段中断还需要从日志还原。先记录报错时间、服务、主机、正在查的启动周期，再看哪份记录讲的是进程退出，哪份记录讲的是应用内部原因。

journal 是 systemd 日志存储，`systemd-journald` 负责接收与保存，`journalctl` 用来读取。systemd 的服务事件、内核消息和进入 journal 的应用标准输出可能同处一个查询接口，却是不同来源的证据。应用自己写入的独立日志文件也要查它自己的路径。

## 二、核心知识速览

| 想回答的问题 | 先取哪类证据 |
|---|---|
| 现在是否在运行、曾经何时恢复 | `systemctl status` 或 `is-active`，再看同一故障时段的服务事件 |
| 重启前还有没有日志 | `journalctl --list-boots`，然后按可用 Boot ID 或偏移查 |
| 服务出现了什么错误 | 先放宽按 Unit 和时间查，再区分优先级与消息文本 |
| 请求到了应用吗 | 当前请求时间、服务日志和应用的入口记录 |
| 应用写入普通文件 | 找日志的真实位置，`tail` 观察，`grep` 定向匹配 |
| 只有 `status=9/KILL` | 说明收到 SIGKILL，继续用内核日志及外部操作记录定位 |

## 三、同一时段，服务管理事件和应用事件分别读

systemd 记录「哪项服务何时启动、何时退出、怎样判定退出、有无再次启动」。应用记录「收到健康检查、打开了哪个端口、访问数据库时遇到了什么」。例如应用在 14:06:30 记录数据库连接失败，systemd 在 14:06:31 看到进程退出。两条时间相邻提供检查线索。是否为同一次进程及同一请求，需要结合进程号、请求上下文、异常栈与随后行为确认。

服务使用的日志位置看实际 Unit 和应用配置。应用标准输出与标准错误若交由 journal 收集，可以和 Unit 事件一起查。有的应用只写 `/var/log/myapp/app.log`，此时直接读文件或到集中采集服务查。以黑马点评（HMDP）为例，排查应对照 Java Unit 的日志、Nginx 错误日志及巡检或备份任务的记录。Nginx 常见的错误日志路径是 `/var/log/nginx/error.log`，仍以该实例的有效配置为准。

## 四、把查询从「最近几条」推进到出错当时

### 1. 先确认正确 Unit、当前状态和日志可见性

从目标主机用批准的身份执行。下面的 `ops-java` 是原实验的服务名。

~~~bash
systemctl status ops-java
systemctl is-active ops-java
sudo journalctl -u ops-java -n 50 --no-pager
~~~

`-u` 按指定 Unit，`-n 50` 取最近 50 条记录，`--no-pager` 直接输出。`sudo` 仅在当前账号需要且获准提升时使用。`is-active` 的 `active` 是当前状态。假设 14:00 启动失败、14:05 才成功，现在状态正常仍应该按 14:00 的日志追查用户遇到的故障。

### 2. 再按本机启动周期和时间收窄

~~~bash
sudo journalctl --list-boots
sudo journalctl -u ops-java -b --no-pager
sudo journalctl -u ops-java --since "10 minutes ago" --no-pager
sudo journalctl -u ops-java \
  --since "2026-11-08 14:00:00" \
  --until "2026-11-08 14:30:00" \
  --no-pager
~~~

`--list-boots` 根据日志列出可查的开机周期，时间列是保留消息的首末时间。`-b` 默认当前启动，`-b -1` 对应列表里上一条可查的启动。

`--since` 和 `--until` 分别定起止。上面两条时间命令选最近 10 分钟和原笔记的指定区间。调查跨主机或从监控平台回查时，先对齐时区；需要在统一 UTC 读数下查询时，给输入明确时区并以 `--utc` 输出。

本次开机或上次开机是否留有日志取决于存储与保留配置。`/run/log/journal` 常用于易失存储，`/var/log/journal` 常用于持久存储。应用自己的文件日志独立存在，不能靠是否见到旧 Boot ID 判断它的留存。

### 3. No entries 先逐项放宽，分清 PRIORITY 和 MESSAGE

遇到 `No entries`，把可疑过滤器逐个暂时去掉。核 Unit 名、主机、时间、启动周期、日志源及权限，再核保留和优先级。如果仍无结果，记录当前证据缺口，并到真正写入的来源查。

~~~bash
sudo journalctl -u ops-java -p err --no-pager
sudo journalctl -u ops-java -g 'ERROR|Exception|Failed' --no-pager
~~~

`-p err` 筛选结构化 `PRIORITY` 为错误或更严重的记录。应用输出里的 `ERROR 数据库连接失败` 可能仍以更普通的优先级写入 journal。

`-g`（`--grep`）查看 `MESSAGE` 字段的模式，单引号中的 `|` 连接多个匹配项。外面再加时间条件可以减少误读旧错误。在没有 `-g` 的版本中，可把日志输出交给 `grep` 进行文本匹配。

## 五、复测时跟踪新记录，检索旧记录时保留异常上下文

### 1. 复测一条健康检查，从请求走到日志

原记录在一个终端跟踪 `ops-java`，在同一台实验主机的另一个终端请求健康接口。`127.0.0.1` 指本机，请使用自己获准的健康探针和目标服务。

~~~bash
sudo journalctl -u ops-java -f
~~~

~~~bash
curl http://127.0.0.1:18080/health
~~~

`-f` 是 follow，会等待追加日志。健康请求可能出现「收到健康检查请求」这类消息。原文明确验证过 Ctrl+C 关闭跟踪时服务仍运行，未附该健康请求对应的日志输出样本。如果复测没有新记录，核请求实际走到的实例、应用是否记录该接口及采集位置。

### 2. 文件与管道的 grep、tail 各处理哪一部分

~~~bash
sudo journalctl -u hmdp -n 80 --no-pager
sudo journalctl -u hmdp -n 120 --no-pager |
  grep -Ei 'redis|mysql|timeout' |
  tail -n 15

tail -n 30 app.log
tail -f app.log
~~~

管道先取 HMDP 最近 120 个 journal 记录的显示。`grep -E` 用扩展正则，`-i` 忽略大小写；最后一段只留末尾 15 个匹配输出行。常规 Bash 管道成功通常只反映最后命令的退出状态，需要时分别确认查询和匹配是否成功。

关键词给出位置后，回到完整时段查异常开头、`Caused by`、请求与上下文。最后两条针对当前目录中的文件。`tail -n 30` 读末尾 30 行，`tail -f` 继续读打开的文件。轮转后核它是否仍在跟踪旧文件。

| grep 参数 | 该怎样读 |
|---|---|
| `-F` | 把模式按固定字符串匹配 |
| `-n` | 显示输入中匹配行的行号 |
| `-c` | 统计匹配行数 |
| `-q` | 不输出匹配行，调用者读取退出状态；0 有匹配、1 无匹配，错误要单独处理 |

## 六、看到 9/KILL 要继续核谁终止了进程

假设服务日志只有 `Main process exited, code=killed, status=9/KILL`。这说明主进程被 SIGKILL 终止。可能涉及管理员、平台进程或内核 OOM。还要按同一启动周期和故障时段查内核或资源控制记录。

~~~bash
sudo journalctl -k -b --no-pager
~~~

`-k` 查询内核消息，`-b` 为本次开机。如果故障在上次开机，应从 Boot 列表改用对应偏移或 ID。找到明确的 OOM 证据再核实际内存和服务资源边界，见[进程、负载与内存诊断](进程、负载与内存诊断.md)。取证后用原入口验证当前服务，并追看是否有新的异常。管理过程见[systemd 服务管理](Linux%20systemd%20服务管理.md)。

## 七、复习与资料依据

1. 服务当前已 `active`，用户说五分钟前失败。如何用日志核对？

   对比报告时间、最近启动、故障时段的服务与应用记录，再走原请求复测。见三、四章。
2. **B · 必须理解**　应用打印了 `ERROR`，用 `-p err` 为什么可能看不到？

   优先级和消息正文是两个字段。用 `-g` 找文本，并核时间、Unit 和实际日志位置。见四.3。
3. 按 Ctrl+C 退出 `journalctl -f` 以后，要怎样确认服务状态？

   命令只跟踪日志。按原服务名核状态和真实业务；原健康检查实验验证了这一行为。见五.1。

依据是 `ops-java` 的服务日志跟踪实验和 HMDP 的运维日志记录。示意时间、业务异常及 SIGKILL 原因用于讲解。未从实际主机采集日志或变更日志设置。

- [journalctl 手册](https://www.freedesktop.org/software/systemd/man/latest/journalctl.html) · [journald 配置手册](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html) · [journal 字段](https://www.freedesktop.org/software/systemd/man/latest/systemd.journal-fields.html)
