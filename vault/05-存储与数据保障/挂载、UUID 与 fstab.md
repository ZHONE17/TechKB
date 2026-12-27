---
title: 挂载、UUID 与 fstab
type: 操作指南
domain: 存储与数据保障
status: 维护中
tags:
  - Linux
  - 挂载
  - fstab
  - UUID
---

# 挂载、UUID 与 fstab

[知识库首页](../00-知识库导航/知识库首页.md) · [掌握等级说明](../00-知识库导航/知识掌握等级说明.md)

## 一、知识导读

服务器重启后，`/data` 目录仍在，昨天的业务文件却不见了。目录原本就是根文件系统的一部分；数据盘挂上时，该目录呈现的是数据盘的文件。只看目录存在，无法判断数据盘是否在提供内容。先确认哪块文件系统正为这个路径服务，再查开机配置。

UUID 是标识具体文件系统的值，`/etc/fstab` 则描述系统希望把什么设备接到哪里。运行中的挂载状态、磁盘上的文件系统标识和 fstab 文本是三份证据。实际排障需要它们相符。

## 二、核心知识速览

| 要核的对象 | 读取方式 |
|---|---|
| 设备及文件系统真实标识 | `lsblk -f` 与 `blkid 设备` |
| fstab 当前配了什么 | 核配置及 `findmnt --verify --verbose` |
| 指定目录上实际挂了什么 | `findmnt -M 目录`、`mountpoint 目录` |
| 挂载缺失时目录落在哪里 | `findmnt -T 路径`、`df -hT 路径` |
| 文件系统与原数据是否正确 | 核来源、类型、容量，读取原测试文件并对照基线哈希 |
| 是否能开机自动恢复 | 获准时重启，从同一目标再做挂载和业务验收 |

## 三、用一块 ext4 逻辑卷解释挂载

### 1. 挂载让指定目录呈现另一块文件系统的数据

原实验使用 `/dev/vg_lab/lv_data` 上的 ext4 文件系统，在 `/mnt/lvm-lab` 读写测试文件。先确认设备、目录、原挂载关系以及目标目录是否遮盖已有文件，再获准改变挂载。卸载前要确认业务及文件引用已释放，不应强行中断正在写入的服务。

~~~bash
sudo mount /dev/vg_lab/lv_data /mnt/lvm-lab
findmnt -M /mnt/lvm-lab
~~~

实验完成、获准卸载时，`sudo umount /mnt/lvm-lab` 解除实际关系。目录仍可能存在，数据盘的数据仅不再经该目录显示。若路径下有业务文件，先分别核它们是在底层目录，还是在要挂入的设备中，必要时先备份和交接。

### 2. 持久化挂载选能定位实际文件系统的标识

~~~bash
lsblk -f
sudo blkid /dev/vg_lab/lv_data
~~~

原 `blkid` 给出 ext4 UUID `2d4e6179-e468-4145-a08a-ec55821c190e`。`/dev/sdb` 这样的名字随硬件枚举可能变化，`/dev/vg_lab/lv_data` 是逻辑卷的设备路径，UUID 是其上 ext4 的标识。LVM PV 另有标识。确认取的是目标文件系统的 UUID。如果克隆设备带来重复 UUID，需要同时核物理设备、挂载和实际数据，避免仅凭 UUID 选错设备。逻辑卷与文件系统层次见[LVM 逻辑卷管理](LVM%20逻辑卷管理.md)。

## 四、修改 fstab 后，静态检查和实际挂载都要验

### 1. 把原 fstab 行的六个字段读明白

~~~text
UUID=2d4e6179-e468-4145-a08a-ec55821c190e /mnt/lvm-lab ext4 defaults,nofail 0 2
~~~

| 字段 | 在这次实验里表示什么 |
|---|---|
| `UUID=...` | 按文件系统 UUID 找来源 |
| `/mnt/lvm-lab` | 已确认存在的挂载目标 |
| `ext4` | 文件系统类型 |
| `defaults,nofail` | 默认选项，且这个非关键测试挂载失败时系统仍可继续启动 |
| `0` | dump 备份标志 |
| `2` | fsck 启动检查顺序字段；传统配置根文件系统常为 1，0 表示跳过 |

手动 `mount` 建立眼下的关系，重启后的配置另由 fstab 等管理。关键业务盘需要核服务与挂载的依赖。在 systemd 中，`nofail` 让启动无需等它成功。业务进程可能早于盘就绪，需要按设计核挂载依赖和实际状态，避免写到根盘的普通目录。

### 2. 先备份和校验，只加载当前需要变更的挂载项

操作前核真实设备和 UUID、工作变更和恢复权限，准备可用的本机控制台。备份 fstab 先独占创建新文件，再复制、比较并核哈希。保存这次成功备份的实际路径和校验值。

~~~bash
backup=$(sudo mktemp /etc/fstab.bak.lvm-lab.XXXXXXXX) &&
sudo cp -a -- /etc/fstab "$backup" &&
sudo cmp -- /etc/fstab "$backup" &&
sudo sha256sum -- /etc/fstab "$backup"
~~~

备份链任一项失败、两份内容不一致或未确认实际备份路径时，先停留排查。核实成功后才运行下一块编辑。

~~~bash
sudo nano /etc/fstab
sudo findmnt --verify --verbose
~~~

按已核设备和目标编辑单条挂载。若校验仍报错，先解决或按备份回退；通过后在 systemd 系统执行 `sudo systemctl daemon-reload`，更新生成的 Unit。加载配置还没有验证实际挂载。

按当前运行状态决定是否测试挂载。目标若已经挂到正确设备，应先核是否需要验证重新挂载；获准卸载时先停写并确认没有使用者。以下命令用于未挂载且已批准测试的原实验目标。

~~~bash
sudo mount /mnt/lvm-lab
findmnt -M /mnt/lvm-lab -o TARGET,SOURCE,FSTYPE,OPTIONS
mountpoint /mnt/lvm-lab
df -hT /mnt/lvm-lab
~~~

先看实际 SOURCE、TARGET 和 FSTYPE 是否匹配，并核文件系统容量。确认这些读数通过后，再用 `sha256sum /mnt/lvm-lab/test.txt` 对照变更前的哈希，继续核原业务读写。原实验重启后自动挂载，测试文件的 SHA-256 与初始记录一致。现场不能重启时，记录当前已验证及开机验证待完成的范围。配置出错时，从保留的管理入口按记录恢复备份、核 fstab 与 Unit，再实际检查挂载及业务。

## 五、两次原故障分别错在目标和来源

### 1. 目标不存在：配置把 lvm-lab 写成了 lmv-lab

原测试 `findmnt --verify --verbose` 得到 `unreachable on boot required target`。逻辑卷、UUID 和 ext4 都能核对。问题集中在该挂载条目的目标，实际目录 `/mnt/lvm-lab` 与配置中的 `/mnt/lmv-lab` 不一致。将配置修正为实际目标后，检查通过。优先对照目标目录与使用方的路径，避免凭错字新建一个以后无人检查的目录。

### 2. 来源找不到：正确目录还在，UUID 指错了盘

原测试故意写错隔离数据盘 UUID。校验结果为 `unreachable on boot required source`，用 `blkid`、`lsblk -f` 对照真实值。原笔记也记录使用 `nofail` 时，`mount` 没显示明显错误，`findmnt` 却没有挂载。改回实际 UUID，重新校验并按四.2 复测后，ext4 容量约 5.9 G，原测试文件哈希未变化。

## 六、重启后 /data 有目录没文件，先保护已写入的两处数据

~~~bash
findmnt -M /data
findmnt -T /data
df -hT /data
~~~

若 `findmnt -M` 没有数据盘而 `-T` 显示根文件系统，协调业务方先停写，将未挂载期间可能写到底层目录的资料保存至批准位置并校对完整性。重新挂入数据盘会遮蔽这些文件的原路径。核设备、UUID、fstab 和启动日志再决定恢复，不能直接清空底层目录。若显示已有挂载，核真实 `SOURCE`、类型、应用具体路径、权限和文件系统状态。

恢复完成后从原业务账号读文件，按场景验证写入，并记录启动和缺盘异常。具体容量证据见[文件系统容量、inode 与磁盘满](文件系统容量、inode%20与磁盘满.md)。这是原材料的企业场景推演，两次错误配置和实验盘重启为原实测。

## 七、复习与资料依据

1. **B · 必须理解**　`findmnt --verify` 通过，系统开机还能没有实际挂载吗？

   静态检查通过只说明相应配置没有发现问题。实际挂载还受设备与启动条件影响，要核来源和数据。见第四章。
2. `/data` 目录存在，`df` 显示根盘，下一步查什么？

   用 `findmnt -M` 和 `-T` 区分精确挂载与目录的实际承载，保护未挂载时误写的文件。见第六章。
3. `required source` 和 `required target` 有什么差别？

   前者优先找设备和 UUID，后者对照准确的目标目录。见第五章。

依据是 LVM 挂载实验、fstab 校验、两次配置错误的记录和现场场景问答。本轮未更改 fstab、挂载设备或重启主机。

- [fstab 手册](https://man7.org/linux/man-pages/man5/fstab.5.html) · [systemd 挂载 Unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.mount.html) · [findmnt 手册](https://man7.org/linux/man-pages/man8/findmnt.8.html)
