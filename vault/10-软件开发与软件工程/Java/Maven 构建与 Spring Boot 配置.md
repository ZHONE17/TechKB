---
title: Maven 构建与 Spring Boot 配置
type: 操作手册
domain: 软件开发与软件工程
status: 维护中
tags:
  - Maven
  - Java
  - Spring Boot
---

# Maven 构建与 Spring Boot 配置

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

黑马点评（HMDP）的 Java 应用在 Windows 上构建 JAR，可在 Ubuntu 宿主或 Docker 容器中运行。同一份 JAR 在两个环境可以使用不同的地址、端口与日志等级。交付前先核构建工具与测试范围，上传后核文件内容，最后用应用实际使用的配置和业务响应证明生效。

## 二、核心知识速览

| 阶段 | 需要核对 |
|---|---|
| 读项目 | POM 的构建插件、配置、数据库初始化和 API 入口 |
| 构建 | Maven 实际使用的 JDK、测试是否编译和运行、产物位置 |
| 传输 | 源端和运行目标的 SHA-256、正确的 JAR 路径和权限 |
| 启动 | 版本、工作目录、Profile 以及同名配置项的来源和优先级 |
| 变更 | 文件挂载、已有容器环境、新镜像和数据库各自的生效方式 |

## 三、读项目并在正确的 JDK 下打包

### 1. 从 POM 和资源文件识别部署条件

在原 HMDP 源码目录，`pom.xml` 声明 Java、Spring Boot、第三方依赖和构建插件，`application.yaml` 给出配置与依赖线索。数据库初始化脚本 `hmdp.sql` 含 DROP 语句，只有在核准的空测试库按流程使用。`db/migration` 是后续迁移脚本位置。前端 `common.js` 里的 `/api` 表示浏览器沿同站入口交给反向代理，路径规则见 [Nginx 请求匹配与资源映射](../../08-Web%20服务与中间件/Nginx/请求匹配与资源映射.md)。

原 4 GB 虚拟机只验证满足实验范围的依赖，关闭 RabbitMQ、Elasticsearch、Canal 的相关部分，未验证这些能力；交付验收按本次目标确认依赖清单和功能覆盖。

### 2. 比较构建 Java 和部署 Java

原 Windows 构建环境默认 Java 21，项目使用 Java 8。切换会话的 `JAVA_HOME` 与 PATH 后，原实验使用 Java 8 和 Maven 3.9.13。用 `java -version`、`javac -version` 分别读取启动器和编译器，再用 `mvn -version` 核 Maven 自身版本、运行 Java 和 Java home。若项目使用 Maven Toolchains 或 fork 编译器，还要查实际编译配置。

| 目标 Java | Class Major Version |
|---|---|
| 8 | 52 |
| 11 | 55 |
| 17 | 61 |
| 21 | 65 |

构建 JDK 版本可以和运行 JDK 不同，实际要求取决于编译目标、所用 API 及依赖类文件。出现 `UnsupportedClassVersionError` 时核报错类和目标运行器。JDK 9 及以上可用兼容构建插件配置 `release` 约束目标 API 与字节码。运行端需匹配类文件和依赖，工具关系见 [JVM 运行环境与内存](JVM%20运行环境与内存.md)。

### 3. 测试状态随制品记录

**C · 能够查阅**　确认当前目录是批准的构建副本及该项目 POM，再执行 `mvn clean package`。clean 清理本项目旧构建输出，package 执行到打包阶段。核 Maven 返回状态、`BUILD SUCCESS` 或 `BUILD FAILURE` 及 `target/` 中的实际产物。失败时先回查第一个有效错误。Spring Boot 可执行包依赖项目的 repackage 等配置。

| 参数 | 一般效果 |
|---|---|
| `-DskipTests` | 跳过 Surefire 测试执行，通常仍编译测试。集成测试需核实际插件 |
| `-Dmaven.test.skip=true` | Maven Compiler、Surefire 和 Failsafe 识别该属性，可跳过测试编译与执行 |

原 `RateLimitAspectTest.java` 的方法签名不匹配，测试编译失败。原实验以 PowerShell 中的 `mvn clean package "-Dmaven.test.skip=true"` 得到 JAR。出现 `Unknown lifecycle phase` 时应检查属性参数在当前 Shell 中的传递。记录为构建通过、自动化测试未执行，正式交付须修复测试并按项目实际测试计划验收。

## 四、交付同一份 JAR，并核归档内容

Windows 用 `Get-FileHash -LiteralPath .\app.jar -Algorithm SHA256`，Ubuntu 用 `sha256sum app.jar`，对比两端 64 个十六进制字符（256 位）的摘要。原实测摘要前缀 `13811de8`、末尾 `15852dd` 可定位记录，实际校验用完整值。受控构建产物可生成 `sha256sum app.jar > jar-sha256.txt` 清单，到接收端在能解析清单相对路径的目录执行 `sha256sum -c jar-sha256.txt`。读取 `OK`、`FAILED` 或找不到文件。校验失败先查上传目录、版本或传输。摘要匹配反映内容一致，来源可信仍依赖可信清单与交付流程。

`python3 -m zipfile -l app.jar` 只读列 JAR 条目。Spring Boot 包中的 `BOOT-INF/classes` 可含配置和迁移，`BOOT-INF/lib` 包含依赖。上线前检查包内配置是否带凭据或私人地址，检查结果按批准范围保留。验收时区分上传暂存路径与 systemd `ExecStart` 引用的正式 JAR，正式文件的摘要、属主、权限和运行用户应再次核验。

## 五、Spring Boot 2.3.12 从哪里取配置

### 1. 工作目录、Profile 和同名项覆盖

原 Ubuntu 服务在 `WorkingDirectory=/opt/hmdp` 启动，`--spring.profiles.active=lab` 让 `/opt/hmdp/config/application-lab.yml` 参与加载。原宿主 MySQL 使用 `127.0.0.1:3306/hmdp`，Redis 使用 `127.0.0.1:6380`。敏感变量来自受权限保护的 `/etc/hmdp/hmdp.env`。普通 YAML 引用凭据变量，部署记录只保留变量名及必要的非敏感配置。

Boot 2.3.12 默认搜索类路径根及 config、当前目录及 config。下表是本项目常见来源，从高到低，省略其他来源。Java 系统属性的 `-D` 放在 `-jar` 前，应用命令行参数跟在 JAR 路径后。

| 高到低 | 配置来源 |
|---|---|
| 1 | 应用命令行参数 |
| 2 | Java 系统属性 |
| 3 | 操作系统环境变量 |
| 4 | JAR 外部带 Profile 的配置 |
| 5 | JAR 内部带 Profile 的配置 |
| 6 | JAR 外部普通配置 |
| 7 | JAR 内部普通配置 |

`spring.config.location` 可替换默认位置，`spring.config.additional-location` 补充默认位置。指定目录时按文档保留目录末尾斜杠，显式指向具体配置文件时，该文件本身不自动搜索 Profile 变体。原 Docker 启动参数 `--logging.level.com.hmdp=INFO` 优先于外部 YAML 的同名 DEBUG。文件已经更新时，仍要核高优先级值。

### 2. Compose 的替换、注入和挂载

原 Dockerfile 的 WORKDIR 为 `/app`，Compose 将 `./config:/app/config:ro` 绑定到容器，启动参数激活 lab。绑定挂载会遮住镜像中目标目录原有内容。宿主 `.env` 常用于 Compose 模型变量替换。要把变量传进容器，通过环境配置如 `environment`、`env_file`；Dockerfile `ENV` 可提供镜像层默认值。应用读取宿主回环或服务名取决于发起连接的位置。

在已批准的 Engine/context、绝对 Compose 文件与 .env 路径、项目名下，先用 `docker compose config -q` 预检。失败即停止后续操作。锁定实际 App 容器 ID，定向检查挂载 `Type`、`Source`、`Destination`、`RW`，预期 bind、正确宿主路径、`/app/config`、RW 为 false。用 `sha256sum` 分别核宿主与容器文件。获准时通过同一 Compose 项目在 App 服务运行 `pwd`，核容器实际工作目录。相同摘要只能证明读到的文件一致。以预检通过的 `approved_context` 和 App 容器 ID 执行下面的只读取证。对照第二、三行分别读实际入口目录和容器内命令执行目录。

~~~bash
: "${approved_context:?}" "${app_id:?}"
docker --context "$approved_context" inspect --format '{{range .Mounts}}{{.Type}} {{.Source}} {{.Destination}} {{.RW}}{{println}}{{end}}' "$app_id"
docker --context "$approved_context" inspect --format '{{.Config.WorkingDir}}' "$app_id"
docker --context "$approved_context" exec "$app_id" pwd
~~~

### 3. 按变更对象选择加载方式并回验

原实验将 Actuator health 的 `management.endpoint.health.show-components` 从 always 改为 never，容器内文件已更新，而运行的应用仍返回旧形态。重启原 App 后才观察到变化。回验时确认同一实例、Profile、接口及请求身份，健康响应内容也可能受其他配置影响。

| 改动 | 先核什么 |
|---|---|
| 外部配置文件 | 挂载路径、摘要、工作目录、Profile、高优先级来源及应用重读方式 |
| Compose 容器环境或启动参数 | 当前容器创建时的数据，配置通过后按批准方案重建；普通 restart 沿用旧创建参数 |
| 镜像内 JAR 或入口 | 镜像标签对应的 ID、实际容器镜像 ID、构建或拉取计划及已验证旧制品 |
| 数据库内账号 | 数据库中的授权和有效凭据，不能靠改容器启动变量更新既有账号 |

定位时对实际容器只取必要字段。沿用五.2 的变量，定向查看下列对象。第一条定位在跑的镜像，第二条查看已核准的本地镜像引用是否解析到同一 ID。第三条从当前容器读最后 50 行，日志仅在受控终端核查。第四条只报告指定变量是否非空。

~~~bash
: "${approved_context:?}" "${app_id:?}" "${approved_image_ref:?}"
docker --context "$approved_context" inspect --format '{{.Image}}' "$app_id"
docker --context "$approved_context" image inspect --format '{{.Id}}' "$approved_image_ref"
docker --context "$approved_context" logs --tail 50 "$app_id"
docker --context "$approved_context" exec "$app_id" sh -c 'if [ -n "${MYSQL_PASSWORD:-}" ]; then printf "%s\n" SET; else printf "%s\n" MISSING; fi'
~~~
不要公开完整 Env、inspect 结果或 JDBC 连接串。需确认敏感变量是否存在时，从受控会话只输出 SET/MISSING，另用批准的最小业务请求验证其有效性。变更前保留旧配置、镜像和回退依据，加载后核启动、监听、实际接口、相关依赖和错误率。

## 六、复习与资料依据

1. 为什么跳过测试执行仍可能构建失败？测试代码仍可能编译，见三.3。
2. 两端摘要相同为何还要核 systemd 路径？实际启动可能引用另一个文件，见第四章。
3. 容器内配置与宿主一致却没生效，怎么查？依次核工作目录、Profile、同名覆盖、应用重读和实际实例，见第五章。

依据是 HMDP 的 Windows 构建、Ubuntu 宿主部署和容器外部配置变更记录。 [Maven Surefire 跳过测试](https://maven.apache.org/surefire/maven-surefire-plugin/examples/skipping-tests.html) · [Spring Boot 2.3.12 外部配置](https://docs.spring.io/spring-boot/docs/2.3.12.RELEASE/reference/html/spring-boot-features.html#boot-features-external-config) · [Compose 插值](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/) · [Compose restart](https://docs.docker.com/reference/cli/docker/compose/restart/)
