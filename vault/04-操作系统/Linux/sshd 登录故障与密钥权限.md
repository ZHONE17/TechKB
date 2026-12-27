---
title: sshd 登录故障与密钥权限
type: 故障排查
domain: 操作系统
status: 维护中
tags:
  - Linux
  - SSH
  - OpenSSH
  - 权限
---

# sshd 登录故障与密钥权限

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

Windows 上连接 Ubuntu，终端返回 `Permission denied (publickey,password)`。有同事准备去改 VMware 的网络，其实此时已经到了用户认证。另一次 Ubuntu 重启后虚拟网卡显示 `NO-CARRIER`，那一回 TCP 还没有到达服务器，应先查网卡和实际地址。

sshd 是 OpenSSH 的服务端进程。对同一次失败，按「到达端口 → 验证服务器身份 → 目标账号认证 → 登录后权限」判断。这里只深入服务监听、目标账号与授权文件。连接各阶段见[SSH 连接与身份认证](../../03-计算机网络/SSH%20连接与身份认证.md)。

## 二、核心知识速览

| 现象 | 下一项检查 |
|---|---|
| `Connection timed out` | 客户端到目标的链路、地址、路由、防火墙 |
| `Connection refused` | 目标实际监听与明确拒绝的策略 |
| 主机指纹与已知记录不符 | 从可信管理入口核服务器与维护记录 |
| `Offering public key` | 核客户端实际选择的密钥，再读后续认证 |
| `Permission denied` | 目标账号、授权来源、有效策略及同一会话日志 |
| 登录成功但业务命令拒绝 | Linux 文件权限、sudo 和会话限制 |

## 三、从 VMware 控制台查地址、监听与防火墙

### 1. 来宾底层链路有没有恢复

原 VMware NAT 失联时从控制台进 Ubuntu 核真实接口。`ens33` 的 `NO-CARRIER` 表示没检测到链路，继续查 VMware 网卡是否连接、来宾接到哪一组虚拟网络。重新确认网卡状态、IPv4 和默认路由。

~~~bash
ip -br link
ip -br addr
ip route
~~~

`-br` 缩短输出。`hostname -I` 可以辅助找地址，但网卡链路、网络选择和真实路径仍需分别核。用 Windows `Test-NetConnection` 的 `-Port 22` 从原客户端测所用 TCP 端口。

Ubuntu 来宾最初可正常经 NAT 建立 SSH 连接。一次来宾重启后，原 NAT 地址消失，Windows 的 VMware NAT Service 为 Stopped。经获准启动后，ens33 重新得到 NAT 地址，FinalShell 恢复。NAT 服务停止与 NO-CARRIER 的底层因果未完全证实。

### 2. 服务 Unit 显示运行，还要验证实际端口

~~~bash
sudo systemctl status ssh.service ssh.socket
sudo ss -lntp 'sport = :22'
sudo ufw status
~~~

有的发行版使用 `sshd.service`。Ubuntu 也可由 `ssh.socket` 监听后按需激活服务，先查实际部署。`ss` 的 `-l` 只看监听，`-n` 数字显示，`-t` 选 TCP，`-p` 看有权查看的进程。这里按端口 22 精确过滤，原笔记用过 `grep` 文本筛选。

单独查看实际防火墙。UFW 未启用时也可能有其他规则。

先取服务为何停止的证据；确认应使用常驻服务且获准恢复时再执行 `sudo systemctl start ssh`。如果实际由 socket 激活，针对实际配置处理。回到原客户端先查 TCP，再实际连接。

## 四、两端观察同一个认证尝试

### 1. 用明确的密钥，把客户端回退方式固定

原 Win11 公钥认证从 PowerShell 执行下面的命令，账号已改为教学名。使用自己获批准的私钥与目标账户，事先对照可信服务器身份。

~~~powershell
ssh -v `
  -i "$HOME\.ssh\ops_lab_ed25519" `
  -o IdentitiesOnly=yes `
  -o PasswordAuthentication=no `
  -o KbdInteractiveAuthentication=no `
  labuser@192.168.100.129
~~~

`-v` 显示详细过程，`-i` 指定实际的非默认私钥，`IdentitiesOnly=yes` 限定明确配置的身份，不排除配置里另有 `IdentityFile`。核最终成功的公钥指纹，确认与本次批准的密钥一致。两个禁用选项分别让这次测试不回退到普通密码和键盘交互。要知道最终使用了什么方法，就继续读完整的调试过程。

| 消息 | 读法 |
|---|---|
| `Connection established` | TCP 连接已建立 |
| `Offering public key` | 提出了某一公钥 |
| `Server accepts key` | 服务器认可所提公钥，仍需完成认证 |
| `Authenticated ... using "publickey"` | 实际公钥认证成功 |
| `No more authentication methods to try` | 客户端没有可继续用的认证方法 |
| `Permission denied` | 用户认证失败 |

### 2. 服务器可以列出不同方法，但客户端可能不会使用

原笔记的 `ops_lab_unregistered_ed25519` 没有登记到当时连接的目标账户。服务器声明 `Authentications that can continue: publickey,password`，客户端禁用了密码回退，公钥未获准时最后收到 `Permission denied (publickey,password)`。后来经实验授权把该公钥登记至测试账户 `opssshlab`，改用这个账户后成功。服务器公钥认证取决于实际登录身份、授权配置和有效策略。

~~~bash
sudo journalctl -t sshd --since "30 minutes ago" --no-pager
~~~

`-t` 匹配日志标识符。无结果时核实际服务 Unit、主机、日志位置及故障时间，见[journald 与服务日志检索](journald%20与服务日志检索.md)。原记录分别有 `Accepted password`、`Accepted publickey`，来自不同会话，服务器看到的来源地址均为 `192.168.100.1`。用相同时间窗口和实际用户名关联日志。来源地址及客户端临时端口无法说明最终使用的认证方式。

## 五、从服务实际用的公钥来源检查文件权限

### 1. 先查运行环境中的授权路径和写入边界

默认的 `authorized_keys` 保存目标账号允许的公钥。写权限关系到账号的授权边界。常见设置是 `.ssh` 目录 0700，授权文件 0600。`~` 展开为当前执行用户的家目录，管理员检查目标账户时要使用其真实路径。

~~~bash
ls -ld ~/.ssh
ls -l ~/.ssh/authorized_keys
namei -l ~/.ssh/authorized_keys
~~~

`StrictModes` 让 OpenSSH 检查相关文件及目录的属主和权限。核文件、家目录及授权来源的控制权，保持安全检查，按批准规则恢复受影响的最小范围。组或其它用户可写的宽松权限不应作为修复。目录搜索权限见[文件权限、服务账户与检查工具](文件权限、服务账户与检查工具.md)。

### 2. 660 的隔离观察：预期拒绝没有发生、根因未知

原测试账户 `opssshlab` 将授权文件从 600 临时调到 660。全局检查返回 `strictmodes yes`，客户端仍然报告公钥认证成功，服务器也记录 `Accepted publickey`。随后恢复至 600，原笔记未确定最终原因。660 允许文件属组写入，这个观察不改变对生产授权文件的权限要求。

~~~bash
sudo sshd -T | grep '^strictmodes '
sudo sshd -T -C user=opssshlab,host=client.example.test,addr=192.168.100.1
~~~

`-T` 检查并输出解析后的配置。`-C` 提供连接场景，`user` 对应目标用户，`host` 是客户端主机名，`addr` 是服务器看到的来源地址。上面用了教学主机名；按实际条件替换，必要时补本地地址及端口。要核 `AuthorizedKeysFile`、`AuthorizedKeysCommand`、`Match`、真实文件和守护进程启动参数。该按连接条件的核法是原笔记列出的后续方向，未完成根因验证。

### 3. 保留原会话，按证据变更和验收

需要变更时先保存原配置及访问属性、确认实际运行实例。以授权身份运行 `sshd -t`，按部署需要指定实际配置文件。保留原连接与控制台，再按服务管理要求加载变更。保留原管理会话。另开终端用原目标和可信主机记录发起新的 TCP 连接，例如在原 SSH 命令中加 `-S none` 禁止复用。普通新窗口仍可能经 ControlMaster 复用已认证的旧连接。以批准的完整认证要求验收，核实际使用的公钥指纹和两端本次成功记录，再核登录后业务。失败时从保留的入口恢复。

## 六、复习与资料依据

1. **A · 必须熟记**　`Offering public key` 之后要看到什么才说明已成功？

   最终的 `Authenticated ... using "publickey"`，再对照同一次服务端成功记录。见四.1。
2. **B · 必须理解**　为什么服务端列出 `password`，本次仍没有任何密码提示？

   客户端固定了认证方法，普通密码及交互回退都被禁用。见四.2。
3. 660 权限下出现认证成功，最合理的下一条证据是什么？

   对照实际连接条件的有效配置、所用公钥和实际授权文件或程序。原记录未确定该次原因，生产保持最小权限。见五.2。

依据是 VMware 来宾的 SSH 连通性记录，以及 Linux 密钥认证和文件权限实验。未实际连接设备、试登录或改动服务与授权。

- [OpenSSH sshd 手册](https://man.openbsd.org/sshd) · [OpenSSH sshd_config 手册](https://man.openbsd.org/sshd_config) · [Ubuntu OpenSSH Server](https://documentation.ubuntu.com/server/how-to/security/openssh-server/)
