---
title: Dockerfile 与镜像构建
type: 机制与原理
domain: 虚拟化与容器技术
status: 维护中
tags:
  - Docker
  - Dockerfile
  - BuildKit
  - 镜像
---

# Dockerfile 与镜像构建

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

两台服务器要部署同一个 Java JAR。如果每台机器手工挑 JRE、安装命令和文件，应用即使使用相同版本的代码，也可能在不同环境表现不同。Dockerfile 将基础环境、依赖、应用文件和默认启动方法写成可复查的构建过程，最后得到镜像。

构建失败时先看失败的那一步。找不到 `app.jar`、拉取基础镜像连接被拒绝、Java 运行时参数不兼容，分别属于上下文、构建网络和启动环节。本文用黑马点评（HMDP）Java 应用的镜像说明这些步骤，再看 Ubuntu 如何通过代理访问 Docker Registry。

## 二、核心知识速览

| 问题 | 先看哪份证据 |
|---|---|
| JAR 会放在哪里、由谁运行 | Dockerfile 的 `WORKDIR`、`COPY`、`USER`、入口与默认参数 |
| `COPY` 提示找不到文件 | 构建上下文的根目录、文件名与 `.dockerignore` |
| `failed to solve` | 继续找具体失败步骤和该步原始日志 |
| 基础镜像拉取失败 | 核实际 Docker Engine 或构建器、DNS、访问路径与代理 |
| 相同标签的实例是否同版本 | 本地镜像 ID、部署镜像及可查的仓库摘要 |
| 两个镜像各显示 562 MB | 用磁盘统计查共享和独占数据，不直接将显示值相加 |

## 三、同一个 Dockerfile，构建和运行先后发生哪些动作

### 1. 原项目把 Java 8 环境和 JAR 一起封装

以下是原实测构建文件。先核 JAR 的编译版本能在该 Java 运行环境执行；版本、基础镜像和系统依赖应按实际交付标准确定。

~~~dockerfile
FROM eclipse-temurin:8-jre-jammy

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 hmdp \
    && useradd --uid 10001 --gid 10001 --create-home hmdp

WORKDIR /app
ENV JAVA_TOOL_OPTIONS="-Xms128m -Xmx768m"
COPY --chmod=0444 app.jar /app/app.jar
USER 10001:10001
EXPOSE 8084
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
CMD ["--spring.profiles.active=lab", "--logging.level.com.hmdp=INFO"]
~~~

`RUN` 在镜像构建时执行。在这里刷新索引、只装必要工具，并在同一层清理不再需要的包索引、创建专用账户。`WORKDIR` 确定后续工作目录，`COPY --chmod=0444` 复制只读 JAR。`USER 10001:10001` 让运行时切到专用 UID/GID。`EXPOSE 8084` 是声明，实际向宿主机发布端口需配置发布规则。

### 2. 入口负责运行应用，默认参数可以覆盖

镜像创建容器并启动时，exec 形式的 `ENTRYPOINT` 加上 `CMD` 给出默认调用。

~~~bash
java -jar /app/app.jar \
  --spring.profiles.active=lab \
  --logging.level.com.hmdp=INFO
~~~

这不属于镜像构建阶段。`docker run 镜像 参数` 在该 exec 形式中用运行时参数替换 `CMD`，传 `--entrypoint` 可以换入口。直接让 Java 做主进程有利于接收停止信号，是否能优雅关闭还要看程序实现。见[容器架构与生命周期](容器架构与生命周期.md)。

| 其它指令 | 什么时间要看 |
|---|---|
| `FROM` | 选定起始镜像版本和平台 |
| `ADD` | 有自动解包等额外行为。复制清楚的本地文件通常选 COPY |
| `ARG` | 传构建参数，不应用来传凭据 |
| `ENV` | 设置镜像环境，可供后续构建及容器默认环境 |
| `LABEL` | 记录版本、来源等元数据 |

真实密码和令牌不应进入上下文、构建参数、镜像配置或历史。原 `JAVA_TOOL_OPTIONS` 设堆参数，实际内存需留出本地分配和线程等空间。

## 四、构建上下文和镜像缓存怎么读

### 1. 点号指定构建范围，用白名单限制内容

~~~bash
docker build -t hmdp-app:v1 .
~~~

`-t` 指构建结果的镜像引用，末尾 `.` 把当前目录当构建上下文。默认 `COPY` 只能读进入上下文的那些文件。原项目在上下文根目录使用下列白名单规则，避免把 `.env`、备份和日志传给构建器，也减少复制量。

~~~text
*
!Dockerfile
!app.jar
!.dockerignore
~~~

所以在错误目录执行或忽略规则排除 JAR，会在 `COPY` 阶段失败。收集完整报错，核文件和过滤规则，再查 `RUN` 命令、外部依赖与代理，不用先清掉构建缓存。

### 2. 先构建变得慢的依赖，再重建常变的应用层

BuildKit 可以复用输入没变的步骤。原文件将 Java 基础镜像和常用依赖放前面，JAR 放后面。更新 JAR 时通常只需重建相关步骤及后继。这不保证所有构建都会复用，例如基础镜像、输入或构建器不同。

~~~bash
docker build --progress=plain -t hmdp-app:v1 .
docker images hmdp-app
docker history hmdp-app:v1
docker image inspect hmdp-app:v1
docker system df -v
~~~

构建日志 `CACHED` 表示复用，相应导出与命名行证明产生本地结果时应核最终引用。`docker history` 看指令和层，输出在分享前需审查敏感内容。`docker image inspect` 报镜像 ID、用户与默认入口，不是当前容器的实际参数。原 `v1`、`v2` 均显示 562 MB。镜像可共享层，`docker system df -v` 的 `SHARED SIZE` 和 `UNIQUE SIZE` 细分共享与独占。`docker system df` 汇总的 `RECLAIMABLE` 是工具估计的可回收量，仍须核业务是否依赖这些版本。

### 3. 镜像标签、ID 和仓库摘要各用于什么

标签可以改指另一镜像，便于日常引用。Image ID 是本地镜像的内容标识，可以因 LABEL 等配置改变而变化，即使文件层没有变化。仓库 Digest 用来精确引用仓库对象，注意多平台镜像列表与单平台清单层次。部署记录同时保留项目版本、标签及实际标识，可以判断回退版本。

`docker tag` 新增名称引用，`docker push` 向指定并获准的仓库上传，`docker pull` 从指定仓库下载或复用可用层。传输成功时通常能见 `digest: sha256:...`，`denied` 或 `unauthorized` 则查仓库路径、实际凭据和授权。原交付主要使用本地镜像，没有完成真实仓库推送演练。

## 五、基础镜像连接被拒绝，先找真正外连的进程

### 1. 当前 Shell 能上网，不能代替 Engine 和构建器验收

`docker pull` 的客户端通过 API 发送请求，通常由所连 Engine 外联 Registry。构建基础镜像有时由独立 BuildKit 构建器取回。当前 Shell、Engine 和构建器可能存在不同的代理、地址空间和 DNS。首先确定连接的是哪台主机与哪个构建器。

~~~bash
env | grep -i proxy
sudo systemctl show docker --property=Environment
docker buildx version
docker buildx ls
~~~

第一条查看当前 Shell 环境，第二条查看 systemd 注入到 Engine 服务的环境。这些输出可能含代理认证信息，只在获准的本地场合读取和脱敏。后两条确认客户端插件及构建器。原实验遇到 Buildx 缺失和代理连接被拒绝两个问题，分别处理兼容插件与实际代理监听。基础镜像读取失败和 `RUN` 内访问软件仓库失败，继续查发生在构建的哪一段。

### 2. 原 Windows 回环代理怎样在 Ubuntu 回环地址提供入口

原隔离实验中 Windows 有用于获准仓库的本地代理，监听 `127.0.0.1:7890`。Windows 和 Ubuntu 的 `127.0.0.1` 各指自己。实验者从 Windows 开获准的 SSH 连接，让 Ubuntu 的回环端口 `18090` 把流量交到 Windows 的本地代理。下面保留原命令及端口，登录名用教学值，需已有可信主机和获准转发策略。先核 Ubuntu 的 sshd 有效 `GatewayPorts` 允许这个监听留在回环地址；若服务端配置会强制通配地址，则停止在这一方案之前。

~~~powershell
ssh -o ExitOnForwardFailure=yes -N -R 127.0.0.1:18090:127.0.0.1:7890 labuser@192.168.100.129
~~~

`-N` 表示不执行远程命令。`-R` 使 Ubuntu 的 SSH 服务在允许的回环地址上提供监听，再沿连接回到 Windows 的 7890。`ExitOnForwardFailure=yes` 使转发建立失败时退出，实际绑定和代理健康还要分别查。在 Ubuntu 用 `ss -lnt 'sport = :18090'` 核实际监听为预期回环地址。若看到 `0.0.0.0`、`::` 或其它非回环地址，立即结束本次转发，核允许范围和生效策略。通过绑定核验后才为 Engine 配置这个获准的仓库访问路径。

原来宾的 Engine 通过 `/etc/systemd/system/docker.service.d/http-proxy.conf` 获得 `HTTP_PROXY`、`HTTPS_PROXY`，指向来宾的这个回环代理入口。仅建立端口不会让 Engine 自动选它。修改服务代理前保存原环境及 Unit，查已有容器和变更影响，按批准方式重读或重启，只从预期 Engine 验收。撤销时恢复原配置，关闭实验转发并核所需仓库访问。

原试验访问 Registry API 收到 401，表示经核实请求已到达要求认证的 HTTP 端点；若响应来自中间代理，需要区分其身份。最后真实拉取镜像并运行 `hello-world` 验证。已有本地镜像的容器可能无需重新拉取就能启动，代理连不上也不能直接判断已运行的数据库突然退出。Windows 的辅助批处理曾出现中文乱码，原环境通过文件 UTF-8 和 `chcp 65001` 修复，属于宿主工具问题。

## 六、复习与资料依据

1. **B · 必须理解**　为什么 Dockerfile 中既有 `RUN`，也有 `ENTRYPOINT`？

   `RUN` 准备镜像层，入口只在启动容器时运行。查构建日志与实际容器状态应使用各自的证据。见第三章。
2. 两个标签都显示 562 MB，可以直接按两份独立占用评估磁盘吗？

   需查层的共享及各镜像的独占量，再核部署是否依赖该版本。见四.2。
3. Windows 能通过代理访问镜像仓库，为什么 Ubuntu 的构建步骤仍报连接被拒绝？

   核这个步骤的实际请求发起者、构建器或 daemon 的环境，按所在网络确认回环端口和代理监听。见第五章。

依据是 HMDP 部署时的依赖镜像拉取，以及应用容器化时编写 Dockerfile、利用构建缓存、发布两个镜像版本和排查构建故障的记录。本轮未建立 SSH 转发、配置代理、构建、拉取或上传镜像。

- [Dockerfile 指令参考](https://docs.docker.com/reference/dockerfile/) · [Docker 构建上下文](https://docs.docker.com/build/concepts/context/) · [Docker daemon 代理配置](https://docs.docker.com/engine/daemon/proxy/) · [OpenSSH 命令手册](https://man.openbsd.org/ssh) · [OpenSSH 服务端转发绑定](https://man.openbsd.org/sshd_config#GatewayPorts)
