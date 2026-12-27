---
title: RDP 登录与连接排障
type: 故障排查
domain: 操作系统
status: 维护中
tags:
  - Windows
  - RDP
  - 远程桌面
---

# RDP 登录与连接排障

> 公开版以 `LAB-WIN-01` 代称原隔离实验的 Windows 计算机名。

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

技术支持从宿主机打开「远程桌面连接」，想进入 Windows 虚拟机。窗口停在连接中，可能是客户端还连不到来宾；如果已经收到「没有授权远程登录」，处理已经到了登录这一关。记下原报错和时间，再选命令，能少走很多弯路。

RDP（Remote Desktop Protocol，远程桌面协议）让客户端显示并操作另一台电脑上的桌面。发起连接的一端可以用 `mstsc`；接受连接的一端要运行支持当主机的 Windows 版本并开启远程桌面。

Windows Home 可以发起连接，Windows Pro、Enterprise 等版本支持作内置远程桌面主机。下文以宿主机访问 Windows 企业评估版来宾为例。

## 二、核心知识速览

| 实际证据 | 已经走到了哪一步 | 接下来去哪里取证 |
|---|---|---|
| Ping 通，目标端口测不通 | 收到 ICMP 回复，TCP 连接失败 | 被控端实际端口、监听和防火墙，见三.2 |
| Ping 超时，RDP 仍登录成功 | TCP 与会话可以工作 | 若需追 ICMP，另开分支，见三.1 |
| `TcpTestSucceeded=True`，凭据失败 | 只证实 TCP 能连 | 明确目标账户及输入，查认证日志，见四.1 |
| 管理员能登录，员工提示未授权 | 该客户端可以建立 RDP 会话 | 原员工的组及 Allow/Deny，见四.2 |
| 变更后端口恢复 | 传输可能已通 | 用原账户真正进桌面，见三.3、四.3 |

正常过程可以沿「目标地址 → TCP → RDP 服务 → 身份认证 → 远程登录授权 → 桌面会话」追踪。默认 TCP 端口为 `3389`，有的部署使用自定义端口；RDP 也可以结合 UDP。下文的 TCP 检查针对原实验使用的直接连接。

## 三、连接阶段：先判断 TCP 到没到被控端

### 1. 分别测 ICMP、端口和实际桌面

在宿主机执行。原 Windows 来宾的地址为 `192.168.100.20`。

~~~powershell
ping 192.168.100.20
Test-NetConnection 192.168.100.20 -Port 3389
mstsc /v:192.168.100.20
~~~

`ping` 要等 ICMP 回应。`-Port 3389` 会实际尝试建立 TCP 连接，请读 `TcpTestSucceeded`。`mstsc` 的 `/v:` 指明目标，使用自定义端口时可填写 `服务器:端口`，前两项需要保持各自指向同一目标。原实验 Ping 持续超时，不过 TCP 为 `True`，宿主机也成功登录了来宾。原记录没有确认 ICMP 超时的具体原因。

### 2. TCP 失败后，在被控端查设置、服务和监听

通过 VMware 控制台或其它获准的本机入口取证。下面只读取配置。

~~~powershell
Get-ItemPropertyValue -Path "HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server" -Name fDenyTSConnections
Get-Service TermService
Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue
~~~

- `fDenyTSConnections` 是是否拒绝连接的标志，`0` 表示这项本地配置允许，`1` 表示拒绝。若设备受域管理，继续检查最终应用的策略。配置位置和生效结果见[组策略应用范围与生效验证](../Windows%20Server/GPO%20应用范围与生效验证.md)。
- `TermService` 是远程桌面服务。`Running` 表示当前在运行。监听行才说明实际端口在等连接。`0.0.0.0` 和 `::` 分别表示所有 IPv4、IPv6 地址的绑定，外部能否到达还要另测。若无行，确认命令及目标端口正确，再查功能和服务。

本地有监听而客户端测不通时，沿「被控端入站 → 中间网络 → 客户端出站」找阻挡点。先检查当前接口对应的网络配置文件及最终生效规则。

~~~powershell
Get-NetConnectionProfile
Get-NetFirewallRule -PolicyStore ActiveStore -Name "RemoteDesktop-UserMode-In-TCP" |
    Format-List Name,Enabled,Profile,Direction,Action
~~~

`Enabled`、`Profile`、`Direction`、`Action` 分别表示开关、适用配置文件、流量方向和允许或阻挡。规则名沿用原实验。如果查不到同名规则，按实际端口查适用规则。即使允许规则已启用，也要继续检查生效的阻止规则、源地址和接口范围及集中策略。启用远程桌面要走授权的管理入口，按用户、来源与接口限制范围，保留可用的本机控制台。

### 3. 原实验用 VMware 控制台恢复，再用 mstsc 真登录

原故障注入在来宾设置里关闭远程桌面。`fDenyTSConnections` 变为 `1`，找不到 TCP 3389 监听，宿主机返回 `False`。实验者用 VMware 控制台进入「设置 → 系统 → 远程桌面」重新打开。原记录的三项读数依次恢复为 `0`、3389 重新监听、宿主机 `True`，最后用 `mstsc` 重新登录成功。

实际变更前保留原配置、可走的控制台与获准身份。验收同时读被控端与客户端的结果，使用原客户端和目标身份重新进桌面。若变更超出批准范围，按记录恢复原设置。

## 四、登录阶段：分清用了谁的凭据，以及谁有登录资格

### 1. 先确认实际提交的账户

原实验最初遇到通用的「凭据不工作」。Windows 远程桌面可能从已有连接配置带出之前保存的账户。实验者通过「更多选项 → 使用其他账户」明确指定 `LAB-WIN-01\OpsRead`，再观察到「没有授权此用户账户进行远程登录」。原正常演示使用 `LAB-WIN-01\LabAdmin`。它与 `OpsRead` 都是被控端本地账户，所具备的登录权各不同。域账户需要明确域。

NLA（网络级别身份验证）让客户端在建立完整远程桌面会话前完成身份验证。确认账户、连接目标和真实报错；需要时请获准的被控端管理员对照安全与远程桌面服务日志的同一时段。根据证据处理身份问题，保留组织要求的 NLA 等安全设置。

### 2. 再查远程登录权，拒绝策略能挡住允许组

`Remote Desktop Users`（远程桌面用户）是常用普通用户组，`Administrators` 通常已经有相应权利。组成员资格要和最终策略一起看。在 `secpol.msc → 本地策略 → 用户权限分配` 查本地配置；域设备再看计算机生效的 GPO。入口是「计算机配置 → 策略 → Windows 设置 → 安全设置 → 本地策略 → 用户权限分配」。

- `Allow log on through Remote Desktop Services` 允许某个账户或组通过 RDP 登录。
- `Deny log on through Remote Desktop Services` 的拒绝命中时优先。用户即使在允许组，也要查有没有落入另一个被拒绝的组。

远程登录权和共享、文件 ACL 是两个检查对象。`icacls` 可看 NTFS 权限，远程登录权在用户权限分配里核对。目标若是域控制器，先确认是否确有获准的登录需求，优先给员工使用正常业务入口或获准的其它服务器。

### 3. 按原实测授权 OpsRead，再撤销并创建新会话复验

原 `OpsRead` 账户已启用，未加入管理员组和远程桌面用户组。实验者在被控端的提升 PowerShell 用内置远程桌面用户组的 SID 定位本地化组名，再查成员。SID `S-1-5-32-555` 在这里用于识别同一个内置组。

~~~powershell
$rdpGroup = Get-LocalGroup |
    Where-Object { $_.SID.Value -eq "S-1-5-32-555" }
Get-LocalGroupMember -Group $rdpGroup.Name
~~~

以下限于经批准的本地成员机实验。先确认找到唯一目标组，核原成员、实际 Allow/Deny 和目标账户。只在现有权限确实需要这样调整时新增授权。记录是否为本次加入，防止撤销时删除来自其它工作的成员关系。

~~~powershell
Add-LocalGroupMember -Group $rdpGroup.Name -Member "LAB-WIN-01\OpsRead"
Get-LocalGroupMember -Group $rdpGroup.Name
~~~

原账户加入后实际登录成功，没给它管理员权限。结束后撤销该实验增加的成员，核组关系，并用同一账户重新尝试。

~~~powershell
Remove-LocalGroupMember -Group $rdpGroup.Name -Member "LAB-WIN-01\OpsRead"
Get-LocalGroupMember -Group $rdpGroup.Name
~~~

取证前保存工作，注销旧远程会话。断开后重连可能接回原会话，令牌仍旧。原实验撤销后查询显示该组成员为空，注销后重新用 OpsRead 登录再次收到拒绝，两项证据共同确认临时授权已收回。令牌见[用户令牌、UAC 与 NTFS 权限](用户令牌、UAC%20与%20NTFS%20权限.md)。

## 五、复习与来源

1. **A · 必须熟记**　两个主机互相 Ping 通，下一条查远程桌面 TCP 的命令和读数是什么？

   `Test-NetConnection 192.168.100.20 -Port 3389`，读 `TcpTestSucceeded`；有自定义端口就查实际端口。见三.1。
2. **B · 必须理解**　TCP 端口恢复后怎样证明故障已经关闭？

   用原客户端和目标身份实际重新登录，确认能建立会话。原实验还对照设置和监听变化，见三.3。
3. 用户已在允许组，仍提示权限不足。从哪个配置继续核对？

   查最终计算机策略的 Deny 是否覆盖该账户或它的其它组，并核会话身份和来源。见四.2、四.3。

依据是 Windows 远程桌面的连接和登录实测，以及访问权限补充笔记。ICMP 超时、来宾关闭远程桌面后的恢复，以及 OpsRead 加组、撤回后的重新登录为原记录。NLA 和最终策略的区分是资料补充。本轮未操作远程桌面、用户组或防火墙。

- [启用远程桌面](https://learn.microsoft.com/en-us/windows-server/remote/remote-desktop-services/remotepc/remote-desktop-allow-access) · [RDP 连接故障](https://learn.microsoft.com/en-us/troubleshoot/windows-server/remote/rdp-error-general-troubleshooting) · [允许远程桌面服务登录](https://learn.microsoft.com/en-us/windows/device-security/security-policy-settings/allow-log-on-through-remote-desktop-services) · [拒绝远程桌面服务登录](https://learn.microsoft.com/en-us/windows/device-security/security-policy-settings/deny-log-on-through-remote-desktop-services)
