---
title: PowerShell 对象、错误与 CSV
type: 操作手册
domain: 编程语言与脚本
status: 维护中
tags:
  - PowerShell
  - Windows
  - CSV
---

# PowerShell 对象、错误与 CSV

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

一份 Windows 巡检报告要回答机器是谁、查到了哪些状态、哪些项目没能查完。先让命令返回对象，用对象的属性计算和筛选，再把结果导出为表格。某项查询失败时，还要把失败的原因保留在表里，避免汇总人员把空值当成正常。

下文以 Windows PowerShell 5.1 为原学习环境，沿着磁盘和网络巡检解释结果如何进入 CSV，再用资产台账演示按编号修改一行。

## 二、核心知识速览

| 环节 | 需要掌握 |
|---|---|
| 读取和计算 | 用对象属性和类型比较，选列用 Select-Object |
| 查询失败 | 判断是否终止、是否能 catch，以及返回的业务状态 |
| 生成报告 | 输出同结构对象，导出前保留关键列及实际状态 |
| 验收报告 | 核路径、编码、各列、设备数量、时间和异常原因 |
| 启动脚本 | 识别解释器版本、组策略优先级和脚本文件编码 |

## 三、从服务与磁盘对象读取属性

### 1. 管道把上游对象交给下游命令

PowerShell cmdlet 通常输出带属性的 .NET 对象。Linux Shell 中常见的外部程序管道传递字节流，工具可再解析文本或 JSON。PowerShell 在传给原生命令时也要考虑文本转换边界。下列是 Windows 上的只读示例。

~~~powershell
Get-Service |
    Where-Object { $_.Status -eq 'Running' } |
    Select-Object -First 5 Name, Status
~~~

`Get-Service` 产生服务对象，`$_` 指这次处理的服务，`.Status` 读取状态。`Select-Object` 选前五条及名称和状态。可先用 `Get-Command Get-Service` 核命令与类型、`Get-Help Get-Service` 查参数，再用 `Get-Service | Get-Member` 看对象属性和方法。系统信息和卷空间也能用这种方式取属性。

### 2. 变量、数值阈值与函数参数

`$name = 'Windows11'` 保存字符串，`Write-Output $name` 送到成功输出流。需要保留对象时，可把 `Get-CimInstance Win32_OperatingSystem` 的返回值赋给 `$os`，再读 `$os.CSName`、`$os.Caption` 与 `$os.Version`。

| 运算符 | 含义 |
|---|---|
| `-eq` / `-ne` | 等于 / 不等于 |
| `-gt` / `-lt` | 大于 / 小于 |
| `-ge` / `-le` | 大于等于 / 小于等于 |
| `-and` / `-or` / `-not` | 逻辑与 / 或 / 非 |

下面用模拟磁盘演示函数。调用者也能把经过校验的实际磁盘对象传入。`foreach` 逐盘处理，`1GB` 用 1024³ 字节换算，原例沿用字段名 FreeGB。阈值比较用未四舍五入的数字，显示才保留两位小数。

~~~powershell
function Get-DiskReport {
    param(
        [Parameter(Mandatory)] [object[]]$Disks,
        [double]$ThresholdGB = 20
    )

    foreach ($disk in $Disks) {
        $freeGB = $disk.FreeSpace / 1GB
        $status = if ($freeGB -lt $ThresholdGB) {
            '空间不足'
        } else {
            '正常'
        }
        [PSCustomObject]@{
            ComputerName = $env:COMPUTERNAME
            Drive        = $disk.DeviceID
            FreeGB       = [math]::Round($freeGB, 2)
            Status       = $status
        }
    }
}

$demo = [PSCustomObject]@{ DeviceID = 'C:'; FreeSpace = 38.5GB }
Get-DiskReport -Disks @($demo) -ThresholdGB 60
~~~

样例输出 C:、38.5 和空间不足。函数参数负责重复调用，脚本顶部的 `param()` 则能为整个 .ps1 接收网卡、端口等参数。多机巡检另需部署和回收报告。日志字符串中的 `$($disk.DeviceID)` 可将属性表达式插入双引号字符串。

## 四、将错误记录和目标状态写进对象

### 1. ErrorAction 控制非终止错误

**B · 必须理解**　`try/catch` 捕获进入当前异常处理范围的终止错误。非终止错误默认可能显示后继续。`-ErrorAction` 是支持通用参数的命令的单次设置。

| 值 | 行为 |
|---|---|
| `Continue` | 报告非终止错误，继续 |
| `SilentlyContinue` | 隐藏该错误的显示，继续 |
| `Stop` | 将此类错误提升为可捕获的终止错误 |

原防火墙实验删除名为 `OpsLab-Block-TCP443` 的规则后，`Get-NetFirewallRule -Name 'OpsLab-Block-TCP443'` 返回 `ObjectNotFound`。加 `-ErrorAction SilentlyContinue` 后无显示。权限错误也可能被隐藏。需要辨别失败时，可在获准的 Windows 测试主机执行以下只读查询。catch 保留错误 ID 与描述，先分类再判断是否为预期的未找到。

~~~powershell
try {
    Get-NetFirewallRule -Name 'OpsLab-Block-TCP443' -ErrorAction Stop
} catch {
    [PSCustomObject]@{
        ErrorId = $_.FullyQualifiedErrorId
        Message = $_.Exception.Message
    }
}
~~~

原 DNS 教学对照用 `Resolve-DnsName` 查询教学名称 `missing.corp.example.test`。若设置 Continue 而下一行直接写“正常”，非终止错误后仍会执行该赋值。将该查询设为 Stop，且对成功返回的记录做必要校验，失败分支再区分名称不存在、超时、服务不可达及权限。查 Windows 原生程序退出时应按其约定读取 `$LASTEXITCODE`，解析阶段的语法错误另行处理。

### 2. 把失败结果与整体状态一起报告

查询成功但筛选后零行，可能只是没有匹配。查询成功但缺少业务必需数据，可在 try 中用 `throw` 转入失败分支。若 `Test-NetConnection` 正常返回对象且 `TcpTestSucceeded` 为 False，业务判断应读属性。需要清理资源时使用 `finally`。

| 单项状态 | 含义 |
|---|---|
| 正常 | 已完成且证据符合预期 |
| 异常 | 已完成且结果确认不符合预期 |
| 检查失败 | 执行或取证未能给出可靠结果 |
| 未检查 | 尚未执行或按计划跳过 |

原巡检把系统、网络和磁盘封装成独立检查，返回 `CollectionStatus`、`ErrorMessage` 与业务字段。成功且无告警才汇总为正常，确认业务异常时汇总为发现异常，证据缺失时汇总为采集不完整。两类问题可以同时留在明细。原测试指定不存在的 `Ethernet99`，网络采集失败，系统、磁盘和 TCP 仍执行，CSV 可回读采集不完整。

## 五、用 CSV 保存结构并回读验收

### 1. 挑选列、导出与类型恢复

**C · 能够查阅**　`Select-Object` 保留为对象，可继续导出。`Format-Table` 或 `Format-List` 生成显示指令，应放在控制台输出末端。下列片段接第三章的模拟对象，`$csvPath` 应预先设为已批准输出目录内的新文件名。`-NoClobber` 保护已有文件。

~~~powershell
try {
    Get-DiskReport -Disks @($demo) |
        Select-Object ComputerName, Drive, FreeGB, Status |
        Export-Csv -LiteralPath $csvPath -NoTypeInformation -Encoding UTF8 -NoClobber -ErrorAction Stop
    $imported = @(Import-Csv -LiteralPath $csvPath -Encoding UTF8 -ErrorAction Stop)
    $imported | Format-Table -AutoSize
} catch {
    throw
}
~~~

`-NoTypeInformation` 禁用类型信息行。`-Encoding UTF8` 明确编码，Windows PowerShell 5.1 的 UTF8 导出带 BOM，PowerShell 7 的 UTF8 默认无 BOM。导入后的 FreeGB 常为字符串，数值排序与阈值判断前要验证非空且可解析，再按来源的数字格式转换，例如已验证的样例可用 `[double]$imported[0].FreeGB`。上面四列是教学对象，原完整巡检还有 IPv4、DNS、TCP、OverallStatus 等字段。

原巡检验收先用 `Test-Path -LiteralPath` 核存在，`Get-Content -LiteralPath` 核文件开头，再 `Import-Csv` 看记录数、列名、计算机名、检查时间和关键状态。若查最新文件，可用 `Get-ChildItem -Filter 'WorkstationReport-*.csv' -File`，按 `LastWriteTime` 降序并取首项，再核记录属于本轮。脚本所在目录可用 `$PSScriptRoot` 定位，文件名可含计算机名和时间戳。终端报告缺交时，先按清单确认设备在线，再核脚本的本地执行记录与 CSV。文件已有时，确认共享路径、执行身份、SMB 认证、共享与 NTFS 写入权限。TCP 验证要核目标地址、监听与防火墙，再验实际共享写入。可 ping 通或能连端口只说明对应网络层有响应。最后核名单和报告数量。

### 2. 原台账按资产编号改一行

原资产台账将 `OPS-WS-001` 的资产状态改为待检查。批准编辑前备份并核真实文件，可用 `Get-ChildItem 'C:\OpsLab\Assets'` 列目录。原记录曾把“台账”输成“台帐”，触发 `FileNotFoundException`。

**C · 能够查阅**　下面把原台账的导入、选择、改值和回读串起来。在已获准且已确认备份可用的工作副本上运行，把 `$workCsv` 和 `$stagedCsv` 分别设为副本和同目录下尚不存在的暂存文件的绝对路径。片段输出验证过的暂存结果，正式发布另按授权执行。

~~~powershell
$assets = @(Import-Csv -LiteralPath $workCsv -Encoding UTF8 -ErrorAction Stop)
if ($assets.Count -eq 0) {
    throw '台账没有数据行。'
}
$columns = @($assets[0].PSObject.Properties.Name)
if ('资产编号' -notin $columns -or '资产状态' -notin $columns) {
    throw '台账缺少资产编号或资产状态列。'
}

$target = @($assets | Where-Object { $_.资产编号 -eq 'OPS-WS-001' })
if ($target.Count -ne 1) {
    throw "OPS-WS-001 匹配到 $($target.Count) 行，停止编辑。"
}
$target[0].资产状态 = '待检查'
$assets | Export-Csv -LiteralPath $stagedCsv -NoTypeInformation -Encoding UTF8 -NoClobber -ErrorAction Stop

$saved = @(Import-Csv -LiteralPath $stagedCsv -Encoding UTF8 -ErrorAction Stop)
if ($saved.Count -ne $assets.Count) {
    throw '回读行数与预期不一致。'
}
$savedColumns = @($saved[0].PSObject.Properties.Name)
if (($savedColumns -join [char]0) -cne ($columns -join [char]0)) {
    throw '回读列名或列顺序与预期不一致。'
}
for ($i = 0; $i -lt $assets.Count; $i++) {
    foreach ($column in $columns) {
        if ($saved[$i].$column -cne $assets[$i].$column) {
            throw "回读第 $($i + 1) 行时，字段 $column 与预期不一致。"
        }
    }
}
$saved | Where-Object { $_.资产编号 -eq 'OPS-WS-001' } | Format-Table -AutoSize
~~~

`@(...)` 让零行、一行和多行都能用 `.Count` 检查。只改目标行，再逐列核对回读内容，包括其他设备的原字段。列名用 CSV 表头中不会出现的空字符连接后比较，以核顺序。导出报错即停止，`-NoClobber` 也防止同名文件被覆盖。最后才用 `Format-Table` 显示目标，应看到 `OPS-WS-001` 的状态为待检查。

台账保存当前状态，交接记录保存人、时间、动作及验收。原训练只生成并验证模拟归还记录，实际数据擦除、实体检查和交接未实测。路径可用 Tab 补全。

## 六、检查 .ps1 的启动策略和编码

用 `$PSVersionTable.PSVersion` 确认解释器。核 `Get-ExecutionPolicy` 的有效值及 `Get-ExecutionPolicy -List` 的作用域。作用域优先级依次为 MachinePolicy、UserPolicy、Process、CurrentUser、LocalMachine。原 Windows PowerShell 5.1 首次运行脚本因策略受限，在获准实验会话运行过 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned -Force`。当时的 `-Force` 仅跳过提示。批准执行后用 `Get-ExecutionPolicy` 核有效策略，再用 `& $scriptPath` 调用。临时设置随会话关闭失效。企业组策略在前，需按管理员约定的签名和执行方式处理。RemoteSigned 对带互联网来源标记的脚本通常要求可信签名。执行策略之外还要核来源、权限和变更流程。

原含中文脚本两次遇到错误，包括意外标记、未终止字符串及缺少右大括号。Windows PowerShell 5.1 可能把无 BOM 的 UTF-8 当本地 ANSI。先按正确编码打开，检查原文，再用 VS Code 的 Save with Encoding 保存为 UTF-8 with BOM。只读核查可用 `[System.IO.File]::ReadAllBytes($scriptPath)`，确认长度至少 3 后用 `[BitConverter]::ToString($bytes, 0, 3)`，`EF-BB-BF` 为 UTF-8 BOM。读取 CSV 时还需要单独确认它的编码。

## 七、复习与资料依据

1. 为什么报告可能写了正常，但 DNS 查询失败？非终止错误可能执行下一行，先核查询状态、返回数据及错误处理。见第四章。
2. 怎样核验 CSV 是本次巡检？同时核时间、计算机名、预期数量、列和失败原因。见五.1。
3. 为什么运行正常的台账更新仍需要发布前回读？内存中可能选中多条，输出也可能错列或错编码。见五.2。
4. 客户端没有提交报告，应先检查什么？确认解释器、作用域、错误日志、输出目录和汇总路径。见五.1 和第六章。

原证据来自 Windows 网络、终端台账、PowerShell 巡检和补充练习。磁盘对象为教学数据。 [PowerShell 通用参数](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_commonparameters) · [执行策略](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_execution_policies) · [字符编码](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_character_encoding)
