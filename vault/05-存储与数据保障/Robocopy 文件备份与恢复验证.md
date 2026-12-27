---
title: Robocopy 文件备份与恢复验证
type: 操作指南
domain: 存储与数据保障
status: 维护中
tags:
  - Windows
  - Robocopy
  - 备份
  - 恢复
---

# Robocopy 文件备份与恢复验证

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

财务共享中的 `report.csv` 不见了，有人找到一个同名备份，并说复制任务返回了 1。需要先知道这个备份是不是正确版本，再决定能不能恢复到员工原路径。恢复以后，还要验证员工确实能在自己的账号下打开它。

一份基线是文件仍正常时保存的参考记录，例如相对路径、大小、SHA-256 内容摘要和记录时间。它让我们能判断到手的备份是不是当时预期的文件。下面使用原笔记的单文件场景，分别验证备份、恢复及业务访问。

## 二、核心知识速览

| 需要确认什么 | 对应证据 |
|---|---|
| 备份当时是哪一份文件 | 原可信基线的相对路径、大小、摘要、时间与版本记录 |
| 复制过程有无异常 | Robocopy 的退出码和详细报告 |
| 备份文件内容是否正确 | 每个批准文件与基线的大小及 SHA-256 对照 |
| 恢复有无覆盖其它文件 | 目标范围、目标不存在、无覆盖复制或发布 |
| 原业务是否能用 | 实际文件 ACL、共享权限、原账号及原工作流程 |

## 三、先保存可信基线，再核备份文件

### 1. 在源文件稳定时记录相对路径、大小和内容摘要

以下是 Windows PowerShell 单文件示例，保留原材料的源目录，备份放新建的独立版本目录。执行者先确认备份盘位置、已有目录和权限，保护基线文件，并确保备份期间源文件稳定，例如按批准流程暂停写入或从一致性副本取文件。

~~~powershell
$baselineReady = $false
$sourceDir = "C:\Shares\Finance"
$name = "report.csv"
$source = Join-Path $sourceDir $name
$backupDir = "D:\Backup\Finance-20261221"
$baselinePath = Join-Path $backupDir "baseline.csv"

try {
    $file = Get-Item -LiteralPath $source -ErrorAction Stop
    $hash = (Get-FileHash -LiteralPath $source -Algorithm SHA256 -ErrorAction Stop).Hash
    New-Item -Path $backupDir -ItemType Directory -ErrorAction Stop | Out-Null

    [pscustomobject]@{
        RelativePath = $name
        Size         = $file.Length
        SHA256       = $hash
        RecordedAt   = (Get-Date).ToString("o")
    } | Export-Csv -LiteralPath $baselinePath -NoTypeInformation -Encoding UTF8 -NoClobber -ErrorAction Stop
    $baselineReady = $true
} catch {
    throw "新备份目录或基线生成失败，停止复制：$_"
}
~~~

`RelativePath` 给出相对位置，`Size` 是字节数，`SHA256` 对照内容，`RecordedAt` 保留时区与采集时间。批量备份要逐项记录有归属的相对路径而非总数。核原源、备份及基线的实际归属，保护清单免遭随意改写。执行时确保同名旧基线和目录不会被覆盖。

### 2. Robocopy 只挑这一个文件，立刻保存退出码

~~~powershell
if (!$baselineReady -or (Test-Path -LiteralPath (Join-Path $backupDir $name))) {
    throw "基线未生成或版本目录已有目标文件，停止复制。"
}
robocopy $sourceDir $backupDir $name /R:2 /W:1
$copyExitCode = $LASTEXITCODE
if ($copyExitCode -ge 8) {
    throw "Robocopy 报告复制失败，请查有问题的文件和报告。"
}
~~~

`/R:2` 最多重试两次，`/W:1` 每次重试等待一秒。第三个位置参数是文件筛选，限制本次范围。准备时确认源、目标和目标容量，避免误操作共享目录。使用 Windows PowerShell 时紧接原生命令读取 `$LASTEXITCODE`，防止被另一条原生命令覆盖。

| 退出码 | 读法 |
|---|---|
| 0 | 没需要复制的文件，未报告额外差异或失败 |
| 1 | 至少有文件复制成功，未报告失败 |
| 2 到 7 | 可能组合了目标独有文件、差异或复制标志；未标记复制失败，检查报告 |
| 8 及以上 | 至少一次复制失败，先排故 |

### 3. 导入基线，核一条与预期版本匹配的记录

~~~powershell
$records = @(Import-Csv -LiteralPath $baselinePath -ErrorAction Stop)
if ($records.Count -ne 1 -or
    $records[0].RelativePath -ne $name -or
    $records[0].SHA256 -notmatch '^[0-9A-Fa-f]{64}$' -or
    $records[0].Size -notmatch '^\d+$' -or
    [string]::IsNullOrWhiteSpace($records[0].RecordedAt)) {
    throw "基线记录不完整，停止恢复。"
}
$expected = $records[0]
$backup = Join-Path $backupDir $name
$actual = Get-Item -LiteralPath $backup -ErrorAction Stop
$actualHash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256 -ErrorAction Stop).Hash
if ($actual.Length -ne [long]$expected.Size -or $actualHash -ne $expected.SHA256) {
    throw "备份文件与基线不一致。"
}
~~~

检查的是本次需要的 `report.csv`，并按外部备份记录确认这条基线的版本和时间与目标一致。示例以单文件一条记录为验收。返回码小于 8 或 `Test-Path=True` 只是前面的部分证据，不能省掉基线和内容核对。

## 四、只恢复缺失文件，保留并发文件的安全边界

### 1. 核准恢复范围、目标和原版本是否存在

从故障工单确认批准、版本、源备份和目标实际位置。检查目标目录已存在且访问正确的共享盘，并判断文件或业务有无占用。应提前核预期的 NTFS ACL、共享权限和必须保留的文件属性。记录旧文件有无被移动、删除或改名等证据。

~~~powershell
$target = "C:\Shares\Finance\report.csv"
Test-Path -LiteralPath $backup -PathType Leaf
Test-Path -LiteralPath $target
~~~

原例在确保目录已审批、备份已验且目标不存在时，用 `Copy-Item -LiteralPath $backup -Destination $target -ErrorAction Stop` 只恢复一个文件。实际恢复还要处理并发写入和暂存权限。下面使用目标 NTFS 卷上的独立受限目录，不放在对员工提供的共享路径内。先核对两目录实际同卷、没有跨卷重解析，并确认暂存目录仅允许获准恢复人员访问。

### 2. 在受限目录复制并校验，再按批准权限无覆盖发布

下面在文件服务器、已通过基线检查的同一 PowerShell 会话运行。`$stageDir` 是由管理员事先建立并核验的受限目录。备份和基线保留在原位置。

~~~powershell
$targetDir = [System.IO.Path]::GetDirectoryName($target)
$stageDir = "C:\Recovery-Staging\Finance"
$stageReady = $false
if (!(Test-Path -LiteralPath $stageDir -PathType Container) -or
    !(Test-Path -LiteralPath $targetDir -PathType Container) -or
    (Test-Path -LiteralPath $target)) {
    throw "暂存或目标目录未就绪，或目标已存在，停止恢复。"
}

$stage = Join-Path $stageDir ("restore-" + [Guid]::NewGuid().ToString("N") + ".tmp")
try {
    [System.IO.File]::Copy($backup, $stage, $false)
    $stagedFile = Get-Item -LiteralPath $stage -ErrorAction Stop
    $stagedHash = (Get-FileHash -LiteralPath $stage -Algorithm SHA256 -ErrorAction Stop).Hash
    if ($stagedFile.Length -ne [long]$expected.Size -or $stagedHash -ne $expected.SHA256) {
        throw "暂存文件与基线不一致。"
    }
    $stageReady = $true
} catch {
    throw "暂存失败，禁止发布。请核本轮暂存路径和错误：$_"
}
~~~

`File.Copy` 的 `$false` 禁止覆盖已存在的文件。成功暂存只证明内容已对。发布前按批准的文件权限基线应用并核对暂存文件的 ACL、属主及必需属性，确认它在实际共享下也符合原权限。若需要继承，先核移动的实际 ACL 行为并明确如何保留盘上预期配置。若无法确认权限，继续将文件留在受限目录。

以下为完成上述检查后才执行的发布块。保护暂存目录不被其它会话修改，同一个故障仍须处在批准的停写或隔离窗口。

~~~powershell
if (!$stageReady -or (Test-Path -LiteralPath $target)) {
    throw "尚未完成暂存校验，或目标已存在，停止发布。"
}
try {
    [System.IO.File]::Move($stage, $target)
} catch {
    throw "发布失败，保护现有目标并核对本轮暂存位置：$_"
}
~~~

此处 `File.Move` 使用无覆盖的两个参数；若同名正式文件在等待期间出现，操作报错，原文件继续保留。若发布失败，记录实际失败原因和暂存位置，按授权处理。单文件恢复不使用 `/MIR`；镜像可能删除目标独有、源端没有的文件。

## 五、恢复以后从内容、权限和原账号三个位置验收

1. 按实际路径读大小并计算 `Get-FileHash -LiteralPath $target -Algorithm SHA256`，与已验证的记录对照。确认文件版本、时间和真实业务用途。
2. 用文件服务器上的 `icacls "C:\Shares\Finance\report.csv"` 核 ACL。恢复文件可能继承目录权限，内容相同不保证原来保护文件的访问条目还在。按批准权限基线核文件及共享两层授权，见[SMB 共享与有效权限](../04-操作系统/Windows/SMB%20共享与有效权限.md)。
3. 从原员工会话用 `Test-NetConnection FS01 -Port 445` 查连接，`Get-ChildItem "\\FS01\Finance"` 查共享。用 `Get-SmbConnection -ServerName FS01` 核实际共享和连接凭据，确认没有沿用管理员会话。再用该员工身份打开、读取文件并验证获准的业务动作。改动业务报表前应明确允许范围及验证后的处理要求。管理员能读不能作为普通用户验收。

完整验收记录应对应具体的恢复对象、版本、大小与摘要、身份、权限及业务读数。整体恢复目标见[快照、备份与恢复目标](快照、备份与恢复目标.md)。

## 六、复习与资料依据

1. **B · 必须理解**　Robocopy 返回 1，还需要拿到什么证据？

   先确认正确版本，用可靠基线核备份文件的大小、内容和路径，再验证实际恢复能力。见第三章。
2. 工作文件在计划恢复时重新出现，应怎样处理？

   停止发布，保护重新出现的文件并核实际版本。此前检查过不存在，仍应使用无覆盖机制。见第四章。
3. 摘要与原文件一致，员工还打不开，去哪核？

   对比真实连接凭据、文件 NTFS ACL、共享 ACL，再由原员工会话按原入口验证。见第五章。

单文件备份、还原与验收案例来自 Windows 文件共享的规划和演练笔记。本文保留原命令的参数和边界，补充无覆盖发布以解决并发出现同名文件的情况。本轮未复制或恢复真实业务文件。

- [Microsoft Robocopy 手册](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/robocopy) · [Robocopy 退出码](https://learn.microsoft.com/en-us/troubleshoot/windows-server/backup-and-storage/return-codes-used-robocopy-utility) · [.NET File.Move](https://learn.microsoft.com/en-us/dotnet/api/system.io.file.move) · [NTFS 复制和移动权限](https://learn.microsoft.com/en-us/troubleshoot/windows-client/windows-security/permissions-on-copying-moving-files)
