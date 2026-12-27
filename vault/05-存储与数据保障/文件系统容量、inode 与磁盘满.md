---
title: 文件系统容量、inode 与磁盘满
type: 故障排查
domain: 存储与数据保障
status: 维护中
tags:
  - Linux
  - 文件系统
  - inode
  - loop
---

# 文件系统容量、inode 与磁盘满

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

数据库报 `No space left on device`，你在根目录运行 `df` 却看到还有 41 GiB。应用可能把文件写在独立数据盘上；也可能目标盘的字节还有余量，却没有空余 inode 可以创建新文件。故障发生后先找出实际失败的路径、运行账户和目标挂载，再读对应空间。

磁盘或逻辑卷提供块设备。文件系统在设备上组织数据块、目录和元数据，再挂到 Linux 的目录树。下面从「应用要追加或新建一个文件」出发，看它消耗什么，再跟踪原来的独立 ext4 写满实验，检查写失败、容量回升与服务恢复分别能拿到什么证据。

## 二、核心知识速览

| 问题 | 检查工具及对象 |
|---|---|
| 主机发现哪些设备 | `lsblk` 查盘、分区、映射和设备层，`lsblk -f` 查类型与标识 |
| 当前目录对应谁 | `findmnt -T 路径` 查承载该路径的挂载，`findmnt -M` 或 `mountpoint` 核指定目录确是挂载点 |
| 字节使用和剩余 | `df -hT 路径` 查当前文件系统，`df -i` 查 inode |
| 哪个目录或文件占空间 | `du -xhd1` 展开同文件系统内的一层，`find -xdev` 找大文件候选 |
| 已删日志还是占空间 | `lsof +L1` 查硬链接计数为零且仍被打开的对象 |
| LV、文件系统和挂载配置 | `pvs`、`vgs`、`lvs` 查 LVM 层；`blkid` 查标识；`findmnt --verify` 验 fstab |
| 文件内容复测 | 用实际业务账号写后读回；`sha256sum` 可核已知测试文件是否一致 |

## 三、先问实际写到了哪个设备，再看容量报表

### 1. 设备、挂载、文件系统和目录有各自的统计范围

常见层次是「磁盘或分区 → LVM 逻辑卷 → ext4 → 目录」。有时直接在分区建立文件系统。LVM 逻辑卷提供容量，文件系统内部再组织可用空间。补充材料的对照例子：`lvs` 给出 6 G，挂上的 ext4 由 `df` 看到 5.9 G，其中某个目录由 `du` 统计为 20 M。三个读数可以同时成立。`du -sh` 调查某一个目录的汇总用量。确认设备、挂载及统计范围后，如果 LV 已到 6 G 而 `df` 仍是旧的 3.9 G，继续核文件系统是否完成扩容。

~~~bash
lsblk
lsblk -f /dev/sdb
findmnt -T /mnt/lvm-lab
findmnt -M /mnt/lvm-lab
df -hT /mnt/lvm-lab
~~~

原实验映射为 `/dev/mapper/vg_lab-lv_data`。把目录传给 `lsblk /mnt/lvm-lab` 曾得到 `not a block device`。设备树用 `lsblk`，查路径实际落点用 `findmnt -T`。如果 `/mnt/lvm-lab` 没挂载，`df` 可继续报告目录所在的根文件系统；`findmnt -M` 则要求这个路径本身是挂载点。LV 与文件系统扩容读数见[LVM 逻辑卷管理](LVM%20逻辑卷管理.md)。

### 2. 同一块文件系统可能耗尽字节、inode 或配额

数据块保存文件内容。inode 是记录文件类型、属主、时间及内容定位等信息的结构；目录项把名字连到它。一个大文件可占很多块。大量小文件可能只用较少数据空间，却消耗许多 inode。不同文件系统分配 inode 的方式不同，ext4 的建库参数不能直接套到所有类型。

~~~bash
df -hT /
df -i /
~~~

原根文件系统 `/dev/mapper/ubuntu--vg-ubuntu--lv` 类型为 ext4；显示 `48G` 总容量、`4.5G` 已用、`41G` 可用、`10%` 使用率，inode 使用率约 `4%`。`-h` 让单位易读，`-T` 显示类型。`Avail` 是可分配空间的统计。以 ext4 为例，普通用户通常不能使用保留块，四舍五入、元数据及统计口径也影响容量列。

| 目标文件系统的读数 | 根据错误继续核 |
|---|---|
| `Avail` 接近 0、`Use%` 接近 100% | 找实际消耗数据块的内容 |
| `IFree` 接近 0、`IUse%` 接近 100% | 检查大量小文件、缓存或目录带来的 inode 压力 |
| 两项都有明显余量 | 核实际失败路径、写入账户配额、挂载及存储限制、报错时间 |

脚本使用可预测的格式和单位，例如 `df -P /` 或 `df -Pk /var/backups/hmdp`，`-P` 采用 POSIX 输出形式、`-k` 指 1024 字节块。备份前只查存在的实际目标，并核独立备份盘是否真的挂在那里。原知识补充使用阈值调低来安全验证告警，未真的耗尽字节或 inode。

## 四、文件系统显示用得多，再查可遍历目录和保留引用

### 1. 只读找大目录和候选文件

~~~bash
sudo du -xhd1 /var/log | sort -h
sudo find /var/log -xdev -type f -size +100M -ls
~~~

`du -x` 限制在同文件系统，`-h` 易读，`-d1` 输出一层，`sort -h` 按带单位容量排序。`find -xdev` 避免进入其它文件系统，`-type f` 只找普通文件，`-size` 依据文件长度筛选。逐个核用途、所有者、日志保留规则和变更批准。原记录 `/var/log/journal` 约 105 M、`/var/log` 约 112 M。与根盘余量结合，这只是目录内占比，不自动构成异常。

### 2. df 比 du 多时，把比较范围与统计对象对齐

用 `df` 查整个文件系统，`du` 通过能访问的目录与文件估计空间。`df` 95 GB 与 `du` 40 GB 是原复习例，先查 `du` 是否覆盖相同挂载、是否有权限、是否跨了别的文件系统或被新挂载遮住了底层目录。元数据、文件系统日志和快照等也会影响实际占用。

目录扫描若出现权限或读取错误，应把已输出的合计视为部分结果。用于比较整个文件系统时，应从实际挂载点开始，并核对扫描期间文件是否在变化。

**C · 能够查阅**　找到现存文件后，还可以区分它的长度和磁盘占用。在 GNU/Linux 上，`du -h -- 文件` 查看为文件分配的空间，`du -h --apparent-size -- 文件` 查看表观大小。把“文件”换成获准检查的实际路径，前后使用同一个文件。

**教学推演。** 一个逻辑长度为 1 GiB 的稀疏文件可能只分配少量数据块。文件中未分配数据块的区间称为空洞，读出来是零。此时表观大小接近 1 GiB，但默认 `du` 的读数可以小得多。定位磁盘占用时，先看默认读数，再用表观大小解释差异。

若怀疑旧应用日志名字已经没了但还被写，在获准主机执行 `sudo lsof +L1`。把查看结果的设备、inode、持有进程和故障挂载匹配。别只凭文件长度或路径显示判断可释放量。链接消失后如果仍有进程持有，需要按应用支持的方式重新打开或受控恢复，见[文件描述符与已删除文件](../04-操作系统/Linux/文件描述符与已删除文件.md)。

## 五、沿独立的 loop 文件系统复盘原写满实验

### 1. 镜像只是常规文件，挂载后才把测试路径接到独立文件系统

loop 设备将普通镜像文件作为块设备提供给 Linux。原实验在专用 `disk.img` 做 ext4，再挂载到 `/mnt/ops-disk-lab`。写进这个目录是否会用实验镜像，取决于挂载实际是否成立。否则写入可能落到根文件系统。

以下为针对原实测的教学重现，只在获准的独立 Ubuntu 来宾上使用。由同一操作者独占完成挂载、写满、恢复和卸载，期间其它会话不要并发装卸、替换挂载或操作本轮目录。先检查来宾及承载虚拟盘的宿主机有足够空间。用新的专用目录、普通镜像文件和其中的新建挂载点。执行下一块之前按说明核确认结果。`mkfs.ext4 -F` 会覆盖格式，只在刚创建的实验普通文件上使用。

~~~bash
lab=$(mktemp -d) || exit 1
img="$lab/disk.img"
mnt="$lab/mnt"
mkdir -- "$mnt" &&
fallocate -l 128M -- "$img" &&
test -f "$img" && test ! -L "$img" &&
mkfs.ext4 -F "$img" &&
sudo mount --source "$img" --target "$mnt" --options loop,nosuid,nodev,noexec
~~~

`fallocate` 预分配约 128 MiB。`mount --options loop` 挂入镜像。原 `findmnt -M`、`mountpoint` 与 `df -hT` 对照读数是 `/dev/loop7 ext4 104M 24K 95M 1% /mnt/ops-disk-lab`。128 MiB 是镜像的长度，文件系统可容纳的数据还受布局及保留块影响。

### 2. 在写入前再次确认镜像对应唯一挂载

每次写入前核该挂载点、设备类型及设备背后的镜像。保留当前路径、镜像和设备读数。下面把这项前检与本次写入连在一起，避免检查失败后仍向普通目录写。

~~~bash
mounted_from() {
    mountpoint -q -- "$mnt" &&
    source=$(findmnt -nr -M "$mnt" -o SOURCE) &&
    test "$(findmnt -nr -M "$mnt" -o FSTYPE)" = ext4 &&
    case "$source" in
        /dev/loop[0-9]*) test "$(sudo losetup -n -O BACK-FILE "$source")" = "$img" ;;
        *) return 1 ;;
    esac
}

unset fill_file fill_identity
if mounted_from &&
   fill_file=$(sudo mktemp "$mnt/fill-test.XXXXXXXX") &&
   mounted_from &&
   test "$(sudo stat -c %d -- "$fill_file")" = "$(stat -c %d -- "$mnt")" &&
   fill_identity=$(sudo stat -c '%d:%i' -- "$fill_file"); then
    df -hT -- "$mnt"
    sudo dd if=/dev/zero of="$fill_file" bs=1M count=120 \
      status=progress conv=nocreat,notrunc
else
    printf '未通过独立镜像或新文件检查，停止写入。\n' >&2
fi
~~~

`dd` 从 `/dev/zero` 读取，按 1 MiB、最多 120 块写入专用文件，`mktemp` 独占创建本轮写满文件，记录其绝对路径与设备号、inode。`nocreat,notrunc` 仅写入已存在的本轮文件，保持实验期间专用目录没有并发写入者。原实验的中止读数为 `104M 102M 0 100%`，inode 使用率仍约 1%。这证明消耗的是可用数据块。若错误表现与已知结果不同，先查生成对象和日志，不能继续扩大写入。

### 3. 只移除本轮测试文件，分别复查实际写入和服务

原实验只删除了自己创建的 `fill-test.bin`，未动真实业务文件。下例仍验证挂载和镜像，仅在同一 Bash 会话中保留了本轮独占创建的路径及文件身份，并且再次核到同一挂载和文件时才清理。如果 `dd` 因写满失败，仍可凭创建的身份清理剩余测试文件。若变量丢失或身份不符，停止并保留现场，避免凭名称猜测。恢复探针由 `mktemp` 单独创建。

~~~bash
if test -n "$fill_identity" &&
   mounted_from &&
   sudo test -f "$fill_file" &&
   sudo test ! -L "$fill_file" &&
   test "$(sudo stat -c '%d:%i' -- "$fill_file")" = "$fill_identity"; then
    sudo rm -- "$fill_file" &&
    df -hT -- "$mnt" &&
    mounted_from &&
    probe=$(sudo mktemp "$mnt/recovery-test.XXXXXXXX") &&
    printf '磁盘空间恢复测试\n' |
      sudo tee "$probe" &&
    sudo cat -- "$probe"
else
    printf '未确认本轮文件身份，停止清理。\n' >&2
fi
~~~

原 `df` 回到 `104M 24K 95M 1%`，`tee` 写入与 `cat` 读回成功。原 Java 仍为 `active`，HTTP `/health` 为 200。两者证明原服务仍可响应，不能由独立镜像的结果推断生产 MySQL 的写满后行为。收尾应由获准操作者确认任务已结束、无进程持有，卸载核实的测试挂载，再按保留要求处理镜像与目录。原实验未完整验收最终卸载和全量清理。

## 六、把同一判断带回 MySQL 或备份写失败

MySQL 容器可能写本机独立卷或绑定目录。先从容器当前挂载与数据库报错中的路径定位宿主机文件系统，再用 `df -hT` 和 `df -i`。

黑马点评（HMDP）的 MySQL 容器遇到容量异常时，可以先从宿主机根挂载取初步读数。这是容量排查推演，数据库写入路径尚未确认。随后用 `sudo docker info --format '{{.DockerRootDir}}'` 查 Docker 根。这个路径是运行时根，用于继续查存储；实际应用数据卷还要对照容器挂载。`sudo docker system df` 可辅助区分镜像、容器及卷的统计范围。

`ENOSPC` 主要是存储写入失败，`Out of Memory` 指内存压力或内存限制，见[cgroup 限制与 OOM 取证](../04-操作系统/Linux/cgroup%20限制与%20OOM%20取证.md)。判断是否出现事务、日志或临时文件写失败需看具体路径和应用错误处理。先保留出错对象与备份，再按变更授权决定归档、轮转、扩容或清理自己的测试对象。禁止未确认就删除 MySQL 数据目录或卷。恢复后用原业务身份核同一路径空间、真实写入和相应服务功能，保留失败时段的历史证据。

## 七、复习与资料依据

1. `df -h /` 显示很多可用空间，MySQL 仍报无法写，先查什么？

   先找到报错的真实写入路径与挂载，再查这个文件系统的 `Avail`、`IFree` 和配额。见三、六章。
2. **B · 必须理解**　给某挂载点写入前，为何不能只看 `df` 能否返回一行？

   没挂上时该目录也属于底层文件系统。检查精确挂载点、设备与对应镜像，成功后才写。见五.2。
3. 测试盘删掉一个大文件，`df` 仍没降，需要继续确认什么？

   核这次操作与异常挂载是否一致，并找打开引用。按获准的服务机制释放后，再核容量及业务。见四.2。
4. 一个现存稀疏文件的逻辑长度为 1 GiB。对同一路径，分别用什么命令看表观大小和已分配空间？为什么读数可能相差很大？

   用 `du -h --apparent-size -- 文件` 查表观大小，读数约为 1 GiB。用 `du -h -- 文件` 查已分配空间，判断磁盘占用时看这一项。空洞没有分配数据块，所以第二个读数可能小得多。见四.2。

依据是 Linux 空间诊断与 loop 写满实验、HMDP 的 MySQL 容量排查推演，以及容量工具笔记。真实耗尽仅限原隔离 loop 的字节；inode 和生产数据库故障是原推演。本轮未创建设备、挂载、写满示例盘或执行清理。

- [Debian df 手册](https://manpages.debian.org/trixie/coreutils/df.1.en.html) · [Debian du 手册](https://manpages.debian.org/trixie/coreutils/du.1.en.html) · [Linux losetup 手册](https://man7.org/linux/man-pages/man8/losetup.8.html) · [ext4 内核文档](https://docs.kernel.org/filesystems/ext4/)
