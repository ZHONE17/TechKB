# AD 域、域控定位与客户端加域

[知识库首页](../../00-知识库导航/知识库首页.md) · [知识掌握等级说明](../../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

给新员工交付一台 Windows 电脑时，如果每台终端都单独建账户，他换电脑或访问一台文件服务器，管理员就得重新处理身份和权限。AD 域可以把用户、计算机和组放到一处管理。员工在哪台机器上能登录、能访问哪个共享，仍要按该身份的授权决定。

原实验在 VMware 中用 `DC01` 建立 `corp.example.test`，再让 Windows 11 客户端加入域。后续巡检曾遇到同样的两个 IPv4 看着在同一网段，域控本机也能查 DNS，来宾客户端却查询超时。下文沿着这台客户端入域的顺序说明：它在找哪个域，怎样从 DNS 找到域控，最后用什么读数确认这台电脑和当前账户各处于什么状态。

## 二、核心知识速览

- **A · 必须熟记**　认识当前账户、电脑的域成员状态和真正使用的 DNS。能用默认解析和指定域 DNS 查同一个 SRV 记录，再核对 DC Locator。
- **B · 必须理解**　域名、域控主机名、域账户、OU、安全组和策略各管什么。IP 看起来同段只有在连接到相应二层网络时才支持直连。
- **C · 能够查阅**　在授权环境核查 AD DS 角色、域控提升结果、目录对象位置、加域权限及安全通道。
- **D · 了解即可**　能区分全局编录、只读域控和功能级别的用途，知道目录恢复与普通虚拟机回退的范围不同。

## 三、本地账户、域账户和服务器角色

### 1. 员工换电脑时谁在认这个账户

在工作组中，电脑通常各自用本地账户管理身份。小规模、独立设备适合这种方式。以原笔记的 `PC01\LabAdmin` 为例，账户存于 PC01 本机的 SAM 账户数据库，登录通常由该设备验证。即使换到另一台电脑创建同名账户，它仍是另一安全主体。

域账户如 `CORP\zhangsan` 存于域的目录数据库。企业可以统一管理账号和组，员工按授权登录成员电脑或访问其它服务。在线域登录通常由域控参与验证，符合策略的客户端离线时也可能使用以前登录的缓存信息。用缓存进入桌面，仍要核对是否真的连通当前域控及资源。

在这两种情形中，`PC01` 和 `CORP` 分别指账号所用的本机和域。即使域用户成功登录，也应根据组、访问令牌和具体对象 ACL 查看权限。 [用户令牌、UAC 与 NTFS 权限](../Windows/用户令牌、UAC%20与%20NTFS%20权限.md)

### 2. AD DS、域控和 DNS 怎样分工

AD DS（Active Directory 域服务）在域控制器上存储用户、计算机和组等目录对象，并提供目录访问和域认证相关服务。`corp.example.test` 是实验域的 DNS 名，`CORP` 是其 NetBIOS 短名，`DC01` 是一台主机。VMware 的虚拟机显示名可以另取。

| 组件或角色 | 在企业网络里负责什么 |
|---|---|
| 域控制器（DC） | 运行域服务。实验实际用了 DC01；DC02 是第二台域控的角色示例。 |
| DNS | 先说出哪些主机提供域服务，再解析这些主机的地址。 |
| 全局编录（GC） | 能搜索林内的目录对象，包含其他域的部分属性，并参与某些认证查询。 |
| 只读域控（RODC） | 目录副本只读，适合经过评估、需要限制域目录写入能力的位置。 |
| FILE01 与 PC01 | 一台可作为文件服务器，一台作为客户端，均可使用域身份并按各自权限控制。 |

林是共享相应目录架构和配置的一组域。林、域功能级别影响 AD DS 可用功能与域控兼容范围。终端需满足加入传统 AD 域的客户端版本要求，和功能级别属于两项核对。

## 四、从安装 AD DS 角色到客户端能找到域控

### 1. 原实验 VMnet1 地址与域控提升

原记录使用 Windows Server 2025 Standard Evaluation（桌面体验）与 Windows 11 企业评估版。在 VMware 宿主机上设置 `VMnet1` 为 Host-only，两台来宾在该网内互通。

| 机器 | 地址 | DNS |
|---|---|---|
| DC01 | 静态 `192.168.126.10/24` | `192.168.126.10` |
| Win11 | `192.168.126.20/24` | `192.168.126.10` |

`/24` 即掩码 `255.255.255.0`。在这套仅主机网络中，DC01 的默认网关留空。对同一虚拟交换网络内的域通信，先核对二层接入和 IP。稳定的域控地址与可解析 AD 区域的 DNS 是后续验证的起点。

原实验先在 Windows Server 更名为 DC01、确认静态地址，再用服务器管理器添加 AD DS 角色。随后在区域和身份已规划好的隔离实验环境执行以下步骤。

1. 选择「将此服务器提升为域控制器」并添加新林，实验根域为 `corp.example.test`。
2. 按本例保留 DNS Server 与全局编录，设置单独保管的 DSRM 恢复凭据，核对短名 `CORP` 与先决条件。
3. 安装并按提示重启后，用获准的域管理员身份验证域、DNS 与共享。首台新林域控提升后，原内置 Administrator 对应新域的内置管理员，本实验用 `CORP\Administrator` 登录。

DSRM 是目录服务还原模式，凭据用于目录服务恢复，应依环境的安全方式保管。默认布局下 `C:\Windows\NTDS\ntds.dit` 保存目录，NTDS 日志参与数据库事务和恢复，SYSVOL 保存要共享的组策略文件和脚本。原笔记在部署前建过基线快照。真实域恢复应准备可验证的系统状态备份和恢复流程；尤其多域控环境，回退操作还要考虑复制与变更记录。

新建隔离实验根域时，向导可能提示找不到父权威区，无法自动创建 DNS 委派。这里要核对是否本来就没有可管理父区。实际域设计需验证委派与解析配置，再分别核实服务能否应答。

### 2. 在 DC01 上确认三种服务和共享入口

安装角色只是形成部署条件。验证时在 DC01 有权限的 PowerShell 运行原笔记的命令。`Get-ADDomain` 需要 ActiveDirectory 模块，`Select-Object` 显示域 DNS 名、短名与 PDC 模拟器角色所在 DC。

```powershell
Get-ADDomain | Select-Object DNSRoot,NetBIOSName,PDCEmulator
Get-Service NTDS,DNS,Netlogon
net share
```

`NTDS` 对应目录服务，`DNS` 负责该区域的解析。`Netlogon` 参与域控制器定位、域登录及安全通道，在域控还参与注册服务定位记录。`net share` 列出本机当前共享。`SYSVOL` 是策略等域共享内容的入口，`NETLOGON` 可用于访问相关的登录脚本。原实验三个服务为 Running，两项共享均存在。客户端能否实际访问还要从另一端验证。

### 3. 从 SRV 到主机地址，再做域控定位

**B · 必须理解**　PC01 要找域控时，先问「哪个主机提供这个域的服务？」域控在 DNS 注册 SRV 记录，里面有目标主机名、端口、优先级和权重。实验查询 `_ldap._tcp.dc._msdcs.corp.example.test`，目标是 `dc01.corp.example.test`，LDAP 端口为 `389`。接着解析这个主机名，A 记录给出 IPv4 `192.168.126.10`；如果有 IPv6 地址，则查看 AAAA。

| 查询对象 | 这次能得到哪部分信息 |
|---|---|
| 区域 `corp.example.test` 的 SOA | 区域主服务器、序列号等管理信息 |
| 区域的 NS | 哪些名称服务器对区域具有权威 |
| LDAP/Kerberos 等服务的 SRV | 候选服务入口及端口 |
| 候选主机的 A 或 AAAA | 用于实际联接的地址 |

DNS 区域是一组由 DNS 服务器管理的记录，这里管理 `corp.example.test`。DC Locator 是 Windows 查找合适域控的过程。找到 SRV 候选后，还要验证这些服务器的可用性和能力，再按域服务需求与站点条件选择。Netlogon 可以缓存定位结果。SOA 查成功表示这次区域查询成功，SRV 有答案表示获取了候选入口。两项之后仍要查能否实际定位域控。

保持同一台客户端、同一张接口，逐项核对原查询。这里的地址是原实验 DNS，请使用业务所在授权环境的配置。

```powershell
ipconfig /all
Get-DnsClientServerAddress -AddressFamily IPv4
Resolve-DnsName "corp.example.test" -Type SOA
Resolve-DnsName "_ldap._tcp.dc._msdcs.corp.example.test" -Type SRV
Resolve-DnsName "_ldap._tcp.dc._msdcs.corp.example.test" -Type SRV -Server 192.168.126.10
Resolve-DnsName "dc01.corp.example.test" -Type A
nltest /dsgetdc:corp.example.test
```

`Get-DnsClientServerAddress` 按接口列出服务器配置，`-AddressFamily IPv4` 只看 IPv4。两条同名 SRV 查询中，一条用客户端的默认解析路径，另一条通过 `-Server` 对照指定 DNS。`Resolve-DnsName` 读的是返回记录或错误。`nltest /dsgetdc:corp.example.test /force` 可请求重新定位，用来复查近期变化。

- 默认解析失败而指定 DC01 成功，先查客户端接入的接口、DNS 配置与解析缓存。
- 两次都失败时，区分服务器返回否定结果和客户端没等到响应。前者先核名称、区域和记录，后者查数据路径、DNS 监听和过滤。
- SRV 与 A 均有预期答复时，再用实际的域控定位和客户端加域结果判断。查必要通信、时间、身份与权限的顺序见七.2。

源记录曾见 `nslookup` 超时，后面的 A 与 SRV 查询成功，原因未完全确定。若 `nslookup` 显示 `Server: UnKnown`，可另核服务器的反向 PTR 记录；还应接着读实际正向查询答复。

## 五、真实案例：IPv4 看似同段却接错 VMnet

### 1. 服务端本机成功后，继续看两台来宾之间的路径

这个案例来自后续 PowerShell 巡检。故障时 DC01 的 DNS 已 Running，网卡 Up，TCP 53 监听正常，本机 SOA 查询成功。Windows 客户端却查不到对应 DNS，TCP 53 也失败。下面是原服务器端命令的含义。

```powershell
Get-Service DNS
Get-NetTCPConnection -State Listen -LocalPort 53
Resolve-DnsName -Name 'corp.example.test' -Server '127.0.0.1' -Type SOA -DnsOnly -ErrorAction Stop
```

第一条查服务，第二条核 TCP 53 监听，第三条确认本机查询可以得到 SOA。DNS 也使用 UDP 53。这个组合确认了本机一侧的三个事实，仍需从 Windows 客户端验证它选择的实际路径。

Windows 是 `192.168.126.20/24`，DNS 是 `192.168.126.10`，看上去与 DC01 同段。检查虚拟网卡后才发现，DC01 接 `VMnet1`（Host-only，`192.168.126.0/24`），Windows 却接 `VMnet8`（NAT，`192.168.100.0/24`）。同样的前缀让终端会尝试在当前链路直连，但两个来宾实际上接在不同的虚拟交换网络上。

### 2. 保持 IP 和 DNS，只调整客户端接入后复测

当时把 Windows 来宾的虚拟网卡从 VMnet8 改到 VMnet1，地址和 DNS 保持原值。复测 TCP 53 为 `True`，SOA 查询成功，并取得域控名称及 `192.168.126.10` 地址。这个前后对照把故障定位到这次虚拟网络配置不一致。

另一个「Ping 通域控，但默认 DNS 配错导致加域失败」是原笔记的排查推演，未单独注入实测。若工作环境确认 DNS 填错，经授权调整目标接口并保存原值。必要时用 `ipconfig /flushdns` 清理该机客户端解析缓存，再重试**默认** SRV 查询与 DC Locator。直接指定正确服务器的成功结果可以用作对照，不能验收默认配置。

## 六、用 OU、安全组和 GPO 分清管理与授权

### 1. 同一用户的目录位置和文件权限从哪里来

本例的 Active Directory 有 `Lab-Users`、`Lab-Groups` 与 `Lab-Computers` 三个 OU（组织单位）。OU 用来整理用户、组或计算机对象，并可用于委派管理或链接组策略。域用户提供员工的身份。安全组把需要同类权限的员工组织起来，作为资源里的授权主体。GPO（组策略对象）描述域用户或电脑应应用的配置。

原实验建立了 `Lab-File-Readers` 和 `Lab-File-Editors`。例如 `zhangsan` 的对象在 `Lab-Users`，他作为 `Lab-File-Editors` 成员获得 `AD-LabShare` 的编辑授权。实际访问还要通过共享与 NTFS 两层检查。移动用户对象会影响目录位置和可能收到的策略，组成员关系由另外的配置决定。

本例的安全组为 **Global + Security**。Global 是组作用域，常用于组织同一域内的成员。Security 是组类别，表示能作为资源授权身份。Distribution 用于分发，通常不能作为 ACL 的授权主体。用户组随令牌参与 ACL 检查，文件继承则来自父目录 ACE。

### 2. 用域控 PowerShell 分别查成员关系和对象位置

用域控或获准的管理工作站上的 ActiveDirectory 模块查看。先从组看成员，再从用户看它具有的组关系。

```powershell
Get-ADGroupMember -Identity "Lab-File-Editors"
Get-ADPrincipalGroupMembership -Identity "zhangsan"
```

排查 OU 位置时用 `-SearchBase` 定搜索起点，`-Filter *` 查该类对象。以下保留原实验的 OU 名称。

```powershell
Get-ADUser -Filter * -SearchBase "OU=Lab-Users,DC=corp,DC=example,DC=test" |
    Select-Object Name,DistinguishedName
Get-ADComputer -Filter * -SearchBase "OU=Lab-Computers,DC=corp,DC=example,DC=test" |
    Select-Object Name,DistinguishedName
```

`DistinguishedName`（DN）是目录对象的位置名称。比如教学值 `CN=PC01,OU=Lab-Computers,DC=corp,DC=example,DC=test`。`CN` 是对象名称，`OU` 表示组织单位，末尾 `DC` 片段组成域名。默认搜索还可覆盖下级容器，要限定直接子对象可用 `-SearchScope OneLevel`。原实验已经建立这些 OU、用户和组，并核实成员关系。对象名和所在 OU 决定后续要找哪些策略链接，不能据此直接判定策略已在客户端应用。

## 七、完成加域并区分三种成功读数

### 1. 先验证条件，再登录复测

原实验的 Windows 11 企业评估版完成真实加域。传统 AD 加域需要支持此功能的客户端版本，例如 Windows 11 Pro 或 Enterprise。Windows Home 不提供普通本地 AD 域成员加入功能。

加域前确认 DC 可达、DNS 能发现域控、时间满足认证条件、域服务可用。分别准备本机管理授权与域侧授权。本机管理员可以更改该机的成员身份，域侧账户还要有创建或复用目标计算机对象的权限。保留原网络、工作组或原域配置、用户数据和本机恢复通道。域对象已存在时，先按当前策略核对对象所有者及复用条件。

在本机以管理权限打开 `sysdm.cpl`，进入「计算机名 → 更改 → 域」。输入 `corp.example.test`，用有权在域内加入或复用该计算机对象的凭据完成验证，看到欢迎提示后按要求重启。

在**成员计算机**上，用获准的本机管理员权限打开提升后的 PowerShell，查机器本身及其与域的连接。

```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object Name,Domain,PartOfDomain
Test-ComputerSecureChannel -Verbose
```

预期 `PartOfDomain=True` 且 `Domain=corp.example.test`，表明该机处于目标域。安全通道检查预期返回 `True`，说明该成员机用于和域通信的信任连接通过本次测试。`-Verbose` 展示检查过程。修复通道需要另行授权。

再让目标员工登录，**在该员工自己的会话中**运行身份查询。

```powershell
whoami
whoami /user
```

`whoami` 给出当前账户，`/user` 同时列出它的 SID。原实验的域用户读数是 `corp\zhangsan`。这个读数验证员工实际登录所用的身份。

### 2. 查到域控但仍加不进去

依照已有证据定位。先确认 DNS 的目标、地址和 Locator 结果，再验证域控需要的通信，包括 DNS、Kerberos、LDAP、SMB 和 RPC。实际端口和过滤边界随部署而定。定位成功后若出现认证错误，再核时钟和相应日志。

若错误出在授权，核实际加域账户、电脑对象及复用策略。客户端 `%windir%\debug\NetSetup.log` 可用同一时段的记录补充证据。处理后复核目标域、机器安全通道及员工会话。

## 八、复习与资料依据

1. 电脑能 Ping 到 `192.168.126.10`，指定它查询 SRV 成功，直接查却失败。先看哪里？

   在客户端查实际接口的 DNS 配置、当前默认解析路径和缓存，复测相同 SRV，再做定位。见四.3 和五.2。
2. SOA、SRV、A 分别回答什么？SRV 之后还要走哪一步？

   SOA 描述区域，SRV 找服务主机与端口，A 给 IPv4。还要验证候选 DC 能提供实际所需服务。见四.3。
3. 员工已经在 `Lab-Users` OU，能否据此确定能改共享文件？

部门文件先查安全组、实际令牌与 SMB、NTFS 两层授权。统一登录提示则是计算机策略，应把 GPO 链接到装有目标计算机对象的 OU，再去客户端验收。见第六章和[组策略应用范围](GPO%20应用范围与生效验证.md)。
4. `PartOfDomain=True`，员工却正在使用本地管理员打开的窗口。怎样验证域登录？

   对照安全通道并在员工的目标会话核对 `whoami` 和 SID。域成员状态与当前窗口身份分别取证。见七.1。

角色部署、DNS 验证、真实加域和目录对象取自 Windows Server AD 实验笔记。错接 VMnet 的恢复取自 PowerShell 巡检原笔记。DC Locator 的区分亦参考技术支持复习。本文未重新创建域、加域或变更 DNS。

- [安装 AD DS](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/deploy/install-active-directory-domain-services--level-100-) · [DC Locator](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/dc-locator) · [AD 安全组](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-security-groups) · [Microsoft 加域诊断](https://learn.microsoft.com/en-us/troubleshoot/windows-server/active-directory/active-directory-domain-join-troubleshooting-guidance)
