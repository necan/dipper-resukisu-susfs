# 小米 8 (dipper) MIUI 12.5 (Android 10 / 4.9.186) ReSukiSU + SUSFS 全功能增强编译仓库

专为保留官方 **MIUI 12.5 (`V12.5.2.0.QEACNXM`, Android 10, Linux 4.9.186)** 的小米 8 (`dipper`) 定制的 GitHub Actions 内核构建仓库。

## 核心特性

1. **内置官方 WLAN + Audio 驱动（解决 MIUI 12.5 刷完没 Wi-Fi / 没声音的问题）**：
   - 自动拉取小米官方对应的 `MiCode/vendor_qcom_opensource_audio-kernel` 与 `MiCode/vendor_qcom_opensource_wlan` 并转为 built-in (`=y`)，调整 `techpack/audio` 初始化链接顺序，清除 `qcacld-3.0` 中的 `-Werror`；
   - 自动向 BakaSU 的 `ksud_integration.c` 注入 `echo 1 > /sys/kernel/boot_wlan/boot_wlan`，开机解密后自动拉起内置 Wi-Fi；
   - 编译完成后自动在 `System.map` 中校验 Wi-Fi、音频、SUSFS 与所有增强驱动符号。
2. **ReSukiSU (BakaSU) + SUSFS v2.4.0 (4.9 non-GKI)**：
   - 集成最新的 `Baka-SU/BakaSU`（原 ReSukiSU）与 Linux 4.9 专用 SUSFS v2.4.0 补丁 + 7 处 inline hook。
3. **增强特性包（`extra_features`，默认全部开启）**：
   - **隐蔽与构建身份净化**：去掉 `-dirty` 与 `+` 后缀、关闭 `CONFIG_LOCALVERSION_AUTO`、保持官方风格 `4.9.186-perf` 与 `builder@mi-server`；保留 `CONFIG_IKCONFIG_PROC=y` 以满足 Android 10 VINTF 启动校验（避免开机弹窗），同时在 `kernel/Makefile` 生成 `/proc/config.gz` 时自动过滤所有 `KSU`/`SUSFS` 条目并将 `CONFIG_SYSVIPC` 伪装为未开启（实际运行内核仍启用 `CONFIG_SYSVIPC=y` 供容器使用）；默认关闭 `KSU_SUSFS_ENABLE_LOG`（可在 workflow 参数按需开启）。
   - **网络与内存增强**：默认拥塞控制切换为 **TCP BBR** + `fq`/`fq_codel` 队列、内置 **WireGuard** (`wireguard-linux-compat`) 内核态驱动、开启 **nftables** (`NF_TABLES` + IPv4/IPv6/INET/NAT/MASQ/REDIR/CT/COMPAT)、开启 **ZRAM LZ4 / LZ4HC + Writeback**。
   - **Realtek USB 千兆与 2.5G 网卡**：移植 `wget/realtek-r8152-linux` (`v2.22.1`) 覆盖 4.9 原版 `r8152.c`，支持 **RTL8152 / RTL8153 (1G)** 与 **RTL8156 / RTL8156B / RTL8156BG / RTL8157 (2.5G/5G)**，同时开启 ASIX AX88179、CDC-ECM/NCM、RNDIS、RTL8150 等常见 USB 网卡驱动。
   - **exFAT + NTFS + ISO / UDF 镜像挂载**：内置 `arter97/exfat-linux`（启用 Android SELinux 虚拟 xattr `u:object_r:exfat:s0`）、4.9 原生 `NTFS_FS + NTFS_RW` + `FUSE_FS`（可配合 `ntfs-3g` 完整读写）、`ISO9660 + Joliet + ZISOFS`、`UDF_FS`、`BLK_DEV_LOOP` 与中文/UTF-8 字符集。
   - **USB OTG 串口驱动**：内置 `USB_SERIAL`、`USB_ACM`、**CH340/CH341**、**CP210x**、**FTDI**、**PL2303**、Qualcomm、Option 驱动，OTG 连接开发板/路由器串口即插即用（`/dev/ttyUSB*`、`/dev/ttyACM*`）。
   - **原生 Docker / Linux 容器全套支持**：关闭 `CONFIG_ANDROID_PARANOID_NETWORK`（解除非 Android 组无法联网限制），开启完整 Namespaces（`USER_NS`/`PID_NS`/`IPC_NS`/`UTS_NS`/`NET_NS`）、`SYSVIPC`、`POSIX_MQUEUE`、Cgroups（`DEVICE`/`PIDS`/`FREEZER`/`CPUACCT`/`CPUSETS`/`MEMCG+SWAP`/`CFS_BANDWIDTH`/`BLK_CGROUP`/`NET_PRIO`/`NET_CLASSID`/`HUGETLB`）、容器网络（`BRIDGE_NETFILTER=y`/`VETH`/`MACVLAN`/`IPVLAN`/`VXLAN`/`IP_VS`/IPv4+IPv6 NAT）、`OVERLAY_FS`、`DM_THIN_PROVISIONING`、`SECCOMP_FILTER`、`EXT4_FS_POSIX_ACL`。
4. **双形态产物**：
   - `dipper-resukisu-susfs.zip`：AnyKernel3 卡刷包（TWRP / KernelFlasher 可刷）；
   - `Image.gz-dtb-susfs`：裸内核镜像，配合本仓库 `tools/repack_boot.py` 与原机 `boot` 备份重打包成 `boot_susfs.img`，支持先用 `fastboot boot` 零风险临时启动测试！

---

## 一、推送更新到 GitHub 并触发编译

```powershell
cd c:\Users\cheng\Desktop\code\_temp\dipper-resukisu-susfs
git add -A
git commit -m "Enable stealth, BBR, WireGuard, nftables, LZ4 ZRAM, r8152 2.5G, exFAT/NTFS/ISO/UDF, USB serial, and Docker support"
git push
```

随后打开仓库页面 → **Actions** → **Build ReSukiSU + SUSFS kernel for Xiaomi Mi 8** → **Run workflow**：
- `variant`: 选 `susfs`
- `builtin_drivers`: 保持 `true`
- `extra_features`: 保持 `true`
- `susfs_enable_log`: 日常使用保持 `false`（排查 SUSFS 问题时可勾选 `true`）

等待约 25–40 分钟构建完成，在 **Artifacts** 或 **Releases (`latest-susfs`)** 下载 `Image.gz-dtb-susfs`（以及 `dipper-resukisu-susfs.zip`）。

---

## 二、安全测试与刷机（强烈建议先 `fastboot boot` 临时引导）

> 已提前备份好原可开机的 boot 分区：`c:\Users\cheng\Desktop\code\_temp\boot_backup_ksu095.img`

1. **在电脑上重打包出可测试的 `boot_susfs.img`**（无需 TWRP，纯 Python 标准库）：
   ```powershell
   python tools\repack_boot.py ..\boot_backup_ksu095.img .\Image.gz-dtb-susfs ..\boot_susfs.img
   ```
2. **手机进入 Fastboot 并临时启动测试（不写入分区，重启即恢复）**：
   ```powershell
   adb reboot bootloader
   fastboot boot ..\boot_susfs.img
   ```
3. **开机后验证新特性**（在 `adb shell` 下执行）：
   ```bash
   # 1) 验证内核版本为干净 4.9.186-perf，且 /proc/config.gz 已净化（不含 KSU/SUSFS 且 SYSVIPC 显示未开启）
   uname -a
   zcat /proc/config.gz | grep -iE 'CONFIG_KSU|SUSFS|KernelSU|SYSVIPC'

   # 2) 验证 BBR 与 WireGuard
   sysctl net.ipv4.tcp_congestion_control
   su -c "ip link add wgtest type wireguard && ip link del wgtest && echo WG_OK"

   # 3) 验证 ZRAM 支持 lz4
   cat /sys/block/zram0/comp_algorithm

   # 4) 验证 exFAT / NTFS / ISO9660 / UDF / OverlayFS
   grep -E 'exfat|ntfs|iso9660|udf|overlay' /proc/filesystems

   # 5) 验证 r8152 2.5G 驱动版本与 USB 串口驱动已注册
   su -c "cat /sys/module/r8152/version 2>/dev/null; ls /sys/bus/usb-serial/drivers"

   # 6) 验证原生容器 / Docker 关键命名空间与网络
   su -c "ls /proc/self/ns && ls /sys/fs/cgroup"
   ```
4. **全部验证无误后固化写入 `boot` 分区**：
   ```powershell
   adb reboot bootloader
   fastboot flash boot ..\boot_susfs.img
   fastboot reboot
   ```

---

## 参考与致谢

- 内核主干与驱动：`MiCode/Xiaomi_Kernel_OpenSource` (`dipper-q-oss`)、`MiCode/vendor_qcom_opensource_audio-kernel`、`MiCode/vendor_qcom_opensource_wlan`
- ReSukiSU (BakaSU)：`Baka-SU/BakaSU`
- SUSFS 4.9 集成脚本与补丁：`UserID114514/dipper-resukisu-build`、`JackA1ltman/NonGKI_Kernel_Build_2nd`、`simonpunk/susfs4ksu`
- 小米 8 内置 WLAN/Audio 驱动方案参考：`Ling-G/xiaomi8-sukisu-build`
- 增强外置驱动：`wget/realtek-r8152-linux`、`arter97/exfat-linux`、`WireGuard/wireguard-linux-compat`
