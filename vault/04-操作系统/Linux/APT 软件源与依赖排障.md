---
title: APT 软件源与依赖排障
type: 操作指南
domain: 操作系统
status: 维护中
tags:
  - Ubuntu
  - APT
  - 软件包
  - DNS
---

# APT 软件源与依赖排障

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

在 Ubuntu 上卸载 `tree` 后，`command -v tree` 还显示 `/usr/bin/tree`。这条路径是当前 Bash 记住的，包管理器已经把程序删掉了。排查 APT 时也经常看到类似的时间差：本地索引里能选出一个版本，此刻仓库或其中的包却可能不可达。

一次安装会经过几个对象。APT 按软件源取索引，用索引选版本并解决依赖，再交给 dpkg 修改本地安装状态。程序真正能跑起来，还要经过 Shell 的路径解析与应用自己的启动过程。按实际错误出现的那一层检查，能解释很多看似冲突的读数。

## 二、核心知识速览

| 想回答的问题或错误 | 使用的证据 |
|---|---|
| 本地装了没有 | `dpkg -s 软件包` 的状态字段 |
| 当前候选版本来自哪里 | `apt-cache policy 软件包`，再核本地索引更新结果 |
| 包没了，Shell 仍找到路径 | 文件是否存在、`hash -t` 的 Bash 缓存 |
| `Temporary failure resolving` | 报错里的仓库主机名、系统解析和当前网络 |
| `Connection timed out` | 实际目标或代理连接、TCP 及路径 |
| `404 Not Found` | 完整请求 URL、代号、镜像索引与包文件 |
| `Unmet dependencies` | 需要与候选版本、依赖求解计划、实际 hold 状态 |

## 三、先确认本地已装、更新索引与候选三件事

### 1. dpkg 记安装，APT 从索引选仓库版本

- `dpkg` 查询和操作本地 Debian 包，`dpkg -s` 读安装状态和版本。
- `apt` 负责安装、升级与卸载，按索引解出依赖。`apt-get update` 或 `apt update` 获取索引，`apt upgrade` 才尝试批量升级已安装的包。
- `apt-cache policy` 看已装、候选和版本来源；`apt-cache depends` 看声明的依赖。
- `apt-mark` 管手动或自动安装标记以及版本保持；`apt-mark showhold` 查被明确保持的包。

软件源地址、套件代号及组件见 `/etc/apt/sources.list` 或 `/etc/apt/sources.list.d/`。旧 Ubuntu 常有 `.list`，Ubuntu 24.04 默认的官方源在 `ubuntu.sources`，采用 deb822 格式。查看系统版本、实际启用条目、架构和企业批准的签名信任配置。若更新部分源失败，还要读完整警告，旧索引可能被继续使用。

### 2. 沿原 tree 实验查看和验证

~~~bash
dpkg -s tree
apt-cache policy tree
~~~

原实验 `dpkg` 显示 `Status: install ok installed` 和 `Version: 2.0.2-1`。同一时刻 `Installed` 与 `Candidate` 为 2.0.2-1，来源是 `cn.archive.ubuntu.com` 的 `jammy/universe`。有候选版本意味着当前索引能选出结果，当下到仓库的网络和包内容还需单独验证。

Ubuntu 来宾的软件源检查实际用 `sudo apt-get update` 访问清华镜像与 Ubuntu 安全更新仓库，读到 `Reading package lists... Done`。以下是同类 Ubuntu 环境中另做的隔离安装流程，用于验证仓库索引、包与命令之间的关系。先对有权维护的来宾核仓库、签名、原包和待修改依赖，再按批准的包变更执行。

~~~bash
sudo apt update
~~~

先读全部输出，确认实际要用的目标源和包索引更新成功，没有忽略而沿用旧索引的失败项。回查 `apt-cache policy tree` 和 `sudo apt -s install tree` 的拟变更。异常先查清，执行计划符合批准范围再继续。

~~~bash
sudo apt install tree
tree --version
dpkg -s tree
command -v tree
~~~

以已知的小目录运行 `tree -L 1 目录` 可以进一步验功能。若怀疑当前环境缺基础命令，用下列检查在当前 Shell 逐个确认能否定位命令。找到命令后，再分别检查版本和实际功能。

~~~bash
for cmd in ssh curl git python3 sudo lsblk; do
    command -v "$cmd" || echo "$cmd 未找到"
done
~~~

### 3. 模拟卸载看影响，再决定真正移除什么

~~~bash
sudo apt -s remove tree
~~~

`-s` 模拟计划，不做计划里的包变更。原实验的摘要为 `1 to remove`，并列出 `Remv tree [2.0.2-1]`。实际环境离开模拟到执行之间，包状态与索引可能变化。变更前保存包版本、源和必要配置，重新确认计划。`remove` 一般保留受管理的配置文件，`purge` 进一步清理这类配置，`autoremove` 根据自动依赖状态去掉现在不再需要的包，尤其要查会移除的列表和真实业务依赖。

## 四、原故障：卸载成功，Bash 仍返回旧路径

原真实卸载 `tree` 后，`apt-cache policy tree` 显示 `Installed: (none)`，而 `ls -l /usr/bin/tree` 得到 `No such file or directory`。同一 Bash 会话里 `command -v tree` 还返回这个路径。原因是命令路径缓存。用 `hash -t` 查缓存，再用 `hash -r` 清除当前 Bash 会话缓存。

~~~bash
hash -t tree
hash -r
command -v tree
tree --version
~~~

清除后原记录的 `command -v` 不再给路径，运行也提示命令不存在。若清除后仍给出另一个位置，则核 PATH 中别的安装、别名或函数。原实验之后重新安装 `tree` 并确认命令可用。这次不需要重装 Bash，也没有更改软件源。

## 五、按错误先定位 DNS、TCP 还是 HTTP

### 1. Temporary failure resolving：先拿到仓库主机的地址

~~~bash
getent ahostsv4 archive.ubuntu.com
resolvectl query archive.ubuntu.com
~~~

第一条经系统名称解析路径看 IPv4，第二条适用于 systemd-resolved，显示对应解析结果。实际替换为失败 URL 的主机名或代理主机。继续核本机地址、路由、DNS 配置和服务器可达性，见[DNS 域名系统](../../03-计算机网络/DNS%20域名系统.md)。

### 2. Connection timed out：先确定实际连的是镜像还是代理

原笔记用下面的 URL 讲解，替换为出错的真实仓库地址及协议。`-I` 发 HEAD 请求读响应头，`-v` 输出连接等诊断信息，`--connect-timeout 5` 限制连接阶段时间。它只测试 curl 的请求，要核 APT 与 curl 是否使用相同代理及路径。

~~~bash
curl -v --connect-timeout 5 \
  -I http://archive.ubuntu.com/ubuntu/dists/jammy/InRelease
~~~

需要时在获准主机用 `tcpdump` 对这次请求做被动短捕获。原笔记使用 `sudo tcpdump -ni any 'tcp port 80'` 作为隔离环境的例子。`-n` 避免地址反查，`-i` 选接口。现场限定到实际出站接口、批准的仓库或代理地址和实际端口，按短窗口停止。下面是模板，替换各占位值；`-c 20` 指定最多捕获 20 个匹配报文。

~~~bash
sudo tcpdump -n -i eth0 -c 20 'host 192.0.2.40 and tcp port 443'
~~~

只看到 SYN 重传说明这个位置未见握手回来，还需结合路由、过滤、抓包位置和远端响应。看到 SYN-ACK 后继续看握手后续和 HTTP 证据。见[TCP 抓包与双向定位](../../03-计算机网络/TCP%20抓包与双向定位.md)。

### 3. 404 已获 HTTP 应答，再查资源、索引和仓库代号

404 说明远端或代理可以回 HTTP，但请求资源没找到。保存完整报错 URL，核操作系统的发布代号、源的路径、组件、索引状态及镜像同步。若是包路径 404，常见原因是本地索引还指向已轮换的文件。经授权更新正确源的索引，检查各项更新结果并复测目标包。若失败的是发布文件，先核该仓库是否支持这个发行版和组件。保持签名校验和批准的仓库信任规则。

## 六、依赖冲突如何读 apt 的求解计划

原教学例子是假想的 `example-app` 需要 `libexample >= 2.0`，当前计划选 `1.5`。错误里的 `is to be installed` 说的是将要选择的版本，已经装在本机的版本另查。先取完整错误和候选来源，核系统与第三方源代号是否一致、优先级与安装状态。出现 `you have held broken packages` 时，再独立查询是否真有保持项。

~~~bash
apt-cache policy libexample
apt-cache depends example-app
apt-mark showhold
sudo apt -s install example-app
~~~

例子包名用于讲解。现场换成实际失败对象。`policy` 说明当前候选与来源，`depends` 给声明依赖，`showhold` 给保持状态。模拟输出需要读要安装、升级、移除或改变哪些相关包。若计划影响正在运行的服务，先对版本兼容、配置、数据和可用的恢复操作做评估。混用系统发行版或强制覆盖会让依赖状态更难追踪。

按变更流程选维护窗口，备份须恢复的配置和数据，记录包及版本、仓库及依赖计划。变更后从 `dpkg -s`、版本命令和实际业务分别检查。原记录安装、模拟卸载、真实卸载、路径缓存及重新安装为实测，DNS、TCP、HTTP 和依赖各故障主要为推演。

## 七、复习与资料依据

1. `apt-cache policy` 能显示候选版本，但下载失败，候选来自哪里？

   当前索引可能是本地旧缓存。回查更新结果和真实报错路径，见三.2、第五章。
2. **B · 必须理解**　`Installed: (none)` 但 `command -v` 返回 `/usr/bin/tree`，怎样查？

   对照文件是否存在和 `hash -t`，清当前 Bash 路径缓存后重试。见第四章。
3. `libexample` 的候选版本小于依赖需求，下一步如何确认风险？

   核索引来源、版本、声明依赖与真实保持状态，先模拟并读完整变更列表。见第六章。

依据是 Ubuntu 来宾的软件源与工具检查，以及 APT 安装和 Bash 命令查找的原实验记录。本轮未连接仓库、抓包、安装或卸载软件。

- [Ubuntu 软件源格式](https://documentation.ubuntu.com/release-notes/24.04/) · [Debian apt-get 手册](https://manpages.debian.org/bookworm/apt/apt-get.8.en.html) · [Debian apt-cache 手册](https://manpages.debian.org/bookworm/apt/apt-cache.8.en.html)
