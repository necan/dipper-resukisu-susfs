# 小米 8 (dipper) MIUI 12.5 (Android 10 / 4.9.186) ReSukiSU + SUSFS 编译仓库

专为保留官方 **MIUI 12.5 (`V12.5.2.0.QEACNXM`, Android 10, Linux 4.9.186)** 的小米 8 (`dipper`) 定制的 GitHub Actions 内核构建仓库。

## 核心特性

1. **内置官方 WLAN + Audio 驱动（解决 MIUI 12.5 刷完没 Wi-Fi / 没声音的问题）**：
   - 自动拉取小米官方对应的 `MiCode/vendor_qcom_opensource_audio-kernel` 与 `MiCode/vendor_qcom_opensource_wlan` 并转为 built-in (`=y`)，调整 `techpack/audio` 初始化链接顺序，清除 `qcacld-3.0` 中的 `-Werror`；
   - 自动向 BakaSU 的 `ksud_integration.c` 注入 `echo 1 > /sys/kernel/boot_wlan/boot_wlan`，开机解密后自动拉起内置 Wi-Fi；
   - 编译完成后自动在 `System.map` 中校验 Wi-Fi、音频与 SUSFS 符号。
2. **ReSukiSU (BakaSU) + SUSFS v2.4.0 (4.9 non-GKI)**：
   - 集成最新的 `Baka-SU/BakaSU`（原 ReSukiSU）与 Linux 4.9 专用 SUSFS v2.4.0 补丁 + 7 处 inline hook。
3. **双形态产物**：
   - `dipper-resukisu-susfs.zip`：AnyKernel3 卡刷包（TWRP / KernelFlasher 可刷）；
   - `Image.gz-dtb-susfs`：裸内核镜像，配合本仓库 `tools/repack_boot.py` 与原机 `boot` 备份重打包成 `boot_susfs.img`，支持先用 `fastboot boot` 零风险临时启动测试！

---

## 一、推送到 GitHub 并触发编译

1. 在 GitHub 新建一个空仓库（公开或私有均可），将本目录推送上去：
   ```powershell
   cd c:\Users\cheng\Desktop\code\_temp\dipper-resukisu-susfs
   git init
   git branch -M main
   git add -A
   git commit -m "MI 8 dipper MIUI 12.5 ReSukiSU + SUSFS + builtin WLAN/Audio"
   git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
   git push -u origin main
   ```
2. 打开仓库页面 → **Actions** → **Build ReSukiSU + SUSFS kernel for Xiaomi Mi 8** → **Run workflow**：
   - `variant`: 选 `susfs`（若想同时留一个无 SUSFS 的对照包可选 `both`）
   - `builtin_drivers`: 保持勾选 **`true`**
3. 等待约 25–40 分钟构建完成，在 **Artifacts** 或 **Releases (`latest-susfs`)** 下载 `Image.gz-dtb-susfs`（以及 `dipper-resukisu-susfs.zip`）。

---

## 二、安全测试与刷机（强烈建议先 `fastboot boot` 临时引导）

> 已提前备份好你当前可正常开机的 boot 分区：`c:\Users\cheng\Desktop\code\_temp\boot_backup_ksu095.img`

1. **在电脑上重打包出可测试的 `boot_susfs.img`**（无需 TWRP，纯 Python 标准库）：
   ```powershell
   python tools\repack_boot.py ..\boot_backup_ksu095.img .\Image.gz-dtb-susfs ..\boot_susfs.img
   ```
2. **手机进入 Fastboot 并临时启动测试（不写入分区，重启即恢复）**：
   ```powershell
   adb reboot bootloader
   fastboot boot ..\boot_susfs.img
   ```
   - 如果卡米或黑屏：长按电源键强制重启即可自动回到原来的 KernelSU 0.9.5 系统，零风险。
3. **成功开机后依次检查**：
   - 确认 **Wi-Fi 联网、蓝牙、外放/听筒声音、相机** 全部正常；
   - 卸载旧的 `me.weishu.kernelsu`（KSU 0.9.5），前往 [Baka-SU/BakaSU Releases](https://github.com/Baka-SU/BakaSU/releases) 安装最新 **ReSukiSU / BakaSU 管理器 APK**；
   - 打开管理器确认显示已生效且内核支持 SUSFS，或在 `adb shell` 下执行：
     ```bash
     su -c "dmesg | grep -i susfs | head -n 20"
     su -c "/data/adb/ksu/bin/ksu_susfs show version"
     ```
   - 确认运行需要开启隐藏挂载体时，在模块 `service.sh` 或管理器中启用：
     ```bash
     ksu_susfs hide_sus_mnts_for_non_su_procs 1
     ```
4. **全部验证无误后固化写入 `boot` 分区**：
   ```powershell
   adb reboot bootloader
   fastboot flash boot ..\boot_susfs.img
   fastboot reboot
   ```
   （若日后需要回退：`fastboot flash boot ..\boot_backup_ksu095.img`）

---

## 参考与致谢

- 内核主干与驱动：`MiCode/Xiaomi_Kernel_OpenSource` (`dipper-q-oss`)、`MiCode/vendor_qcom_opensource_audio-kernel`、`MiCode/vendor_qcom_opensource_wlan`
- ReSukiSU (BakaSU)：`Baka-SU/BakaSU`
- SUSFS 4.9 集成脚本与补丁：`UserID114514/dipper-resukisu-build`、`JackA1ltman/NonGKI_Kernel_Build_2nd`、`simonpunk/susfs4ksu`
- 小米 8 内置 WLAN/Audio 驱动方案参考：`Ling-G/xiaomi8-sukisu-build`
