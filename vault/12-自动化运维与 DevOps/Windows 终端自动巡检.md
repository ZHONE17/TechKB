---
type: 代码与脚本
domain: 自动化运维与 DevOps
tags:
  - PowerShell
  - Windows
  - 巡检
---

# Windows 终端自动巡检

[知识库首页](../00-知识库导航/知识库首页.md) · [知识掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

早上查 Windows 域客户端时，桌面支持需要知道它接在哪块网卡上、能不能联系域内 DNS，以及系统盘还能写多少数据。手工查一次可以用几个命令。定期收集时，脚本还要把每项结果写进固定字段，让接收方区分正常、异常和没有读到数据。

原实验用相同的 `Get-WorkstationReport.ps1` 本地检查了两台 Windows 11 终端。先跟虚拟机的 `Ethernet0` 看报告怎样生成，再将这台虚拟机的 CSV 与宿主机 CSV 合并。最后推演扩大到 50 台时怎样检查缺报。先了解 PowerShell 的对象、错误处理和 CSV 导入有助于理解代码。 [PowerShell 对象、错误与 CSV](../09-编程语言与脚本/PowerShell%20对象、错误与%20CSV.md)

## 二、核心知识速览

- **A · 必须熟记**　分别记录采集是否成功、读数或目标是否符合预期，以及本轮报告是否送达。先看错误字段，再解释空值。
- **B · 必须理解**　按真实接口采集。有 IPv4、没有默认网关的隔离终端仍可能访问同一子网的域控制器。
- **C · 能够查阅**　按终端传入网卡、TCP 目标、磁盘阈值和 DNS 查询。分别检查报告列、行数及中央清单。
- **D · 了解即可**　企业可用计划任务、组策略或终端管理平台推广。执行身份、权限和收集方式要在小批设备上实证。

## 三、从 Windows 对象生成终端和磁盘读数

### 1. CIM 读取计算机名、系统名称与版本

CIM（公共信息模型）类把系统管理信息提供为可读取的属性。以 Windows PowerShell 5.1 在授权的本机查询为例，`Win32_OperatingSystem` 是系统信息类。先确认对象有值，再决定写哪些字段。

~~~powershell
Get-CimInstance Win32_OperatingSystem |
    Select-Object CSName, Caption, Version
~~~

`CSName` 是计算机名，`Caption` 是系统名称，`Version` 是操作系统版本。用于生成报告时，在 `try` 中使用 `Get-CimInstance Win32_OperatingSystem -ErrorAction Stop`。这样查询报错能进入 `catch`，记录 `$_.Exception.Message`。报表中应同时留下系统采集状态和错误字段，系统属性在读不到的情况下可以为空。

原实验用不存在的 `Win32_InvalidTestClass` 模拟查询失败，捕获了无效类错误。实际管理组件损坏、权限或远程连接故障需要独立证据。另一次 `OSVersion` 为空，最后追到赋值与引用的变量名不一致。窗口默认非严格模式时，未定义的变量可能给出 `$null`，因此先对比源对象的 `Version` 和报告赋值语句。

### 2. 固定逻辑盘的剩余空间与采集状态

下面以本机的固定逻辑盘为对象。`DriveType=3` 筛选固定逻辑磁盘，`DeviceID` 给出盘符，`Size` 和 `FreeSpace` 为字节数。原 `Get-DiskReportSafe` 的要点是拿到数据后才比较阈值。

~~~powershell
$disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -ErrorAction Stop)
if ($disks.Count -eq 0) {
    throw '没有采集到固定磁盘'
}
foreach ($disk in $disks) {
    if ($null -eq $disk.FreeSpace -or $null -eq $disk.Size) {
        throw '磁盘容量数据缺失'
    }
    $disk | Select-Object DeviceID, Size, FreeSpace
}
~~~

此片段演示有效性检查。接入巡检时由磁盘采集函数捕获异常，写到 `CollectionStatus` 和 `ErrorMessage`，主脚本可继续其他检查。`DiskHealth` 在采集有效时才判断可用空间是否达到告警阈值。将字节除以 PowerShell 的 `1GB` 得到以 1024 为进位的 GiB。比较原始换算值，显示时可以四舍五入。以原笔记的 38 GB 读数例，20 GB 阈值下正常，60 GB 阈值下告警。

原实验验证了默认阈值、改阈值和无效 CIM 类三种场景。原版尚未实现单块磁盘失败后完整保留其他盘数据，也未采集内存使用率。

## 四、沿虚拟机网卡区分配置、TCP 和 DNS

### 1. 用接口名称和实际网络设计解释空网关

原虚拟机的 IPv4 是 `192.168.126.20/24`，Windows Server 是 `192.168.126.10/24`。在相通的同一二层网段，客户端可直接联系服务器，默认网关可以留空。原脚本的筛选条件为 `$_.IPv4Address -and $_.IPv4DefaultGateway`，要求同时有 IPv4 和默认网关。这让符合实验设计的 `Ethernet0` 被排除，最后变量 `$net` 为空。

`Get-NetAdapter` 可查网卡名称与状态，`ipconfig /all` 可读终端的地址信息，脚本则主要处理 `Get-NetIPConfiguration` 返回的对象。单台只读核查可以直接用 `Get-NetIPConfiguration -InterfaceAlias Ethernet0`。程序内要区分没有找到接口和查询命令失败，可先取全量配置再筛选。

~~~powershell
$InterfaceAlias = 'Ethernet0'
$net = Get-NetIPConfiguration -All -ErrorAction Stop |
    Where-Object { $_.InterfaceAlias -eq $InterfaceAlias } |
    Select-Object -First 1

if ($null -eq $net) {
    throw "指定网卡不存在：$InterfaceAlias"
}
~~~

`-All` 纳入默认查询可能省略的虚拟、回环及断开接口。用 `-eq` 匹配预定名称，`-First 1` 取第一项。以原实验的 `Ethernet99` 验证时，最初把查询错误归为没有 IPv4，修订后可以先判断接口是否存在，再检查对象的 IPv4 属性。若 `Get-NetIPConfiguration` 本身失败，外层捕获查询异常并保留原错误类别，不应把这次查询写成接口不存在。

| 读取值 | 放进报告时的判断 |
|---|---|
| `InterfaceAlias` | 记录实际接口名称，和脚本参数核对 |
| `IPv4Address.IPAddress` | 记录 IPv4 地址，接口存在但该属性为空时单独记录无 IPv4 |
| `IPv4DefaultGateway.NextHop` | 记录网关。确实为空时写「未配置」，根据网络设计判断是否告警 |
| `DNSServer.ServerAddresses` | 记录 DNS 服务器列表。多个地址可用 `-join ';'` 写入同一个 CSV 字段 |

### 2. 测 TCP 53 端口与验证 DNS 响应

请求地址是 `192.168.126.10` 的 Windows Server。在虚拟机的 Windows PowerShell 5.1 中，用以下两次只读检查分别发起连接和查询。目标必须在授权范围内。

~~~powershell
Test-NetConnection -ComputerName 192.168.126.10 -Port 53
Resolve-DnsName -Name 'corp.example.test' -Server 192.168.126.10 -DnsOnly
~~~

前一条使用 `-ComputerName` 指定连接目标、`-Port` 指定 TCP 端口。`TcpTestSucceeded=True` 表示此次建连成功，`False` 表示本次未建连。用 `SourceAddress` 和 `InterfaceAlias` 核对探测实际走的网卡。

后一条用 `-Name` 选域名，`-Server` 指定解析器，`-DnsOnly` 限定 DNS 查询。核对返回记录类型和地址是否符合实验域设计。TCP 53 可连接时，具体域名仍可能解析失败。

原实验在本机检查 `127.0.0.1:65000` 时，Ping 成功但 TCP 失败，先核目标监听和过滤。连接拒绝时先核目标监听、端口和拒绝规则。连接超时则再区分路径、过滤和目标是否在线。TCP 成功后的业务失败，应转查上层协议、身份、配置和服务逻辑。仅凭超时无法确认主机是否关机。 [TCP 与 UDP、ICMP 和端口诊断](../03-计算机网络/TCP%20与%20UDP、ICMP%20和端口诊断.md)

### 3. 用 TcpClient 限制巡检等待时间

Windows PowerShell 5.1 的 `Test-NetConnection` 未提供专门的 TCP 等待超时参数。原 `Test-TcpPort` 使用 .NET `TcpClient`：`BeginConnect()` 发异步连接，`WaitOne(TimeoutMs)` 等待完成信号，完成后调用 `EndConnect()` 读取成功或异常，`catch` 记录错误，`finally` 释放等待句柄和客户端。等待返回 false 时记录超时，并关闭客户端以取消此次探测。完整实现还须按运行时的异步契约收尾。等待完成时也有可能收到连接错误，须用 `EndConnect()` 读取结果。 [TcpClient.BeginConnect 文档](https://learn.microsoft.com/en-us/dotnet/api/system.net.sockets.tcpclient.beginconnect?view=netframework-4.8.1)

例如 `WaitOne(2000)` 用毫秒计时，只限制走到该调用后的等待。准备工作、DNS、清理与其他采集仍占时间。原记录曾把本机未监听端口报成超时。遇到这种差异应对照系统自带的连接测试、目标监听和底层异常，再判断是否需要查防火墙。报告字段应能反查超时与连接异常的区别。

## 五、终端报告的参数、汇总字段与回读

### 1. 脚本如何从单项采集得到 OverallStatus

`Get-WorkstationReport.ps1` 起初做基础采集，后来加入异常处理、TCP 自定义等待和 DNS 查询。每个函数先写自己的读数和异常，主程序再组合自定义对象，最后以 `Export-Csv` 导出固定列。

| 原脚本函数 | 提供给主程序的证据 |
|---|---|
| `Get-SystemReport` | 计算机名、系统名称和版本，失败时写 `SystemError` |
| `Get-NetworkReport` | 选定接口的 IPv4、网关和 DNS，失败时写 `NetworkError` |
| `Get-DiskReportSafe` | 容量、空间告警和采集失败信息，由汇总保留 `DiskError` |
| `Test-TcpPort` | 建连、等待超时或异常，保留 `TcpError` |
| `Test-DnsResolution` | 域名解析结果和 `DnsQueryError` |

读 `OverallStatus` 时，要能回到具体的列。例如一次报告有正常的系统信息、合规的空网关、磁盘空间不足、TCP 成功和 DNS 查询失败。磁盘这一项是**采集成功且有告警**，DNS 这一项是**目标功能未验证成功**。汇总需要把两条事实都留下。采集失败时标出未知范围，保留独立函数的有效数据。已经探测且目标不可达，与前置条件不齐而未执行探测，也分别记录。这里解释原设计如何汇总，原记录未列出完整的状态枚举或各分支优先顺序。

### 2. 同一脚本在虚拟机和宿主机调用

下列命令为原调用记录，需在持有已审阅的原脚本、具备授权且确认网络目标后，从脚本所在目录运行。前面各节的查询片段可用来独立理解输出。

~~~powershell
.\Get-WorkstationReport.ps1 `
    -InterfaceAlias 'Ethernet0' `
    -Target '192.168.126.10' `
    -Port 53 `
    -ThresholdGB 20 `
    -DNSServer '192.168.126.10' `
    -DnsQueryName 'corp.example.test'
~~~

`InterfaceAlias` 决定采集的网卡，`Target` 与 `Port` 只用于 TCP 探测。`ThresholdGB` 选择磁盘剩余量阈值。DNS 服务器及待查域名由 `DNSServer` 和 `DnsQueryName` 分别指定。换终端时先确定实际接口与获准目标，再调整参数。运行后用 `Import-Csv` 打开本轮生成的文件，核计算机身份、列名、`OverallStatus` 与原 TCP、DNS 读数。

### 3. 两台终端报告自动合并的原实测

原实验分别在 Windows 11 企业评估版虚拟机的 `Ethernet0`，以及 Windows 11 家庭中文版宿主机的「以太网」上本地运行同一脚本。两端均为 Windows PowerShell 5.1。虚拟机报告复制到宿主机集中目录。

下面的示例保留合并方式，要求明确选定两个已核对的本轮 CSV，先确认列名兼容、各自来自正确设备且输出使用本轮新文件名。例中使用的三条文件路径应替换为检查过的本机路径。

~~~powershell
$hostCsvPath = 'C:\Inspection\Host.csv'
$vmCsvPath = 'C:\Inspection\Guest.csv'
$summaryPath = 'C:\Inspection\TwoWorkstations-Report.csv'

$hostReport = @(Import-Csv -LiteralPath $hostCsvPath -ErrorAction Stop)
$vmReport = @(Import-Csv -LiteralPath $vmCsvPath -ErrorAction Stop)
if ($hostReport.Count -ne 1 -or $vmReport.Count -ne 1) {
    throw '预期两份输入分别只有一条终端记录'
}

($hostReport + $vmReport) |
    Export-Csv -LiteralPath $summaryPath -NoTypeInformation -Encoding UTF8 -NoClobber -ErrorAction Stop

@(Import-Csv -LiteralPath $summaryPath -ErrorAction Stop).Count
~~~

`@(...)` 让单行报告也按数组处理，`+` 将两个数组合成两行。`-LiteralPath` 按字面读取路径，`-NoTypeInformation` 省去类型信息行，`-NoClobber` 在目标已存在时报错。Windows PowerShell 5.1 的 `-Encoding UTF8` 适合这次含中文的 CSV。原实测按相同合并逻辑导出 `TwoWorkstations-Report.csv`，重新导入读到 **2 条**。现场还要核两个计算机名、时间和状态，才能排除重复行或旧报告。

## 六、用预期设备清单找出缺报

### 1. 从 50 台中的 3 台缺报追到传输环节

假设预期 50 台终端在本轮出报告，中央目录有 47 台的有效新报。用资产 ID 或可稳定识别的计算机名对比清单，同设备重复报告按本轮时间和报告状态检查。以下是规模化推演。原实验实际完成两端本地执行、复制、合并与回读，尚未验证 WinRM 批量执行、GPO（组策略）下发、任务计划程序、自动上传或 50～100 台集中运行。

| 找哪一步 | 如何判断 |
|---|---|
| 设备是否在线 | 查清三台具体资产、在线记录和实际 IP。关机时本地脚本无法写新报告，缺报也可能来自后续环节 |
| 脚本是否执行 | 查运行账户、脚本路径、执行策略、计划任务状态和本地日志，确认本轮确实启动 |
| 本地是否落盘 | 对照本轮时间核本机 CSV。无新文件时检查脚本退出和导出错误。有新文件则先读表头和终端标识 |
| 是否成功传输 | 若走 SMB（Windows 文件共享），可在终端对实际文件服务器运行 `Test-NetConnection -ComputerName 实际文件服务器 -Port 445`。连接成功后核共享路径、认证身份、共享权限及 NTFS（文件系统）写权限 |
| 中央是否成功接收 | 在授权目录核文件、时间、计算机名、表头和导入结果，确认汇总的是本轮该设备 |

### 2. 报告里的一项失败和整个设备没报

如果系统信息和磁盘采集成功、DNS 查询失败，主脚本应产出报告并存下故障线索。如果目标 DNS 服务停止，本机仍可报告连接失败或超时。如果这台终端本身没有执行，中央目录不会凭空收到错误行。把「哪几项异常」和「哪几台缺报」分别反馈给支持人员，排障时沿表里的第一处缺证重新查。 [SMB 共享与有效权限](../04-操作系统/Windows/SMB%20共享与有效权限.md)

## 七、复习与来源

1. 原虚拟机的默认网关为空，为什么还能查询域内 DNS？先对照同网段、二层连通及指定 DNS 的查询结果，再解释空网关。见四.1、四.2。
2. 采到 38 GB 剩余与 CIM 查询异常各如何处理？前者与阈值比较，后者给采集失败并保留错误，健康结论待查。见三.2。
3. 本地 CSV 已生成，中央只看到上周文件，先查什么？核本轮文件时间，查传输身份、实际共享目录权限和接收结果。见六.1。
4. 如何从两台扩展到 50 台？先审定执行入口、参数与输出身份，在小批终端验证执行、传输和中央回读，再按预期清单查缺报。见五、六章。

来源为 Windows PowerShell 运维脚本与自动巡检原笔记，覆盖 CIM、网卡、磁盘、连接超时、参数化报告及双端汇总。正文的短片段和路径示例用于独立练习，报告字段及双端范围按原记录说明。
