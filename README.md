# zwrt-f7005mv3

ZTE ZXHN F7005MV3 专用固件云编译仓库。
上游：[fxfall/ZWRT](https://github.com/fxfall/ZWRT) —— ImmortalWrt + Linux 7.3，中兴 ZX279133。

## 纯净编译承诺

本仓库**源码层面只编译上游原版**，不做任何补丁修改：

- 不应用任何 patch，不覆盖任何软件包，不改任何上游源文件
- 本仓库只包含 `.github/`（流水线）、`README.md` 和 `scripts/gate_zwrt.py`（定时门控脚本），不存放源码副本
- 每次构建前强制校验，任一项不过直接失败：
  1. 源码树 `git status` 必须干净（无本地改动）
  2. 构建仓库 `git ls-tree` 中不得出现 `.github/`、`README.md`、`scripts/gate_zwrt.py` 以外的文件
  3. `feeds update` / `defconfig` 之后再校验一次，确认上游跟踪文件未被改动
- 与上游 `origin/master` 不一致时只告警，仍按原版源码编译（不会引入改动）

允许写入的只有**构建选项**：设备选择（`CONFIG_TARGET_zte_zx279133_DEVICE_zte_f7005mv3`）、`CONFIG_TARGET_ROOTFS_INITRAMFS`（多出一个 RAM 启动镜像）、`CONFIG_CCACHE`（仅影响编译速度），以及下方固定插件集合的 `CONFIG_PACKAGE_*=y`。

## 固定插件集合

写在工作流 `env.EXTRA_PACKAGES` 里，构建时逐个校验是否真的被选中（上游改名/移除会直接失败，不会静默少装）。全部取自上游 `package/` 或官方 feeds，**不引入任何第三方源码**：

| 插件 | 来源 | 说明 |
| --- | --- | --- |
| `luci-app-zte-iptv` | 上游 `package/zte/` | 专用 IPTV（桥接 / 纯 fw4 OMCProxy / MSD Hub） |
| `zte-iptv-omcproxy` | 上游 `package/zte/` | 自动被上者带入，此处显式列出便于校验 |
| `zte-iptv-msd` | 上游 `package/zte/` | 自动被上者带入 |
| `luci-app-prism` | 上游 `package/fxfall/` | 轻量透明路由 + NPU 桥接（`TARGET_zte` 下用 `kmod-npu-tun`） |
| `luci-app-flowproxy` | 上游 `package/fxfall/` | 流量分流（nftables + ip-full + curl + jsonfilter） |
| `mcfast` | 上游 `package/network/services/mcfast` | tc ingress eBPF 组播快转，配合 omcproxy 使用（无 LuCI 界面） |
| `luci-app-lumen` | 上游 `package/fxfall/` | 轻量边缘网关（DDNS / ACME 证书 / 反向代理 / 端口转发） |
| `luci-app-upnp`、`luci-i18n-upnp-zh-cn` | 上游 feeds | UPnP / NAT-PMP（带入 miniupnpd-nftables） |
| `luci-app-samba4`、`luci-i18n-samba4-zh-cn` | 上游 feeds | Samba 文件共享（带入 samba4-server 及依赖库） |
| `kmod-fs-exfat`、`exfat-mkfs`、`exfat-fsck` | 上游 feeds | exFAT 读写与格式化/检查工具 |
| `kmod-fs-vfat`、`kmod-fs-ntfs3`、`kmod-nls-utf8`、`kmod-nls-cp936` | 上游 feeds | FAT32 / NTFS3 与中文文件名 |
| `iperf3` | 上游 feeds | 吞吐测试工具 |
| `luci-app-wol`、`luci-i18n-wol-zh-cn` | 上游 feeds | 网络唤醒 |
| `zerotier`、`luci-app-zerotier`、`luci-i18n-zerotier-zh-cn` | 上游 feeds | ZeroTier 组网 |
| `tailscale`、`luci-app-tailscale-community`、`luci-i18n-tailscale-community-zh-cn` | 上游 feeds | Tailscale 组网（WireGuard；需登录与 WAN） |
| `tcpdump` | 上游 feeds | 抓包诊断工具 |
| `shadow-utils`、`shadow-useradd` | 上游 feeds | 提供 `useradd`（子包须连同父项 shadow-utils 选择，并关闭 `shadow-all`） |

说明两处容易误判的地方：

- `mcfast` 也已在上游源码树内，与 `HAN767/immortalwrt` 的版本字节相同，**无需引入第三方代码**
- **不上 `luci-app-dae`**：它 `select dae-geoip` / `dae-geosite`，而这两个包依赖 feeds 里不存在的 `v2ray-geoip` / `v2ray-geosite`，选中后必然编不过；需要 Web 界面的话得另加 v2ray-geoip 源，超出「只编上游原版」范围

改插件清单请改 `.github/workflows/build.yml` 的 `EXTRA_PACKAGES` 并提交，不要靠临时输入。

体积参考：`luci-app-samba4`（含 samba4-server 与依赖库）约 +15 MB，`zerotier` 约 +4 MB，其余均 < 1 MB；`mcfast` 很小（一个二进制 + 一个 BPF 目标文件，约 100 KB），但同样需要 `bpf-headers`。


## 用法

**Actions** → **Build F7005MV3 Firmware** → **Run workflow**

| 参数 | 说明 |
| --- | --- |
| `upstream_ref` | 上游分支或提交 SHA，默认 `master` |
| `release` | 是否发 Release（默认勾选，tag 形如 `f7005mv3-20261203-0305`） |

每日 03:00（北京时间）会先由门控脚本 `scripts/gate_zwrt.py` 判断，再决定是否自动构建并发布：

- 只跟随上游 `next` 分支；无相关新提交 → 跳过
- 有 **关键路径** 提交（PON / 2.5G PHY / DHCP / 冷启动 / panic 等关键词）→ 立即构建
- 否则：距上次构建 **≥3 天且 ≥5 条相关提交** → 构建；距上次 **≥7 天** → 兜底构建
- 手动 `workflow_dispatch` 仍按输入立即构建，不受门控限制

## 产物

| 文件 | 用途 |
| --- | --- |
| `zte_f7005mv3_immortalwrt-zte-zx279133-zte_f7005mv3-squashfs-sysupgrade.bin` | 日常升级，LuCI「系统 → 备份/刷写固件」或 `sysupgrade -n` |
| `zte_f7005mv3_immortalwrt-zte-zx279133-zte_f7005mv3-initramfs.itb` | RAM 启动救援，不写 flash |
| `zte_f7005mv3_SHA256SUMS.txt` | 校验 |

Release 说明里会写明本次编译的上游 commit。

## 硬件

- SoC：ZX279133（双核 Cortex-A53），512 MiB RAM
- 光口：10G XG-PON / 10G-EPON（GN28L96 / GN28L97 BOSA 光校准）
- 电口：1× 2.5G（RTL8221B）+ 3× 1G
- 闪存：256 MiB SPI-NAND —— `16 MiB` `kernel` + `233 MiB` 共享动态 UBI

## 可选：固定签名密钥

不配也能编，只是每次构建签名密钥不同，跨构建升级时软件源校验会不一致。

```bash
usign -G -s key-build -p key-build.pub
```

Secrets 里加 `ZWRT_BUILD_KEY`（私钥）和 `ZWRT_BUILD_KEY_PUB`（公钥）。

## 耗时

首次约 1.5 小时，之后靠 ccache 通常 40–60 分钟（缓存不跨仓库）。

## 注意

- 刷机前先备份原厂分区（`kernel` / `parameter tags` / BOSA 校准区）
- 改 SN / MAC 涉及运营商认证，先确认本地 OLT 绑定策略
- 建议每次升级前留一份 `initramfs.itb`，砖机靠它 RAM 启动恢复
