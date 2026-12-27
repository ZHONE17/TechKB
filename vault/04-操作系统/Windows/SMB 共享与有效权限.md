---
title: SMB 共享与有效权限
type: 机制与原理
domain: 操作系统
status: 维护中
tags:
  - Windows
  - SMB
  - NTFS
---

# SMB 共享与有效权限

> 公开版以 `LAB-WIN-01` 代称原隔离实验的 Windows 计算机名。

[知识库首页](../../00-知识库导航/知识库首页.md) · [掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

财务向员工发来地址 `\\FILE01\Finance`。在资源管理器里打开的目录实际位于文件服务器。SMB（Server Message Block）让 Windows 客户端能请求这台服务器列目录、读取文件或提交写入。`\\服务器\共享名` 是 UNC（统一命名约定）路径，它说明要找哪台服务器、从哪个共享入口进去。

能打开报表，表示这次读取请求走通了。保存是一个新请求。服务器先认出这个连接使用的账户，再分别检查共享入口允许什么，以及账户对磁盘上目标文件或父目录有什么权限。原材料有两次「能读不能写」的实测，可以借它们学会分辨哪一层挡住了写入。

## 二、核心知识速览

这里的 SMB 连接走 `TCP 445`。连接建立后，客户端还要协商、认证身份并请求目标共享。NTFS 是这里用来保存文件及其访问规则的 Windows 文件系统。从服务器本地打开文件时，检查 NTFS；从共享访问，同一项操作还得通过共享 ACL（访问控制列表）。权限检查都针对实际请求与身份。

**B · 必须理解**　先观察权限同层如何叠加。员工加入 `Finance_Read` 和 `Finance_Edit`，在 NTFS 分别有 `RX`（读取和执行）与 `M`（修改）。如果相关 ACL 没有拒绝项和其它限制，两组的允许项一起参与计算，员工便能修改。现在给共享入口配置 `Read`，那么这个员工从服务器本地能改，从共享进来却只能读。

| SMB 共享层 | 目标的 NTFS 层 | 通过共享进行修改 |
|---|---|---|
| Change | M | 可以 |
| Change | RX | 在文件系统层受限 |
| Read | M | 在共享层受限 |
| Read | RX | 两层均只允许相应读取 |

`Full` 和 `F` 代表各自权限层的完全控制，`M` 通常包含读写和删除。表里的判断以目标实际 ACL 为准。还要核文件显式授权、继承、拒绝项的具体权限和顺序，以及已建立的会话身份。授权时采用最小权限，分析已有权限时则按身份和 ACL 的实际条目判断。基础见[用户令牌、UAC 与 NTFS 权限](用户令牌、UAC%20与%20NTFS%20权限.md)。

## 三、共享打不开，先检查连接到哪儿和连上时用谁

### 1. 从客户端测 445，再看服务器选中的网卡和监听

这次文件共享实验以 Windows 宿主机为客户端，由来宾 `192.168.100.20` 提供 SMB 共享。

~~~powershell
# 在宿主机运行
Test-NetConnection 192.168.100.20 -Port 445

# 在提供共享的来宾运行
Get-Service LanmanServer
Get-NetTCPConnection -LocalPort 445 -State Listen -ErrorAction SilentlyContinue
Get-NetConnectionProfile
Get-NetAdapterBinding -Name "Ethernet0" -ComponentID ms_server |
    Select-Object Name,Enabled
~~~

`LanmanServer` 提供服务器端共享功能。`-State Listen` 查监听，`ms_server` 对应指定接口上的文件和打印机共享绑定。网络配置文件可能是 Public、Private 或 DomainAuthenticated，它决定哪些防火墙规则能用。服务运行、来宾本机正在监听时，仍要用客户端结果 `TcpTestSucceeded` 确认访问路径。

### 2. Public 下只放行原实验的一个来源

原实验中服务运行，445 已监听，宿主机仍返回 `False`。网卡活动配置是 Public，入站规则 `FPS-SMB-In-TCP` 的 `Enabled=False`。规则的 `Enabled` 看是否打开，`Profile` 看适用网络，`Direction` 看流量方向，`Action` 看允许或阻止。`Allow` 要和其它字段及实际策略一起读。

原实验在隔离环境用提升后的 PowerShell 增加以下规则，仅给宿主机的 VMnet8 地址。下面补上唯一规则名以便回退。先核准操作和生效范围。若目标策略存储已有同名规则，先核用途。

~~~powershell
$ruleName = "OpsLab-SMB445-HostOnly"
if (Get-NetFirewallRule -PolicyStore PersistentStore -Name $ruleName -ErrorAction SilentlyContinue) {
    throw "同名规则已经存在，先核配置来源。"
}
New-NetFirewallRule -PolicyStore PersistentStore -Name $ruleName -DisplayName "OpsLab-SMB445-HostOnly" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 445 -RemoteAddress 192.168.100.1 -InterfaceAlias "Ethernet0" -Profile Public
~~~

复测 `TcpTestSucceeded=True`。`-Protocol TCP` 是协议，`-LocalPort 445` 是服务端端口。原实验误用 `-Protocol 445` 收到协议编号错误，普通窗口还收到系统错误 5 或 `PermissionDenied`。命令拆行时，PowerShell 的续行符是行末反引号。

原笔记提出过按显示名删除的**建议清理**，未做实测。显示名可能重复，回退时用创建时记录的唯一 Name 及同一策略存储。先确认无文件访问或实验依赖，核返回的规则与本次变更一致，再执行最后一行并从原客户端复测。

~~~powershell
$rule = Get-NetFirewallRule -PolicyStore PersistentStore -Name "OpsLab-SMB445-HostOnly" -ErrorAction Stop
$rule | Format-List Name,DisplayName,Enabled,Profile,Direction,Action
$rule | Get-NetFirewallAddressFilter
$rule | Get-NetFirewallPortFilter
$rule | Get-NetFirewallInterfaceFilter

# 核对宿主机来源、TCP 445、Ethernet0、Public 和创建记录后再删。
Remove-NetFirewallRule -PolicyStore PersistentStore -Name $rule.Name -Confirm
~~~

### 3. Windows 登录账户和 SMB 连接身份分别看

在受影响会话中执行以下查询。`whoami` 和 `whoami /groups` 查当前窗口的账户及组令牌。`Get-SmbConnection` 查客户端已建立的连接和凭据。服务器管理员也可用 `Get-SmbSession` 对照 `ClientUserName`、客户端及打开数。

~~~powershell
Test-NetConnection dc01.corp.example.test -Port 445
whoami
whoami /groups
net use
Get-SmbConnection -ServerName "dc01.corp.example.test" |
    Select-Object ServerName,ShareName,UserName,Credential
~~~

445 通过后若路径打不开，核共享名、认证和授权；若已经可读，就以实际凭据对照两层的写入权限。切换身份前先关正在访问共享的文件及程序，确认允许中断。原本地账户测试分次用以下命令。`*` 会交互提示密码。

~~~powershell
net use \\192.168.100.20\OpsShare /user:LAB-WIN-01\OpsRead *
net use \\192.168.100.20\OpsShare /delete
net use \\192.168.100.20\OpsShare /user:LAB-WIN-01\OpsWrite *
~~~

系统错误 `1219` 常见于同一登录上下文已用其它凭据接入同一个服务器。检查同服务器的连接，仅处理确认冲突且可以关闭的连接。经批准只清理域实验连接时也可用 `net use \\dc01.corp.example.test\AD-LabShare /delete`。原域实验用注销并分别登录张三、李四的方法避免复用旧令牌和连接。改变组成员关系后，也需要确认访问所用的会话已经更新。

## 四、本地账户实测，共享 Change 仍被 NTFS 拦住

### 1. 建立两种账户权限，实际执行读写

以下为原隔离来宾的管理员操作。使用全新的实验目录、共享和账户，逐项确认目标尚不存在后再创建，遇到错误停止。客户端通过 `\\192.168.100.20\OpsShare` 进入。

~~~powershell
New-Item -Path "C:\OpsShare" -ItemType Directory -ErrorAction Stop
Set-Content -Path "C:\OpsShare\readme.txt" -Value "SMB共享测试文件" -Encoding UTF8
New-LocalUser -Name "OpsRead" -Password (Read-Host -AsSecureString)
New-LocalUser -Name "OpsWrite" -Password (Read-Host -AsSecureString)

$reader = "$env:COMPUTERNAME\OpsRead"
$writer = "$env:COMPUTERNAME\OpsWrite"
icacls "C:\OpsShare" /grant "${reader}:(OI)(CI)RX" "${writer}:(OI)(CI)M"
New-SmbShare -Name "OpsShare" -Path "C:\OpsShare" -ReadAccess $reader -ChangeAccess $writer

Get-SmbShare -Name OpsShare
Get-SmbShareAccess -Name OpsShare
icacls "C:\OpsShare"
~~~

三个检查分别给出共享和本地路径、共享 ACL、NTFS ACL。`(OI)` 让授权可由文件继承，`(CI)` 对应下级容器。同时确认目录上其它组和继承权限。

在客户端依次核对只读账户和编辑账户。只读身份验证前两项；编辑身份从初始不存在的专用测试文件开始逐行执行。创建失败立即停，之后的写入和删除只针对本轮创建的文件。两轮之间按三.3 检查并切换连接。

~~~powershell
Get-Content "\\192.168.100.20\OpsShare\readme.txt"
New-Item "\\192.168.100.20\OpsShare\test.txt" -ItemType File -ErrorAction Stop
Set-Content "\\192.168.100.20\OpsShare\test.txt" -Value "测试内容"
Get-Content "\\192.168.100.20\OpsShare\test.txt"
Remove-Item "\\192.168.100.20\OpsShare\test.txt"
Test-Path "\\192.168.100.20\OpsShare\test.txt"
~~~

原实测 `OpsRead` 读取成功，创建报 `PermissionDenied`，修改和删除无授权，原记录未用只读账户逐项实测。`OpsWrite` 创建、写入、读取和删除均成功，删除后检查得 `Test-Path=False`。

### 2. 只改变 NTFS 层，定位并恢复原授权

原实验先保存目录树的 DACL（控制哪些身份获准或被拒绝访问的权限项列表），再把 `OpsWrite` 在目录上的显式允许从 `M` 改为 `RX`。`/save ... /T` 保存可读取的目录和文件 DACL，应查看失败项和计数。它不备份内容、共享权限或完整安全描述符。保存变更前的条目以便定向恢复。

~~~powershell
icacls "C:\OpsShare" /save "C:\OpsShare-acl-backup.txt" /T
icacls "C:\OpsShare" /grant:r "LAB-WIN-01\OpsWrite:(OI)(CI)RX"
~~~

`/grant:r` 替换该主体在指定对象上的显式允许。此时原账号仍能读，TCP 正常，`Get-SmbShareAccess` 仍为 `Change`。`icacls` 给出 `RX`，新建文件报 `PermissionDenied`，证据指向 NTFS。原实验只将测试账户的这一条恢复成 `M`。

~~~powershell
icacls "C:\OpsShare" /grant:r "LAB-WIN-01\OpsWrite:(OI)(CI)M"
~~~

用 `OpsWrite` 重新创建、修改、读取和删除测试文件，原记录均成功。

## 五、域组实测，NTFS Modify 仍被共享 Read 拦住

### 1. 核对域安全组怎样落到共享权限和文件 ACL

AD 实验把 `C:\AD-LabShare` 发布为 `\\dc01.corp.example.test\AD-LabShare`。DC01 临时兼任实验文件服务器，正式环境需按职责隔离要求规划。测试目录关闭来自上级的 NTFS 继承，保留管理员和 SYSTEM 的必要权限，另外授予两个安全组以下权限。

| 身份 | SMB | NTFS |
|---|---|---|
| `Lab-File-Editors`（`CORP\zhangsan`） | Change | Modify |
| `Lab-File-Readers`（`CORP\lisi`） | Read | Read & execute |
| 管理员、SYSTEM | 必要管理权限 | Full control |

在服务器先用 `Get-SmbShare -Name "AD-LabShare"` 对照共享名和本地路径。再用 `Get-SmbShareAccess -Name "AD-LabShare"` 列出共享入口的授权。

读取文件权限用 `icacls C:\AD-LabShare`。编辑组的原 NTFS 结果为 `CORP\Lab-File-Editors:(OI)(CI)(M)`。在 Windows 11 上分开登录验证，张三可创建文件，李四能读但创建被拒绝。设计财务的读者组与编辑组时同时检查 `Everyone`、`Users` 和继承授权，并补验未授权账户。

### 2. 只改变共享层，然后让张三原路复测

这次把编辑组的共享权限从 `Change` 换成 `Read`，保留 NTFS `Modify`。张三仍能读，创建和修改都提示被拒。先询问是否全组异常、是否只是一个文件，再按地点查三个读数。

~~~powershell
# 获准的 AD 管理端
Get-ADGroupMember -Identity "Lab-File-Editors"

# 文件服务器
Get-SmbShareAccess -Name "AD-LabShare"
icacls C:\AD-LabShare
~~~

张三仍在编辑组，目录仍为 `(M)`，共享显示 `CORP\Lab-File-Editors Allow Read`。原实验在「属性 → 共享 → 高级共享 → 权限」只把编辑组恢复为 `Change`。在 Windows 11 上用张三重新打开共享、读文件、创建、写入并再次修改保存，原实测均成功。

## 六、只有单个文件出问题，就检查它自己的权限与失败动作

能写同目录的其它文件时，分别检查目标文件和父目录的 ACL，再核身份是否还有其它组资格。某些应用保存时会生成临时文件并替换原文件，所需权限可能涉及创建、写入、重命名和删除。保留原应用报错并检查文件属性、锁和打开情况。

~~~powershell
# 文件服务器，文件名沿用原笔记的排查示例
Get-SmbShareAccess -Name "AD-LabShare"
icacls "C:\AD-LabShare\Finance\report.xlsx"
# 有主动目录模块且有权查询的管理端
Get-ADPrincipalGroupMembership -Identity "zhangsan" |
    Select-Object Name
~~~

重点看是否继续继承、有无用户或某个组的额外拒绝、具体拒绝的是哪项动作。目录组关系还要和实际 SMB 身份、客户端令牌对照。原补充实操中见过写入拒绝项范围过广，连带影响其它访问。先保存原 ACL，确认限制是否出于业务要求，再按最小范围调整。验收时由原员工通过相同 UNC 路径执行原来的保存动作。

## 七、复习与资料依据

1. **A · 必须熟记**　445 测试为 `True`，共享访问却报拒绝，接下来核什么？

   核路径、服务器识别的连接身份，以及共享和 NTFS 权限。见第三章。
2. **B · 必须理解**　共享能读却不能写，为什么两个实测各有一个根因？

   本地账户案例中共享仍是 `Change`，NTFS 从 `M` 变为 `RX`；域组案例中 NTFS 仍是 `M`，共享从 `Change` 变为 `Read`。对具体操作分别检查两层。
3. 同组员工都能写，只有张三保存一个文件失败，怎样取证？

   先检查这个文件自身的 ACL 和应用的确切失败动作，再核会话及张三的其它组关系，见第六章。

依据是 Windows 文件共享和 AD 域的授权实验，以及两种权限叠加的补充笔记。445 规则创建和复测、双账户读写以及两次权限回退均为原材料实测，规则删除是原建议。本轮未重跑实验。

- [查看共享 ACL](https://learn.microsoft.com/en-us/powershell/module/smbshare/get-smbshareaccess) · [客户端连接](https://learn.microsoft.com/en-us/powershell/module/smbshare/get-smbconnection) · [服务器会话](https://learn.microsoft.com/en-us/powershell/module/smbshare/get-smbsession) · [icacls](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls)
