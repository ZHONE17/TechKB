---
title: Compose 编排与健康检查
type: 操作指南
domain: 虚拟化与容器技术
status: 维护中
tags:
  - Docker
  - Compose
  - 健康检查
---

# Compose 编排与健康检查

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

在黑马点评（HMDP）容器化实验中，MySQL 和 Redis 已启动，Java 应用也可以返回业务数据，但 App 的健康接口给了 503。原因在于 Actuator 还检查了这个实验环境没有部署的两个组件。理解这类问题，要分清 YAML 能否解析、容器主进程是否持续运行、探针实际检查什么、原业务能否正确工作。

Compose 负责将镜像、网络、卷、环境变量和启动依赖放到一个项目里管理，底层仍由 Docker Engine 执行。这里先把项目的原拓扑和实际作用范围钉住，再解释启动、探针、配置更新和恢复分别怎么验。

## 二、核心知识速览

| 正在核对哪一级 | 用哪一组证据 |
|---|---|
| 镜像 | 构建成功及真正使用的镜像 ID |
| 编排文件 | `config -q` 退出 0、实际项目和有效配置 |
| 容器 | `ps -a` 中的实例、状态、端口，必要时再看 `inspect` |
| 探针 | 探针内容、执行处所、历史结果与依赖是否真的需要 |
| 业务 | 原访问入口的响应、有效权限、返回内容和数据 |
| 变更后是否生效 | 实际容器配置、容器 ID/镜像 ID 或应用自身读数 |

## 三、Compose 如何把原项目的三个服务组合起来

### 1. 先查项目名、配置文件和 Engine

原实验在独立 `docker-app/` 中放 Dockerfile、`.dockerignore`、JAR、`compose.yaml`、`.env`、`config/application-lab.yml` 及备份与证据目录。服务名是 `mysql`、`redis`、`app`；原项目名 `hmdp-docker-lab` 形成诸如 `hmdp-docker-lab-app-1`、`hmdp-docker-lab_mysql_data` 的资源名。切换目录、配置、项目名或 context 都可能选到其它实例，换个项目创建的同名逻辑卷也可能是空卷。

下面在获准 Ubuntu 实验来宾的同一个 Bash 执行。先用 `docker context show` 了解当前设置，再选该来宾本地的 context 与正确目录，确认 `.env` 为该项目的版本。下面显式限定 Engine、项目目录、配置文件和项目名。`project_dir` 是需替换的教学绝对路径；如果部署确实使用其它端点，则应按其批准的范围重新核入口，本示例遇到不同端点就停止。

~~~bash
context=default
project_dir=/srv/docker-app
project_name=hmdp-docker-lab

docker_local() {
    local engine_host
    engine_host=$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}') || return 1
    if [ "$engine_host" != 'unix:///var/run/docker.sock' ]; then
        printf 'Docker 端点不是核准的来宾本地 Socket，停止。\n' >&2
        return 1
    fi
    docker --context "$context" "$@"
}

compose_local() {
    docker_local compose --project-directory "$project_dir" \
      --env-file "$project_dir/.env" -f "$project_dir/compose.yaml" \
      -p "$project_name" "$@"
}
~~~

`compose_local` 是此例在当前 Bash 定义的命令，后文用它固定作用域。`journalctl` 以及对 `127.0.0.1:8085` 的访问仍须在 Engine 所在来宾执行。

### 2. 读结构图，辨认端口、目录、依赖和用量

下面是原 HMDP 配置的选段，展示镜像、原绑定和依赖关系。认证、初始化、环境变量和 MySQL/Redis 探针在此省略，此片段只用于阅读，不能直接部署。

~~~yaml
services:
  mysql:
    image: mysql:8.4.13
    volumes:
      - mysql_data:/var/lib/mysql
    mem_limit: 1g
  redis:
    image: redis:7.2.17-alpine
    volumes:
      - redis_data:/data
    mem_limit: 256m
  app:
    image: hmdp-app:v1
    ports:
      - "127.0.0.1:8085:8084"
    volumes:
      - ./config:/app/config:ro
    depends_on:
      mysql:
        condition: service_healthy
      redis:
        condition: service_healthy
    mem_limit: 1280m
    restart: "no"
volumes:
  mysql_data:
  redis_data:
~~~

应用发布只绑定宿主回环的 8085，容器服务自身使用 8084。`:ro` 使来自宿主的配置目录在容器内只读。命名卷对应数据库和 Redis 的实际目录；在重建前确认当前卷、备份与恢复方案。限制作用到容器组，和 JVM 堆限制的区别见[cgroup 限制与 OOM 取证](../../04-操作系统/Linux/cgroup%20限制与%20OOM%20取证.md)。

### 3. 先通过配置检查，再启动已审批的项目

~~~bash
compose_local config -q
echo $?
~~~

`-q`（`--quiet`）只校验，成功通常无输出。`echo $?` 紧接上一条，返回 0 表示该 Compose 配置检查成功。非零时先修正，完成镜像、挂载和环境变量的核对再启动。原 Compose 校验错误有 `retries` 拼错、`volumes` 缺冒号及服务缩进错误。应用 YAML 自己的重复键错误发生在应用读取配置时，Compose 校验不会替它解析。需要分析合并和变量结果时才在获准环境用 `compose_local config`，它可能展开敏感值。

~~~bash
(
    compose_local config -q || exit "$?"

    if compose_local up -d; then
        compose_local ps -a || exit "$?"
        compose_local logs --tail 100 app
    else
        rc=$?
        compose_local logs --tail 100 app || :
        exit "$rc"
    fi
)
~~~

`up -d` 在后台按配置创建或启动对应项目，也可能因镜像或配置有变化而重建服务。运行这一段前应确认目标、计划和变更授权。括号让流程在子 Shell 中执行，退出码返回调用方。

配置非零时立即停止。`up` 非零时先保留它的退出码，之后读取日志仅用于定位。`up` 成功后，用 `ps -a` 查看包括已停止的实际实例，再看 App 日志。原数据库和缓存的参考读数是 `Up (healthy)`，启动命令返回成功后仍要用实际请求复验。

## 四、状态已经 Up，探针到底检查了什么

### 1. 容器内部探测 8084，宿主上看的是 8085

~~~yaml
healthcheck:
  test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8084/actuator/health"]
  interval: 10s
  timeout: 5s
  retries: 5
  start_period: 30s
~~~

`test` 是实际探测命令，`interval` 是间隔，`timeout` 是单次超时，`retries` 是连续失败的判定阈值，`start_period` 给应用初始化宽限。`curl -f` 将 HTTP 错误转成失败状态，`-s` 减少一般输出，`-S` 保留错误提示。命令在 App 容器内部执行，要有 curl，且要确认 8084 和 Actuator 路径。宿主访问按端口发布配置使用 8085。

`starting` 表示尚在完成健康判定；`healthy` 说明探针当前通过；`unhealthy` 说明失败达到阈值；进程退出则是另一类状态。普通 `depends_on` 管启动顺序，`service_healthy` 等依赖自身探针通过才启动 App。之后依赖若故障，应用自己的重试、超时和故障处理仍然需要。普通 Engine 重启策略也不会仅因容器显示 unhealthy 就让它重启。

### 2. 原实验 503/DOWN，但一项业务接口仍返回 200

先查目标服务的真实容器 ID，不要从相似的项目或旧实例取日志。`ps -a --format json app` 含实例 ID。按服务与时间核实 `appId` 后继续，和同一 Engine 的项目日志对照。健康状态里可查 `Status`、`FailingStreak` 和最近 `Log` 的时间、`ExitCode`、`Output`；未配置探针或已经退出时要按实际情况解释空字段。

~~~bash
compose_local ps -a --format json app
~~~

~~~bash
appId='获准核查的实际容器ID'
docker_local container inspect --format '{{json .State.Health}}' "$appId"
compose_local logs --tail 100 app
curl -i http://127.0.0.1:8085/actuator/health
curl -i http://127.0.0.1:8085/shop-type/list
~~~

`-i` 显示 HTTP 响应头。原 App 业务端点 200，Actuator 503、状态 DOWN。RabbitHealthIndicator 和 ElasticsearchRestHealthIndicator 为未部署组件报 `Connection refused`。`curl -f` 遇 HTTP 503 时常是退出 22；`curl (7)` 则是建立连接失败。未部署的组件在本实验的业务功能已关闭，确认它们不是当前必须的依赖后，实验对外部配置做了这两项调整。

~~~yaml
management:
  health:
    rabbit:
      enabled: false
    elasticsearch:
      enabled: false
  endpoint:
    health:
      show-components: always
~~~

重启 App 后实际恢复 UP。`show-components: always` 是本实验内部诊断设置，正式环境按权限限制内部细节。真实依赖应继续纳入相应健康范围。原另一案例中，MySQL 实际 SQL 查询正常，但探针使用旧密码，容器显示 unhealthy。确认原卷和备份后，应用正确配置并受控重建，探针恢复通过。此时要把探针用的身份、真实数据库登录与卷分别保留证据。

### 3. 从结果明确四层验收

构建验镜像，`config -q` 验编排，`ps`、`logs`、`inspect` 验实际进程及检查项，最后从应用原访问路径验业务和数据。原健康端点恢复到 HTTP 200、`status=UP`，业务端点预期 HTTP 200 并有 `success=true`。数据库连通也需检查业务所需表和数据。即使外层 HTTP 状态为 200，应用结果为失败时仍要按业务错误取证。

## 五、日志和重启策略要读当前容器的实际值

### 1. 按同一故障窗口对照应用、引擎和内核

| 证据 | 原命令及用途 |
|---|---|
| 应用标准输出 | `docker compose logs --since 30m --timestamps app`，对照失败请求与依赖 |
| Engine 日志 | `sudo journalctl -u docker --since "30 min ago"`，查创建、服务与网络 |
| 内核 | `sudo journalctl -k --since "30 min ago"`，查 OOM 或 I/O |
| 容器历史事件 | `docker events --since 30m --until 0s --filter type=container`，从有限的历史事件里核对异常退出及健康状态 |
| Engine 默认日志驱动 | `docker info --format '{{.LoggingDriver}}'`，随后核容器实际配置 |

这里的 `docker events` 行查的是 Engine 容器事件，不包括内核日志。按实际项目与实例过滤结果，分享前脱敏。容器日志驱动通常收集 stdout/stderr；另写文件的应用日志要从实际路径寻找。

~~~bash
docker_local container inspect --format '{{json .HostConfig.LogConfig}}' "$appId"
~~~

原笔记举 `{"Type":"json-file","Config":{}}` 示例。`json-file` 若没有轮转限制，日志可以增长至占满宿主磁盘。按批准的保留策略可以在相应服务配置以下示例，再重建对应容器并核 `LogConfig`。

~~~yaml
logging:
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"
~~~

旧日志会按保留淘汰，实际长期留存需另有归档或集中采集。避免直接删写 Docker 管理的日志文件。该轮转做法为原补充，未专项实操。

### 2. 宿主重启、引擎重启、App 重启影响的层次不同

| `restart` 值 | 行为 |
|---|---|
| `no` | 不按策略自动重启 |
| `on-failure` | 进程异常退出时按设置重启，Engine 重启不能靠这一项恢复 |
| `always` | 自动重启，手动停止后通常在 daemon 重启时重新启动 |
| `unless-stopped` | 类似 always，但保留人工停止意图 |

原来宾被关闭再启动后，三容器为 `Exited (255)`。当时知道实验被人工中断。先 `compose_local ps -a` 查看旧实例，经批准用 `compose_local start mysql redis app` 启动已有容器，原记录成功。App 策略为 `no`，其它两个的具体未恢复原因仍要单独核，不能凭 255 一口定因。用各容器 ID 的 `.HostConfig.RestartPolicy.Name` 确认实际策略。

要只重启 App 时明确 `--no-deps`，避免依赖关系中的重启联动。在原项目中还应核服务定义和实时业务影响。重启宿主 Docker Engine 可能影响多个项目、网络及已有容器。影响与 live-restore、策略及环境有关。

一次 VMware 来宾从挂起恢复后，Docker 项目的网桥丢失 IPv4 地址和直连路由。受控重启 Engine 后，地址与路由恢复，同一业务请求也通过复验。参见 [Docker 网络机制](Docker%20网络机制.md)。现场有变更需求时保存证据、查影响、留恢复方案，再逐层验引擎、实例和业务。

## 六、重启、重建、重新构建，按哪一层有变化来选

| 修改了什么 | 生效操作 |
|---|---|
| 已绑定到容器的外部 YAML 内容 | 按应用支持重新加载，或重启现有容器 |
| 由 `.env` 插值并实际注入、Compose environment | 用新定义重新创建容器 |
| 端口发布、挂载定义、所用镜像版本 | 重新创建容器 |
| 复制进镜像的 JAR 或 Dockerfile 入口 | 先构建出目标镜像，再按新镜像重建容器 |

已获准且依赖运行正常时，外部 YAML 变更可用 `compose_local config -q && compose_local restart --no-deps app`，核容器 ID 保持、实际配置优先级及新响应。环境变量、端口等是在容器创建时确定的，变更后先再校验配置，确认镜像和卷，通过获准范围执行 `compose_local config -q && compose_local up -d --no-deps --force-recreate --no-build --pull never app`。该例要求实际本地镜像已经就绪；`--no-deps` 建立在依赖已可用而且无需本次重建的前提。重建后在同一范围重新取得容器 ID。用 `docker_local inspect --format` 只查 `.Image`、`.Config.Healthcheck`、`.Mounts` 和 `.NetworkSettings.Ports` 的实际值，分别确认镜像、探针定义、挂载和端口。`.State.Health` 则是探针执行结果。完整 inspect 输出可能含明文环境变量，不作为共享证据。原实测有文件同步、`RW=false` 和重启生效，另行写入只读目录的拒绝证据未完整。

MySQL 在新空数据目录初始化时才通过初始化变量建立相应账户。已含数据的原卷不会因改变变量就自动改库内密码，要按获准流程修改真实账户并同步应用连接，保留原卷数据。

| 维护需要 | 实际命令和边界 |
|---|---|
| 看日志和追踪 | `docker compose logs --tail 100 app` 或 `logs -f app`，Ctrl+C 终止日志显示 |
| 进入已运行的服务 | `docker compose exec app sh`，退出临时 Shell 不停止原主进程 |
| 临时任务 | `docker compose run --rm app 命令` 会新建服务容器，可能启依赖；隔离诊断优先明确的受控容器 |
| 操作现有服务 | `docker compose stop app`、`start app`、`restart app` 不换镜像定义 |
| 删除停止实例、停拆项目 | `docker compose rm app` 或 `docker compose down` 范围不同。曾见的 `down -v` 可移除声明的命名卷及相关匿名卷，不能作为普通恢复操作 |

标成 external 的卷不由 Compose down 删除，仍需确认它有没有被其它清理规则管理。

在真实项目进行删除、重建或重启之前核项目、Engine、依赖、备份及业务窗口。数据行为要从卷和当前容器一起核，不由某条命令退出码担保。

## 七、复习与资料依据

1. **B · 必须理解**　App 为 Up、Actuator 为 DOWN，业务接口是 200。要采信哪个结果？

   三项分别给进程、探针和单项业务结果。核有效依赖、探针执行位置和实际返回 JSON。见第四章。
2. Compose 配置改了环境变量，重启后还不变，下一步是什么？

   校验有效配置后重建目标容器，验证实际环境及相关业务。见第六章。
3. 若曾关虚拟机，恢复时 MySQL 容器没自动跑，能直接执行 `down -v` 么？

   先查旧实例和重启策略，获准时尝试启动已有容器并验原数据。`-v` 有删除卷的风险，见五.2、六章。

依据是 HMDP 的 Linux 部署、Compose 容器化交付及运维记录。健康误判、重启恢复、YAML 校验及绑定配置有实验记录。日志轮转、部分命令体系和异常处理是工程补充。本轮未启动、重建、删除容器或访问服务。

- [Compose 启动顺序](https://docs.docker.com/compose/how-tos/startup-order/) · [Compose 服务配置](https://docs.docker.com/reference/compose-file/services/) · [Docker 重启策略](https://docs.docker.com/engine/containers/start-containers-automatically/) · [Compose restart](https://docs.docker.com/reference/cli/docker/compose/restart/)
